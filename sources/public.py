"""Public, read-only discovery. Call only after approval of the network scope."""
from __future__ import annotations

import re
from time import perf_counter

from engine.schemas import Candidate, FetchIn, FetchOut, SearchIn, SearchOut, Usage
from ._fetch import read_live
from ._github import ReadError, now, open_api, require, safe_parts, target, valid_repo
from .snapshot import cached, shortlist


def _reply(kind, action, req):
    start = perf_counter()
    try:
        reply = action(req)
    except ReadError as exc:
        reply = kind(status="failed", error=exc.error)
    except (ValueError, TypeError, OSError, RecursionError):
        err = ReadError("source_invalid", "공개 자료나 스냅샷을 검증할 수 없습니다.").error
        reply = kind(status="failed", error=err)
    if reply.error and isinstance(reply, FetchOut):
        reply.reason = reply.error.message
    reply.duration_ms = round((perf_counter() - start) * 1000)
    reply.usage = Usage(cost_usd=0)
    return reply


def _fetch(req):
    t = target(req)
    verified = cached(req.url)
    if verified is not None:
        return verified
    with open_api() as api:
        return read_live(api, t)


def fetch_skill(req: FetchIn) -> FetchOut:
    """A successful read is not permission: require license_status == 'allowed'."""
    return _reply(FetchOut, _fetch, req)


def _terms(req):
    # Send only one of these public terms; never send raw goals, examples or credentials.
    query = req.query.lower().replace("-", " ")
    if re.search(r"humaniz|ai\s*티|문체|자연스럽", query):
        return "humanizer"
    if req.description == "detailed" and re.search(r"plain|simplif|쉽게|쉬운|비전문|초보", query):
        return "plain language"
    if re.search(r"writ|edit|technical|document|prose|plain|simplif|문서|편집|수치|인용|설명|글|쉽게|기술|교정", query):
        return "technical writing" if req.description == "detailed" else "writing"
    raise ReadError("search_unavailable", "기술 문서 편집만 자동 탐색합니다. 공개 SKILL.md 주소를 입력하세요.")


def _paths(tree, terms):
    matches = []
    for path, entry in tree.items():
        if (not safe_parts(path) or path.split("/")[-1] != "SKILL.md"
                or entry.get("mode") != "100644" or entry.get("type") != "blob"):
            continue
        name = path.split("/")[-2] if "/" in path else ""
        tokens = set(re.split(r"[-_.]", name.lower()))
        score = len(tokens.intersection(terms.split()))
        if score or not name or tokens.intersection({"writing", "humanizer", "edit", "editing", "prose"}):
            matches.append((score, path, name))
    return sorted(matches, key=lambda m: (-m[0], len(m[1]), m[1]))


def _github(terms, limit):
    ranked = []
    seen = set()
    # Repository search is anonymous. GitHub code search requires a token.
    with open_api() as api:
        response = api.get("search/repositories", params={
            "q": f'"{terms}" skill in:name,description license:mit',
            "sort": "stars", "order": "desc", "per_page": min(limit, 3),
        }, cap=300_000)
        observed = now()
        items = response.get("items")
        require(isinstance(items, list))
        for item in items[:3]:
            if (not isinstance(item, dict) or item.get("private") is not False
                    or item.get("visibility", "public") != "public" or item.get("archived")):
                continue
            repo, ref, stars = item.get("full_name"), item.get("default_branch"), item.get("stargazers_count")
            if (not isinstance(repo, str) or not valid_repo(repo) or repo.lower() in seen
                    or not isinstance(ref, str) or not safe_parts(ref) or "/" in ref
                    or type(stars) is not int or stars < 0):
                continue
            seen.add(repo.lower())
            try:
                paths = _paths(api.tree(repo, ref), terms)
            except ReadError as exc:
                if exc.error.code in {"source_not_found", "source_too_large"}:
                    continue
                raise
            if paths:
                relevance, path, name = paths[0]
                candidate = Candidate(url=f"https://github.com/{repo}/blob/{ref}/{path}",
                                      name=name or repo.split("/")[1], source="github",
                                      popularity=stars, metric_type="github_stars", observed_at=observed)
                ranked.append((relevance, stars, candidate))
    ranked.sort(key=lambda entry: (-entry[0], -entry[1], entry[2].url))
    return [c for _, _, c in ranked][:limit]


def _search(req):
    if "://" in req.query:
        t = target(FetchIn(url=req.query))
        return SearchOut(candidates=[Candidate(url=req.query, name=t.slug or t.repo,
                                              source="skills_sh" if t.slug else "github")])
    if req.source == "skills_sh":
        raise ReadError("search_unavailable", "skills.sh 자동 검색 대신 해당 스킬의 공개 URL을 입력하세요.")
    terms = _terms(req)
    limit = min(3, req.limit)
    candidates = _github(terms, limit)
    if not candidates:
        # Disclose the recorded source and original timestamps. Never mask a network failure.
        candidates = shortlist()
        candidates.sort(key=lambda c: (-len(set(terms.split()) & set(c.name.split("-"))),
                                       -(c.popularity or 0)))
    if not candidates:
        raise ReadError("search_unavailable", "일치하는 후보가 없습니다. 공개 SKILL.md 주소를 입력하세요.")
    return SearchOut(candidates=candidates[:limit])


def search_skills(req: SearchIn) -> SearchOut:
    """Up to three suggestions. Only fetch_skill validates immutable bytes and rights."""
    return _reply(SearchOut, _search, req)
