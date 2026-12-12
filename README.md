# Talent Market Scout Agent

A Python 3.10+ application that searches live Adzuna listings, analyzes them in
parallel with Groq-backed LangChain structured outputs, and produces a
downloadable talent-market brief. Streamlit and an interactive CLI share the
same LangGraph workflow.

## Setup

1. Register for Adzuna API credentials at [developer.adzuna.com](https://developer.adzuna.com/)
   and a Groq API key at [console.groq.com](https://console.groq.com/keys).
2. From this folder, create and activate a virtual environment:

   ```powershell
   py -3.10 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   python -m pip install -r requirements.txt
   Copy-Item .env.example .env
   ```

3. Add `ADZUNA_APP_ID`, `ADZUNA_APP_KEY`, and `GROQ_API_KEY` to `.env`.
4. Start the interface:

   ```powershell
   streamlit run app.py
   ```

   Or use the CLI:

   ```powershell
   python main.py --query "data analyst" --country gb --location London
   ```

   `main.py` prompts for missing search criteria and asks for confirmation
   before external requests. Add `--generate-samples` to save a real confirmed
   run to `samples/sample_market_brief.md` and
   `samples/sample_market_brief.json`.

### Using the Streamlit app

Enter the role and search preferences in the browser, then select **Review
search**. Review the search details and select **Approve and search** to call
Adzuna and Groq, or **Cancel** to stop without making those requests. When the
brief is ready, use the download buttons to save it as Markdown or JSON.

## Architecture

```mermaid
flowchart TD
    U[Streamlit or CLI preferences] --> V[Validate country and preferences]
    V --> H{LangGraph interrupt: confirm}
    H -->|cancel| X[End]
    H -->|approve| A[Adzuna API search with retries]
    A --> B[Normalize, clean, and deduplicate]
    B --> C{Split into batches of 8}
    C -->|Send API fan-out| M[Groq structured batch analysis]
    M --> R[Reduce and merge by source job ID]
    R --> S[Groq market synthesis]
    S --> O[Validated MarketBrief]
    O --> F[Markdown and JSON exports]
```

`MemorySaver` checkpoints interrupt/resume state by thread ID. An `InMemoryStore`
is attached to the compiled graph for LangGraph store support. The map stage
uses LangGraph `Send` fan-out and a list reducer; each parallel task receives
only one batch.

## Confidence rules

Confidence describes listing volume, not statistical certainty: **High** means
20 or more returned listings, **Moderate** means 8–19, and **Low** means fewer
than 8. The brief includes the threshold explanation. Skill signals, fit scores,
and market commentary are model-generated interpretations of the search
snapshot; verify important claims against the linked listings.

## Data and privacy

The app sends search parameters to Adzuna and job title, company, location,
salary fields, category, and at most 450 characters of each cleaned description
to Groq. API credentials are read from environment variables and are not
included in prompts or reports. Preferences and graph checkpoints are held in
memory only. Do not submit confidential candidate or employer information.

## Limitations

- Adzuna coverage, pagination, and fields vary by country and may omit jobs.
- Remote-only is expressed as a search term; confirm remote status on the source
  listing.
- Adzuna salary values may have inconsistent currency/period conventions; the
  report exposes source salary figures only as supporting evidence.
- This is a market research aid, not hiring, compensation, or legal advice.
- Groq model availability and free-tier rate limits can change. Structured
  output falls back across the configured model sequence, but missing API
  credentials, exhausted quotas, and invalid API responses remain explicit
  errors rather than producing fabricated reports.
