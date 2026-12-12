"""LangGraph nodes for search, parallel analysis, and report synthesis."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from typing import Any

from dotenv import load_dotenv
from langchain_core.prompts import ChatPromptTemplate
from langchain_groq import ChatGroq
from langgraph.types import interrupt

from src.state import (
    BatchAnalysis,
    JobAssessment,
    JobOpportunity,
    JobPosting,
    MarketBrief,
    MarketNarrative,
    ScoutState,
    SkillSignal,
    UserPreferences,
)
from src.tools import COUNTRY_CODES, normalize_country, search_adzuna_jobs

load_dotenv()


def _as_preferences(value: UserPreferences | dict[str, object]) -> UserPreferences:
    preferences = value if isinstance(value, UserPreferences) else UserPreferences.model_validate(value)
    country = normalize_country(preferences.country)
    return preferences.model_copy(update={"country": country})


def validate_preferences(state: ScoutState) -> dict[str, Any]:
    preferences = _as_preferences(state["preferences"])
    return {"preferences": preferences.model_dump(mode="json"), "status": "running"}


def confirm_preferences(state: ScoutState) -> dict[str, Any]:
    """Pause the graph until the user approves the search scope."""
    preferences = _as_preferences(state["preferences"])
    response = interrupt(
        {
            "kind": "confirm_search",
            "message": "Review the search scope before making live API and LLM requests.",
            "preferences": preferences.model_dump(mode="json"),
        }
    )
    approved = bool(response.get("approved")) if isinstance(response, dict) else False
    return {"approved": approved, "status": "running" if approved else "cancelled"}


def route_after_confirmation(state: ScoutState) -> str:
    return "search_jobs" if state.get("approved") else "finish"


def search_jobs(state: ScoutState) -> dict[str, Any]:
    preferences = _as_preferences(state["preferences"])
    records = search_adzuna_jobs.invoke(
        {
            "query": preferences.query,
            "country": preferences.country,
            "location": preferences.location,
            "results_per_page": preferences.results_per_page,
            "remote_only": preferences.remote_only,
        }
    )
    jobs = [JobPosting.model_validate(record) for record in records]
    return {
        "preferences": preferences.model_dump(mode="json"),
        "jobs": [job.model_dump(mode="json") for job in jobs],
    }


def prepare_batches(state: ScoutState) -> dict[str, Any]:
    jobs = state.get("jobs", [])
    batch_size = 8
    return {
        "batches": [jobs[index : index + batch_size] for index in range(0, len(jobs), batch_size)],
        "map_results": [],
    }


def _structured_model(schema: type[BatchAnalysis] | type[MarketNarrative]) -> Any:
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        raise RuntimeError("Missing GROQ_API_KEY. Add it to your .env file.")
    models = [
        ChatGroq(model="openai/gpt-oss-120b", temperature=0, api_key=api_key),
        ChatGroq(model="llama-3.3-70b-versatile", temperature=0, api_key=api_key),
        ChatGroq(model="openai/gpt-oss-20b", temperature=0, api_key=api_key),
    ]
    primary = models[0].with_structured_output(schema)
    return primary.with_fallbacks(
        [model.with_structured_output(schema) for model in models[1:]]
    )


def _job_prompt_record(job: JobPosting) -> dict[str, Any]:
    record = job.model_dump(mode="json")
    record["description"] = record["description"][:450]
    return record


def analyze_batch(state: dict[str, Any]) -> dict[str, Any]:
    preferences = _as_preferences(state["preferences"])
    jobs = [JobPosting.model_validate(job) for job in state["batch_jobs"]]
    prompt = ChatPromptTemplate.from_messages(
        [
            (
                "system",
                "You are a labor-market analyst. Analyze only evidence present in these "
                "Adzuna listings. Never invent salary, employer, skills, or job facts. "
                "Assess each supplied job_id once. Skill evidence must describe patterns "
                "visible in these listings. Give cautious scores for fit to the requested role.",
            ),
            (
                "human",
                "Search preferences: {preferences}\nListings (descriptions have been "
                "truncated to 450 characters):\n{jobs}",
            ),
        ]
    )
    chain = prompt | _structured_model(BatchAnalysis)
    result = chain.invoke(
        {
            "preferences": preferences.model_dump_json(),
            "jobs": json.dumps([_job_prompt_record(job) for job in jobs], ensure_ascii=True),
        }
    )
    known_ids = {job.job_id for job in jobs}
    filtered_assessments = [
        assessment for assessment in result.assessments if assessment.job_id in known_ids
    ]
    filtered_signals: list[SkillSignal] = result.skill_signals
    cleaned = result.model_copy(
        update={
            "assessments": filtered_assessments,
            "skill_signals": filtered_signals,
        }
    )
    return {"map_results": [cleaned.model_dump(mode="json")]}


def _confidence(source_count: int) -> tuple[str, str]:
    if source_count >= 20:
        return "High", "Based on 20 or more live listings; findings still reflect one search snapshot."
    if source_count >= 8:
        return "Moderate", "Based on 8–19 live listings; results may not represent the full market."
    return "Low", "Fewer than 8 live listings were found; treat market patterns as directional."


def _salary_insights(jobs: list[JobPosting]) -> list[str]:
    reported_values = [
        value
        for job in jobs
        for value in (job.salary_min, job.salary_max)
        if value is not None
    ]
    listings_with_salary = sum(
        job.salary_min is not None or job.salary_max is not None for job in jobs
    )
    if not reported_values:
        return ["Adzuna did not provide salary fields for the returned listings."]
    low, high = min(reported_values), max(reported_values)
    return [
        (
            f"Adzuna supplied salary fields for {listings_with_salary} of {len(jobs)} "
            f"listings. Reported values span {low:,.0f}–{high:,.0f}; currency and pay "
            "period are not normalized by this report."
        )
    ]


def synthesize(state: ScoutState) -> dict[str, Any]:
    preferences = _as_preferences(state["preferences"])
    jobs = [JobPosting.model_validate(job) for job in state.get("jobs", [])]
    analyses = [
        result if isinstance(result, BatchAnalysis) else BatchAnalysis.model_validate(result)
        for result in state.get("map_results", [])
    ]
    assessments: dict[str, JobAssessment] = {}
    for analysis in analyses:
        for assessment in analysis.assessments:
            current = assessments.get(assessment.job_id)
            if current is None or assessment.relevance_score > current.relevance_score:
                assessments[assessment.job_id] = assessment
    jobs_by_id = {job.job_id: job for job in jobs}
    opportunities = [
        JobOpportunity(job=jobs_by_id[job_id], assessment=assessment)
        for job_id, assessment in assessments.items()
        if job_id in jobs_by_id
    ]
    opportunities.sort(key=lambda item: item.assessment.relevance_score, reverse=True)

    if not jobs:
        narrative = MarketNarrative(
            market_overview=(
                f"No listings were returned for '{preferences.query}' in "
                f"{preferences.location or COUNTRY_CODES[preferences.country]}. "
                "Try broadening the title or location and run another search."
            ),
            recommendations=["Broaden the search query or choose a nearby location."],
        )
        signals: list[SkillSignal] = []
    else:
        prompt = ChatPromptTemplate.from_messages(
            [
                (
                    "system",
                    "Synthesize a concise labor-market brief using only the supplied "
                    "Adzuna listing metadata and batch analyses. Do not invent market "
                    "statistics, salary values, employers, or trends. Do not include "
                    "salary claims; salary evidence is calculated separately from source "
                    "fields. If evidence is insufficient, say so plainly.",
                ),
                (
                    "human",
                    "Preferences: {preferences}\nBatch findings: {analyses}\n"
                    "Listings and source salary fields: {jobs}",
                ),
            ]
        )
        chain = prompt | _structured_model(MarketNarrative)
        narrative = chain.invoke(
            {
                "preferences": preferences.model_dump_json(),
                "analyses": json.dumps(
                    [analysis.model_dump(mode="json") for analysis in analyses],
                    ensure_ascii=True,
                ),
                "jobs": json.dumps(
                    [
                        {
                            "job_id": job.job_id,
                            "title": job.title,
                            "company": job.company,
                            "location": job.location,
                            "category": job.category,
                            "description_excerpt": job.description[:450],
                        }
                        for job in jobs
                    ],
                    ensure_ascii=True,
                ),
            }
        )
        signal_by_name: dict[str, SkillSignal] = {}
        for analysis in analyses:
            for signal in analysis.skill_signals:
                key = signal.skill.casefold()
                if key not in signal_by_name:
                    signal_by_name[key] = signal
        signals = list(signal_by_name.values())[:12]

    confidence, explanation = _confidence(len(jobs))
    brief = MarketBrief(
        query=preferences.query,
        country=preferences.country,
        location=preferences.location,
        generated_at=datetime.now(timezone.utc),
        market_overview=narrative.market_overview,
        skills_in_demand=signals,
        salary_insights=_salary_insights(jobs) if jobs else [],
        recommendations=narrative.recommendations,
        opportunities=opportunities[:20],
        source_count=len(jobs),
        confidence=confidence,
        confidence_explanation=explanation,
    )
    return {"brief": brief.model_dump(mode="json"), "status": "complete"}
