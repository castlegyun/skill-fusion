"""End-to-end engine contracts. The fake model and the synthetic final set imply no quality claim."""
from __future__ import annotations

from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

import pytest
from pydantic import ValidationError

from engine import workflow
from engine.schemas import Error, FetchOut, FlowError, Limits, ModelResult, Plan, SearchOut, State
from engine.service import Service
from evals.cases import load_cases
from sources.snapshot import PINS
from state.policy import ACTIVE

URLS = list(PINS)
OWNER = "fixture-owner"


class Replies:
    def __init__(self, *, weak=True, wrong=False):
        self.requests = []
        self.weak = weak
        self.wrong = wrong
        self.revisions = 0

    def __call__(self, request):
        assert request.approved
        self.requests.append(request)
        payload = json.loads(request.prompt.splitlines()[-1])
        if request.role == "plan":
            action = "fetch_skill" if payload["approved_url_count"] else "search_skills"
            return ModelResult(output=json.dumps({
                "action": "search_skills" if self.wrong else action, "reason": "fixture"}))
        if request.role == "edit":
            text = payload["source"]
            if self.weak and "name: technical-editing" in payload["skill_text"]:
                text = "[weak] " + text
            return ModelResult(output=text)
        if request.role == "optimize":
            assert "final" not in payload
            self.revisions += 1
            return ModelResult(output=f"Keep exact quotes. Revision {self.revisions}.")
        assert request.role == "judge"
        assert not {"name", "variant_id", "popularity", "skill_text", "case_id"} & payload.keys()
        entries = [
            {"category": cat, "index": i, "status": "지킴", "evidence": "모의 근거"}
            for cat in ("must_keep_meaning", "must_not_add")
            for i in range(1, len(payload[cat]) + 1)
        ]
        if payload["output"].startswith("[weak]"):
            entries[0]["status"] = "위반"
        return ModelResult(output=json.dumps(
            {"criteria": entries, "readability": 4, "notes": ["모의 참고"]}, ensure_ascii=False))


def create(service, **options):
    defaults = dict(goal="처음 읽는 독자에게 쉽게 편집", candidate_urls=URLS[:1], mode="dev")
    return service.plan(OWNER, Plan(**{**defaults, **options}))


def drive(service, snap):
    for _ in range(150):
        if snap.state not in ACTIVE:
            return snap
        snap = service.step(snap.experiment_id, OWNER)
    pytest.fail("service did not terminate")


@pytest.fixture
def model():
    return Replies()


@pytest.fixture
def service(model):
    engine = Service("sqlite:///:memory:", invoke=model)
    yield engine
    engine.close()


@pytest.fixture
def synthetic_final(monkeypatch):
    seen = []
    dev = load_cases("dev")
    def loader(split):
        seen.append(split)
        if split == "dev":
            return dev
        assert split == "final"
        return [dev[i % 3].model_copy(update={"case_id": f"practice-{i}", "split": "final"})
                for i in range(4)]
    monkeypatch.setattr(workflow, "load_cases", loader)
    return seen


def test_full_flow_frozen_before_final(service, model, synthetic_final):
    s = create(service, mode="full", candidate_urls=URLS, provider="claude_cli",
               control_model_id="gpt-6.3-astra")
    eid = s.experiment_id
    with pytest.raises(FlowError):
        service.step(eid, OWNER)
    assert not model.requests and s.calls == 0
    s = drive(service, service.approve(eid, OWNER))
    assert s.state == State.PAUSED and "final" not in synthetic_final
    assert len(s.data["frozen"]["candidates"]) == 5
    assert len(s.data["revisions"]) == 2 and s.tasks == 18
    frozen = json.loads(service.download(eid, OWNER, "freeze.json")[0])
    assert frozen == s.data["frozen"]
    with pytest.raises(FlowError):
        service.resume(eid, OWNER)
    with pytest.raises(FlowError):
        service.confirm_final(eid, OWNER, "bad")
    s = drive(service, service.confirm_final(eid, OWNER, frozen["manifest_sha256"]))
    assert s.state == State.WAITING_REVIEW and "final" in synthetic_final
    assert s.tasks == 38 and s.calls <= 100 and s.decision is None
    assert len(s.data["outputs"]) == 38 and len(s.data["candidates"]) == 3
    assert all(not k.startswith("_") for k in s.data)
    assert all(r.provider == ("claude_cli" if r.role == "edit" else "codex_cli") for r in model.requests)
    assert s.data["recommendation"] == "none"
    assert any(r["kind"] == "improved" for r in s.data["revisions"])
    assert "기존에 통과한 문제" in s.data["reason"]
    with pytest.raises(FlowError):
        service.download(eid, "other", "bundle.zip")
    with pytest.raises(FlowError):
        service.download(eid, OWNER, "../file")
    with ZipFile(BytesIO(service.download(eid, OWNER, "bundle.zip")[0])) as z:
        assert z.testzip() is None and "SKILL.md" not in z.namelist()
        record = json.loads(z.read("benchmark.json"))
        assert record["recommendation"] == "none" and record["execution_kind"] == "모의 검증"
        assert record["outputs"][0]["notes"] == ["모의 참고"]
    assert service.review(eid, OWNER, "adopt").state == State.COMPLETED
    with pytest.raises(FlowError):
        service.review(eid, OWNER, "adopt")


