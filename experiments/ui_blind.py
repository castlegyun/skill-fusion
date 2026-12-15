"""채점용으로 화면 캡처를 무작위 이름으로 복사한다. 짝 정보는 key.json에만 둔다(채점자에게 주지 않음).
사용: python -B -m experiments.ui_blind <screen> <seed>"""
from __future__ import annotations
import json, random, shutil, sys
from pathlib import Path
UI = Path(__file__).resolve().parents[1] / "runs/ui"


def main(screen, seed):
    out = UI / screen / "out"
    names = sorted(p.stem for p in out.glob("*.html"))
    rng = random.Random(int(seed))
    labels = [chr(ord("A") + i) for i in range(len(names))]
    rng.shuffle(names)
    blind = UI / screen / "blind"
    shutil.rmtree(blind, ignore_errors=True); blind.mkdir()
    key = {}
    for lab, n in zip(labels, names):
        shutil.copy(out / f"{n}.png", blind / f"{lab}.png")
        shutil.copy(out / f"{n}-m.png", blind / f"{lab}-m.png")
        key[lab] = n
    shutil.copy(UI / "source" / f"{screen}.png", blind / "원본.png")
    (UI / screen / "key.json").write_text(json.dumps(key, ensure_ascii=False, indent=1), encoding="utf-8")
    print("labels", labels)


if __name__ == "__main__":
    main(*sys.argv[1:3])
