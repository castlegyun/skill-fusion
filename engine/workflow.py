"""One bounded observation and next action per step; external effects are checkpointed."""
from __future__ import annotations

from functools import partial
from hashlib import sha256
from threading import Lock

from evals.cases import load_cases
from sources.snapshot import PINS, shortlist
from state.store import Store
from .policy import accepted, frozen_variants, needs_revision, optimization_request, plan_request, proposal
from .report import HOLD, decide, export_result, files, save_variant
from .schemas import (CallSpec, ExportIn, FetchIn, FetchOut, FlowError, ModelResult,
                      SaveVariantIn, SearchIn, SearchOut, Snapshot, State)
from .tasks import budget_timeout, case_meta, next_pair, work_one
from .freeze import freeze, verify


class Workflow:
    def __init__(self, store: Store, invoke, fetch, search, *, judge_mode="rubric-only"):
        self.store, self.invoke, self.fetch, self.search = store, invoke, fetch, search
        self.judge_mode = judge_mode
        # Single-process Render. Locks only serialize the same run (hash stripes).
        self._locks = [Lock() for _ in range(127)]

    def _save(self, s, owner, patch=None, state=None):
        return self.store.update(s.experiment_id, owner, state=state, patch=patch)

    def _call(self, s, owner, key, tool, purpose, summary, fn, max_ms=10):
        spec = CallSpec(key=key, tool=tool, purpose=purpose, input_summary=summary,
                        max_ms=max_ms)
        return self.store.execute(s.experiment_id, owner, spec, fn)

    def _dispatch(self, s, request):
        if request.role != "edit" and s.plan.control_model_id:
            request = request.model_copy(update={
                "provider": "codex_cli", "model_id": s.plan.control_model_id})
        return self.invoke(request)

    def _model(self, s, owner, request, key, purpose, summary):
        raw = self._call(s, owner, key, request.role, purpose, summary,
                         lambda: self._dispatch(s, request), round(request.timeout_s*1000))
        return ModelResult.model_validate(raw)

    def step(self, s: Snapshot, owner: str) -> Snapshot:
        lock = self._locks[int(s.experiment_id[:8], 16) % len(self._locks)]
        if not lock.acquire(blocking=False):
            raise FlowError("busy", "이 실행을 처리하고 있습니다.")
        try:
            current = self.store.load(s.experiment_id, owner)
            if current.version != s.version:
                return current
            if not s.approved:
                raise FlowError("approval_required", "실험 계획을 먼저 승인하세요.")
            if s.state not in (State.BENCHMARKING, State.OPTIMIZING, State.VALIDATING):
                return s
            if s.elapsed_ms >= s.plan.limits.max_ms:
                return self._partial(self._save(s, owner, {"stop_reason": "실행 시간 상한 도달"},
                                                State.BUDGET_EXHAUSTED), owner)
            try:
                return self._next(current, owner)
            except FlowError:
                current = self.store.load(s.experiment_id, owner)
                if current.state in (State.BUDGET_EXHAUSTED, State.FAILED):
                    return self._partial(current, owner)
                if current.state in (State.PAUSED, State.CANCELLED):
                    return current
                raise
        finally:
            lock.release()

    def _partial(self, s, owner):
        # No extra paid or counted effects once the budget has stopped the run.
        patch = {"recommendation": HOLD, "reason": "중도 종료: 확보한 출력과 판정만 제공합니다.",
                 "artifacts": ["bundle.zip", *files(s)]}
        return self._save(s, owner, patch)

    def _next(self, s: Snapshot, owner):
        p, d = s.plan, s.data
        obs = d["observations"]
        if "recommendation" in d:
            req = ExportIn(experiment_id=s.experiment_id, recommendation_id=d["recommendation"])
            result = self._call(s, owner, "export", "export_result", "보고서와 허용된 파일 내보내기",
                                "현 실험만 · ZIP 및 개별 파일", lambda: export_result(req, s))
            if result["status"] != "success":
                return self._partial(self._save(s, owner, {"stop_reason": "내보내기 실패"},
                                                State.FAILED), owner)
            return self._save(s, owner, {"artifacts": result["artifact_ids"]}, State.WAITING_REVIEW)
        if s.state == State.BENCHMARKING and not d.get("_discovered"):
            return self._discover(s, owner)

        if s.state == State.OPTIMIZING:
            return self._optimize(s, owner)

        # No final cases are read until development methods have been frozen.
        split = "final" if s.state == State.VALIDATING else "dev"
        if split == "final":
            if s.data.get("final_confirmation_pending") or not s.data.get("final_confirmed"):
                return self._save(s, owner, {"stop_reason": "조건 동결 완료. 최종 4문제 실행을 확인하세요."},
                                  State.PAUSED)
            verify(s)
        cases = load_cases(split)
        if p.mode == "trial":
            cases = cases[:2]
        variants = [v for v in d["_variants"]
                    if split == "dev" or v["variant_id"] in d["_frozen"]]
        if not any(v["split"] == split for v in d["cases"]):
            return self._save(s, owner, {"cases": [*d["cases"], *case_meta(cases)]})
        pair = next_pair(s, cases, variants)
        if pair:
            return work_one(self.store, s, owner, *pair, invoke=partial(self._dispatch, s), judge_mode=self.judge_mode)
        if split == "dev":
            return self._observe(s, owner)
        return self._rank(s, owner, variants, split, len(cases))

    def _discover(self, s, owner):
        p, d = s.plan, s.data
        obs, warnings = d["observations"], d["warnings"]
        manual = bool(p.candidate_urls)
        if "planner" not in d:
            if p.mode == "trial":
                proposed = {"proposed": "fetch_skill", "selected": "fetch_skill",
                            "expected": "fetch_skill", "wrong_tool": False, "reason": "고정 체험 후보"}
            else:
                req = plan_request(p, budget_timeout(s))
                result = self._model(s, owner, req, "plan:first", "목표에 맞는 첫 도구 선택",
                                     f"{p.description} · 승인 후보 {len(p.candidate_urls)}개")
                proposed = proposal(result, pinned=manual)
            patch = {"planner": proposed,
                     "observations": [*obs, f"선택: {proposed['selected']}. {proposed['reason']}"]}
            if proposed["wrong_tool"]:
                patch["warnings"] = [*warnings, "도구 선택 오류: 사전 승인 범위로 되돌렸습니다."]
            if proposed["selected"] == "stop":
                patch.update(recommendation=HOLD, reason="기술 문서 편집으로 평가할 수 없어 보류합니다.")
            return self._save(s, owner, patch)
        if "_queue" not in d:
            if manual:
                urls = p.candidate_urls
                source = "계획에서 승인한 후보만 조회합니다."
            else:
                req = SearchIn(query=p.goal[:500], description=p.description)
                result = SearchOut.model_validate(self._call(
                    s, owner, "discover:0", "search_skills", "공개 원본 후보 탐색",
                    "GitHub 저장소 · 허용한 공개 검색어만 전송", lambda: self.search(req), 15000))
                urls = list(dict.fromkeys(c.url for c in result.candidates))[:3]
                source = "검색 결과에서 최대 3개를 검토합니다."
                if not urls:
                    urls = list(PINS)
                    source = "검색 실패 또는 빈 결과: 검증한 공개 스냅샷으로 대체합니다."
                elif all(c.source == "github_snapshot" for c in result.candidates):
                    source = "검색 결과가 없어 기록된 GitHub 스냅샷을 사용합니다."
            return self._save(s, owner, {"_queue": urls, "observations": [*obs, source]})
        if d["_queue"] and len(d["candidates"]) < 3:
            url = d["_queue"][0]
            token = sha256(url.encode()).hexdigest()[:24]
            result = FetchOut.model_validate(self._call(
                s, owner, "fetch:" + token, "fetch_skill", "버전·본문 무결성·재사용 권한 확인",
                url[:500], lambda: self.fetch(FetchIn(url=url)), 15000))
            patch = {"_queue": d["_queue"][1:]}
            distinct = not any(c["content_sha256"] == result.content_sha256 for c in d["candidates"])
            if accepted(result) and distinct:
                vid = f'p{len(d["candidates"])+1}'
                row = {**result.model_dump(mode="json"), "variant_id": vid, "kind": "original"}
                candidate = {k: v for k, v in row.items() if k not in {"content", "notice", "license_text"}}
                if url in PINS:
                    popularity = next((v for v in shortlist() if v.url == url), None)
                    if popularity:
                        candidate.update(popularity=popularity.popularity, metric_type=popularity.metric_type,
                                         popularity_observed_at=popularity.observed_at)
                patch.update(_variants=[*d["_variants"], row], candidates=[*d["candidates"], candidate])
            else:
                reason = ("이미 읽은 본문과 동일합니다." if not distinct else
                          (result.reason or (result.error.message if result.error else "저작권·무결성 확인 불가")))
                patch.update(excluded=[*d["excluded"], {"url": url, "reason": reason,
                                                         "license_status": result.license_status}],
                             observations=[*obs, "후보 제외: " + reason])
            return self._save(s, owner, patch)
        if not d["candidates"]:
            if not manual and not d.get("_expanded"):
                tried = {v["url"] for v in d["excluded"]}
                extra = [url for url in PINS if url not in tried]
                if extra:
                    return self._save(s, owner, {"_expanded": True, "_queue": extra,
                        "observations": [*obs, "적격 후보가 없어 검증된 공개 원본을 추가 탐색합니다."]})
            return self._save(s, owner, {"recommendation": HOLD,
                                        "reason": "사용이 허용된 원본이 없어 다른 공개 URL이 필요합니다."})
        return self._save(s, owner, {"_discovered": True,
                                     "observations": [*obs, f'{len(d["candidates"])}개 원본 확정']})

    def _observe(self, s, owner):
        if s.plan.mode == "trial" or not s.plan.improve:
            return self._freeze(s, owner, "승인한 비교 범위에서 개선을 제외했습니다.")
        needed, reason = needs_revision(s, 0)
        if needed:
            return self._save(s, owner, {"observations": [*s.data["observations"], reason],
                                          "_revise": True}, State.OPTIMIZING)
        return self._freeze(s, owner, reason)

    def _optimize(self, s, owner):
        d = s.data
        n = len(d["revisions"]) + 1
        if d.get("_revise"):
            request = optimization_request(s, budget_timeout(s))
            proposal_result = self._model(s, owner, request, f"optimize:{n}", "개발 관찰로 개선안 작성",
                                          f"{n}차 · 최종 문제 접근 없음")
            body = proposal_result.output.strip()
            if proposal_result.status != "success" or not body or len(body) > 5000:
                return self._freeze(s, owner, "개선안이 유효하지 않아 기존 후보만 검증합니다.")
            if body.startswith("---"):
                # Do not trust model-supplied front matter or activation settings.
                body = body.split("\n---", 1)[-1].strip()
            if any(v["content"].strip() == body for v in d["_variants"]):
                return self._freeze(s, owner, "동일 지침 반복을 발견해 추가 호출을 중단합니다.")
            return self._save(s, owner, {"_body": body, "_revise": False})
        if d.get("_body"):
            content = ("---\nname: technical-editing\ndescription: Preserve numbers, links, "
                       "citations and scope while simplifying a technical document.\n---\n\n" + d["_body"] + "\n")
            parents = [v["variant_id"] for v in d["_variants"] if v["kind"] != "baseline"]
            req = SaveVariantIn(experiment_id=s.experiment_id, parent_ids=parents, content=content,
                                reason=d["observations"][-1])
            result = self._call(s, owner, f"save:{n}", "save_variant", "개선안을 새 버전으로 저장",
                                f"{n}차 · 원본 덮어쓰기 없음", lambda: save_variant(req))
            if result["status"] != "success":
                return self._freeze(s, owner, "개선안 저장을 확인하지 못해 이전 후보만 유지합니다.")
            row = {"variant_id": result["variant_id"], "name": f"개선안 {n}", "kind": "improved",
                   "content_sha256": result["hash"], "parent_ids": parents, "reason": req.reason}
            return self._save(s, owner, {"_body": None, "revisions": [*d["revisions"], row],
                                         "_variants": [*d["_variants"], {**row, "content": content}]})
        pair = next_pair(s, load_cases("dev"), d["_variants"])
        if pair:
            return work_one(self.store, s, owner, *pair, invoke=partial(self._dispatch, s), judge_mode=self.judge_mode)
        needed, reason = needs_revision(s, n - 1)
        if needed:
            return self._save(s, owner, {"_revise": True, "observations": [*d["observations"], reason]})
        return self._freeze(s, owner, reason)

    def _freeze(self, s, owner, reason):
        chosen = frozen_variants(s)
        patch = {"_frozen": [v["variant_id"] for v in chosen],
                 "observations": [*s.data["observations"], reason]}
        if s.plan.mode == "full":
            patch.update(frozen=freeze(s, chosen), final_confirmation_pending=True,
                         stop_reason="개발 후보 고정 완료. 확인 전까지 최종 자료는 읽지 않습니다.")
            locked = self._save(s, owner, patch, State.VALIDATING)
            return self._save(locked, owner, state=State.PAUSED)
        s = self._save(s, owner, patch)
        return self._rank(s, owner, chosen, "dev", 2 if s.plan.mode == "trial" else 3)

    def _rank(self, s, owner, chosen, split, expected):
        rows = [r for r in s.data["outputs"] if r["split"] == split]
        table, winner, reason = decide(rows, chosen, expected)
        return self._save(s, owner, {"ranking": table, "recommendation": winner,
                                     "reason": reason, "ranked_split": split})
