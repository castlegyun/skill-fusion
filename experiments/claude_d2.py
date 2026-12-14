"""One owner-approved diagnostic from the original local dev snapshot.

Requires separate explicit consent and does not touch final cases, existing
experiments, variant contents on disk, or providers other than Claude CLI.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import stat

from engine import providers
from engine.runner import _prompt
from engine.schemas import ModelRequest, RunTaskIn
from evals.cases import load_cases

ROOT = Path(__file__).absolute().parents[1]
SOURCE_RUN = "c5699acb2c554ad89b388ab42a7c7d44"
SOURCE_DB = ".work/rehearsal-2fb6ce06fb014d668ea92c75fb6d5b38.db"
VARIANT = "v-bc961b786cdf76e6"
VARIANT_SHA = "bc961b786cdf76e6185c95e3ec563cc148d4a33faee0f3b4c0fa9c18991d5123"
DEV_SHA = "761474add9d6645370bac4171ecf8109ab3bd3d302b3692ccad5a68fe21f03a1"
MODEL = "claude-haiku-5-5"
RESULT_DIR = "runs/private/claude-d2"
FILE_TOOLS = frozenset({"Bash", "Read", "Write", "Edit", "Glob", "Grep"})


def dry_paths(relative: str, *, dirs=False) -> Path:
    """Require local ordinary entries and an exact relative path."""
    path, root = ROOT, ROOT
    items = Path(relative).parts
    if not items or any(p in {"..", ".", "/"} or ":" in p or "\\" in p for p in items):
        raise ValueError("unsafe relative path")
    for part in ("", *items):
        if part:
            path = path / part
        try:
            info = path.lstat()
        except FileNotFoundError:
            if dirs:
                path.mkdir()
                info = path.lstat()
            else:
                raise
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("project path reparse point")
        if not path.is_relative_to(root):
            raise ValueError("path boundary")
    return path


def _locked_request() -> tuple[ModelRequest, str, str]:
    if sha256(dry_paths("evals/dev.yaml").read_bytes()).hexdigest() != DEV_SHA:
        raise ValueError("d2 fixture changed")
    db = dry_paths(SOURCE_DB)
    import contextlib
    with contextlib.closing(sqlite3.connect(db.as_uri() + "?mode=ro&immutable=1", uri=True)) as con:
        row = con.execute(
            "SELECT json_extract(e.plan,'$.goal'), json_extract(e.plan,'$.model_id'), "
            "json_extract(v.value,'$.content') "
            "FROM experiments e, json_each(e.data, '$._variants') v "
            "WHERE e.id=? AND e.approved=1 AND json_extract(e.plan,'$.provider')='claude_cli' "
            "AND json_extract(v.value,'$.variant_id')=?",
            (SOURCE_RUN, VARIANT),
        ).fetchone()
    if not row or row[1] != MODEL or sha256(row[2].encode()).hexdigest() != VARIANT_SHA:
        raise ValueError("exact approved dev variant unavailable")
    case = next(c for c in load_cases("dev") if c.case_id == "d2")
    # The same work_one payload as the original, without a planner or judge call.
    task = RunTaskIn(case_id="d2", variant_id=VARIANT, provider="claude_cli", model_id=MODEL,
                     source=case.source, instruction=f"{case.instruction}\n공통 편집 목표: {row[0]}",
                     skill_text=row[2], timeout_s=65, approved=True)
    prompt = _prompt(task)
    return ModelRequest(provider=task.provider, model_id=task.model_id, role="edit",
                        prompt=prompt, timeout_s=task.timeout_s,
                        max_output_tokens=task.max_output_tokens, approved=True), case.source, row[2]


def _compare_allowed(record: dict, prompt_hash: str, skill: str) -> bool:
    import re
    # A named file-tool denial justifies one paired defensive test if the
    # frozen text has no direct instruction to invoke a file/shell tool.
    # This is not proof of the source of the instruction.
    commands = re.search(r"(?im)^\s*(?:[-*]|\d+[.)])?\s*(?:use|run|call|open|read|write|execute)\s+(?:the\s+)?(?:tool|file|shell|bash|read\b|write\b|grep|glob)", skill)
    return (record.get("status") == "failed" and record.get("phase") == "baseline"
            and record.get("prompt_sha256") == prompt_hash and not commands
            and record.get("error") == "tool_use_detected"
            and FILE_TOOLS.intersection(record.get("projection", {}).get("permission_denials") or [])
            != set())


def _save(f, record: dict):
    f.seek(0)
    f.write(json.dumps(record, ensure_ascii=False, indent=2) + "\n")
    f.truncate()
    f.flush()
    os.fsync(f.fileno())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--approved-live-d2", action="store_true")
    parser.add_argument("--append-once", action="store_true")
    args = parser.parse_args()
    req, fixture, skill = _locked_request()
    ph = sha256(req.prompt.encode()).hexdigest()
    if not args.approved_live_d2:
        if args.append_once:
            parser.error("comparison requires explicit d2 approval")
        print("dev d2 only; exact frozen input", ph, "live calls 0")
        return 0
    if (os.getenv("RENDER") or os.getenv("SKILL_FUSION_DEPLOYED") == "1"
            or os.getenv("SKILL_FUSION_MODE") != "local"
            or any(os.getenv(k) != "1" for k in ("SKILL_FUSION_LOCAL_CLI",
                   "SKILL_FUSION_ALLOW_NATIVE_CACHE", "CLAUDE_CLI_VERIFIED"))):
        parser.error("approve the local subscription and essential native cache first")
    folder = dry_paths(RESULT_DIR, dirs=True)
    phase = "append" if args.append_once else "baseline"
    if args.append_once:
        prior = json.loads(dry_paths(f"{RESULT_DIR}/baseline.json").read_bytes())
        if not _compare_allowed(prior, ph, skill):
            parser.error("first record does not warrant a paired call")
    now = lambda: datetime.now(timezone.utc).isoformat()
    path = folder / f"{phase}.json"
    record = {"source_run": SOURCE_RUN, "case_id": "d2", "variant": VARIANT,
              "variant_sha256": VARIANT_SHA, "prompt_sha256": ph,
              "model_requested": MODEL, "phase": phase, "start_utc": now(),
              "status": "pending", "file_access_confirmed": None}
    try:
        f = path.open("x", encoding="utf-8", newline="\n")
    except FileExistsError:
        parser.error("already attempted; inspection only, no rerun")
    with f:
        _save(f, record)
        projection: list[dict] = []
        response = providers.invoke(req, claude_observer=projection.append, claude_fixture=fixture,
                                    append_no_tools=args.append_once)
        record.update(status=response.status, error=response.error.code if response.error else None,
                      model_reported=response.usage.model_id, elapsed_ms=response.duration_ms,
                      projection=(projection[0] if projection else {}),
                      end_utc=now())
        _save(f, record)
    printable = {**record, "projection": {k: v for k, v in record["projection"].items()
                                         if k != "result_preview"}}
    print(json.dumps(printable, ensure_ascii=False))
    print(f"record runs/private/claude-d2/{phase}.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
