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
