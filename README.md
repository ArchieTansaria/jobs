# Daily Job Alerts

A nightly job discovery pipeline for a 2027 graduate in Bengaluru. It collects public feeds and configured ATS boards, screens deterministically, optionally ranks with Gemini, stores all new discoveries in the existing Google Sheet, and sends a Telegram shortlist. It never pads a digest to reach a quota; the default maximum is 15.

## Existing configuration preserved

- `config/profile.yaml` remains the candidate source of truth.
- `config/companies.yaml` remains the editable company board registry. Verify every board slug before relying on it.
- Existing Google Sheets, Telegram, Gemini and optional Adzuna environment variable names are unchanged.
- GitHub Actions runs at 21:00 India time (`15:30 UTC`) and supports manual dispatch.
- Google Sheets remains the history and notification ledger. A successful Telegram delivery is recorded only after all message parts send successfully.

## Active and available sources

Enabled in `config/sources.yaml`:

- Adzuna API when `ADZUNA_APP_ID` and `ADZUNA_APP_KEY` are supplied.
- Configured Greenhouse, Lever and Ashby public posting APIs.
- Himalayas JSON API (cursor pagination).
- Remote OK public JSON feed.
- We Work Remotely public RSS feed.
- Jobicy public jobs API (bounded cursor pagination; public URLs point to Jobicy listings).

Each source has an independent timeout/retry boundary and execution summary. Public remote jobs with no evidence of India eligibility are filtered out. WWR and Remote OK attribution is retained through the original listing URL; Jobicy attribution stays with its Jobicy listing. Public feed support is based on the providers' documented endpoints and feed terms. Refer to the provider docs for [Himalayas](https://himalayas.app/docs/remote-jobs-api), [Remote OK](https://remoteok.com/faq), [We Work Remotely](https://weworkremotely.com/remote-job-rss-feed), and [Jobicy](https://jobicy.com/jobs-rss-feed).

Gmail ingestion is implemented, but disabled until its OAuth details are supplied. It uses the read-only Gmail scope and configurable sender queries in `config/sources.yaml`. It parses plain text and HTML bodies, keeps the selected link and message date, and recognizes labeled company/location lines where present. Alert layouts vary, so review the first output from each sender before enabling it.

LinkedIn, Wellfound, Cutshort, Naukri, Instahyre, Hirist, Foundit, Indeed and YC Work at a Startup have no active direct platform collectors; Gmail alerts are the supported path. Do not scrape authenticated pages. Workable, SmartRecruiters, Recruitee, Personio, Teamtailor, Workday and Darwinbox are not implemented because no verified provider adapter is configured here. No company board identifier has been independently verified in this repository audit; the current user-provided registry contains 11 identifiers, which are configuration entries, not a claim that 11 boards work.

## Screening, history and delivery

The deterministic screen checks role title relevance, seniority, India/location eligibility, listing age (30 days by default), application URL format, known expiration, explicit zero pay, and unrelated training/annotation listings. Missing salary and dates do not cause automatic rejection. Unknown remote-country eligibility is not treated as India-eligible. Gemini ranks screened jobs when configured; deterministic keyword scoring remains available when Gemini is missing or fails.

Set `freshness_days` in `config/profile.yaml` to change the freshness window; its default is 30 days.

`Jobs` in the existing spreadsheet is an append-only discovery history with added tracking columns for source references, last seen, selection, verification status and notification time. Older headers are extended in place. Previously discovered but unnotified jobs can fill unused digest slots while inside the freshness window. `DRY_RUN=true` still persists discoveries but sends no Telegram messages and records no notifications. The system does not mark unverified listings as open; the current feeds do not perform a provider-backed open check for every job.

The digest includes title, company, location, employment classification, known pay, source, posting date, match explanation and application link. Telegram messages are split under the message size limit.

## Setup

Install dependencies in a virtual environment and load your local `.env` without committing it:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env  # only if you do not already have a local .env
set -a; source .env; set +a
```

Keep the existing configured values for `GOOGLE_SERVICE_ACCOUNT_JSON`, `GOOGLE_SHEET_ID`, `GEMINI_API_KEY`, `GEMINI_MODEL`, `TELEGRAM_BOT_TOKEN`, and `TELEGRAM_CHAT_ID`. The shared spreadsheet must contain a tab named `Jobs`, and the service account needs edit access. `ADZUNA_APP_ID` and `ADZUNA_APP_KEY` are optional.

To enable email alerts, create OAuth credentials for a Gmail API client, authorize the mailbox with `https://www.googleapis.com/auth/gmail.readonly`, and supply a refresh token as `GMAIL_CLIENT_ID`, `GMAIL_CLIENT_SECRET`, and `GMAIL_REFRESH_TOKEN`. Set `gmail_alerts.enabled: true` under `sources` and adjust sender queries under `alert_rules` in `config/sources.yaml`. This setup is only needed if you want those platform alerts; public feeds and configured ATS collectors work without it.

For GitHub Actions, add the existing Sheets, Gemini and Telegram settings as repository secrets. Add Adzuna secrets only if using that API. Gmail OAuth secrets are optional. The `DRY_RUN` repository variable defaults to `false` in Actions so an established workflow delivers; set it to `true` while validating configuration. `MAX_DAILY_JOBS` defaults to 15 and is capped at 15.

## Run and validate

```bash
./.venv/bin/python main.py                      # DRY_RUN follows the environment; Sheets writes still occur
DRY_RUN=true ./.venv/bin/python main.py         # explicit no-Telegram run
./.venv/bin/python -m unittest discover -v     # mocked tests; no credentials or network required
```

To run a full live delivery, use `DRY_RUN=false ./.venv/bin/python main.py` with working existing integrations. Inspect the Telegram digest and `Jobs` tab after the run. The collection summary reports each enabled source's success/failure, result count, duplicate count and duration. Secrets are not included in those summaries.

## Configuration reference

New optional environment variables:

- `GMAIL_CLIENT_ID`, `GMAIL_CLIENT_SECRET`, `GMAIL_REFRESH_TOKEN`: Gmail read-only OAuth; required only when email ingestion is enabled.
- `SOURCE_TIMEOUT_SECONDS` (20): HTTP timeout for public sources.
- `SOURCE_RETRIES` (2): bounded retries with exponential backoff.

New source configuration keys are under `sources` in `config/sources.yaml`: `himalayas.enabled/pages`, `remoteok.enabled`, `we_work_remotely.enabled`, `jobicy.enabled`, and `gmail_alerts.enabled/alert_rules`. Existing ATS keys and company registry values remain unchanged.

## Current limits

- Public source results vary nightly; the 10–15 range is a target, never a quota.
- Gmail alert parsing is generic because platform email templates vary and needs review against alerts in the user's mailbox.
- Most remote feeds do not expose a dependable direct employer application URL in public mode; their original listing links are kept, and listings without a credible HTTP(S) destination are rejected.
- Company registry entries have not been independently verified. Only Greenhouse, Lever and Ashby APIs are implemented for direct career boards; additional ATS providers remain unsupported.
- Application URLs are syntax-checked, but the pipeline does not make arbitrary per-job link requests. Job status is shown as unverified unless a source explicitly provides verification; no source is currently used to check every listing's live status.
