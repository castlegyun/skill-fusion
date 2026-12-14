"""No providers: reconstruct measurements solely from immutable benchmark logs."""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re

from experiments.matrix import ARMS

ROOT = Path(__file__).resolve().parents[1]


def local(path: Path) -> Path:
    if path.resolve() != path or not path.is_relative_to(ROOT):
        raise ValueError("Untrusted data path")
    return path


def tokens(usage):
    pairs = [(u.get("input_tokens"), u.get("output_tokens")) for u in usage]
    measured = [a + b for a, b in pairs if a is not None and b is not None]
    return (sum(measured) if measured else None), len(measured)


def group(rows, expected):
    judged = [r for r in rows if r["passed"] is not None]
    complete = [r for r in rows if r["task_status"] == "success"]
    size = sum(len(r["output"]) for r in complete)
    value, n = tokens([r["task_usage"] for r in complete])
    return {
        "planned": expected, "completed": len(complete), "judged": len(judged),
        "passed": sum(r["passed"] is True for r in judged),
        "semantic_passed": sum(r["semantic_passed"] is True for r in judged),
        "violations": sum(r["passed"] is False for r in judged),
        "unknown": expected - len(judged), "total_characters": size,
        "mean_characters": round(size / len(complete), 1) if complete else None,
        "edit_tokens": value, "edit_token_measurements": n,
        "edit_ms": sum(r["task_duration_ms"] for r in rows),
    }


def stats(path, b):
    trace = b["trace"]
    observed, n = tokens([t["usage"] for t in trace])
    assert (observed, n) == (b["known_tokens"], b["token_measurements"])
    assert len(trace) == b["calls"] and b["tasks"] == sum(t["tool"] == "run_task" for t in trace)
    assert b["tasks"] <= 38 and b["calls"] <= 100
    assert b["state"] == "WAITING_REVIEW" and b["approved"] and b["decision"] is None
    assert b["execution_kind"] == "실제 로컬 구독 CLI" and b["judge_mode"] == "rubric-only"
    by_tool = {}
    for tool in sorted({t["tool"] for t in trace}):
        subset = [t for t in trace if t["tool"] == tool]
        tok, measured = tokens([t["usage"] for t in subset])
        by_tool[tool] = {"count": len(subset), "ms": sum(t["duration_ms"] for t in subset),
                         "observed_tokens": tok, "measured": measured}
    attempts = Counter(t["key"] for t in trace)
    actual = sorted({t["usage"]["model_id"] for t in trace
                     if t["tool"] == "run_task" and t["usage"].get("model_id")})
    return {
        "id": b["experiment_id"], "path": path.relative_to(ROOT).as_posix(),
        "sha256": sha256(path.read_bytes()).hexdigest(), "editor": b["plan"]["model_id"],
        "observed_edit_models": actual, "control_model_id": b["plan"]["control_model_id"],
        "description": b["plan"]["description"], "improve": b["plan"]["improve"],
        "first_tool": b["planner"], "tasks": b["tasks"], "calls": b["calls"],
        "known_tokens": observed, "token_measurements": n, "elapsed_ms": b["elapsed_ms"],
        "recommended": b["recommendation"], "revision_count": len(b["revisions"]),
        "by_tool": by_tool, "extra_attempts": sum(v-1 for v in attempts.values()),
        "non_success": [[t["key"], t["status"], t["error"]["code"] if t["error"] else None]
                        for t in trace if t["status"] != "success"],
        "max_extra_usd": b["plan"]["limits"]["max_cost_usd"],
        "billed_cost_usd": b.get("billed_cost_usd"), "recommendation_basis": b["reason"],
    }


def matrix(folder):
    result, common = {}, None
    for arm, config in ARMS.items():
        dirs = [p for p in folder.iterdir() if re.fullmatch(arm + r"-[0-9a-f]{32}", p.name)]
        if len(dirs) != 1:
            raise ValueError(f"Condition {arm} is missing or ambiguous")
        path = local(dirs[0] / "benchmark.json")
        b = json.loads(path.read_bytes())
        p = b["plan"]
        assert b["comparison_arm"] == arm and p["mode"] == "dev"
        assert (p["provider"], p["description"], p["improve"]) == config
        assert len(b["candidates"]) == 1 and not b["excluded"]
        assert all(r["split"] == "dev" for r in b["outputs"])
        fixed = [p["goal"], p["candidate_urls"], p["limits"], p["control_model_id"],
                 b["judge_mode"], b["engine_sha256"], b["dev_file_sha256"],
                 b["cases"], b["candidates"][0]["content_sha256"]]
        if common is None:
            common = fixed
        assert common == fixed, "Not a one-factor comparison"
        r = stats(path, b)
        r["all"] = group(b["outputs"], 3 * (2 + len(b["revisions"])))
        r["paired"] = group([v for v in b["outputs"] if v["variant_id"] in {"none", "p1"}], 6)
        r["scores"] = b["ranking"]
        result[arm] = r
    return result


