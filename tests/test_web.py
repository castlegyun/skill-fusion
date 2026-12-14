"""HTTP contract tests. No external network, credentials, generated reports or model calls."""
import re
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
import yaml
from fastapi.testclient import TestClient

from engine.schemas import FlowError, Snapshot, State, Trace, Usage
from web.main import create_app

ID = "a" * 32
PATH = f"/experiments/{ID}"
GOAL = "수치와 인용을 유지하며 설치 안내를 쉽게 고쳐 줘."


class FixtureService:
    def __init__(self):
        self.calls = 0
        self.started, self.release = Event(), Event()
        self.release.set()

    def plan(self, owner, plan):
        self.owner = owner
        self.snap = Snapshot(
            experiment_id=ID, state=State.WAITING_APPROVAL, plan=plan,
            data={"plan_summary": "비교할 후보", "candidates": [
                {"name": "example", "url": "https://github.com/a/b", "sha": "123456",
                 "license_id": "MIT", "content_sha256": "abcd", "observed_at": "2026-01-01"},
                {"name": "<unsafe>", "url": "javascript:alert(1)", "reason": "라이선스 불명"},
            ]},
        )
        return self.snap

    def read(self, eid, owner):
        if owner != self.owner or eid != ID:
            raise FlowError("missing", "실험을 찾을 수 없습니다.", 404)
        return self.snap

    def change(self, state):
        self.snap.state = state
        self.snap.version += 1
        return self.snap

    def approve(self, eid, owner):
        self.read(eid, owner).approved = True
        return self.change(State.BENCHMARKING)

    def pause(self, eid, owner):
        return self.change(State.PAUSED)

    def acknowledge_unknown(self, eid, owner, key):
        self.snap.data["reviewed_unknown"] = [key]
        return self.change(State.PAUSED)

    def resume(self, eid, owner):
        return self.change(State.BENCHMARKING)

    def step(self, eid, owner):
        self.read(eid, owner)
        self.calls += 1
        self.started.set()
        assert self.release.wait(8)
        self.snap.trace = [
            Trace(key="execution", status="success", tool="run_task", purpose="원문 편집",
                  input_summary="입력 예시", output_summary="출력 예시", started_at=2,
                  usage=Usage(input_tokens=21, output_tokens=18, cost_usd=0), duration_ms=17),
            Trace(key="read", status="success", tool="fetch_skill", purpose="라이선스", started_at=1),
        ]
        self.snap.data.update(
            recommendation="baseline", reason="보존 조건 위반 없음",
            execution_kind="fixture", observations=["추가 검색 중단"],
            excluded=[dict(url="https://github.com/example/none", reason="재배포 불가")],
            revisions=[dict(variant_id="new", reason="인용 보존 지침 추가")],
            outputs=[dict(case_id="d1", variant_id="baseline", split="dev",
                          output="<script>alert(2)</script>", passed=True, evidence=["분모 보존"])],
            ranking=[dict(name="스킬 없음", variant_id="baseline", total=3, passed=2,
                          unknown=1, task_cost_usd=0, mean_readability=4.5)],
        )
        return self.change(State.WAITING_REVIEW)

    def review(self, eid, owner, decision):
        self.read(eid, owner).decision = decision
        self.snap.data["artifacts"] = ["REPORT.md", "bundle.zip"]
        return self.change(State.COMPLETED)

    def download(self, eid, owner, name):
        assert name in self.read(eid, owner).data["artifacts"]
        return b"fixture", "text/markdown"


def token(client):
    page = client.get("/")
    assert page.status_code == 200
    assert "httponly" in page.headers["set-cookie"].lower()
    return re.search(r'name="csrf" value="([^"]+)"', page.text)[1]


@pytest.fixture
def web(monkeypatch):
    monkeypatch.delenv("RENDER", raising=False)
    monkeypatch.delenv("SKILL_FUSION_DEPLOYED", raising=False)
    engine = FixtureService()
    with TestClient(create_app(engine, trial=False)) as client:
        yield client, engine, {"csrf": token(client)}


