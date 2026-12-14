"""Deployment design, not a claim of a live Supabase or Gemini transaction."""
from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.schema import CreateTable

from engine.schemas import Base, TrialQuota
from web.main import create_app


def test_postgres_tables_and_quota_upsert_compile_without_a_connection():
    dialect = postgresql.dialect()
    tables = {t.name: str(CreateTable(t).compile(dialect=dialect)) for t in Base.metadata.sorted_tables}
    assert set(tables) == {"experiments", "calls", "trial_quotas"}
    assert "UNIQUE" in tables["calls"]
    query = insert(TrialQuota).values(owner="example", count=0).on_conflict_do_nothing()
    assert "ON CONFLICT DO NOTHING" in str(query.compile(dialect=dialect))


def test_hosted_startup_requires_secret_and_supports_sqlite(monkeypatch):
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.delenv("SECRET_KEY", raising=False)
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        create_app()
    monkeypatch.setenv("SECRET_KEY", "synthetic-for-startup-check-" * 2)
    monkeypatch.setenv("GEMINI_API_KEY", "fixture")
    monkeypatch.setenv("GEMINI_FREE_VERIFIED", "1")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-fixture")
    # The application rejects databases outside the checkout; pytest's
    # default tmp_path lives outside it on many machines.
    scratch = Path(__file__).resolve().parents[1] / "tmp"
    assert scratch.resolve() == scratch, "The test scratch directory must not be redirected"
    scratch.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=scratch, prefix="pytest-hosted-sqlite-") as folder:
        db = Path(folder) / "new-demo.db"
        monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db.as_posix()}")
        with TestClient(create_app(), base_url="https://testserver") as client:
            assert client.get("/healthz").json() == {"status": "ok"}
            assert 'id="goal"' in client.get("/").text
            assert client.app.state.service is not None
        assert db.exists()


def test_hosted_no_key_displays_saved_archive_and_never_starts_an_experiment(monkeypatch):
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.setenv("SECRET_KEY", "synthetic-for-startup-check-" * 2)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("DATABASE_URL", "unavailable:do-not-open")
    with TestClient(create_app(), base_url="https://testserver") as client:
        home = client.get("/")
        assert home.status_code == 200
        assert 'id="trial-archive"' in home.text
        assert "체험 실행 불가 — 저장된 실험 기록 보기" in home.text
        assert "테스트 버전 · 과제용 데모" in home.text
        assert "무료 등급 입력은 Google 제품 개선에 쓰일 수 있으니" in home.text
        assert 'href="https://ai.google.dev/gemini-api/docs/pricing"' in home.text
        assert 'id="goal"' not in home.text
        assert "9개 통과" in home.text and "5개 미판정" in home.text
        assert client.get("/archive").status_code == 200
        form = {"goal": "이 방식으로 고쳐 줘", "csrf": "not-used"}
        # Set an ordinary signed-session CSRF cookie with the same test app.
        from itsdangerous import TimestampSigner
        from base64 import b64encode
        import json
        signer = TimestampSigner("sf_trial" + "synthetic-for-startup-check-" * 2)
        form_cookie = signer.sign(b64encode(json.dumps({
            "csrf": "not-used", "owner": "fixture",
        }).encode())).decode()
        client.cookies.clear()
        client.cookies.set("sf_trial", form_cookie)
        for path in ("/experiments", "/experiments/" + "a" * 32 + "/step"):
            rejected = client.post(path, data=form)
            assert rejected.status_code == 503
            assert "체험 실행 불가" in rejected.text
        assert client.app.state.service is None
        assert client.get("/healthz").status_code == 200
