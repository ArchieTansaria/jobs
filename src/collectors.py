import os
import requests
from datetime import datetime, timezone
from urllib.parse import quote

TIMEOUT = 25
HEADERS = {"User-Agent": "PersonalJobAlerts/1.0 (job discovery; contact: user)"}

def norm_job(source, company, title, location, url, description="", posted="", salary_min=None, salary_max=None, employment_type=""):
    canonical = (url or "").split("?")[0].rstrip("/")
    job_id = f"{source}:{canonical.lower()}" if canonical else f"{source}:{company}:{title}:{location}".lower()
    return {
        "job_id": job_id,
        "source": source,
        "company": company or "Not specified",
        "title": title or "Untitled role",
        "location": location or "Not specified",
        "url": url or "",
        "description": (description or "")[:12000],
        "posted_at": posted or "",
        "salary_min": salary_min,
        "salary_max": salary_max,
        "employment_type": employment_type or "",
    }

def get_json(url, params=None):
    r = requests.get(url, params=params, headers=HEADERS, timeout=TIMEOUT)
    r.raise_for_status()
    return r.json()

def greenhouse(board):
    data = get_json(f"https://boards-api.greenhouse.io/v1/boards/{quote(board)}/jobs", {"content": "true"})
    out = []
    for x in data.get("jobs", []):
        out.append(norm_job("greenhouse", board, x.get("title"), x.get("location", {}).get("name"),
                            x.get("absolute_url"), x.get("content"), x.get("updated_at")))
    return out

def lever(site):
    data = get_json(f"https://api.lever.co/v0/postings/{quote(site)}", {"mode": "json"})
    out = []
    for x in data if isinstance(data, list) else []:
        cats = x.get("categories") or {}
        location = cats.get("location") or cats.get("allLocations") or ""
        desc = " ".join(filter(None, [x.get("descriptionPlain"), x.get("additionalPlain")]))
        salary = x.get("salaryRange") or {}
        out.append(norm_job("lever", site, x.get("text"), location, x.get("hostedUrl"),
                            desc, x.get("createdAt"), salary.get("min"), salary.get("max"),
                            cats.get("commitment") or ""))
    return out

def ashby(board):
    data = get_json(f"https://api.ashbyhq.com/posting-api/job-board/{quote(board)}")
    out = []
    for x in data.get("jobs", []):
        out.append(norm_job("ashby", board, x.get("title"), x.get("location"),
                            x.get("jobUrl"), x.get("descriptionPlain") or x.get("description"),
                            x.get("publishedAt"), x.get("compensation", {}).get("min"),
                            x.get("compensation", {}).get("max"), x.get("employmentType") or ""))
    return out

def adzuna():
    app_id, app_key = os.getenv("ADZUNA_APP_ID"), os.getenv("ADZUNA_APP_KEY")
    if not app_id or not app_key:
        print("Adzuna credentials missing; skipping Adzuna.")
        return []
    country = os.getenv("ADZUNA_COUNTRY", "in")
    queries = ["software engineer intern", "backend developer", "full stack developer",
               "applied ai engineer", "machine learning engineer", "graduate software engineer"]
    out = []
    # Separate location searches improve coverage; Remote India remains a best-effort query.
    for query in queries:
        for where in ["Bengaluru", "India"]:
            try:
                data = get_json(f"https://api.adzuna.com/v1/api/jobs/{country}/search/1", {
                    "app_id": app_id, "app_key": app_key, "results_per_page": 50,
                    "what": query, "where": where, "content-type": "application/json"
                })
                for x in data.get("results", []):
                    loc = (x.get("location") or {}).get("display_name", "")
                    out.append(norm_job("adzuna", (x.get("company") or {}).get("display_name"),
                                        x.get("title"), loc, x.get("redirect_url"), x.get("description"),
                                        x.get("created"), x.get("salary_min"), x.get("salary_max"),
                                        x.get("contract_type") or ""))
            except Exception as e:
                print(f"Adzuna query '{query}' in '{where}' failed: {e}")
    return out

def collect_all(companies):
    all_jobs = []
    collectors = [
        ("greenhouse", greenhouse),
        ("lever", lever),
        ("ashby", ashby),
    ]
    for key, fn in collectors:
        for board in companies.get(key, []) or []:
            try:
                result = fn(board)
                print(f"{key}/{board}: {len(result)} listings")
                all_jobs.extend(result)
            except Exception as e:
                print(f"Could not collect {key}/{board}: {e}")
    try:
        result = adzuna()
        print(f"Adzuna: {len(result)} listings")
        all_jobs.extend(result)
    except Exception as e:
        print(f"Adzuna collection failed: {e}")

    unique = {}
    for job in all_jobs:
        unique[job["job_id"]] = job
    return list(unique.values())