def test_preview_approve_resume_review_and_download(web):
    c, engine, auth = web
    preview = c.post("/experiments", data={**auth, "goal": GOAL, "improve": "on"})
    assert preview.url.path == PATH and "비교할 후보" in preview.text and GOAL in preview.text
    assert "&lt;unsafe&gt;" in preview.text and 'href="javascript:' not in preview.text
    assert not engine.calls and engine.snap.plan.improve
    assert c.post(PATH + "/approve", data={**auth, "version": 9}).status_code == 409
    running = c.post(PATH + "/approve", data={**auth, "version": 0})
    assert 'id="poll"' in running.text and engine.snap.approved
    assert c.get("/static/ui.js").status_code == c.get("/static/ui.css").status_code == 200
    assert c.get(PATH).status_code == 200 and not engine.calls  # no side effects on GET
    assert 'id="resume"' in c.post(PATH + "/pause", data=auth).text
    c.post(PATH + "/resume", data=auth)
    assert c.post(PATH + "/step", data={**auth, "version": 1}).status_code == 204
    assert not engine.calls  # stale browser
    assert c.post(PATH + "/step", data={**auth, "version": 3}).status_code == 204
    result = c.get(PATH).text
    assert result.index("fetch_skill") < result.index("run_task")
    for label in ["원문 편집", "입력 예시", "출력 예시", "성공", "17 ms", "입력 21", "출력 18",
                  "$0.0000", "2 / 2", "4.5", "분모 보존", "abcd", "라이선스 불명", "&lt;script&gt;",
                  "fixture", "추가 검색 중단", "재배포 불가", "인용 보존 지침 추가"]:
        assert label in result
    assert "<script>alert" not in result
    assert "참고(감점 없음)" not in result and "세부 기준 판정" not in result
    assert "REPORT.md" in c.post(PATH + "/adopt", data=auth).text
    assert engine.snap.decision == "adopt"
    report = c.get(PATH + "/files/REPORT.md")
    assert report.content == b"fixture" and "attachment" in report.headers["content-disposition"]
    assert c.get(PATH + "/files/..%5Csecret").status_code == 404
    assert PATH in c.get("/").text


def test_result_displays_advisory_and_criteria_without_rescoring(web):
    c, engine, auth = web
    c.post("/experiments", data={**auth, "goal": GOAL})
    c.post(PATH + "/approve", data={**auth, "version": 0})
    c.post(PATH + "/step", data={**auth, "version": 1})
    outputs = engine.snap.data["outputs"]
    outputs[0].update(
        notes=["<advisory>독자에게 낯선 단어를 설명하면 좋습니다.</advisory>"],
        criteria=[dict(category="must_keep_meaning", index=1, status="지킴",
                       rule="<rule>분모를 유지한다</rule>", evidence="<evidence>대상 24명 유지</evidence>")],
    )
    outputs.append(dict(case_id="d2", variant_id="original", split="dev", output="편집 예시",
                        passed=False, evidence=[], notes=[],
                        criteria=[dict(category="must_not_add", index=1, status="위반",
                                       rule="새 주장을 추가하지 않는다", evidence="출처 없는 효과 주장")]))
    page = c.get(PATH)
    assert page.status_code == 200
    # One card per document; each card shows every condition side by side.
    body = page.text.split('id="outputs">', 1)[1].split("</section>", 1)[0]
    cards = body.split('<details class="doc"')[1:]
    assert len(cards) == 2
    assert 'class="chip success">' in cards[0] and "통과</span>" in cards[0]
    assert 'class="chip failed">' in cards[1] and "위반</span>" in cards[1]
    for label in ("참고(감점 없음)", "뜻 지키기 1", "지킴", "&lt;rule&gt;분모를 유지한다",
                  "근거: &lt;evidence&gt;대상 24명 유지", "&lt;advisory&gt;독자에게 낯선 단어"):
        assert label in cards[0]
    assert all(tag not in body for tag in ("<rule>", "<evidence>", "<advisory>"))
    assert "참고(감점 없음)" not in cards[1]
    for label in ("없는 말 넣지 않기 1", "새 주장을 추가하지 않는다", "근거: 출처 없는 효과 주장"):
        assert label in cards[1]
    assert "추천: 스킬 없음" in page.text and "2 / 2" in page.text


def test_owner_csrf_and_origin(web):
    c, engine, auth = web
    assert c.post("/experiments", data={"goal": GOAL}).status_code == 403
    assert c.post("/experiments", data=auth, headers={"Origin": "https://example.org"}).status_code == 403
    data = {**auth, "goal": GOAL}
    assert c.post("/experiments", data={**data, "candidate_urls": "https://127.0.0.1/a"}).status_code == 422
    c.post("/experiments", data=data)
    with TestClient(c.app) as other:
        second = token(other)
        assert c.get(PATH).status_code == 200
        assert other.get(PATH).status_code == 404
        assert other.post(PATH + "/approve", data={"csrf": second, "version": 0}).status_code == 404
        assert other.get(PATH + "/files/REPORT.md").status_code == 404
        assert engine.snap.approved is False


def test_unknown_requires_confirmation_before_resume(web):
    c, engine, auth = web
    c.post("/experiments", data={**auth, "goal": GOAL})
    engine.change(State.PAUSED)
    engine.snap.trace = [Trace(key="x", status="unknown", tool="run_task", purpose="edit", started_at=1)]
    assert 'id="resume"' not in c.get(PATH).text
    ack = PATH + "/acknowledge_unknown"
    assert c.post(ack, data={**auth, "key": "x"}).status_code == 400
    result = c.post(ack, data={**auth, "key": "x", "confirm": "1"})
    assert 'id="resume"' in result.text and not engine.calls


