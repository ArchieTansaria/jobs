import os, json
from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]

HEADERS = ["job_id","discovered_at","source","company","title","location","url",
           "posted_at","employment_type","salary_min","salary_max","match_score",
           "match_reason","concerns","fte_conversion","stipend_or_salary","matched_skills","status"]

def service():
    info = json.loads(os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"])
    creds = Credentials.from_service_account_info(info, scopes=SCOPES)
    return build("sheets", "v4", credentials=creds, cache_discovery=False)

def ensure_header(api, sheet_id):
    values = api.spreadsheets().values().get(spreadsheetId=sheet_id, range="Jobs!A1:R1").execute().get("values", [])
    if not values:
        api.spreadsheets().values().update(spreadsheetId=sheet_id, range="Jobs!A1",
            valueInputOption="RAW", body={"values":[HEADERS]}).execute()

def load_seen_ids():
    api, sheet_id = service(), os.environ["GOOGLE_SHEET_ID"]
    ensure_header(api, sheet_id)
    rows = api.spreadsheets().values().get(spreadsheetId=sheet_id, range="Jobs!A2:A").execute().get("values", [])
    return {row[0] for row in rows if row}

def append_jobs(jobs):
    api, sheet_id = service(), os.environ["GOOGLE_SHEET_ID"]
    rows = []
    for j in jobs:
        rows.append([j.get(k, "") if j.get(k) is not None else "" for k in HEADERS])
    api.spreadsheets().values().append(spreadsheetId=sheet_id, range="Jobs!A:R",
        valueInputOption="USER_ENTERED", insertDataOption="INSERT_ROWS",
        body={"values": rows}).execute()
