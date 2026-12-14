"""Only a narrow, verifiable MIT subset is eligible for processing or redistribution."""
from hashlib import sha256
from pathlib import PurePosixPath
import re

from engine.schemas import FetchOut, Usage
from ._github import GitHub, ReadError, SECRET, SHA, Target, now, require, safe_parts

# SHA256 of the standard MIT grant, conditions and disclaimer after joining whitespace.
# The variable copyright notice is required and preserved verbatim.
MIT_BODY = "fe2a9817987f862eaced948f0468c7f51d2fedfc48c5c505b246a49a3870e9a5"
LICENSE = re.compile(r"(?:licen[cs]e|copying)(?:\.(?:md|txt))?", re.I)
NOTICE = re.compile(r"(?:notice|attribution|copyright)(?:\.(?:md|txt))?", re.I)
RIGHTS = re.compile(r"(?:unlicen[cs]e|licen[cs]e|copying|notice|attribution|copyright|patents)", re.I)
UNCLEAR = "라이선스 또는 고지 범위를 확인할 수 없어 원문 사용과 재배포를 제외했습니다."
TEXT_ONLY = "텍스트만 비교합니다. 언급된 도구·파일·보조 스킬은 불러오거나 실행하지 않습니다."


def digest(text: str) -> str:
    return sha256(text.encode()).hexdigest()


def mit(text: str) -> bool:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return (len(lines) >= 3 and lines[0] == "MIT License"
            and bool(re.fullmatch(r"Copyright (?:\(c\)|©) \d{4}(?:-\d{4})? .{1,160}", lines[1]))
            and digest(" ".join(" ".join(lines[2:]).split())) == MIT_BODY)


def choose(t: Target, tree: dict) -> str:
    if t.path:
        require(t.path in tree, "지정한 위치에서 SKILL.md를 찾을 수 없습니다.")
        return t.path
    paths = [p for p in tree if p.split("/")[-1] == "SKILL.md" and safe_parts(p)]
    if t.slug:
        matches = [p for p in paths if p.endswith(f"/{t.slug}/SKILL.md")]
        paths = matches or [p for p in paths if p == "SKILL.md"]
    elif "SKILL.md" in paths:
        return "SKILL.md"
    require(len(paths) == 1, "후보가 없거나 여러 개입니다. GitHub의 정확한 SKILL.md 주소를 입력하세요.")
    return paths[0]


def _rights_files(tree, path):
    # Nested terms can override the repository license. Ambiguity fails closed.
    parents = set(PurePosixPath(path).parents)
    licenses, notices = [], []
    for entry in tree:
        if entry.lower().startswith(path.lower() + ".license"):
            return None, []  # REUSE per-file terms
        file = PurePosixPath(entry)
        if file.parent not in parents or not RIGHTS.match(file.name):
            continue
        if LICENSE.fullmatch(file.name) and file.parent == PurePosixPath("."):
            licenses.append(entry)
        elif NOTICE.fullmatch(file.name):
            notices.append(entry)
        else:
            return None, []
    if len(licenses) != 1 or len(notices) > 1:
        return None, []
    return licenses[0], notices


def _conflicting(text):
    return bool(re.search(
        r"(?im)^[ \t]*(?:licen[cs]e|spdx-license-identifier)[ \t]*:(?![ \t]*MIT[ \t]*$)|"
        r"\ball rights reserved\b|\bnon-commercial only\b|\bno redistribution\b", text))


def _unsafe(text):
    # A conservative screen, not a sandbox: the runner must also isolate all model calls.
    return bool(SECRET.search(text) or re.search(
        r"(?i)<(?:script|iframe|object|embed)\b|javascript:|"
        r"\b(?:ignore|disregard|override)\s+(?:all\s+)?(?:previous|prior|system)\s+(?:instructions|prompt)|"
        r"(?m:^[ \t]*(?:[$>][ \t]*)?(?:curl|wget|powershell|bash|sudo|npm install|pip install)\s)", text))


