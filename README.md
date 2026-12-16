# Daily Job Alerts

Personal job-discovery automation built from your existing starter. It currently has working collector adapters for Adzuna (when credentials are configured) and public Greenhouse, Lever and Ashby boards you configure. It ranks candidates with Gemini (or a deterministic fallback), stores discoveries in Google Sheets, and can send a Telegram digest.

**This is a staged starter, not yet a fully integrated seven-platform aggregator.** LinkedIn, Wellfound, YC Work at a Startup, Cutshort, Naukri and additional company career pages are included in the source plan, but their adapters are not active in this version. We will implement and test those next. For platforms without stable public APIs, prefer alert-email ingestion over authenticated scraping.

## What changed from the previous starter

- Replaced WhatsApp Cloud API delivery with Telegram Bot API.
- Added a GitHub Actions workflow for 9:00 PM IST (15:30 UTC), plus manual dispatch.
- Added `.env.example` and `.gitignore`.
- Expanded Adzuna searches to Bengaluru and India-wide queries (the latter is not a guarantee of remote-only results; location filtering still applies).
- Added a source roadmap in `config/sources.yaml` for all requested platforms.
- Persisted every newly discovered listing to Sheets, including screened-out and unselected jobs, so they do not repeatedly appear as new.
- Kept unknown salary as unknown rather than rejecting it automatically.

## Project structure

```text
.github/workflows/daily-jobs.yml
config/profile.yaml
config/companies.yaml
config/sources.yaml
src/collectors.py
src/filters.py
src/ranker.py
src/sheets.py
src/telegram.py
main.py
requirements.txt
.env.example
```

## 1. Create Telegram bot

1. Open https://t.me/BotFather and send `/newbot`.
2. Copy the bot token into `TELEGRAM_BOT_TOKEN` (keep it secret).
3. Open your new bot and press **Start** once.
4. Obtain your chat ID and set `TELEGRAM_CHAT_ID`. One simple method is to send the bot a message, then inspect `https://api.telegram.org/bot<YOUR_TOKEN>/getUpdates` in your browser. Do not share the token or URL.

## 2. Configure Google Sheets

1. Create a Google Cloud project and enable Google Sheets API.
2. Create a service account and JSON key.
3. Create a Google Sheet and copy its spreadsheet ID.
4. Share the sheet with the service account `client_email` as Editor.
5. Set `GOOGLE_SERVICE_ACCOUNT_JSON` and `GOOGLE_SHEET_ID` as GitHub Actions secrets. The script creates the `Jobs` header row if the tab is empty; create a tab named `Jobs` first.

## 3. Configure Gemini and Adzuna

- Gemini key: https://aistudio.google.com/apikey → `GEMINI_API_KEY`.
- Adzuna API credentials: `ADZUNA_APP_ID` and `ADZUNA_APP_KEY` (optional; without them Adzuna is skipped).

## 4. Configure ATS boards

Edit `config/companies.yaml` with verified board identifiers:
- Greenhouse: board token from the company's Greenhouse board URL.
- Lever: site slug from `jobs.lever.co/<slug>`.
- Ashby: board name from `jobs.ashbyhq.com/<board>`.

Do not assume a company has a board on a particular ATS; verify each identifier first.

## 5. Candidate profile and filtering

Edit `config/profile.yaml`. Defaults reflect a 2027 graduate, Bengaluru/Remote India, relevant SDE/backend/full-stack/AI/platform roles and a preferred internship stipend of ₹30,000/month. Unknown compensation is retained for review. Compensation units from third-party sources can be ambiguous, so do not treat every raw salary field as monthly stipend.

## 6. Run locally

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Fill .env, then:
set -a; source .env; set +a
python main.py
```

`DRY_RUN=true` by default: the script writes newly discovered listings to Sheets but does not send Telegram messages. Use a test run to verify collection, filtering, ranking and persistence first.

## 7. GitHub Actions secrets and variables

Add repository secrets:

- `GOOGLE_SERVICE_ACCOUNT_JSON`
- `GOOGLE_SHEET_ID`
- `GEMINI_API_KEY`
- `TELEGRAM_BOT_TOKEN`
- `TELEGRAM_CHAT_ID`
- `ADZUNA_APP_ID` (optional)
- `ADZUNA_APP_KEY` (optional)

Optional repository variables:
- `DRY_RUN` = `true` initially; change to `false` only after a successful local/manual test.
- `MAX_DAILY_JOBS` = `10`.
- `GEMINI_MODEL` = `gemini-2.5-flash`.

The workflow targets 9 PM IST. GitHub scheduled workflows can be delayed, and schedules run from the default branch.

## 8. All requested platforms

In scope:
1. LinkedIn — saved-search alert emails via Gmail (not logged-in scraping).
2. Wellfound — alert emails or a verified public feed.
3. YC Work at a Startup — verify an official/public feed before relying on it.
4. Cutshort — alert emails or supported public listings.
5. Naukri — fresher/entry-level alert emails.
6. Company career pages — verified public ATS feeds, starting with Greenhouse, Lever and Ashby.
7. Adzuna — API integration.

Only Adzuna and configured ATS boards are active in this starter. The remaining sources will be added in subsequent steps, with tests; no brittle scraping or invented listings. Internshala is excluded. The target is up to 10 genuinely relevant new jobs, never padding the digest.

## Known limitations to address in the next implementation steps

- Gmail alert ingestion and OAuth setup are not implemented yet.
- YC feed availability and supported endpoints need verification before integration.
- Company ATS board lists start empty and must be configured.
- Notification retry/status reconciliation can be made more robust; this version records discoveries before sending, but does not yet maintain a separate delivery ledger.
- Adzuna's India-wide search may include locations outside Bengaluru/remote India; the profile filter narrows results, but location metadata quality varies.
- This project does not auto-apply to jobs and does not use Internshala.
