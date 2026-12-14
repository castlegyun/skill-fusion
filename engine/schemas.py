"""Shared Skill Fusion contracts (v1.1), frozen before worker implementation.

Wire values use JSON, seconds since epoch UTC for timestamps, milliseconds for
durations, USD for incremental spend. None means unknown, never 'zero'. The
model sees none of the ORM, experiment ID, candidate identity or popularity.
"""
from __future__ import annotations

from enum import StrEnum
from typing import Any, Callable, Literal
from uuid import uuid4
from time import time

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import (JSON, Boolean, Float, ForeignKey, Integer, String,
                        UniqueConstraint)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

Provider = Literal["claude_cli", "codex_cli", "gemini"]
Role = Literal["plan", "edit", "judge", "optimize"]
Status = Literal["success", "failed", "unknown"]
MAX_TASKS, MAX_CALLS, MAX_MS = 38, 100, 1_200_000


class Wire(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Error(Wire):
    code: str
    message: str
    retryable: bool = False


class Usage(Wire):
    input_tokens: int | None = Field(None, ge=0)
    output_tokens: int | None = Field(None, ge=0)
    cost_usd: float | None = Field(None, ge=0)
    model_id: str | None = None


class Reply(Wire):
    status: Status = "success"
    error: Error | None = None
    duration_ms: int = Field(0, ge=0)
    usage: Usage = Field(default_factory=Usage)

    @model_validator(mode="after")
    def consistent(self):
        if (self.status == "success") != (self.error is None):
            raise ValueError("A failed or unknown reply requires an error; success cannot carry one.")
        return self


class Case(Wire):
    """No references, answers, grading labels or source identities in edit requests."""
    case_id: str
    split: Literal["dev", "final", "control"]
    provenance: str
    source: str
    instruction: str
    must_preserve: list[str] = []
    must_keep_meaning: list[str] = []
    must_not_add: list[str] = []
    rubric: str = ""


class Check(Wire):
    name: str
    passed: bool | None
    evidence: list[str] = []


class ModelRequest(Wire):
    provider: Provider
    model_id: str = ""
    role: Role
    judge_schema: Literal["original", "rubric-only"] | None = None
    prompt: str = Field(min_length=1, max_length=120_000)
    max_output_tokens: int = Field(2048, ge=1, le=8192)
    timeout_s: float = Field(60, gt=0, le=1200)
    approved: bool = False


class ClaudeResponseDiagnostic(Wire):
    """Allowed protocol fields only; no paths, tool args, answer text, or reasoning."""
    num_turns: int | None = Field(None, ge=0, lt=1000)
    stop_reason: Literal["end_turn", "stop_sequence", "max_tokens", "tool_use", "pause_turn",
                         "refusal", "model_context_window_exceeded", "stop"] | None = None
    permission_denials: list[Literal["Bash", "Read", "Write", "Edit", "Glob", "Grep",
                                     "WebFetch", "WebSearch", "Agent", "MCP", "unknown"]] | None = Field(None, max_length=32)
    permission_denials_total: int | None = Field(None, ge=0)
    structured_tool_trace: bool | None = None


class ModelResult(Reply):
    output: str = ""
    claude_diagnostic: ClaudeResponseDiagnostic | None = None


Invoke = Callable[[ModelRequest], ModelResult]


class Candidate(Wire):
    url: str
    name: str
    popularity: int | None = None
    metric_type: str | None = None
    observed_at: str | None = None
    source: str = "github"


class SearchIn(Wire):
    query: str = Field(min_length=1, max_length=500)
    source: Literal["github", "skills_sh"] = "github"
    limit: int = Field(3, ge=1, le=10)
    description: Literal["detailed", "short"] = "detailed"


class SearchOut(Reply):
    candidates: list[Candidate] = []


class FetchIn(Wire):
    url: str = Field(default="", max_length=2048)
    repo: str = ""
    path: str = "SKILL.md"
    ref: str = ""

    @model_validator(mode="after")
    def target(self):
        if not (self.url or self.repo):
            raise ValueError("Specify a public URL or owner/repository.")
        return self


class FetchOut(Reply):
    url: str = ""
    name: str = ""
    content: str = ""
    sha: str = ""  # commit
    content_sha256: str = ""
    license_status: Literal["allowed", "unknown", "excluded"] = "unknown"
    license_id: str = ""
    license_text: str = ""
    notice: str = ""
    dependencies: list[str] = []
    reason: str = ""
    observed_at: str | None = None


class RunTaskIn(Wire):
    case_id: str
    variant_id: str
    provider: Provider
    model_id: str = ""
    source: str
    instruction: str
    skill_text: str = ""
    max_output_tokens: int = Field(2048, ge=1, le=8192)
    timeout_s: float = Field(60, gt=0, le=1200)
    approved: bool = False


class RunTaskOut(ModelResult):
    run_id: str = Field(default_factory=lambda: uuid4().hex)


class EvaluateIn(Wire):
    run_id: str
    rubric_id: str = "editing-v1.1"
    case: Case
    output: str
    provider: Provider
    model_id: str = ""
    timeout_s: float = Field(60, gt=0, le=1200)
    approved: bool = False


class Evaluation(Reply):
    checks: list[Check] = []
    passed: bool | None = None
    evidence: list[str] = []
    semantic_passed: bool | None = None
    criteria: list[dict[str, Any]] = []
    notes: list[str] = []
    readability: int | None = Field(None, ge=1, le=5)


class SaveVariantIn(Wire):
    experiment_id: str
    parent_ids: list[str] = []
    content: str = Field(min_length=1, max_length=50_000)
    reason: str


class SaveVariantOut(Reply):
    variant_id: str = ""
    hash: str = ""


class ExportIn(Wire):
    experiment_id: str
    recommendation_id: str


class ExportOut(Reply):
    artifact_ids: list[str] = []
    download_urls: list[str] = []


TOOLS = {
    "search_skills": (SearchIn, SearchOut, "Find public SKILL.md candidates; never run their contents.", "Find skills."),
    "fetch_skill": (FetchIn, FetchOut, "Read a public skill at a pinned revision with its license and provenance; reject unclear rights.", "Read skill."),
    "run_task": (RunTaskIn, RunTaskOut, "Edit one document using the approved model and one isolated instruction variant.", "Edit document."),
    "evaluate_result": (EvaluateIn, Evaluation, "Check exact values and ask a blinded judge about meaning and readability.", "Evaluate."),
    "save_variant": (SaveVariantIn, SaveVariantOut, "Append an immutable skill revision derived only from development observations.", "Save revision."),
    "export_result": (ExportIn, ExportOut, "Export scoped report, benchmark, provenance and permitted skill files.", "Export result."),
}


class State(StrEnum):
    CREATED = "CREATED"
    DISCOVERING = "DISCOVERING"
    WAITING_APPROVAL = "WAITING_APPROVAL"
    BENCHMARKING = "BENCHMARKING"
    OPTIMIZING = "OPTIMIZING"
    VALIDATING = "VALIDATING"
    WAITING_REVIEW = "WAITING_REVIEW"
    COMPLETED = "COMPLETED"
    PAUSED = "PAUSED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    BUDGET_EXHAUSTED = "BUDGET_EXHAUSTED"


class Limits(Wire):
    max_tasks: int = Field(MAX_TASKS, ge=1, le=MAX_TASKS)
    max_calls: int = Field(MAX_CALLS, ge=1, le=MAX_CALLS)
    max_ms: int = Field(MAX_MS, ge=1, le=MAX_MS)
    max_cost_usd: float = Field(0, ge=0, le=0)


class Plan(Wire):
    goal: str = Field(min_length=1, max_length=1000)
    provider: Provider = "codex_cli"
    model_id: str = Field(default="", max_length=100, pattern=r"^[A-Za-z0-9._:/-]*$")
    candidate_urls: list[str] = Field(default_factory=list, max_length=3)
    description: Literal["detailed", "short"] = "detailed"
    improve: bool = True
    mode: Literal["full", "dev", "trial"] = "full"
    # Explicit local opt-in. Never route a judge/plan to a second CLI silently.
    control_model_id: Literal["gpt-6.3-astra"] | None = None
    limits: Limits = Field(default_factory=Limits)

    @model_validator(mode="after")
    def valid(self):
        if not self.goal.strip():
            raise ValueError("A goal is required.")
        if any(len(s) > 2048 for s in self.candidate_urls):
            raise ValueError("Candidate URL too long.")
        if (self.provider == "gemini") != (self.mode == "trial"):
            raise ValueError("Use Gemini only in trial mode and CLI only in local modes.")
        if self.mode == "trial" and (len(self.candidate_urls) > 1 or self.improve or self.control_model_id):
            raise ValueError("Trial supports one public candidate and no optimization.")
        return self


class CallSpec(Wire):
    key: str = Field(min_length=1, max_length=180)
    tool: str = Field(min_length=1, max_length=64)
    purpose: str
    input_summary: str = ""
    is_task: bool = False
    max_cost_usd: float | None = Field(0, ge=0)
    max_ms: int = Field(1, ge=1, le=MAX_MS)


class Trace(Wire):
    key: str
    tool: str
    purpose: str
    input_summary: str = ""
    output_summary: str = ""
    status: Literal["pending", "success", "failed", "unknown"]
    attempt: int = 1
    error: Error | None = None
    duration_ms: int = 0
    usage: Usage = Field(default_factory=Usage)
    started_at: float
    finished_at: float | None = None


class Snapshot(Wire):
    experiment_id: str
    state: State
    plan: Plan
    approved: bool = False
    decision: str | None = None
    data: dict[str, Any] = {}
    tasks: int = 0
    calls: int = 0
    elapsed_ms: int = 0
    spent_usd: float = 0
    trace: list[Trace] = []
    version: int = 0


class FlowError(Exception):
    def __init__(self, code: str, message: str, http_status: int = 409):
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status


class Base(DeclarativeBase):
    pass


class Experiment(Base):
    __tablename__ = "experiments"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: uuid4().hex)
    owner: Mapped[str] = mapped_column(String(128), index=True)
    state: Mapped[str] = mapped_column(String(32), default="CREATED")
    paused_from: Mapped[str | None] = mapped_column(String(32))
    plan: Mapped[dict] = mapped_column(JSON)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    approved: Mapped[bool] = mapped_column(Boolean, default=False)
    decision: Mapped[str | None] = mapped_column(String(180))
    tasks: Mapped[int] = mapped_column(Integer, default=0)
    calls: Mapped[int] = mapped_column(Integer, default=0)
    elapsed_ms: Mapped[int] = mapped_column(Integer, default=0)
    active_since: Mapped[float | None] = mapped_column(Float)
    spent_usd: Mapped[float] = mapped_column(Float, default=0)
    version: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[float] = mapped_column(Float, default=time)
    updated_at: Mapped[float] = mapped_column(Float, default=time, onupdate=time)


