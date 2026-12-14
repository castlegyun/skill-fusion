"""Small unauthenticated, bounded GitHub API reader. Remote data is never a URL to follow."""
from __future__ import annotations

import base64
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha1
import json
import re
from time import monotonic

import httpx

from engine.schemas import Error, FetchIn

SHA = re.compile(r"[0-9a-f]{40}")
PART = re.compile(r"[a-zA-Z0-9._-]{1,128}")
SECRET = re.compile(
    r"(?i)(?<![a-z0-9])(?:gh[pousr]_|github_pat_|sk-|AIza)[\w-]{20,}|"
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|"
    r"\b(?:api[_-]?key|password|secret|access[_-]?token)[ \t]*[:=][ \t]*\S{6,}"
)
MAX_SKILL = 48_000
TIMEOUT = 15


class ReadError(Exception):
    def __init__(self, code, message, retryable=False):
        super().__init__(message)
        self.error = Error(code=code, message=message, retryable=retryable)


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def require(condition, message="공개 GitHub 자료의 형식을 검증할 수 없습니다."):
    if not condition:
        raise ReadError("source_invalid", message)


def safe_parts(value: str) -> bool:
    if len(value) > 2048 or SECRET.search(value):
        return False
    parts = value.split("/")
    return (len(parts) <= 32
            and all(p not in {".", ".."} and PART.fullmatch(p) for p in parts))


def valid_repo(repo: str) -> bool:
    return (repo.count("/") == 1 and safe_parts(repo)
            and bool(re.fullmatch("[A-Za-z0-9][A-Za-z0-9-]{0,38}", repo.split("/")[0])))


@dataclass(frozen=True)
class Target:
    repo: str
    ref: str
    path: str
    slug: str = ""


def target(req: FetchIn) -> Target:
    """Parse data only. No generic URL opener, ports, credentials, escapes or traversal."""
    msg = "공개 GitHub 저장소·SKILL.md 또는 skills.sh/소유자/저장소/스킬 HTTPS 주소를 입력하세요."
    if not req.url:
        ref = req.ref or "HEAD"
        require(valid_repo(req.repo) and safe_parts(ref) and "/" not in ref
                and safe_parts(req.path) and req.path.split("/")[-1] == "SKILL.md", msg)
        return Target(req.repo, ref, req.path)
    match = re.fullmatch(r"https://(github\.com|raw\.githubusercontent\.com|skills\.sh)/(.+)", req.url)
    require(match and not req.repo and not req.ref and req.path == "SKILL.md", msg)
    host, value = match.groups()
    value = value.removesuffix("/")
    require(safe_parts(value), msg)
    parts = value.split("/")
    repo, rest = "/".join(parts[:2]), parts[2:]
    require(valid_repo(repo), msg)
    if host == "skills.sh":
        require(len(rest) == 1 and re.fullmatch("[a-z0-9][a-z0-9-]{0,63}", rest[0]), msg)
        return Target(repo, "HEAD", "", rest[0])
    if host == "github.com":
        if not rest:
            return Target(repo, "HEAD", "")
        require(len(rest) >= 2 and rest[0] in {"blob", "tree"}, msg)
        if rest[0] == "tree":
            return Target(repo, rest[1], "/".join([*rest[2:], "SKILL.md"]))
        rest = rest[1:]
    require(len(rest) >= 2 and rest[-1] == "SKILL.md", msg)
    return Target(repo, rest[0], "/".join(rest[1:]))


@contextmanager
def open_api():
    # No environment proxy, netrc, browser cookies, private tokens or transport retries.
    deadline = monotonic() + TIMEOUT
    with httpx.Client(trust_env=False, follow_redirects=False, headers={
        "Accept-Encoding": "identity", "User-Agent": "Skill-Fusion-public-reader",
    }) as client:
        yield GitHub(client, deadline)


