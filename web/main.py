"""Korean, three-screen UI. The engine owns every workflow transition and artifact."""
from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from os import getenv
from pathlib import Path
import re
import secrets
from threading import Lock
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, Request
from fastapi.responses import RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError
from starlette.middleware.sessions import SessionMiddleware

from engine.providers import gemini_trial_ready
from engine.schemas import FlowError, Limits, Plan, State

ROOT = Path(__file__).parent
TRIAL_OFFLINE = "체험 실행 불가 — 저장된 실험 기록 보기"
RUNNING = {State.CREATED, State.DISCOVERING, State.BENCHMARKING,
           State.OPTIMIZING, State.VALIDATING}
STATES = {
    State.CREATED: "실험 준비", State.DISCOVERING: "후보 탐색",
    State.WAITING_APPROVAL: "계획 승인 대기", State.BENCHMARKING: "원본 비교",
    State.OPTIMIZING: "개선안 실험", State.VALIDATING: "최종 평가",
    State.WAITING_REVIEW: "최종 검토", State.COMPLETED: "검토 완료",
    State.PAUSED: "일시중단", State.FAILED: "실행 실패",
    State.CANCELLED: "실행 취소", State.BUDGET_EXHAUSTED: "한도 도달",
}
PROVIDERS = {"codex_cli": "Codex CLI", "claude_cli": "Claude CLI", "gemini": "Gemini"}
KST = timezone(timedelta(hours=9))
templates = Jinja2Templates(directory=ROOT / "templates")
templates.env.filters["kst"] = lambda t: datetime.fromtimestamp(t, KST).strftime("%H:%M:%S")


def public_url(value: str) -> bool:
    try:
        url = urlsplit(value)
        return (url.scheme == "https" and url.netloc in {"github.com", "skills.sh"}
                and not url.query and not url.fragment and "\\" not in value)
    except ValueError:
        return False


def parse_plan(form, trial: bool) -> Plan:
    urls = [line.strip() for line in form.get("candidate_urls", "").splitlines() if line.strip()]
    if any(not public_url(url) for url in urls):
        raise FlowError("URL", "쿼리나 인증 정보가 없는 공개 GitHub 또는 Skills.sh HTTPS 주소를 입력하세요.", 422)
    provider = form.get("provider", "gemini" if trial else "codex_cli")
    improve = form.get("improve", "") in {"on", "1", "true"}
    if trial and urls:
        raise FlowError("TRIAL", "공개 체험은 사전 검증한 고정 스킬 한 개만 사용합니다.", 422)
    fixed = form.get("fixed_control") in {"on", "true", "1"}
    if trial and (provider != "gemini" or improve or fixed or form.get("mode", "trial") != "trial"):
        raise FlowError("TRIAL", "체험에서는 Gemini로 원본 한 개만 비교할 수 있습니다.", 422)
    try:
        limits = Limits(max_tasks=4, max_calls=16) if trial else Limits(
            max_tasks=form.get("max_tasks", 38), max_calls=form.get("max_calls", 100)
        )
        return Plan(goal=form.get("goal", "").strip(), provider=provider,
                    candidate_urls=urls, improve=improve, limits=limits,
                    control_model_id="gpt-6.3-astra" if fixed else None,
                    mode="trial" if trial else "full",
                    model_id=getenv("GEMINI_MODEL", "").strip() if trial else "",
                    description=form.get("description", "detailed"))
    except ValidationError:
        raise FlowError("PLAN", "목표, 후보 수, 모델과 호출 한도를 다시 확인하세요.", 422) from None


async def checked_form(request: Request):
    headers = request.headers
    allowed = {"same-origin", "none"}
    if headers.get("sec-fetch-site", "none") not in allowed:
        raise FlowError("ORIGIN", "이 사이트에서만 실행할 수 있습니다.", 403)
    origin = headers.get("origin")
    scheme = "https" if getenv("RENDER") else request.url.scheme
    if origin and origin != f"{scheme}://{request.url.netloc}":
        raise FlowError("ORIGIN", "다른 사이트에서 보낸 요청입니다.", 403)
    if headers.get("content-type", "").split(";")[0] != "application/x-www-form-urlencoded":
        raise FlowError("FORM", "양식으로 요청하세요.", 415)
    length = headers.get("content-length", "")
    if not length.isdecimal() or int(length) > 65536:
        raise FlowError("SIZE", "입력 내용이 너무 깁니다.", 413)
    form = await request.form()
    token = request.session.get("csrf")
    if not token or not secrets.compare_digest(form.get("csrf", "").encode(), token.encode()):
        raise FlowError("SESSION", "세션이 만료되었습니다. 새로고침 후 다시 시도하세요.", 403)
    return form


