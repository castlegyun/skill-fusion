"""Application boundary used by both the Jinja app and local experiment driver."""
from __future__ import annotations

import os
from pathlib import Path

from sqlalchemy.engine import make_url

from . import providers
from .report import bundle, files, public_data
from .schemas import FlowError, Invoke, Plan, Snapshot, State, MAX_MS
from .workflow import Workflow
from .freeze import verify
from .tasks import case_meta
from evals.cases import load_cases
from sources.public import fetch_skill, search_skills
from sources.snapshot import PINS
from state.store import Store

ROOT = Path(__file__).resolve().parents[1]
CLI_WARNING = ("두 CLI 모두 전역 지침의 영향을 받을 수 있습니다. 같은 공급자 안에서는 설정을 "
               "고정했지만 완벽한 격리나 공급자 간 동등성을 입증하지 않았습니다.")


def validate_db_url(database_url: str) -> str:
    """Do not write a local database outside this checkout, including via symlinks."""
    url = make_url(database_url)
    if url.get_backend_name() == "sqlite":
        if url.query or url.host:
            raise ValueError("Use a plain local SQLite path.")
        if url.database in (None, "", ":memory:"):
            return database_url
        db_path = Path(url.database).absolute()
        if (not db_path.is_relative_to(ROOT) or db_path.resolve() != db_path
                or ".." in db_path.parts or db_path.is_dir()
                or (db_path.exists() and db_path.stat().st_nlink != 1)):
            raise ValueError("SQLite path must be a project-local regular file.")
        for suffix in ("-journal", "-wal", "-shm"):
            sidecar = Path(str(db_path) + suffix)
            if sidecar.resolve() != sidecar or (sidecar.exists() and sidecar.stat().st_nlink != 1):
                raise ValueError("SQLite sidecar must remain project-local.")
    elif url.get_backend_name() not in {"postgres", "postgresql"}:
        raise ValueError("Only SQLite and Supabase Postgres URLs are supported.")
    return database_url


