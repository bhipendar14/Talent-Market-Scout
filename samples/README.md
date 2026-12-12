# Generated sample reports

This folder contains reports generated from a real, user-approved Adzuna search.
No sample job listings or fabricated market data are bundled in the repository.

From the project directory, set `ADZUNA_APP_ID`, `ADZUNA_APP_KEY`, and
`GROQ_API_KEY` in `.env`, then run:

```powershell
python main.py --generate-samples --query "data analyst" --country gb --location London
```

The CLI asks you to confirm the search before making external requests. It writes
`sample_market_brief.md` and `sample_market_brief.json` here. Re-running replaces
those generated report files with the latest live result.
