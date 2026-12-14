"""Deployment design, not a claim of a live Supabase or Gemini transaction."""
from __future__ import annotations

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


def test_hosted_startup_refuses_missing_secret_or_sqlite(monkeypatch):
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.delenv("SECRET_KEY", raising=False)
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        create_app()
    monkeypatch.setenv("SECRET_KEY", "synthetic-for-startup-check-" * 2)
    monkeypatch.setenv("DATABASE_URL", "sqlite:///:memory:")
    with pytest.raises(RuntimeError, match="DATABASE_URL"):
        with TestClient(create_app(), base_url="https://testserver"):
            pytest.fail("A public SQLite instance must not start")
