"""Shared Pydantic schemas and LangGraph state."""

from __future__ import annotations

import operator
from datetime import datetime
from typing import Annotated, Literal, TypedDict

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator


class UserPreferences(BaseModel):
    """Search criteria supplied by a user."""

    model_config = ConfigDict(str_strip_whitespace=True)

    query: str = Field(min_length=2, max_length=120, description="Role, title, or skill")
    country: str = Field(default="gb", min_length=2, max_length=2)
    location: str | None = Field(default=None, max_length=120)
    results_per_page: int = Field(default=30, ge=1, le=50)
    remote_only: bool = False
    experience_level: str | None = Field(default=None, max_length=60)
    job_type: str | None = Field(default=None, max_length=60)

    @field_validator("country")
    @classmethod
    def normalize_country(cls, value: str) -> str:
        return value.lower()


class JobPosting(BaseModel):
    """A normalized job listing returned by Adzuna."""

    model_config = ConfigDict(extra="forbid")

    job_id: str
    title: str
    company: str
    location: str
    description: str
    url: HttpUrl
    created_at: str | None = None
    salary_min: float | None = Field(default=None, ge=0)
    salary_max: float | None = Field(default=None, ge=0)
    category: str | None = None


class JobAssessment(BaseModel):
    """LLM assessment tied to a specific source listing."""

    job_id: str
    relevance_score: int = Field(ge=0, le=100)
    rationale: str = Field(min_length=1, max_length=500)
    matched_skills: list[str] = Field(default_factory=list, max_length=12)
    seniority: str | None = Field(default=None, max_length=60)


class SkillSignal(BaseModel):
    """Skill signal grounded in the returned listings."""

    skill: str = Field(min_length=1, max_length=80)
    evidence: str = Field(min_length=1, max_length=300)


class BatchAnalysis(BaseModel):
    """Structured findings produced for one parallel batch of listings."""

    market_notes: str = Field(max_length=1000)
    skill_signals: list[SkillSignal] = Field(default_factory=list, max_length=12)
    assessments: list[JobAssessment] = Field(default_factory=list, max_length=50)


class MarketNarrative(BaseModel):
    """Market-level synthesis; listing facts are attached from API records later."""

    market_overview: str = Field(min_length=1, max_length=1800)
    recommendations: list[str] = Field(default_factory=list, max_length=8)


class JobOpportunity(BaseModel):
    """A source listing paired with its relevance assessment."""

    job: JobPosting
    assessment: JobAssessment


class MarketBrief(BaseModel):
    """Validated, exportable report from a scout run."""

    query: str
    country: str
    location: str | None = None
    generated_at: datetime
    market_overview: str
    skills_in_demand: list[SkillSignal] = Field(default_factory=list)
    salary_insights: list[str] = Field(default_factory=list)
    recommendations: list[str] = Field(default_factory=list)
    opportunities: list[JobOpportunity] = Field(default_factory=list)
    source_count: int = Field(ge=0)
    confidence: Literal["Low", "Moderate", "High"]
    confidence_explanation: str


class ScoutState(TypedDict, total=False):
    """State passed between graph nodes."""

    preferences: dict[str, object]
    approved: bool
    status: Literal["running", "cancelled", "complete"]
    jobs: list[dict[str, object]]
    batches: list[list[dict[str, object]]]
    map_results: Annotated[list[dict[str, object]], operator.add]
    brief: dict[str, object]