def test_two_tabs_cannot_start_parallel_steps(web):
    c, engine, auth = web
    c.post("/experiments", data={**auth, "goal": GOAL})
    c.post(PATH + "/approve", data={**auth, "version": 0})
    engine.release.clear()
    with ThreadPoolExecutor(1) as pool:
        data = {**auth, "version": 1}
        first = pool.submit(c.post, PATH + "/step", data=data)
        try:
            assert engine.started.wait(3)
            assert c.post(PATH + "/step", data=data).status_code == 204
            assert engine.calls == 1
        finally:
            engine.release.set()
        assert first.result().status_code == 204


def test_render_forces_trial(monkeypatch):
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.setenv("SECRET_KEY", "test" * 10)
    monkeypatch.setenv("GEMINI_API_KEY", "fixture")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-fixture")
    monkeypatch.setenv("GEMINI_FREE_VERIFIED", "1")
    engine = FixtureService()
    with TestClient(create_app(engine, trial=False), base_url="https://testserver") as c:
        data = {"csrf": token(c), "goal": GOAL}
        assert "codex_cli" not in c.get("/").text
        assert 'id="candidate_urls"' not in c.get("/").text
        for opposite in ({"candidate_urls": "https://github.com/example/elsewhere"},
                         {"fixed_control": "on"}):
            assert c.post("/experiments", data={**data, **opposite}).status_code == 422
        for override in ({"provider": "claude_cli"}, {"improve": "on"}, {"mode": "full"},
                         {"candidate_urls": "https://github.com/a/b\nhttps://github.com/b/c"}):
            assert c.post("/experiments", data={**data, **override}).status_code == 422
        assert c.post("/experiments", data={**data, "max_tasks": 38}).status_code == 200
        plan = engine.snap.plan
        assert plan.mode == "trial" and plan.provider == "gemini" and not plan.improve
        assert (plan.limits.max_tasks, plan.limits.max_calls) == (4, 16)


def test_render_blueprint_contains_no_credentials():
    config = yaml.safe_load(Path("render.yaml").read_text(encoding="utf-8"))["services"][0]
    assert config["plan"] == "free" and config["healthCheckPath"] == "/healthz"
    assert "web.main:app" in config["startCommand"] and "--workers 1" in config["startCommand"]
    env = {row["key"]: row for row in config["envVars"]}
    assert env["SKILL_FUSION_MODE"]["value"] == "trial"
    assert env["SECRET_KEY"]["generateValue"] is True
    assert env["DATABASE_URL"]["value"] == "sqlite:///./skill_fusion.db"
    assert "EXAONE_API_KEY" not in env
    for key in ["GEMINI_API_KEY", "GEMINI_MODEL", "GEMINI_FREE_VERIFIED"]:
        assert env[key]["sync"] is False and "value" not in env[key]


def test_watch_only_view_never_starts_polling(web):
    c, engine, auth = web
    c.post("/experiments", data={**auth, "goal": GOAL})
    running = c.post(PATH + "/approve", data={**auth, "version": 0})
    assert 'id="poll"' in running.text
    watch = c.get(PATH + "?watch=1").text
    assert 'id="poll"' not in watch and "이어서 진행하기" in watch and not engine.calls
    assert 'href="' + PATH + '?watch=1"' in running.text  # error link opens the read-only view


def test_stopped_run_says_what_happened_and_what_to_do(web):
    c, engine, auth = web
    c.post("/experiments", data={**auth, "goal": GOAL})
    engine.change(State.PAUSED)
    engine.snap.data["cases"] = [dict(case_id="d1", split="dev")]
    engine.snap.data["outputs"] = [dict(case_id="d1", variant_id="none", name="무스킬", split="dev",
                                        judge_status="pending", passed=None, output="x")]
    engine.snap.trace = [Trace(key="j", status="unknown", tool="evaluate_result", purpose="judge",
                               input_summary="d1 · 출력 1자", started_at=1)]
    stuck = c.get(PATH).text
    assert "AI 응답을 받지 못해 멈췄어요" in stuck and "지금 상태" in stuck and "할 일" in stuck
    assert "연습 문서 1의" in stuck and "응답 없음" in stuck and "채점 중" not in stuck
    assert "AI 서비스의 일시 오류일 수 있어요" in stuck and "무료 Gemini" not in stuck  # local wording
    done = c.post(PATH + "/acknowledge_unknown", data={**auth, "key": "j", "confirm": "1"}).text
    assert "잠시 멈춰 있어요" in done and "이어서 실행" in done and "지금 상태" in done
