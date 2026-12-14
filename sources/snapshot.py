"""Reproduce the three reviewed public inputs: python -m sources.snapshot [--record]."""
import argparse
import json
from datetime import datetime
import stat
from pathlib import Path
from time import perf_counter

from engine.schemas import Candidate, FetchIn, FetchOut, SearchOut, Usage
from ._fetch import TEXT_ONLY, _inspect, digest, mit, read_live
from ._github import now, open_api, require, target

ROOT = Path(__file__).absolute().parents[1]
PUBLIC = ROOT / "runs" / "public"

# Recorded independently against the raw files at each pinned revision. Never execute them.
# Order: simplification, technical precision, stylistic editing.
PINS = {
    "https://github.com/arjunprabhulal/agent-skills/blob/"
    "42dd24080fce6d731d00e2a1134f398c3da4171b/skills/docs/plain-language/SKILL.md": (
        "plain-language",
        "5e146a79331ef0bab7a5d41e3735327d77e41fad51ba1cd2cb9eb0db578ee9e8",
        "3a9cf254e155282014880e9569b9039bc17ce6a43919df23741cf14d24481244"),
    "https://github.com/mlwelles/technical-writing-density/blob/"
    "55d9dc6ddb969eb24d4a8d99a64a4b423f18c72c/skills/technical-writing-density/SKILL.md": (
        "technical-writing-density",
        "3a090a3c9da6205e7d5afd0376a601bc8155e63376b0042f0250e98242512b9e",
        "fd7dd2b571b353fbae44267b2135d64a40391f54f2ab521afab5ef7a057f78a4"),
    "https://github.com/blader/humanizer/blob/a7d8ee075f06e624024beac0d4485b179a5e16ab/SKILL.md": (
        "humanizer",
        "27056f29f711f28d4f397cb2d8df448f96fac1fa52d1cf90da4feee17690ff62",
        "4ac4810254ab36d45419141aeb8e69bf50652cfafe5b2dab947d06d44e5cbf96"),
}


def _file(name):
    file = PUBLIC / name
    for path in (ROOT / "runs", PUBLIC, file):
        try:
            info = path.lstat()
        except FileNotFoundError:
            continue
        require(not stat.S_ISLNK(info.st_mode)
                and not (getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
                and not (stat.S_ISREG(info.st_mode) and info.st_nlink > 1),
                "스냅샷 링크는 허용하지 않습니다.")
    return file


def _verify(item: FetchOut) -> FetchOut:
    expected = PINS.get(item.url)
    require(expected and item.sha == target(FetchIn(url=item.url)).ref
            and item.status == "success" and item.observed_at
            and item.license_status == "allowed" and item.license_id == "MIT"
            and mit(item.license_text) and not item.notice
            and item.content_sha256 == digest(item.content)
            and (item.name, item.content_sha256, digest(item.license_text)) == expected,
            "공개 스냅샷의 커밋·원문·라이선스 검증에 실패했습니다.")
    require(datetime.fromisoformat(item.observed_at).tzinfo is not None)
    return item


def cached(url: str) -> FetchOut | None:
    if url not in PINS:
        return None
    path = _file("candidates.json")
    if not path.exists():
        return None
    require(path.stat().st_size < 200_000)
    records = json.loads(path.read_text(encoding="utf-8"))
    require(isinstance(records, list) and len(records) == len(PINS))
    items = [_verify(FetchOut.model_validate(row)) for row in records]
    require([item.url for item in items] == list(PINS))
    item = next(item for item in items if item.url == url)
    item.reason = "검증된 공개 스냅샷입니다. " + TEXT_ONLY
    item.dependencies = _inspect(item.content)[3]
    return item


def shortlist() -> list[Candidate]:
    path = _file("search.json")
    if not path.exists():
        return []
    require(path.stat().st_size < 20_000)
    result = SearchOut.model_validate_json(path.read_bytes())
    require(result.status == "success" and [c.url for c in result.candidates] == list(PINS))
    for c in result.candidates:
        require(c.name == PINS[c.url][0] and c.observed_at and c.metric_type == "github_stars"
                and c.popularity is not None and c.popularity >= 0)
        require(datetime.fromisoformat(c.observed_at).tzinfo is not None)
        c.source = "github_snapshot"
    return result.candidates


def reproduce(record=False):
    """No discovery claims: the URLs were manually selected, stars observed via the API."""
    results, candidates, evidence = [], [], []
    metadata_ms = 0
    for url in PINS:
        t = target(FetchIn(url=url))
        start = perf_counter()
        with open_api() as api:
            info = api.get(f"repos/{t.repo}")
        require(info.get("private") is False and info.get("visibility") == "public"
                and info.get("full_name", "").lower() == t.repo.lower())
        observed_at = now()
        metadata_ms += round((perf_counter() - start) * 1000)
        start = perf_counter()
        with open_api() as api:
            item = _verify(read_live(api, t))
        item.duration_ms = round((perf_counter() - start) * 1000)
        results.append(item.model_dump(mode="json"))
        candidates.append(Candidate(url=url, name=item.name, source="github_snapshot",
                                    metric_type="github_stars", popularity=info["stargazers_count"],
                                    observed_at=observed_at))
        evidence.append({"url": url, "sha": t.ref, "content_sha256": item.content_sha256,
                         "content_bytes": len(item.content.encode()), "license_id": item.license_id,
                         "license_url": f"https://github.com/{t.repo}/blob/{t.ref}/LICENSE",
                         "license_sha256": digest(item.license_text), "observed_at": item.observed_at,
                         "repository_metadata_url": f"https://api.github.com/repos/{t.repo}",
                         "repository_stars": info["stargazers_count"], "stars_observed_at": observed_at})
        print(item.name, item.sha, item.license_id, len(item.content.encode()), item.content_sha256)
    search = SearchOut(candidates=candidates, duration_ms=metadata_ms, usage=Usage(cost_usd=0))
    if record:
        files = {"candidates.json": results, "search.json": search.model_dump(mode="json"),
                 "evidence.json": {"method": "Manual public GitHub shortlist, not live search results. "
                                   "Unauthenticated API GETs, commit-pinned tree/blob/license checks. "
                                   "Stars apply to repositories, not individual skills.",
                                   "sources": evidence}}
        for filename, value in files.items():
            output = _file(filename)
            output.parent.mkdir(exist_ok=True)
            with output.open("x", encoding="utf-8", newline="\n") as stream:
                json.dump(value, stream, ensure_ascii=False, indent=2)
                stream.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", action="store_true", help="Write new files only; never overwrite.")
    reproduce(parser.parse_args().record)
