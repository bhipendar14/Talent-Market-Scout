"""Interactive command-line runner for Talent Market Scout."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from uuid import uuid4

from dotenv import load_dotenv
from langgraph.types import Command

from src.formatter import brief_to_json, brief_to_markdown
from src.graph import graph
from src.state import MarketBrief, UserPreferences
from src.tools import COUNTRY_CODES, normalize_country

PROJECT_ROOT = Path(__file__).resolve().parent


def _input_preferences(args: argparse.Namespace) -> UserPreferences:
    query = args.query or input("Role or skills to scout: ").strip()
    country_input = args.country or input(
        f"Country code ({', '.join(sorted(COUNTRY_CODES))}) [gb]: "
    ).strip() or "gb"
    country = normalize_country(country_input)
    location = args.location
    if location is None:
        location = input("City or region (optional): ").strip() or None
    if args.results_per_page is not None:
        result_count = args.results_per_page
    else:
        raw_count = input("Maximum listings [30]: ").strip()
        result_count = int(raw_count) if raw_count else 30
    remote_only = args.remote_only
    if not args.query and not remote_only:
        remote_only = input("Remote-only search? [y/N]: ").strip().lower() in {"y", "yes"}
    return UserPreferences(
        query=query,
        country=country,
        location=location,
        results_per_page=result_count,
        remote_only=remote_only,
        experience_level=args.experience_level,
        job_type=args.job_type,
    )


def _run(preferences: UserPreferences):
    config = {"configurable": {"thread_id": str(uuid4())}}
    state = graph.invoke(
        {"preferences": preferences.model_dump(mode="json")},
        config=config,
    )
    if state.get("__interrupt__"):
        interrupt_value = state["__interrupt__"][0].value
        print("\nSearch confirmation")
        print(json.dumps(interrupt_value["preferences"], indent=2))
        approved = input("Continue with live search and LLM analysis? [y/N]: ").strip().lower()
        state = graph.invoke(
            Command(resume={"approved": approved in {"y", "yes"}}),
            config=config,
        )
    return state


def _save_sample(brief) -> tuple[Path, Path]:
    samples_dir = PROJECT_ROOT / "samples"
    samples_dir.mkdir(parents=True, exist_ok=True)
    markdown_path = samples_dir / "sample_market_brief.md"
    json_path = samples_dir / "sample_market_brief.json"
    markdown_path.write_text(brief_to_markdown(brief), encoding="utf-8")
    json_path.write_text(brief_to_json(brief), encoding="utf-8")
    return markdown_path, json_path


def main() -> None:
    load_dotenv(PROJECT_ROOT / ".env")
    parser = argparse.ArgumentParser(description="Scout a live talent market with Adzuna.")
    parser.add_argument("--query", help="Role, title, or skills to search")
    parser.add_argument("--country", help="Adzuna country code (default: gb)")
    parser.add_argument("--location", help="City or region")
    parser.add_argument("--results-per-page", type=int, help="Number of listings (1–50)")
    parser.add_argument("--remote-only", action="store_true", help="Append remote to search")
    parser.add_argument("--experience-level", help="Optional experience preference")
    parser.add_argument("--job-type", help="Optional job type preference")
    parser.add_argument(
        "--generate-samples",
        action="store_true",
        help="Save a Markdown and JSON report from a live, confirmed scout run",
    )
    args = parser.parse_args()

    preferences = _input_preferences(args)
    result = _run(preferences)
    if result.get("status") == "cancelled":
        print("Search cancelled.")
        return
    brief = MarketBrief.model_validate(result["brief"])
    print(brief_to_markdown(brief))
    if args.generate_samples:
        markdown_path, json_path = _save_sample(brief)
        print(f"\nSaved live sample reports:\n- {markdown_path}\n- {json_path}")


if __name__ == "__main__":
    main()