def create_app(service=None, *, trial=None) -> FastAPI:
    render = bool(getenv("RENDER"))
    trial = render or getenv("SKILL_FUSION_DEPLOYED") == "1" or (getenv("SKILL_FUSION_MODE", "local") == "trial" if trial is None else trial)
    trial_ready = not trial or gemini_trial_ready()
    secret = getenv("SECRET_KEY", "")
    if len(secret) < 32:
        if render or secret:
            raise RuntimeError("SECRET_KEY must contain at least 32 random characters.")
        secret = secrets.token_hex(32)

    @asynccontextmanager
    async def lifespan(app):
        owns_service = service is None and trial_ready
        if owns_service:
            from engine.service import Service

            database = getenv("DATABASE_URL") or "sqlite:///./skill_fusion.db"
            if render and not database.startswith(("sqlite:///", "postgresql://", "postgresql+psycopg://")):
                raise RuntimeError("Set DATABASE_URL to a SQLite or PostgreSQL URL.")
            app.state.service = Service(database, trial=trial)
        try:
            yield
        finally:
            if owns_service:
                app.state.service.close()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.service = service
    cookie = "sf_trial" if trial else "sf_session"
    app.add_middleware(SessionMiddleware, secret_key=cookie + secret, session_cookie=cookie,
                       https_only=render, same_site="lax", max_age=30 * 24 * 3600)
    app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
    # One Render worker. Guard concurrent tabs; the DB is authoritative after restart.
    active: set[str] = set()
    mutex = Lock()

    @app.middleware("http")
    async def privacy(request: Request, call_next):
        response = await call_next(request)
        response.headers.update({
            "Cache-Control": "private, no-store",
            "Referrer-Policy": "same-origin",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": ("default-src 'self'; object-src 'none'; base-uri 'none'; "
                                        "form-action 'self'; frame-ancestors 'none'"),
        })
        return response

    def page(request, name, *, snap=None, status=200, **extra):
        session = request.session
        context = dict(
            snap=snap, trial=trial, states=STATES, providers=PROVIDERS, status_code=status,
            unresolved=[t for t in snap.trace if t.status == "unknown"
                        and t.key not in snap.data.get("reviewed_unknown", [])] if snap else [],
            csrf=session.get("csrf"), history=session.get("history", []) if trial_ready else [],
            trial_ready=trial_ready, trial_offline=TRIAL_OFFLINE,
            transient=not getenv("SECRET_KEY"), public_url=public_url,
            trial_limit=getenv("TRIAL_MAX_RUNS_PER_VISITOR", "3"),
            running=bool(snap and snap.state in RUNNING),
            plan=snap.plan if snap else None, data=snap.data if snap else {}, **({"watch": False} | extra),
        )
        return templates.TemplateResponse(request=request, name=name + ".html",
                                          context=context, status_code=status)

    @app.exception_handler(FlowError)
    async def flow_error(request: Request, exc: FlowError):
        return page(request, "base", status=exc.http_status, error=exc.message,
                    experiment=request.path_params.get("eid"))

    @app.get("/healthz")
    def health():
        return {"status": "ok"}

    @app.get("/")
    def home(request: Request):
        if "owner" not in request.session:
            request.session.update(owner=secrets.token_hex(32), csrf=secrets.token_urlsafe(32))
        return page(request, "plan" if trial_ready else "trial_archive")

    @app.get("/archive")
    def archive(request: Request):
        return page(request, "trial_archive")

    def require_live_trial():
        if not trial_ready:
            raise FlowError("TRIAL_OFFLINE", TRIAL_OFFLINE, 503)

    @app.post("/experiments")
    def create(request: Request, form=Depends(checked_form)):
        require_live_trial()
        session = request.session
        snap = app.state.service.plan(session["owner"], parse_plan(form, trial))
        session["history"] = [snap.experiment_id, *session.get("history", [])][:5]
        return RedirectResponse(f"/experiments/{snap.experiment_id}", status_code=303)

    def owned(request, eid):
        if not request.session.get("owner") or not re.fullmatch(r"[a-f0-9]{32}", eid):
            raise FlowError("NOT_FOUND", "이 브라우저에서 볼 수 없는 실험입니다.", 404)
        return request.session["owner"]

    @app.get("/experiments/{eid}")
    def show(request: Request, eid: str):
        owner = owned(request, eid)
        require_live_trial()
        snap = app.state.service.read(eid, owner)
        if snap.state == State.WAITING_APPROVAL:
            screen = "plan"
        elif snap.state in RUNNING or snap.state == State.PAUSED:
            screen = "run"
        else:
            screen = "result"
        return page(request, screen, snap=snap, watch=request.query_params.get("watch") == "1")

    @app.post("/experiments/{eid}/{action}")
    def transition(request: Request, eid: str, action: str, form=Depends(checked_form)):
        owner = owned(request, eid)
        require_live_trial()
        engine = app.state.service
        if action == "step":
            with mutex:
                if owner in active:
                    return Response(status_code=204)
                active.add(owner)
            try:
                current = engine.read(eid, owner)
                if current.state in RUNNING and form.get("version") == str(current.version):
                    engine.step(eid, owner)
            finally:
                with mutex:
                    active.discard(owner)
            return Response(status_code=204)
        if action == "approve":
            # Only approve the displayed, persisted plan. Changes need a new preview.
            current = engine.read(eid, owner)
            if current.state != State.WAITING_APPROVAL or form.get("version") != str(current.version):
                raise FlowError("STALE", "계획이 바뀌었습니다. 최신 내용을 다시 확인하세요.")
            engine.approve(eid, owner)
        elif action == "confirm_final" and form.get("confirm") == "1":
            engine.confirm_final(eid, owner, form.get("manifest_sha256", ""))
        elif action in {"pause", "resume", "cancel"}:
            getattr(engine, action)(eid, owner)
        elif action in {"adopt", "reject"}:
            engine.review(eid, owner, action)
        elif action == "acknowledge_unknown" and form.get("confirm") == "1":
            engine.acknowledge_unknown(eid, owner, form.get("key", ""))
        else:
            raise FlowError("ACTION", "허용하지 않는 요청입니다.", 400)
        return RedirectResponse(f"/experiments/{eid}", status_code=303)

    @app.get("/experiments/{eid}/files/{name}")
    def file(request: Request, eid: str, name: str):
        owner = owned(request, eid)
        require_live_trial()
        if not re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,119}", name):
            raise FlowError("INVALID_FILE", "다운로드할 수 없는 파일입니다.", 404)
        content, mime = app.state.service.download(eid, owner, name)
        return Response(content, media_type=mime,
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})

    return app


app = create_app()