def _inspect(text):
    """Read scalar metadata, never instantiate YAML tags, open links or import plugins."""
    parts = text.splitlines()
    require(parts and parts[0] == "---" and "---" in parts[1:130], "SKILL.md 헤더를 확인할 수 없습니다.")
    end = parts.index("---", 1)
    require(end + 1 < len(parts) and any(line.strip() for line in parts[end + 1:]))
    fields = {}
    for line in parts[1:end]:
        if not line or line.startswith((" ", "#")):
            continue
        key, sep, value = line.partition(":")
        require(sep and re.fullmatch("[a-zA-Z0-9_-]+", key) and key.lower() not in fields)
        fields[key.lower()] = value.strip().strip("'\"")
    name = fields.get("name", "")
    require(re.fullmatch("[a-z0-9][a-z0-9-]{0,63}", name), "올바른 스킬 이름이 없습니다.")
    nested = "\n".join(line for line in parts[1:end] if line.startswith(" "))
    conflict = (fields.get("license", "MIT") != "MIT" or "licence" in fields
                or _conflicting(nested) or _conflicting("\n".join(parts[end + 1:])))
    risky = _unsafe(text)
    deps = []
    if {"allowed-tools", "tools", "dependencies", "requires"} & fields.keys():
        deps.append("declared-tools-or-dependencies")
    if re.search(r"\b(?:scripts|references|assets)/|\b[\w-]{1,128}\.md\b", text, re.I):
        deps.append("external-files")
    deps += ["skill:" + d for d in re.findall(r"(?i)load alongside ([a-z0-9-]{1,64})", text)[:5]]
    return name, conflict, risky, deps


def read_live(api: GitHub, t: Target) -> FetchOut:
    base = f"repos/{t.repo}"
    sha = api.get(f"{base}/commits/{t.ref}", commit=True, cap=128)
    require(not SHA.fullmatch(t.ref.lower()) or t.ref.lower() == sha, "요청한 커밋과 응답이 일치하지 않습니다.")
    tree = api.tree(t.repo, sha)
    path = choose(t, tree)
    result = dict(url=f"https://github.com/{t.repo}/blob/{sha}/{path}", sha=sha,
                  observed_at=now(), usage=Usage(cost_usd=0))
    license_path, notices = _rights_files(tree, path)
    if not license_path:
        return FetchOut(**result, reason=UNCLEAR)
    try:
        doc = api.get(f"{base}/license", params={"ref": sha})
    except ReadError as exc:
        if exc.error.code == "source_not_found":
            return FetchOut(**result, reason=UNCLEAR)
        raise
    info = doc.get("license")
    spdx = info.get("spdx_id") if isinstance(info, dict) else None
    if doc.get("path") != license_path or not isinstance(spdx, str):
        return FetchOut(**result, reason=UNCLEAR)
    if spdx == "NOASSERTION":
        return FetchOut(**result, reason="GitHub SPDX: NOASSERTION. " + UNCLEAR)
    if spdx == "OTHER" or not re.fullmatch("[A-Za-z0-9.-]{1,48}", spdx):
        return FetchOut(**result, reason=UNCLEAR)
    if spdx != "MIT":
        return FetchOut(**result, license_status="excluded", license_id=spdx,
                        reason="자동 허용 범위는 검증된 MIT 라이선스만입니다.")
    license_text = api.text(t.repo, tree[license_path], doc, cap=8192)
    if not mit(license_text):
        return FetchOut(**result, reason=UNCLEAR)
    notice = "".join(api.text(t.repo, tree[p], cap=16384) for p in notices)
    text = api.text(t.repo, tree[path])
    name, conflict, risky, deps = _inspect(text)
    require(not t.slug or name == t.slug, "skills.sh 이름이 GitHub 스킬과 다릅니다.")
    if conflict or _conflicting(notice):
        return FetchOut(**result, reason=UNCLEAR)
    if risky or _unsafe(notice) or _unsafe(license_text):
        return FetchOut(**result, license_status="excluded", reason="위험 지시 또는 비밀 형식이 감지되어 제외했습니다.")
    return FetchOut(**result, name=name, content=text, content_sha256=digest(text),
                    license_status="allowed", license_id="MIT", license_text=license_text,
                    notice=notice, dependencies=deps, reason=TEXT_ONLY)
