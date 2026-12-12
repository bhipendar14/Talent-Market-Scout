"""Adzuna API integration and listing normalization helpers."""

from __future__ import annotations

import hashlib
import html
import os
import re
from typing import Any

import httpx
from langchain_core.tools import tool
from pydantic import BaseModel, Field
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from src.state import JobPosting

COUNTRY_CODES = {
    "at": "Austria",
    "au": "Australia",
    "be": "Belgium",
    "br": "Brazil",
    "ca": "Canada",
    "ch": "Switzerland",
    "de": "Germany",
    "es": "Spain",
    "fr": "France",
    "gb": "United Kingdom",
    "in": "India",
    "it": "Italy",
    "mx": "Mexico",
    "nl": "Netherlands",
    "nz": "New Zealand",
    "pl": "Poland",
    "sg": "Singapore",
    "za": "South Africa",
    "us": "United States",
}

_COUNTRY_ALIASES = {
    "uk": "gb",
    "united kingdom": "gb",
    "great britain": "gb",
    "united states": "us",
    "usa": "us",
    "india": "in",
    "australia": "au",
    "canada": "ca",
}


def normalize_country(value: str) -> str:
    """Return a supported Adzuna country code or raise a helpful error."""
    candidate = value.strip().lower()
    candidate = _COUNTRY_ALIASES.get(candidate, candidate)
    if candidate not in COUNTRY_CODES:
        available = ", ".join(sorted(COUNTRY_CODES))
        raise ValueError(f"Unsupported country '{value}'. Use one of: {available}.")
    return candidate


def strip_html(value: str) -> str:
    """Remove markup and normalize whitespace in an API description."""
    text = re.sub(r"<[^>]+>", " ", value)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def deduplicate_jobs(jobs: list[JobPosting]) -> list[JobPosting]:
    """Keep the first listing for each stable source identifier."""
    seen: set[str] = set()
    unique: list[JobPosting] = []
    for job in jobs:
        key = job.job_id.strip().lower()
        if key and key not in seen:
            seen.add(key)
            unique.append(job)
    return unique


class AdzunaSearchInput(BaseModel):
    query: str = Field(min_length=2, max_length=120)
    country: str = Field(default="gb", min_length=2, max_length=2)
    location: str | None = Field(default=None, max_length=120)
    results_per_page: int = Field(default=30, ge=1, le=50)
    remote_only: bool = False


def _is_retryable(error: BaseException) -> bool:
    if isinstance(error, httpx.TransportError):
        return True
    if isinstance(error, httpx.HTTPStatusError):
        return error.response.status_code == 429 or error.response.status_code >= 500
    return False


@retry(
    retry=retry_if_exception(_is_retryable),
    wait=wait_exponential(multiplier=1, min=1, max=8),
    stop=stop_after_attempt(3),
    reraise=True,
)
def _fetch_page(url: str, params: dict[str, str | int], timeout: float) -> dict[str, Any]:
    with httpx.Client(timeout=timeout) as client:
        response = client.get(url, params=params)
        response.raise_for_status()
        payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError("Adzuna returned an unexpected response format.")
    return payload


def _to_job(item: dict[str, Any]) -> JobPosting | None:
    title = str(item.get("title") or "").strip()
    if not title:
        return None

    company_data = item.get("company") or {}
    location_data = item.get("location") or {}
    category_data = item.get("category") or {}
    raw_url = item.get("redirect_url")
    if not raw_url:
        return None

    raw_id = item.get("id")
    stable_id = str(raw_id) if raw_id is not None else hashlib.sha256(
        f"{title}|{company_data.get('display_name', '')}|{raw_url}".encode("utf-8")
    ).hexdigest()[:20]
    try:
        salary_min = float(item["salary_min"]) if item.get("salary_min") is not None else None
        salary_max = float(item["salary_max"]) if item.get("salary_max") is not None else None
        return JobPosting(
            job_id=stable_id,
            title=title,
            company=str(company_data.get("display_name") or "Not specified"),
            location=str(location_data.get("display_name") or "Not specified"),
            description=strip_html(str(item.get("description") or "")),
            url=raw_url,
            created_at=str(item["created"]) if item.get("created") else None,
            salary_min=salary_min,
            salary_max=salary_max,
            category=str(category_data.get("label") or "") or None,
        )
    except (TypeError, ValueError):
        return None


@tool("search_adzuna_jobs", args_schema=AdzunaSearchInput)
def search_adzuna_jobs(
    query: str,
    country: str = "gb",
    location: str | None = None,
    results_per_page: int = 30,
    remote_only: bool = False,
) -> list[dict[str, Any]]:
    """Search live Adzuna job listings for a role and location."""
    app_id = os.getenv("ADZUNA_APP_ID")
    app_key = os.getenv("ADZUNA_APP_KEY")
    if not app_id or not app_key:
        raise RuntimeError(
            "Missing ADZUNA_APP_ID or ADZUNA_APP_KEY. Add both to your .env file."
        )

    country_code = normalize_country(country)
    search_term = f"{query.strip()} remote" if remote_only else query.strip()
    page_url = f"https://api.adzuna.com/v1/api/jobs/{country_code}/search/1"
    params: dict[str, str | int] = {
        "app_id": app_id,
        "app_key": app_key,
        "what": search_term,
        "results_per_page": results_per_page,
        "content-type": "application/json",
        "sort_by": "date",
    }
    if location:
        params["where"] = location.strip()

    response = _fetch_page(page_url, params, timeout=20.0)
    results = response.get("results")
    if not isinstance(results, list):
        raise ValueError("Adzuna response did not contain a results list.")
    parsed = [_to_job(item) for item in results if isinstance(item, dict)]
    return [job.model_dump(mode="json") for job in deduplicate_jobs(
        [job for job in parsed if job is not None]
    )]