class Call(Base):
    __tablename__ = "calls"
    __table_args__ = (UniqueConstraint("experiment_id", "key", "attempt", name="uq_call_attempt"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    experiment_id: Mapped[str] = mapped_column(ForeignKey("experiments.id"), index=True)
    key: Mapped[str] = mapped_column(String(180))
    tool: Mapped[str] = mapped_column(String(64))
    purpose: Mapped[str] = mapped_column(String(1000))
    input_summary: Mapped[str] = mapped_column(String(1500), default="")
    output_summary: Mapped[str] = mapped_column(String(1500), default="")
    status: Mapped[str] = mapped_column(String(24), default="pending")
    attempt: Mapped[int] = mapped_column(Integer, default=1)
    is_task: Mapped[bool] = mapped_column(Boolean, default=False)
    max_cost_usd: Mapped[float] = mapped_column(Float, default=0)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    result: Mapped[dict | None] = mapped_column(JSON)
    started_at: Mapped[float] = mapped_column(Float, default=time)
    finished_at: Mapped[float | None] = mapped_column(Float)


class TrialQuota(Base):
    __tablename__ = "trial_quotas"
    owner: Mapped[str] = mapped_column(String(128), primary_key=True)
    count: Mapped[int] = mapped_column(Integer, default=0)
