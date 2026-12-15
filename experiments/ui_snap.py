"""실제 화면을 읽기 전용으로 찍는다(UI 비교 실험의 입력). 모델 호출 없음. DB는 사본만 읽는다.
사용: python -B -m experiments.ui_snap <out_dir>"""
from __future__ import annotations
import re, shutil, sys, tempfile
from pathlib import Path
from fastapi.testclient import TestClient
from state.store import Store
from web.main import create_app

ROOT = Path(__file__).resolve().parents[1]
OWNER = __import__("os").environ.get("SF_SNAP_OWNER", "")  # 실험 화면을 찍을 때만 로컬 소유자 ID를 넣는다
# 공개 저장소에 남기는 것은 첫 화면뿐이다(실험 화면에는 실제 실험 목표·결과가 들어 있다).
PAGES = {"home": "/"}


class ReadOnly:
    def __init__(self, store): self.store = store
    def read(self, eid, owner): return self.store.load(eid, OWNER)
    def close(self): self.store.close()


def inline(html: str) -> str:
    css = (ROOT / "web/static/ui.css").read_text(encoding="utf-8")
    html = re.sub(r'<link[^>]+href="/static/ui\.css[^"]*"[^>]*>', lambda m: "<style>\n" + css + "\n</style>", html)
    home = ROOT / "web/static/home.css"
    if home.exists():
        hc = home.read_text(encoding="utf-8")
        html = re.sub(r'<link[^>]+href="/static/home\.css[^"]*"[^>]*>', lambda m: "<style>\n" + hc + "\n</style>", html)
    html = re.sub(r'<script[^>]+src="/static/[^"]*"[^>]*></script>', "", html)  # 정지 화면만 비교한다
    html = re.sub(r'(name="csrf" value=")[^"]+"', r'\1REDACTED"', html)  # 세션 토큰은 남기지 않는다
    return html


def main(out: Path):
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as d:
        db = Path(d) / "copy.db"
        shutil.copy(ROOT / "skill_fusion.db", db)
        svc = ReadOnly(Store(f"sqlite:///{db.as_posix()}"))
        with TestClient(create_app(svc, trial=False)) as c:
            c.get("/")
            for name, path in PAGES.items():
                r = c.get(path)
                print(name, r.status_code, len(r.text))
                (out / f"{name}.html").write_text(inline(r.text), encoding="utf-8")
        svc.close()


if __name__ == "__main__":
    main(Path(sys.argv[1]))