def full(folder):
    path = local(folder / "benchmark.json")
    b = json.loads(path.read_bytes())
    freeze = json.loads(local(folder / "freeze.json").read_bytes())
    assert freeze == b["frozen"] and b["final_confirmed"] and b["ranked_split"] == "final"
    assert len(b["candidates"]) == 3 and b["experiment_id"] == folder.name
    result = stats(path, b)
    result["freeze"] = freeze["manifest_sha256"]
    result["scores"] = b["ranking"]
    result["by_variant"] = {}
    for v in freeze["candidates"]:
        rows = [x for x in b["outputs"] if x["split"] == "final" and x["variant_id"] == v["id"]]
        assert len({r["case_id"] for r in rows}) == 4
        result["by_variant"][v["id"]] = {
            **group(rows, 4), "name": v["name"], "kind": v["kind"],
            "failed_cases": [{"case": r["case_id"], "code": [c["name"] for c in r["checks"]
                             if c["passed"] is False], "semantic": r["semantic_passed"]}
                             for r in rows if r["passed"] is False],
        }
    result["all"] = group(b["outputs"], 3 * (4 + len(b["revisions"])) + 4 * len(freeze["candidates"]))
    return result


def render(values, mode):
    if mode == "matrix":
        lines = ["# 개발 문제의 설정별 실측", "",
                 "같은 비교: 무스킬·공개 원본 각각 3개. 전체는 개발 개선안까지 포함합니다. "
                 "평가·계획·개선은 같은 Codex 요청 ID로 고정했습니다. 실제 청구액은 미확인입니다.", "",
                 "| 조건 | 도구 오선택 | 공통 통과 | 공통 의미 | 공통 평균 글자 | 전체 정상 편집 | 전체 통과 | 미판정 | 위반 | 호출 | 관측 토큰 | 시간(초) | 추천 |",
                 "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|"]
        for label, r in values.items():
            p, a = r["paired"], r["all"]
            link = r["path"].split("/")[-2] + "/benchmark.json"
            lines.append(f'| [{label}]({link}) | {int(r["first_tool"]["wrong_tool"])}/1 | '
                         f'{p["passed"]}/{p["judged"]} | {p["semantic_passed"]}/{p["judged"]} | '
                         f'{p["mean_characters"]} | {a["completed"]}/{a["planned"]} | '
                         f'{a["passed"]}/{a["judged"]} | {a["unknown"]} | {a["violations"]} | '
                         f'{r["calls"]} | {r["known_tokens"]} | {r["elapsed_ms"]/1000:.3f} | {r["recommended"]} |')
    else:
        lines = ["# 최종 4문제 비교", "",
                 "| 조건 | 통과 | 의미 | 미판정 | 평균 글자 | 편집 토큰 | 편집 시간(초) |",
                 "|---|---:|---:|---:|---:|---:|---:|"]
        for vid, r in values["by_variant"].items():
            lines.append(f'| {vid} | {r["passed"]}/{r["judged"]} | {r["semantic_passed"]}/{r["judged"]} | '
                         f'{r["unknown"]} | {r["mean_characters"]} | {r["edit_tokens"]} | '
                         f'{r["edit_ms"]/1000:.3f} |')
        lines += ["", "추천 ID: " + values["recommended"] + " · 사용자 채택 아님.",
                  "세부 판정과 원문 결과: [benchmark.json](benchmark.json)"]
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("matrix", "full"))
    parser.add_argument("run_id")
    args = parser.parse_args()
    if not re.fullmatch("[0-9a-f]{32}", args.run_id):
        raise ValueError("Invalid run id")
    folder = local(ROOT / "runs" / args.mode / args.run_id)
    data = (matrix if args.mode == "matrix" else full)(folder)
    report = render(data, args.mode)
    local(folder / "summary.json").write_bytes((json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode())
    local(folder / "summary.md").write_bytes(report.encode())
    print(report)


if __name__ == "__main__":
    main()
