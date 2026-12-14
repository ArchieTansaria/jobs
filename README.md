# Job Alerts — GitHub Actions + WhatsApp

A personal job-discovery workflow. It collects listings from Adzuna and configured public ATS boards (Greenhouse, Lever, Ashby), filters/ranks them against `config/profile.yaml`, stores results in Google Sheets, and sends a WhatsApp Cloud API digest.

It does **not** apply to jobs. It does not scrape LinkedIn or Internshala.

## 1. Create the accounts / credentials

### GitHub
1. Create a **private** GitHub repository named `job-alerts`.
2. Upload this folder's contents to the repository root.
3. In GitHub, open **Settings → Secrets and variables → Actions → New repository secret**.
4. Add the secrets listed below.

### Google Sheets
1. Create a Google Cloud project and enable **Google Sheets API**.
2. Create a **service account**, then create a JSON key.
3. Create a Google Sheet named `Job Alerts`.
4. Copy its spreadsheet ID from the URL: `https://docs.google.com/spreadsheets/d/SPREADSHEET_ID/edit`.
5. Share the sheet with the service account's `client_email` as an **Editor**.
6. Store the complete service-account JSON as one GitHub secret named `GOOGLE_SERVICE_ACCOUNT_JSON`.

### Gemini
1. Create an API key in Google AI Studio: https://aistudio.google.com/apikey
2. Add it as `GEMINI_API_KEY`.
3. The starter uses the Gemini `generateContent` REST API. You can change the model using `GEMINI_MODEL`.

### WhatsApp Cloud API
1. Go to https://developers.facebook.com/ and create a Meta app.
2. Add the WhatsApp product and complete the Cloud API getting-started steps.
3. Use a phone number that is enabled for the WhatsApp Business Platform. Add your own WhatsApp number as a recipient and opt in.
4. Create a message template in WhatsApp Manager. Suggested template name: `daily_job_digest`; language: `English (US)` / `en_US`; body:
   `Your job matches:\n{{1}}`
   Submit it for approval. Meta decides the final category and approval.
5. Add the phone number ID, access token, recipient number (international format, digits only, no `+`), and approved template name to GitHub secrets.

Important: business-initiated messages outside the customer-service window require an approved template. A successful API response means accepted by the API, not necessarily delivered.

## 2. GitHub repository secrets

Add these under **Settings → Secrets and variables → Actions → Secrets**:

| Secret | Value |
|---|---|
| `GOOGLE_SERVICE_ACCOUNT_JSON` | Entire service-account JSON contents |
| `GOOGLE_SHEET_ID` | Spreadsheet ID |
| `GEMINI_API_KEY` | Gemini API key |
| `ADZUNA_APP_ID` | Adzuna app ID (optional, but recommended) |
| `ADZUNA_APP_KEY` | Adzuna app key (optional, but recommended) |
| `WHATSAPP_TOKEN` | Meta access token |
| `WHATSAPP_PHONE_NUMBER_ID` | WhatsApp Cloud API phone number ID |
| `WHATSAPP_TO` | Your opted-in WhatsApp number, digits only |
| `WHATSAPP_TEMPLATE_NAME` | Approved template name, e.g. `daily_job_digest` |
| `WHATSAPP_TEMPLATE_LANGUAGE` | Template language, e.g. `en_US` |

Optional variables can be set under **Settings → Secrets and variables → Actions → Variables**:

| Variable | Default |
|---|---|
| `GEMINI_MODEL` | `gemini-2.5-flash` |
| `ADZUNA_COUNTRY` | `in` |
| `MAX_DAILY_JOBS` | `10` |
| `DRY_RUN` | `true` |

Set `DRY_RUN` to `false` only after testing. The workflow runs in dry-run mode by default and will not send WhatsApp messages.

## 3. Configure the company boards

Edit `config/companies.yaml`. Add real company board slugs you want monitored.

- Greenhouse: board token, usually visible in the company's Greenhouse job-board URL.
- Lever: site name used in `jobs.lever.co/<site>`.
- Ashby: job-board name used in `jobs.ashbyhq.com/<board>`.

Example entries are commented out. Replace them with verified board identifiers. These endpoints are company-specific; there is no single global ATS endpoint.

## 4. Customize your profile

Edit `config/profile.yaml`. The defaults reflect the requested roles, technologies, 2027 graduation, Bengaluru/remote India, and ₹30k/month internship preference.

The filter treats missing salary as **unknown**, not automatically below threshold. It also tries not to discard a job simply because an employer doesn't state PPO/FTE conversion.

## 5. Test locally before enabling the schedule

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Fill .env with the same values as the GitHub secrets.
set -a; source .env; set +a
python main.py
```

The default is `DRY_RUN=true`: it prints the digest and writes no WhatsApp message. The Google Sheet is still used for persistence. Run once, inspect the `Jobs` tab, and tune `config/companies.yaml`.

For a local run, `GOOGLE_SERVICE_ACCOUNT_JSON` must be a single-line JSON string. In GitHub Secrets, paste the full JSON as-is.

## 6. Enable the workflow

The workflow is scheduled for 9:00 AM India time (03:30 UTC). GitHub scheduled workflows use UTC cron. GitHub may delay scheduled starts during periods of high load. You can also run it manually using **Actions → Daily Job Alerts → Run workflow**.

After the first successful dry run:
1. Inspect the Sheet.
2. Confirm the WhatsApp template is approved and credentials are correct.
3. Set the repository variable `DRY_RUN` to `false`.
4. Run the workflow manually once to test delivery.

## 7. What is included / limitations

- Adzuna India search (when API credentials are configured).
- Greenhouse, Lever and Ashby public job-board ingestion for configured companies.
- Deterministic location/title/seniority/compensation screening.
- Gemini scoring of new candidate listings.
- Google Sheets persistence and deduplication.
- WhatsApp template-message delivery in small batches to stay within template parameter length limits.
- No Internshala.
- No LinkedIn/Wellfound scraping in this starter. Use their saved-search email alerts as a later ingestion source; avoid brittle or unauthorized scraping.
- A target of 10 means **up to 10 verified matches**. It will send fewer rather than inventing or padding results if the sources return fewer suitable jobs.
- This is a starter workflow, not a guarantee of completeness. Job-board APIs, access terms, and availability can change. Respect each site's terms and rate limits.