class Service:
    def __init__(self, database_url: str, *, trial: bool = False, invoke: Invoke | None = None,
                 fetch=None, search=None, recover: bool = True, judge_mode: str = "rubric-only"):
        self.trial = bool(trial or os.environ.get("RENDER") or os.getenv("SKILL_FUSION_MODE") == "trial")
        self.fixture = invoke is not None
        if self.fixture and os.environ.get("RENDER"):
            raise ValueError("A deployed service cannot use a test provider.")
        self.store = Store(validate_db_url(database_url))
        if recover:
            self.store.recover()
        self.flow = Workflow(self.store, invoke or providers.invoke, fetch or fetch_skill,
                             search or search_skills, judge_mode=judge_mode)

    def close(self):
        self.store.close()

    @staticmethod
    def _visible(s: Snapshot) -> Snapshot:
        return s.model_copy(update={"data": public_data(s)})

    def _load(self, experiment_id: str, owner: str) -> Snapshot:
        s = self.store.load(experiment_id, owner)
        if (s.plan.mode == "trial") != self.trial or bool(s.data.get("_fixture")) != self.fixture:
            raise FlowError("not_found", "실험을 찾을 수 없습니다.", 404)
        return s

    def read(self, experiment_id: str, owner: str) -> Snapshot:
        return self._visible(self._load(experiment_id, owner))

    def plan(self, owner: str, plan: Plan) -> Snapshot:
        if self.trial != (plan.mode == "trial"):
            raise FlowError("mode", "로컬 실험과 공개 체험을 바꿔 실행할 수 없습니다.", 403)
        plan = Plan.model_validate(plan.model_dump(mode="json"))
        if self.trial:
            if plan.candidate_urls and plan.candidate_urls != [next(iter(PINS))]:
                raise FlowError("url", "공개 체험에서는 지정된 공개 원본만 사용합니다.", 422)
            plan.model_id = os.getenv("GEMINI_MODEL", "")
            plan.candidate_urls = [next(iter(PINS))]
            plan.limits.max_tasks = min(4, plan.limits.max_tasks)
            plan.limits.max_calls = min(16, plan.limits.max_calls)
        else:
            model = providers.DEFAULT_MODELS[plan.provider]
            if plan.model_id and plan.model_id != model:
                raise FlowError("model", "비교 실험은 고정한 모델만 허용합니다.", 422)
            plan.model_id = model
        if len(set(plan.candidate_urls)) != len(plan.candidate_urls):
            raise FlowError("duplicate", "같은 주소를 중복 입력하지 마세요.", 422)
        from urllib.parse import urlsplit
        for link in plan.candidate_urls:
            try:
                parts = urlsplit(link)
                valid = (parts.scheme == "https" and parts.netloc in
                         {"github.com", "skills.sh", "www.skills.sh", "raw.githubusercontent.com"}
                         and not parts.query and not parts.fragment and not any(c.isspace() for c in link))
            except ValueError:
                valid = False
            if not valid:
                raise FlowError("url", "인증정보나 쿼리가 없는 공개 GitHub 또는 skills.sh URL만 입력하세요.", 422)
        s = self.store.create(owner, plan, trial_limit=int(os.getenv("TRIAL_MAX_RUNS_PER_VISITOR", "3")))
        eid = s.experiment_id
        self.store.update(eid, owner, state=State.DISCOVERING)
        n = len(plan.candidate_urls) or 3
        case_desc = {"full": "개발 3개와 실사례 최종 4개", "dev": "개발 3개", "trial": "체험용 개발 2개"}[plan.mode]
        discover = ("승인된 주소만 조회" if plan.candidate_urls else
                    "정해진 공개 검색어로 GitHub를 조회하고 실패 시 검증된 공개 스냅샷 이용")
        summary = (f"{discover}. 무스킬과 공개 후보 최대 {n}개, {case_desc}. "
                   f"{plan.provider} / {plan.model_id or '서버 모델 미설정'}. "
                   "목표·원문·편집 요청과 지침은 편집 모델에, 출력과 기준은 이름을 가린 평가 모델에 보냅니다. "
                   f"개선 {'활성' if plan.improve else '제외'}. "
                   f"편집 {plan.limits.max_tasks}회 · 전체 {plan.limits.max_calls}회 · "
                   f"{plan.limits.max_ms/60000:g}분 이내. 추가 지출 한도 0원. 기존 구독료는 제외합니다.")
        if plan.control_model_id:
            summary += (f" 편집은 {plan.provider}만, 계획·익명 판정·개선은 Codex CLI "
                        f"({plan.control_model_id})로 고정합니다. 두 CLI에 위 범위의 자료를 전송합니다.")
        warnings = ["표본이 작아 다른 모델·문서 전체로 일반화할 수 없습니다.",
                    "외부 스킬은 텍스트 원칙만 검토하며 스크립트·설치·외부 명령은 실행하지 않습니다."]
        if not self.trial:
            warnings += [CLI_WARNING, "출력에 도구 사용 흔적이 있으면 실패 처리합니다. 완전한 도구 감사는 아닙니다."]
        if plan.mode == "full":
            warnings.append("최종 4개는 개선 단계에서 제외했지만 검사기 검증에 쓴 실제 사례와 겹칩니다.")
        if self.fixture:
            warnings.insert(0, "모의 모델로 확인한 동작입니다. 실제 모델 품질이나 비용으로 해석하지 마세요.")
        kind = "모의 검증" if self.fixture else ("Gemini 공개 체험" if self.trial else "실제 로컬 구독 CLI")
        data = {
            "plan_summary": summary, "warnings": warnings, "execution_kind": kind,
            "judge_mode": self.flow.judge_mode, "observations": [], "candidates": [], "outputs": [],
            "dev_version": case_meta(load_cases("dev")[:2 if self.trial else 3]),
            "excluded": [], "revisions": [], "artifacts": [], "ranking": [], "cases": [],
            "_fixture": self.fixture, "_variants": [
                {"name": "무스킬", "kind": "baseline", "variant_id": "none", "content": ""}],
        }
        return self._visible(self.store.update(eid, owner, state=State.WAITING_APPROVAL, patch=data))

    def approve(self, experiment_id, owner, plan=None):
        self._load(experiment_id, owner)
        return self._visible(self.store.approve(experiment_id, owner, plan))

    def step(self, experiment_id, owner):
        s = self._load(experiment_id, owner)
        if s.data.get("judge_mode") != self.flow.judge_mode:
            raise FlowError("judge", "재개하려면 같은 평가 기준을 사용하세요.")
        if (s.state in {State.BENCHMARKING, State.OPTIMIZING} and
                s.data.get("dev_version") != case_meta(load_cases("dev")[:2 if self.trial else 3])):
            raise FlowError("dataset_changed", "개발 자료가 바뀌었습니다. 새 계획으로 시작하세요.", 409)
        return self._visible(self.flow.step(s, owner))

    def pause(self, experiment_id, owner):
        self._load(experiment_id, owner)
        return self._visible(self.store.pause(experiment_id, owner))

    def resume(self, experiment_id, owner):
        current = self._load(experiment_id, owner)
        if current.data.get("final_confirmation_pending"):
            raise FlowError("confirm_final", "고정한 후보와 평가 조건을 먼저 확인하세요.", 409)
        return self._visible(self.store.resume(experiment_id, owner))

    def confirm_final(self, experiment_id, owner, manifest_sha256: str):
        current = self._load(experiment_id, owner)
        if (current.state != State.PAUSED or not current.data.get("final_confirmation_pending")
                or current.data["frozen"]["manifest_sha256"] != manifest_sha256):
            raise FlowError("confirm_final", "현재 실험과 일치하는 승인 정보가 필요합니다.", 409)
        verify(current)
        self.store.update(experiment_id, owner, expected_version=current.version, patch={
            "final_confirmation_pending": False, "final_confirmed": True})
        return self._visible(self.store.resume(experiment_id, owner))

    def acknowledge_unknown(self, experiment_id, owner, key):
        self._load(experiment_id, owner)
        return self._visible(self.store.acknowledge_unknown(experiment_id, owner, key))

    def cancel(self, experiment_id, owner):
        s = self._load(experiment_id, owner)
        if s.state in {State.COMPLETED, State.FAILED, State.CANCELLED, State.BUDGET_EXHAUSTED}:
            raise FlowError("state", "이미 종료된 실험입니다.")
        return self._visible(self.store.update(experiment_id, owner, state=State.CANCELLED,
                                               patch={"stop_reason": "사용자가 취소했습니다."}))

    def review(self, experiment_id, owner, decision):
        s = self._load(experiment_id, owner)
        if decision not in {"adopt", "reject"}:
            raise FlowError("decision", "채택 또는 거절을 선택하세요.", 422)
        if decision == "adopt" and s.data.get("recommendation", "hold") == "hold":
            raise FlowError("hold", "근거가 부족한 결과는 채택할 수 없습니다.")
        return self._visible(self.store.review(experiment_id, owner, decision))

    def download(self, experiment_id, owner, name):
        s = self._load(experiment_id, owner)
        if name == "freeze.json" and s.data.get("frozen"):
            import json
            return (json.dumps(s.data["frozen"], ensure_ascii=False, indent=2) + "\n").encode(), "application/json"
        if (s.state not in {State.WAITING_REVIEW, State.COMPLETED, State.BUDGET_EXHAUSTED,
                           State.FAILED, State.CANCELLED} or name not in s.data.get("artifacts", [])):
            raise FlowError("not_found", "다운로드할 수 없는 파일입니다.", 404)
        payload = files(s)
        if name == "bundle.zip":
            return bundle(payload), "application/zip"
        if name not in payload:
            raise FlowError("not_found", "파일을 찾을 수 없습니다.", 404)
        mime = "application/json" if name.endswith(".json") else "text/plain; charset=utf-8"
        return payload[name], mime
