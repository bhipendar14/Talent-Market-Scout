"""Markdown and JSON renderers for validated market briefs."""

from __future__ import annotations

import json

from src.state import MarketBrief


def brief_to_json(brief: MarketBrief, *, indent: int = 2) -> str:
    """Serialize a market brief using JSON-compatible Pydantic values."""
    return json.dumps(brief.model_dump(mode="json"), ensure_ascii=False, indent=indent)


def brief_to_markdown(brief: MarketBrief) -> str:
    """Render a concise, link-rich Markdown report."""
    lines = [
        f"# Talent Market Brief: {brief.query}",
        "",
        f"**Market:** {brief.location or brief.country.upper()}  ",
        f"**Generated:** {brief.generated_at.strftime('%Y-%m-%d %H:%M UTC')}  ",
        f"**Listings reviewed:** {brief.source_count}  ",
        f"**Confidence:** {brief.confidence} — {brief.confidence_explanation}",
        "",
        "## Market overview",
        "",
        brief.market_overview,
    ]
    if brief.skills_in_demand:
        lines.extend(["", "## Skills appearing in listings", ""])
        lines.extend(
            f"- **{signal.skill}:** {signal.evidence}"
            for signal in brief.skills_in_demand
        )
    if brief.salary_insights:
        lines.extend(["", "## Salary signals", ""])
        lines.extend(f"- {insight}" for insight in brief.salary_insights)
    if brief.recommendations:
        lines.extend(["", "## Recommendations", ""])
        lines.extend(f"- {recommendation}" for recommendation in brief.recommendations)
    lines.extend(["", "## Relevant opportunities", ""])
    if not brief.opportunities:
        lines.append("No assessed opportunities were available in this search.")
    for opportunity in brief.opportunities:
        job = opportunity.job
        assessment = opportunity.assessment
        lines.extend(
            [
                f"- **[{job.title}]({job.url})** — {job.company}, {job.location} "
                f"(fit {assessment.relevance_score}/100)",
                f"  - {assessment.rationale}",
            ]
        )
        if assessment.matched_skills:
            lines.append(f"  - Matching skills: {', '.join(assessment.matched_skills)}")
    lines.extend(
        [
            "",
            "---",
            "Listings sourced from Adzuna. Job availability and compensation can change.",
        ]
    )
    return "\n".join(lines)