def test_weaker_rewrite_never_beats_existing(service):
    s = drive(service, service.approve(create(service).experiment_id, OWNER))
    assert all(r["passed"] is False for r in s.data["outputs"] if r["variant_id"].startswith("v-"))
    assert s.data["recommendation"] == "none" and s.data["ranking"][0]["passed"] == 3


def test_partial_report_at_cap(service, model):
    s = create(service, limits=Limits(max_calls=4))
    s = drive(service, service.approve(s.experiment_id, OWNER))
    assert s.state == State.BUDGET_EXHAUSTED and s.calls == 4 and s.tasks == 1
    assert len(model.requests) == 3 and len(s.data["outputs"]) == 1
    body, mime = service.download(s.experiment_id, OWNER, "benchmark.json")
    raw = json.loads(body)
    assert raw["calls"] == 4 and raw["stop_reason"] and raw["recommendation"] == "hold"
    assert service.step(s.experiment_id, OWNER).calls == 4


def test_e3_replay_public_license_exclusion(model):
    row = json.loads(Path("runs/public/live.json").read_bytes())["license_check"]["output"]
    engine = Service("sqlite:///:memory:", invoke=model, fetch=lambda _: FetchOut.model_validate(row))
    s = create(engine, candidate_urls=[row["url"]])
    s = drive(engine, engine.approve(s.experiment_id, OWNER))
    assert not s.data["candidates"] and s.tasks == 0
    assert s.data["excluded"][0]["license_status"] == "unknown"
    assert s.data["recommendation"] == "hold" and len(model.requests) == 1
    assert "SKILL.md" not in s.data["artifacts"]
    with pytest.raises(FlowError):
        engine.review(s.experiment_id, OWNER, "adopt")
    assert engine.review(s.experiment_id, OWNER, "reject").state == State.COMPLETED
    engine.close()


def test_trial_fixed_model_quotas_and_no_other_cli(monkeypatch, model):
    monkeypatch.setenv("TRIAL_MAX_RUNS_PER_VISITOR", "1")
    engine = Service("sqlite:///:memory:", trial=True, invoke=model)
    with pytest.raises(ValidationError):
        create(engine, mode="trial", provider="gemini", improve=False, control_model_id="gpt-6.3-astra")
    s = create(engine, mode="trial", provider="gemini", improve=False)
    assert s.plan.limits.max_tasks == 4
    s = drive(engine, engine.approve(s.experiment_id, OWNER))
    assert s.state == State.WAITING_REVIEW and s.tasks == 4 and s.calls <= 16
    assert all(r.provider == "gemini" for r in model.requests)
    with pytest.raises(FlowError):
        create(engine, mode="trial", provider="gemini", improve=False)
    engine.close()


