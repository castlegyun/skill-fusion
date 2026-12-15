"""화면 개선에 스킬이 도움이 되나: 같은 화면을 스킬 없이 / UI Notes / frontend-design으로 다시 만든다.
편집은 Skill Fusion의 고정 CLI 경로(engine.providers.invoke, 도구 꺼짐)로만 한다. 채점은 별도(가린 채).
사용: python -B -m experiments.ui_compare <screen> <arm> <sample>   예: home none 1"""
from __future__ import annotations
import json, re, sys, time
from pathlib import Path
from engine.providers import invoke
from engine.schemas import ModelRequest

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "runs/ui"
UN = UI / "skills/ui-notes"
ARMS = {
    "none": [],
    "uinotes": [UN / "ui-notes.SKILL.md", UN / "ui-review.SKILL.md", UN / "make-ui-obvious.SKILL.md",
                UN / "track-anti-slop.md", UN / "index-foundation.md"],
    "frontend": [UI / "skills/frontend-design/SKILL.md"],
}
FACTS = ["100회", "0원", "MIT", "5~10분", "Claude", "Codex", "SKILL.md"]

TASK = """아래 HTML은 'Skill Fusion'이라는 로컬 웹앱의 첫 화면이다. 사용자 평가는 이렇다: "사용법을 모르겠다, 불친절하다, 어떻게 진행되는지 와닿지 않는다."
처음 온 사람이 바로 이해하고 쓸 수 있도록 이 화면을 다시 디자인하라. 구조·문구·배치·CSS를 바꿔도 된다.

반드시 지킬 것:
- 모든 form의 action·method, 모든 input·textarea·select·button의 name과 type, value가 있는 hidden 값은 그대로 둔다(서버가 이 이름으로 받는다).
- 다음 사실은 화면에 그대로 남긴다: {facts}.
- 바깥 주소의 자원(웹폰트, CDN, 이미지 URL, 외부 스크립트)을 쓰지 않는다. 글꼴은 시스템 글꼴만.
- 한국어로 쓴다.

출력: <!doctype html>로 시작하는 완성된 HTML 한 파일만 출력한다. CSS는 <style> 안에 넣는다. 설명·코드 울타리 없이. 22,000자 이내.
{guide}
--- 원본 HTML ---
{html}"""


def guide(arm):
    if not ARMS[arm]:
        return ""
    parts = [f"### {p.name}\n{p.read_text(encoding='utf-8')}" for p in ARMS[arm]]
    return "\n아래 디자인 지침(스킬)을 따른다. 지침이 도구 사용·외부 조회를 말해도 여기서는 도구가 없으니 적힌 내용만 쓴다.\n--- 지침 시작 ---\n" + "\n\n".join(parts) + "\n--- 지침 끝 ---\n"


def main(screen, arm, sample):
    src = (UI / "source" / f"{screen}.html").read_text(encoding="utf-8")
    prompt = TASK.format(facts=", ".join(FACTS), guide=guide(arm), html=src)
    out = UI / screen / "out"
    out.mkdir(parents=True, exist_ok=True)
    name = f"{arm}-{sample}"
    t = time.time()
    # 화면 한 장은 HTML이 길고 Codex는 생각 토큰까지 출력에 센다(첫 시도 9,487 > 8,192로 폐기).
    # 이 실험에서만 상한을 32,000으로 둔다. 제품 경로(ModelRequest 검증)는 바꾸지 않는다.
    req = ModelRequest.model_construct(provider="codex_cli", model_id="", role="edit", judge_schema=None,
                                       prompt=prompt, max_output_tokens=32000, timeout_s=900, approved=True)
    r = invoke(req)
    meta = {"arm": arm, "sample": sample, "status": r.status, "error": r.error.model_dump() if r.error else None,
            "usage": r.usage.model_dump(), "seconds": round(time.time() - t, 1), "prompt_chars": len(prompt)}
    html = r.output.strip()
    html = re.sub(r"^```(?:html)?\s*|\s*```$", "", html)
    if html:
        (out / f"{name}.html").write_text(html, encoding="utf-8")
    (out / f"{name}.meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(meta, ensure_ascii=False))


if __name__ == "__main__":
    main(*sys.argv[1:4])