@dataclass
class GitHub:
    client: httpx.Client
    deadline: float

    def remaining(self):
        left = self.deadline - monotonic()
        if left <= 0:
            raise ReadError("source_timeout", "공개 조회 제한 시간을 넘겼습니다.", True)
        return min(5, left)

    def get(self, endpoint, *, params=None, commit=False, cap=130_000):
        accept = "application/vnd.github.sha" if commit else "application/vnd.github+json"
        try:
            self.client.cookies.clear()
            with self.client.stream("GET", "https://api.github.com/" + endpoint, params=params,
                                    headers={"Accept": accept}, timeout=self.remaining()) as r:
                if r.status_code == 429 or (r.status_code == 403 and
                        (r.headers.get("x-ratelimit-remaining") == "0" or "retry-after" in r.headers)):
                    raise ReadError("source_rate_limit", "GitHub 공개 조회 한도에 도달했습니다.")
                if r.status_code == 404:
                    raise ReadError("source_not_found", "공개 파일이나 커밋을 찾을 수 없습니다.")
                if r.status_code != 200:
                    raise ReadError("source_unavailable", f"GitHub 공개 조회 실패(HTTP {r.status_code}).",
                                    500 <= r.status_code < 600)
                require(r.headers.get("content-encoding", "identity") == "identity")
                if int(r.headers.get("content-length", "0")) > cap:
                    raise ReadError("source_too_large", "공개 파일 크기가 제한을 넘습니다.")
                data = bytearray()
                for chunk in r.iter_bytes():
                    self.remaining()
                    if len(data) + len(chunk) > cap:
                        raise ReadError("source_too_large", "공개 파일 크기가 제한을 넘습니다.")
                    data.extend(chunk)
            if commit:
                sha = data.decode("ascii").strip()
                require(SHA.fullmatch(sha))
                return sha
            result = json.loads(data)
            require(isinstance(result, dict))
            return result
        except httpx.TimeoutException:
            raise ReadError("source_timeout", "GitHub 공개 조회 시간 초과입니다.", True) from None
        except httpx.HTTPError:
            raise ReadError("source_unavailable", "GitHub 공개 조회에 실패했습니다.", True) from None
        except (ValueError, RecursionError):
            raise ReadError("source_invalid", "GitHub 응답 형식을 확인할 수 없습니다.") from None

    def tree(self, repo: str, ref: str) -> dict:
        result = self.get(f"repos/{repo}/git/trees/{ref}", params={"recursive": "1"}, cap=2_000_000)
        require(result.get("truncated") is False and isinstance(result.get("tree"), list),
                "전체 파일 목록을 확인할 수 없어 제외했습니다.")
        items = result["tree"]
        require(all(isinstance(e, dict) and isinstance(e.get("path"), str) for e in items))
        tree = {entry["path"]: entry for entry in items}
        require(len(tree) == len(items))
        return tree

    def text(self, repo, item, supplied=None, cap=MAX_SKILL):
        require(item.get("mode") == "100644" and item.get("type") == "blob",
                "일반 텍스트 파일만 읽습니다. 심볼릭 링크나 실행 파일은 제외합니다.")
        require(isinstance(item.get("size"), int) and 0 < item["size"] <= cap,
                "파일이 비었거나 허용 크기를 초과했습니다.")
        digest = item.get("sha", "")
        require(isinstance(digest, str) and SHA.fullmatch(digest))
        doc = supplied or self.get(f"repos/{repo}/git/blobs/{digest}")
        require(doc.get("sha") == digest and doc.get("encoding") == "base64"
                and isinstance(doc.get("content"), str))
        try:
            raw = base64.b64decode(doc["content"].replace("\n", ""), validate=True)
            require(len(raw) == item["size"] and
                    sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest() == digest,
                    "커밋 파일 해시가 일치하지 않습니다.")
            text = raw.decode("utf-8")
            require(not re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u202a-\u202e\u2066-\u2069]", text))
            return text
        except ValueError:
            raise ReadError("source_invalid", "올바른 UTF-8 텍스트 파일이 아닙니다.") from None
