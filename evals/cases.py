"""Load only the requested split. No answers or origin metadata leave in a Case."""
from __future__ import annotations

import json
import re
import stat
from dataclasses import dataclass
from pathlib import Path

import yaml

from engine.schemas import Case

_ROOT = Path(__file__).absolute().parent
_REAL = ("r1-ai-first-hire", "r2-microsoft-agents", "r3-rest-rate", "r4-denominator")
_LISTS = ("must_preserve", "must_keep_meaning", "must_not_add")


@dataclass(frozen=True)
class Pair:
    case: Case
    reference_answer: str
    bad_answer: str


def _read(*parts: str) -> str:
    # All components are constants. Never traverse a replaced directory or file.
    path = _ROOT
    for part in (".", *parts):
        path /= part
        info = path.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("Linked evaluation files are not supported")
    return path.read_text(encoding="utf-8-sig")


def _real(name: str) -> Pair:
    text = _read("real", name + ".md")
    header, body = text.removeprefix("---\n").split("\n---\n", 1)
    # The immutable front matter is not general YAML: some free-text bullets
    # begin with quotes or contain ': '. Read these verbatim, not as mappings.
    meta = dict(re.findall(r"(?m)^(id|provenance): (.+)$", header))
    if meta.get("id") != name or meta.get("provenance") not in {"real-error", "real-pattern"}:
        raise ValueError(f"Unexpected case metadata: {name}")
    lists = {}
    for key in _LISTS:
        match = re.search(rf"(?m)^{key}:\n((?:  - [^\n]+(?:\n|$))+)", header)
        if not match:
            raise ValueError(f"Missing {key}: {name}")
        values = [line[4:] for line in match[1].splitlines()]
        lists[key] = [json.loads(v) for v in values] if key == "must_preserve" else values

    pieces = re.split(r"(?m)^## (원문|요청|bad_answer|reference_answer|정성 기준)(?: [^\n]*)?\n", body)
    if pieces[1::2] != ["원문", "요청", "bad_answer", "reference_answer", "정성 기준"]:
        raise ValueError(f"Unexpected sections: {name}")
    source, instruction, bad, reference, rubric = (s.strip() for s in pieces[2::2])
    if not all((source, instruction, bad, reference, rubric)):
        raise ValueError(f"Empty section: {name}")
    case = Case(case_id=name, split="final", provenance=meta["provenance"],
                source=source, instruction=instruction, rubric=rubric, **lists)
    return Pair(case, reference, bad)


def load_cases(split: str, *, archived_v1: bool = False) -> list[Case]:
    """Development never reads final or calibration files, including at import."""
    if split == "dev":
        rows = yaml.safe_load(_read("dev_v1.yaml" if archived_v1 else "dev.yaml"))
        if [r["case_id"] for r in rows] != ["d1", "d2", "d3"]:
            raise ValueError("Development set is incomplete")
        return [
            Case(split="dev", provenance="ai-generated",
                 **{k: v for k, v in row.items() if k != "reference_answer"})
            for row in rows
        ]
    if split == "final":
        return [_real(name).case for name in _REAL]
    raise ValueError("split must be dev or final")


def calibration_pairs() -> list[Pair]:
    """For checker validation only; do not pass these objects to the optimizer."""
    control = yaml.safe_load(_read("control.yaml"))
    ref, bad = control.pop("reference_answer").strip(), control.pop("bad_answer").strip()
    extra = Case(split="control", provenance="ai-generated", **control)
    return [_real(name) for name in _REAL] + [Pair(extra, ref, bad)]
