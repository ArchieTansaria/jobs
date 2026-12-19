"""Google Sheets discovery ledger. Existing Jobs columns are kept in place."""
import json
import os
from datetime import datetime, timezone

from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]
BASE_HEADERS = ["job_id","discovered_at","source","company","title","location","url",
                "posted_at","employment_type","salary_min","salary_max","match_score",
                "match_reason","concerns","fte_conversion","stipend_or_salary","matched_skills","status"]
EXTRA_HEADERS = ["source_job_id","source_refs","description","workplace_type","currency","pay_period",
                 "listing_url","company_url","updated_at","last_seen_at","last_verified_at",
                 "eligibility","verification_status","selected_at","notified_at","application_status",
                 "source_metadata","freshness_days"]
HEADERS = BASE_HEADERS + EXTRA_HEADERS


def service():
    info = json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"])
    creds = Credentials.from_service_account_info(info, scopes=SCOPES)
    return build("sheets", "v4", credentials=creds, cache_discovery=False)


def _values(api, sheet_id):
    return api.spreadsheets().values().get(spreadsheetId=sheet_id, range="Jobs!A1:AZ").execute().get("values", [])


def ensure_header(api, sheet_id):
    values = _values(api, sheet_id)
    current = values[0] if values else []
    if not current:
        api.spreadsheets().values().update(spreadsheetId=sheet_id, range="Jobs!A1",
            valueInputOption="RAW", body={"values":[HEADERS]}).execute()
        return HEADERS
    extended = list(current)
    for col in HEADERS:
        if col not in extended: extended.append(col)
    if extended != current:
        end = _col(len(extended))
        api.spreadsheets().values().update(spreadsheetId=sheet_id, range=f"Jobs!A1:{end}1",
            valueInputOption="RAW", body={"values":[extended]}).execute()
    return extended


def _col(number):
    out = ""
    while number:
        number, rem = divmod(number - 1, 26)
        out = chr(65 + rem) + out
    return out


def load_records():
    api, sheet_id = service(), os.environ["GOOGLE_SHEET_ID"]
    headers = ensure_header(api, sheet_id)
    values = _values(api, sheet_id)
    rows = []
    for rownum, row in enumerate(values[1:], 2):
        record = {key: row[idx] if idx < len(row) else "" for idx, key in enumerate(headers)}
        record["_row"] = rownum
        rows.append(record)
    return rows


def load_seen_ids():
    return {row["job_id"] for row in load_records() if row.get("job_id")}


def _cell(value):
    if value is None: return ""
    if isinstance(value, (dict, list)): return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return value


def append_jobs(jobs):
    if not jobs: return
    api, sheet_id = service(), os.environ["GOOGLE_SHEET_ID"]
    headers = ensure_header(api, sheet_id)
    rows = [[_cell(j.get(k, "")) for k in headers] for j in jobs]
    api.spreadsheets().values().append(spreadsheetId=sheet_id,
        range=f"Jobs!A:{_col(len(headers))}", valueInputOption="RAW", insertDataOption="INSERT_ROWS",
        body={"values": rows}).execute()


def update_records(records, updates):
    if not records or not updates: return
    api, sheet_id = service(), os.environ["GOOGLE_SHEET_ID"]
    headers = ensure_header(api, sheet_id)
    indices = {key: idx for idx, key in enumerate(headers)}
    data = []
    for record in records:
        rownum = record.get("_row")
        if not rownum: continue
        for key, value in updates.items():
            if key in indices:
                col = _col(indices[key] + 1)
                data.append({"range": f"Jobs!{col}{rownum}", "values":[[_cell(value)] ]})
    if data:
        api.spreadsheets().values().batchUpdate(spreadsheetId=sheet_id,
            body={"valueInputOption":"RAW", "data": data}).execute()


def mark_notified(job_ids):
    ids = set(job_ids)
    now = datetime.now(timezone.utc).isoformat()
    records = [r for r in load_records() if r.get("job_id") in ids]
    update_records(records, {"status":"notified", "notified_at":now})


def mark_selected(job_ids):
    ids = set(job_ids)
    now = datetime.now(timezone.utc).isoformat()
    records = [r for r in load_records() if r.get("job_id") in ids]
    update_records(records, {"status":"selected_pending_notification", "selected_at":now})
