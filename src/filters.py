"""Deterministic hard eligibility checks performed before optional AI ranking."""
import re
from datetime import datetime, timezone
from urllib.parse import urlparse

from src.collectors import normalize_date


def text_of(job):
    return " ".join(str(job.get(k) or "") for k in
                    ["title", "location", "description", "employment_type", "company", "eligibility"]).lower()


def _country_restricted(job):
    elig = job.get("eligibility") or {}
    values = []
    if isinstance(elig, dict):
        for key in ("location_restrictions", "country_restrictions", "geo", "countries"):
            value = elig.get(key)
            if isinstance(value, list): values.extend(str(x).lower() for x in value)
            elif value: values.append(str(value).lower())
    blob = " ".join(values)
    if not blob: return False
    return not any(x in blob for x in ("india", "worldwide", "anywhere", "global", "world"))


def _fresh(job, days):
    stamp = normalize_date(job.get("posted_at"))
    if not stamp: return True
    try:
        return (datetime.now(timezone.utc) - datetime.fromisoformat(stamp.replace("Z", "+00:00"))).days <= days
    except ValueError:
        return True


def prefilter(jobs, profile, max_age_days=30):
    accepted = []
    role_terms = [x.lower() for x in profile.get("role_keywords", [])]
    excluded = [x.lower() for x in profile.get("experience_exclude", [])]
    locations = [x.lower() for x in profile.get("locations", [])]
    fresh_days = int(profile.get("freshness_days", max_age_days))
    graduation = str(profile.get("graduation_year", "2027"))
    for job in jobs:
        title = (job.get("title") or "").lower()
        text = text_of(job)
        if not title or any(term in title for term in excluded): continue
        if re.search(r"\b(?:3|4|5|6|7|8|9|10)\+?\s+years?\b", text): continue
        if any(x in text for x in ["unpaid internship", "unpaid position", "stipend: 0", "salary: 0"]): continue
        try:
            zero_pay = float(job.get("salary_min")) == 0 and job.get("salary_max") in (None, "", 0, "0")
        except (TypeError, ValueError):
            zero_pay = False
        if zero_pay: continue
        if any(x in text for x in ["ai annotation gig", "data annotation task", "training program", "training programme", "bootcamp"]): continue
        if job.get("source_metadata", {}).get("expired") is True: continue
        if not _fresh(job, fresh_days): continue
        app_url = job.get("application_url") or job.get("url")
        try:
            parsed = urlparse(app_url or "")
            if parsed.scheme not in {"http", "https"} or not parsed.netloc: continue
        except Exception: continue
        if role_terms and not any(term in title for term in role_terms):
            # Descriptions cannot rescue arbitrary jobs; require a technical role title.
            if not re.search(r"\b(software|backend|full.?stack|ai|machine learning|ml|llm|platform|infrastructure|cloud|devops|developer|engineer)\b", title):
                continue
        loc = (job.get("location") or "").lower()
        location_ok = any(term in loc for term in locations) or "india" in loc
        remote = "remote" in loc or job.get("workplace_type") == "remote"
        india_scope = any(term in loc for term in ["india", "bengaluru", "bangalore"]) or "india" in text
        if locations and not (location_ok or (remote and india_scope)):
            # A structured country eligibility restriction can establish India eligibility.
            elig = job.get("eligibility") or {}
            allowed = " ".join(map(str, elig.values())).lower() if isinstance(elig, dict) else str(elig).lower()
            if not (remote and "india" in allowed): continue
        if _country_restricted(job): continue
        grad_years = re.findall(r"\b(?:batch|class of|graduat(?:e|ing) in)\s*(20\d{2})\b", text)
        if grad_years and graduation not in grad_years and "intern" in title: continue
        job["is_internship"] = bool(re.search(r"\b(intern|internship)\b", title))
        job["fte_signal"] = any(term in text for term in [x.lower() for x in profile.get("fte_terms", [])])
        job["freshness_days"] = _age_days(job)
        accepted.append(job)
    return accepted


def _age_days(job):
    stamp = normalize_date(job.get("posted_at"))
    if not stamp: return None
    try: return max(0, (datetime.now(timezone.utc) - datetime.fromisoformat(stamp)).days)
    except ValueError: return None
