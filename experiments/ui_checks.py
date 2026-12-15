"""원본과 비교한 기계 검사. 사용: python -B -m experiments.ui_checks <screen>"""
from __future__ import annotations
import json, sys
from collections import Counter
from pathlib import Path
from experiments.ui_compare import FACTS

UI = Path(__file__).resolve().parents[1] / "runs/ui"


def main(screen):
    src = json.loads((UI / "source" / f"{screen}.json").read_text(encoding="utf-8"))["1280"]
    rows = {}
    for f in sorted((UI / screen / "out").glob("*.json")):
        if f.name.endswith(".meta.json"):
            continue
        d = json.loads(f.read_text(encoding="utf-8"))
        w, m = d["1280"], d["390"]
        need = Counter(c for c in src["controls"] if not c.startswith("|"))
        have = Counter(w["controls"])
        missing_controls = sorted((need - have).elements())
        missing_forms = sorted(set(src["forms"]) - set(w["forms"]))
        missing_facts = [x for x in FACTS if x not in w["text"]]
        problems = {"입력칸 빠짐": missing_controls, "폼 빠짐": missing_forms, "사실 빠짐": missing_facts,
                    "가로 넘침": [k for k, v in (("1280", w), ("390", m)) if v["overflowX"]],
                    "스크립트 오류": w["js_errors"] + m["js_errors"], "바깥 요청": sorted(set(w["external"] + m["external"]))}
        rows[f.stem] = {"통과": not any(problems.values()), **{k: v for k, v in problems.items() if v},
                        "높이1280": w["height"], "높이390": m["height"]}
    (UI / screen / "checks.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(rows, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main(sys.argv[1])
