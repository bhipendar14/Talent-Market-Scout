# Talent Market Scout — engineering write-up

Talent Market Scout turns a role-and-location query into a compact, sourced
market snapshot. A shared LangGraph workflow serves both Streamlit and the CLI;
Pydantic v2 validates user preferences, normalized Adzuna listings, structured
LLM results, and the final exportable brief.

The graph validates country codes before pausing at a human confirmation
interrupt. Only an approved search calls the Adzuna API. The API client uses
bounded retries for transport errors, rate limits, and server failures, then
cleans descriptions and deduplicates results by source ID. Listings are split
into groups of eight and analyzed concurrently through LangGraph's `Send` API.
Descriptions are stripped of markup and capped at 450 characters before they
are sent to Groq. A reducer gathers analyses, after which a final structured
call synthesizes market-level commentary. Opportunities are reattached to
original API records by listing ID, preventing generated job links or employer
facts from becoming report data.

`ChatGroq` uses the requested 120B model first, with the 70B and 20B models as
structured-output fallbacks. A `MemorySaver` checkpoint supports
`Command(resume=...)`; an `InMemoryStore` is attached to the graph. The report's
confidence label is deterministic and based only on the count of live listings:
20+ is High, 8–19 Moderate, and fewer than 8 Low. It is a measure of evidence
volume, not accuracy or population-level representativeness.

The design favors traceability over synthetic completeness. No results produce
an explicit empty-search report; missing credentials, exhausted API retries,
and model errors fail visibly. The app does not cache or persist searches, and
external providers receive the query and limited job excerpts. Production
deployment should add authenticated user isolation, durable encrypted
checkpointing, provider usage monitoring, and policy review before broadening
data retention or use in hiring decisions.
