"""Real local UI rehearsal. Manual final adoption is never simulated in a live run."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import time
from uuid import uuid4
from zipfile import ZipFile

from playwright.sync_api import sync_playwright
from experiments.pilot import GOAL
from sources.snapshot import PINS

ROOT = Path(__file__).resolve().parents[1]
FILES = {"REPORT.md", "benchmark.json", "provenance.json", "REVIEW-PROMPT.md", "SKILL.md", "LICENSES.txt"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--approved", action="store_true")
    parser.add_argument("--confirm-final", action="store_true",
                        help="Separately authorize final evaluation once the manifest has been frozen")
    args = parser.parse_args()
    uid = uuid4().hex
    work = ROOT / ".work"
    target = ROOT / "runs" / "full"
    for directory in (work, work / "pw", work / "tmp", target):
        if directory.resolve() != directory:
            raise PermissionError("프로젝트 경계 오류")
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(work / "pw")
    with socket.socket() as sk:
        sk.bind(("127.0.0.1", 0))
        port = sk.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    env = dict(os.environ, SECRET_KEY=secrets.token_urlsafe(36), SKILL_FUSION_MODE="local",
               DATABASE_URL=f"sqlite:///./.work/rehearsal-{uid}.db")
    cmd = [sys.executable, "-B", "-m", "uvicorn", "web.main:app", "--host", "127.0.0.1",
           "--port", str(port), "--workers", "1", "--no-access-log"]
    print("python", *cmd[1:], flush=True)
    log = work / f"uvicorn-{uid}.log"
    with log.open("xb") as output:
        proc = subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=output, stderr=output,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            for _ in range(120):
                if proc.poll() is not None:
                    raise RuntimeError("uvicorn startup failed")
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=1):
                        break
                except OSError:
                    time.sleep(.25)
            with sync_playwright() as pw:
                browser = pw.chromium.launch(headless=True)
                page = browser.new_page(accept_downloads=True, viewport={"width": 1280, "height": 900})
                errors = []
                page.on("pageerror", lambda e: errors.append(type(e).__name__))
                page.on("response", lambda r: errors.append(r.status) if r.status >= 400 else None)
                page.route("**/*", lambda r: r.continue_() if r.request.url.startswith(base + "/") else r.abort())
                print("GET /", page.goto(base + "/").status, "Chromium", browser.version)
                page.locator("#goal").fill(GOAL)
                page.locator("#candidate_urls").fill("\n".join(PINS))
                page.locator("#provider").select_option("claude_cli")
                page.locator("#fixed_control").check()
                page.locator("#description").select_option("detailed")
                page.locator("#improve").check()
                page.locator("#plan").click()
                page.locator("main[data-state=WAITING_APPROVAL]").wait_for()
                eid = page.locator("main").get_attribute("data-id")
                assert len(eid) == 32 and eid.isalnum()
                print("WAITING_APPROVAL", eid, "3 pinned URLs", flush=True)
                if not args.approved:
                    print("외부 호출 없음")
                    return
                folder = target / eid
                folder.mkdir(parents=True)
                page.locator("#approve").click()
                timeline = []
                locked = False
                start = time.monotonic()
                while time.monotonic() - start < 1250:
                    state = page.locator("main").get_attribute("data-state")
                    count = page.locator("#trace li").count()
                    item = [state, count]
                    if not timeline or timeline[-1][1:] != item:
                        timeline.append([round(time.monotonic() - start, 2), *item])
                        (folder / "browser.json").write_text(json.dumps(timeline, indent=2), "utf8")
                        print(*timeline[-1], flush=True)
                    if state == "PAUSED":
                        if locked or not page.locator("#freeze").count():
                            print("Still paused: provider response, quota or recovery requires review.", flush=True)
                            raise SystemExit(2)
                        with page.expect_download(timeout=10000) as manifest_file:
                            page.locator("#manifest").click()
                        manifest_file.value.save_as(folder / "freeze.json")
                        manifest = json.loads((folder / "freeze.json").read_bytes())
                        from hashlib import sha256
                        digest = manifest.pop("manifest_sha256")
                        canonical = json.dumps(manifest, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
                        assert digest == sha256(canonical.encode()).hexdigest()
                        assert manifest["experiment_id"] == eid
                        assert len([v for v in manifest["candidates"] if v["kind"] == "original"]) == 3
                        assert manifest["plan"]["model_id"] == "claude-haiku-5-5"
                        assert manifest["plan"]["control_model_id"] == "gpt-6.3-astra"
                        print("freeze verified", digest, "candidates", len(manifest["candidates"]), flush=True)
                        if not args.confirm_final:
                            print("Final evaluation has not been authorized.", flush=True)
                            return
                        page.locator('#freeze input[name="confirm"]').check()
                        page.locator("#confirm_final").click()
                        page.locator("main[data-state=VALIDATING]").wait_for()
                        locked = True
                        continue
                    if state not in {"WAITING_APPROVAL", "BENCHMARKING", "OPTIMIZING", "VALIDATING"}:
                        break
                    if page.locator("#refresh").is_visible():
                        raise RuntimeError(f"polling halted {errors}")
                    page.wait_for_timeout(1200)
                if page.locator("#outputs details").count():
                    page.locator("#outputs summary").first.click()
                    assert page.locator("#outputs pre").first.is_visible()
                print("Rendered outputs", page.locator("#outputs pre").count(), "errors", errors)
                with page.expect_download(timeout=10000) as pending:
                    page.locator('#downloads a[href$="bundle.zip"]').click()
                dest = folder / "bundle.zip"
                pending.value.save_as(dest)
                with ZipFile(dest) as archive:
                    assert archive.testzip() is None and set(archive.namelist()) <= FILES
                    for name in archive.namelist():
                        (folder / name).write_bytes(archive.read(name))
                data = json.loads((folder / "benchmark.json").read_bytes())
                assert data["experiment_id"] == eid
                print("verified", eid, state, data["calls"], data["tasks"], data["recommendation"], flush=True)
                assert state == "WAITING_REVIEW" and not errors and data["decision"] is None
                assert locked and data["frozen"]["manifest_sha256"] == digest
                assert len(data["candidates"]) == 3
                print("final rows", sum(r["split"] == "final" for r in data["outputs"]),
                      "adoption pending user review", flush=True)
                browser.close()
        finally:
            proc.terminate()
            proc.wait(timeout=20)


if __name__ == "__main__":
    main()
