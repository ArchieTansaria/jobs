"""Nightly job discovery pipeline."""
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import yaml

from src.collectors import collect_all, normalize_date, canonical_url
from src.filters import prefilter
from src.ranker import score_jobs
from src.sheets import append_jobs, load_records, update_records, mark_notified, mark_selected
from src.telegram import send_digest

ROOT = Path(__file__).parent


def load_yaml(path):
    with open(ROOT / path, "r", encoding="utf-8") as handle:
        return yaml.safe_load(handle) or {}


def _decode(value):
    if not value: return None
    try: return json.loads(value)
    except (TypeError, json.JSONDecodeError): return value


def _history_record(record):
    job = dict(record)
    for key in ["salary_min", "salary_max", "match_score", "freshness_days"]:
        value = job.get(key)
        try: job[key] = float(value) if value not in (None, "") else None
        except (TypeError, ValueError): job[key] = None
    for key in ["source_refs", "eligibility", "source_metadata"]: job[key] = _decode(job.get(key))
    job["url"] = job.get("url") or job.get("application_url")
    job["application_url"] = job.get("url")
    return job


def _age(job):
    stamp = normalize_date(job.get("posted_at"))
    if not stamp: return None
    try: return max(0, (datetime.now(timezone.utc) - datetime.fromisoformat(stamp)).days)
    except ValueError: return None


def main():
    profile = load_yaml("config/profile.yaml")
    companies = load_yaml("config/companies.yaml")
    source_config = load_yaml("config/sources.yaml")
    max_jobs = max(1, min(15, int(os.getenv("MAX_DAILY_JOBS", "15"))))
    print("Collecting job listings from enabled sources...")
    jobs, health = collect_all(companies, source_config)
    for result in health:
        print(json.dumps(result, sort_keys=True))
    print(f"Collected {len(jobs)} normalized, cross-source unique listings")

    try:
        records = load_records()
    except Exception as exc:
        print(f"Persistence failed; no digest will be sent ({type(exc).__name__}). Check Google Sheets configuration/access.")
        return 1
    by_id = {row.get("job_id"): row for row in records if row.get("job_id")}
    by_url = {canonical_url(row.get("url")): row for row in records if row.get("url")}
    now = datetime.now(timezone.utc).isoformat()
    new_jobs, updates = [], []
    for job in jobs:
        existing = by_id.get(job["job_id"]) or by_url.get(canonical_url(job.get("application_url") or job.get("url")))
        if existing:
            existing["_job"] = job
            updates.append(existing)
        else:
            job["discovered_at"] = now
            job["last_seen_at"] = now
            job["status"] = "discovered"
            new_jobs.append(job)
    print(f"Found {len(new_jobs)} new listings; {len(updates)} were seen before")

    candidates = prefilter(new_jobs, profile)
    eligible_by_source = {}
    for job in candidates:
        for ref in job.get("source_refs", []):
            source = ref.get("source")
            eligible_by_source[source] = eligible_by_source.get(source, 0) + 1
    for result in health:
        result["accepted"] = eligible_by_source.get(result["source"], 0)
        result["rejected"] = max(0, result["parsed"] - result["duplicates"] - result["accepted"])
        print(json.dumps(result, sort_keys=True))
    fallback = []
    for record in records:
        if record.get("notified_at") or record.get("job_id") in {j["job_id"] for j in new_jobs}: continue
        job = _history_record(record)
        if job.get("status") in {"closed", "expired", "rejected"}: continue
        if _age(job) is not None and _age(job) > int(profile.get("freshness_days", 30)): continue
        job["_sheet_record"] = record
        fallback.append(job)
    fallback = prefilter(fallback, profile)
    # New postings always take precedence; prior discoveries fill only unused slots.
    seen = {job["job_id"] for job in candidates}
    candidates.extend(job for job in fallback if job["job_id"] not in seen)
    print(f"{len(candidates)} jobs passed deterministic role, location, freshness and URL checks")

    ranked = score_jobs(candidates, profile)
    ranked.sort(key=lambda j: (j.get("job_id") not in {x["job_id"] for x in new_jobs},
                               -int(j.get("match_score", 0)), j.get("freshness_days") or 999))
    selected = ranked[:max_jobs]
    selected_ids = {j["job_id"] for j in selected}
    for job in new_jobs:
        if job["job_id"] in selected_ids:
            job["status"] = "selected_pending_notification"
            job["selected_at"] = now
            ranked_job = next(x for x in selected if x["job_id"] == job["job_id"])
            job.update({k: ranked_job.get(k) for k in ["match_score", "match_reason", "concerns", "matched_skills",
                                                        "fte_conversion", "stipend_or_salary", "freshness_days"]})
        elif job["job_id"] in {x["job_id"] for x in candidates}:
            job["status"] = "ranked_not_selected"
        else:
            job["status"] = "screened_out"

    # Persist every new source discovery and refresh last-seen timestamps before delivery.
    try:
        append_jobs(new_jobs)
        for row in updates:
            job = row.pop("_job")
            update = {"last_seen_at": now}
            old_refs = _decode(row.get("source_refs")) or []
            new_refs = job.get("source_refs") or []
            if isinstance(old_refs, list):
                update["source_refs"] = old_refs + [ref for ref in new_refs if ref not in old_refs]
            update_records([row], update)
    except Exception as exc:
        print(f"Persistence failed; no digest will be sent ({type(exc).__name__}). Check Google Sheets configuration/access.")
        return 1

    if not selected:
        print("No eligible jobs to send; discoveries persisted.")
        return 0
    print(f"Shortlist contains {len(selected)} jobs")
    for idx, job in enumerate(selected, 1):
        print(f"{idx}. {job.get('title')} — {job.get('company')} ({job.get('match_score', 0)}/100)")

    try:
        mark_selected(selected_ids)
    except Exception as exc:
        print(f"Could not record selected jobs; no digest will be sent ({type(exc).__name__}).")
        return 1

    if os.getenv("DRY_RUN", "true").strip().lower() in {"true", "1", "yes"}:
        print("DRY_RUN enabled: persistence completed; Telegram not sent and notification ledger unchanged.")
        return 0
    # Delivery occurs only after successful persistence. Marking follows successful Telegram sends.
    try:
        send_digest(selected, on_sent=lambda sent: mark_notified([job["job_id"] for job in sent]))
    except Exception as exc:
        print(f"Telegram delivery or notification tracking failed ({type(exc).__name__}); unsent jobs remain pending.")
        return 1
    print("Telegram digest sent and notification status updated.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