def test_raw_trial_without_key_fails_without_charging(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_FREE_VERIFIED", raising=False)
    engine = Service("sqlite:///:memory:", trial=True)
    s = create(engine, mode="trial", provider="gemini", improve=False)
    s = drive(engine, engine.approve(s.experiment_id, OWNER))
    assert s.state == State.FAILED and s.trace[-1].error.code == "missing_key"
    assert s.spent_usd == 0 and not s.data["outputs"]
    result = json.loads(engine.download(s.experiment_id, OWNER, "benchmark.json")[0])
    assert result["observed_incremental_cost_usd"] is None
    engine.close()


def test_browser_local_approval_chain(service, synthetic_final, monkeypatch):
    """Real Chromium + uvicorn + service, mock model and non-held-out final cases."""
    import os
    import socket
    import threading
    import time

    from web.main import create_app
    import uvicorn

    browsers = os.getenv("PLAYWRIGHT_BROWSERS_PATH")
    if not browsers or not Path(browsers).is_dir():
        pytest.skip("Set PLAYWRIGHT_BROWSERS_PATH to the local Chromium installation for UI verification.")
    ply = pytest.importorskip("playwright.sync_api")
    monkeypatch.setenv("SKILL_FUSION_MODE", "local")
    with socket.socket() as http:
        http.bind(("127.0.0.1", 0))
        port = http.getsockname()[1]
        base = f"http://127.0.0.1:{port}"
        app = create_app(service, trial=False)
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, workers=1,
                                                access_log=False, log_level="error", ws="none"))
        t = threading.Thread(target=server.run, kwargs={"sockets": [http]}, daemon=True)
        t.start()
        try:
            for _ in range(150):
                if server.started:
                    break
                time.sleep(.1)
            assert server.started
            with ply.sync_playwright() as runtime:
                browser = runtime.chromium.launch(headless=True)
                page = browser.new_page(accept_downloads=True, viewport={"width": 390, "height": 850})
                page.set_default_timeout(65000)
                errors = []
                page.on("pageerror", lambda e: errors.append(type(e).__name__))
                page.on("response", lambda r: errors.append(r.status) if r.status >= 400 else None)
                page.route("**/*", lambda r: r.continue_() if r.request.url.startswith(base + "/") else r.abort())
                assert page.goto(base + "/").status == 200
                print("fixture Chromium", browser.version, "NEW width 390", flush=True)
                page.locator("[data-goal]").first.click()  # 첫 화면(12-15 E안)은 예시 넣기 대신 예시 버튼 3개
                page.locator("#skill-settings > summary").click()  # 첫 화면(12-15 E안)은 스킬 주소 칸을 접어 둔다
                page.locator("#candidate_urls").fill("\n".join(URLS))
                page.locator("details.advanced > summary").click()
                page.locator("#provider").select_option("claude_cli")
                page.locator("#fixed_control").check()
                page.locator("#plan").click()
                page.locator("main[data-state=WAITING_APPROVAL]").wait_for()
                print("fixture WAITING_APPROVAL", flush=True)
                assert page.locator("body").bounding_box()["width"] <= 390
                page.locator("#approve").click()
                page.locator("#trace li").first.wait_for()
                page.locator("#pause").click()
                page.locator("main[data-state=PAUSED]").wait_for()
                print("fixture PAUSED, reloading and resuming", flush=True)
                page.reload()
                page.locator("#resume").click()
                page.locator("#manifest").wait_for()
                assert "final" not in synthetic_final
                with page.expect_download() as manifest:
                    page.locator("#manifest").click()
                frozen = json.loads(manifest.value.path().read_bytes())
                assert len(frozen["candidates"]) == 5
                print("fixture frozen before final", len(frozen["candidates"]), "candidates", flush=True)
                page.locator('#freeze input[name="confirm"]').check()
                page.locator("#confirm_final").click()
                page.locator("main[data-state=VALIDATING]").wait_for()
                page.set_viewport_size({"width": 1280, "height": 900})
                page.locator("main[data-state=WAITING_REVIEW]").wait_for()
                page.locator("#outputs summary").first.click()
                assert page.locator("#outputs pre").first.is_visible()
                assert page.locator("#outputs .advisory").first.is_visible()
                print("fixture WAITING_REVIEW width 1280; notes visible", flush=True)
                with page.expect_download() as download:
                    page.locator('#downloads a[href$="bundle.zip"]').click()
                with ZipFile(download.value.path()) as z:
                    raw = json.loads(z.read("benchmark.json"))
                    assert raw["frozen"] == frozen
                    assert raw["tasks"] == 38 and raw["decision"] is None
                    assert z.testzip() is None
                    print("fixture ZIP OK", raw["tasks"], "tasks", raw["calls"], "calls", flush=True)
                page.locator("#adopt").click()
                page.locator("main[data-state=COMPLETED]").wait_for()
                assert not errors
                print("fixture COMPLETED, JS/HTTP errors:", errors, flush=True)
                browser.close()
        finally:
            server.should_exit = True
            t.join(10)
            assert not t.is_alive()


@pytest.mark.parametrize("repair_succeeds", [True, False])
def test_trial_gemini_schema_repair_is_one_budgeted_attempt(repair_succeeds):
    normal = Replies(weak=False)
    first_pair = []
    pair_payload = None

    def model(request):
        nonlocal pair_payload
        if request.role == "judge":
            payload = json.loads(request.prompt.splitlines()[-1])
            if pair_payload is None:
                pair_payload = payload
            if payload == pair_payload and len(first_pair) < 2:
                first_pair.append(request)
                if len(first_pair) == 1 or not repair_succeeds:
                    return ModelResult(output="{bad JSON")
        return normal(request)

    with_service = Service("sqlite:///:memory:", trial=True, invoke=model)
    try:
        s = create(with_service, mode="trial", provider="gemini", improve=False)
        s = drive(with_service, with_service.approve(s.experiment_id, OWNER))
        assert s.state == State.WAITING_REVIEW
        assert len(first_pair) == 2
        first, second = first_pair
        assert first.judge_schema == second.judge_schema == "rubric-only"
        assert "previous verdict" not in first.prompt and "previous verdict" in second.prompt
        assert first.prompt.splitlines()[-1] == second.prompt.splitlines()[-1]
        judge_calls = [row for row in s.trace if row.tool == "evaluate_result"]
        first_key = judge_calls[0].key
        assert sorted(row.attempt for row in judge_calls if row.key == first_key) == [1, 2]
        assert len(judge_calls) == 5
        assert s.calls == len(s.trace) <= s.plan.limits.max_calls
        assert s.data["outputs"][0]["judge_status"] == ("success" if repair_succeeds else "failed")
    finally:
        with_service.close()
