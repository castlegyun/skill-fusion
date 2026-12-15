"""HTML 파일을 브라우저로 그려 캡처하고 기계 검사값을 낸다. 외부 요청은 막는다.
사용: python -B -m experiments.ui_shot <html...>  → 같은 이름 .png(1280) / -m.png(390) / .json"""
from __future__ import annotations
import json, sys
from pathlib import Path
from playwright.sync_api import sync_playwright

PROBE = """() => {
 const vis = e => { const s = getComputedStyle(e); const r = e.getBoundingClientRect();
   return s.display !== 'none' && s.visibility !== 'hidden' && r.width > 0 && r.height > 0; };
 const text = document.body.innerText.replace(/\\s+/g,' ').trim();
 return {
  text,
  links: [...document.querySelectorAll('a[href]')].map(a => a.getAttribute('href')),
  controls: [...document.querySelectorAll('button,input,select,textarea')]
     .map(e => (e.getAttribute('name')||'') + '|' + (e.type||e.tagName)),
  forms: [...document.querySelectorAll('form')].map(f => (f.getAttribute('action')||'') + '|' + (f.getAttribute('method')||'get').toLowerCase()),
  overflowX: document.documentElement.scrollWidth > window.innerWidth + 1,
  height: document.documentElement.scrollHeight,
 }; }"""


def shoot(paths):
    res = {}
    with sync_playwright() as p:
        b = p.chromium.launch()
        for path in map(Path, paths):
            out = {}
            for tag, w in (("", 1280), ("-m", 390)):
                ctx = b.new_context(viewport={"width": w, "height": 900}, java_script_enabled=True)
                ext = []
                def make(ext):
                    def route(r):
                        if r.request.url.startswith(("file:", "data:")):
                            return r.continue_()
                        ext.append(r.request.url)
                        return r.abort()
                    return route
                ctx.route("**/*", make(ext))
                pg = ctx.new_page(); errs = []
                pg.on("pageerror", lambda e: errs.append(str(e)))
                pg.goto(path.resolve().as_uri()); pg.wait_for_timeout(300)
                pg.screenshot(path=str(path.with_name(path.stem + tag + ".png")), full_page=True)
                d = pg.evaluate(PROBE); d["js_errors"] = errs; d["external"] = ext
                out[w] = d; ctx.close()
            path.with_suffix(".json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
            res[path.name] = {w: {"overflowX": v["overflowX"], "height": v["height"], "errs": len(v["js_errors"])} for w, v in out.items()}
        b.close()
    print(json.dumps(res, ensure_ascii=False))


if __name__ == "__main__":
    shoot(sys.argv[1:])
