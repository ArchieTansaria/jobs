import os
from datetime import datetime, timezone
from pathlib import Path
import yaml

from src.collectors import collect_all
from src.filters import prefilter
from src.ranker import score_jobs
from src.sheets import load_seen_ids, append_jobs
from src.telegram import send_digest

ROOT = Path(__file__).parent

def load_yaml(path):
    with open(ROOT / path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}

def main():
    profile = load_yaml("config/profile.yaml")
    companies = load_yaml("config/companies.yaml")
    limit = int(os.getenv("MAX_DAILY_JOBS", "10"))

    print("Collecting job listings...")
    jobs = collect_all(companies)
    print(f"Collected {len(jobs)} raw listings")

    seen = load_seen_ids()
    fresh = [j for j in jobs if j["job_id"] not in seen]
    print(f"Found {len(fresh)} previously unseen listings")
    if not fresh:
        print("No new listings. No digest sent.")
        return

    timestamp = datetime.now(timezone.utc).isoformat()
    for job in fresh:
        job["discovered_at"] = timestamp
        job["status"] = "screened_out"

    candidates = prefilter(fresh, profile)
    print(f"{len(candidates)} new listings passed deterministic filters")

    ranked = score_jobs(candidates, profile)
    ranked = sorted(ranked, key=lambda j: j.get("match_score", 0), reverse=True)
    selected = ranked[:limit]
    selected_ids = {j["job_id"] for j in selected}

    for job in candidates:
        job["status"] = "ranked_not_selected" if job["job_id"] not in selected_ids else "selected_pending_notification"
    for job in selected:
        job["status"] = "selected_pending_notification"

    # Persist every discovery, not only the top-N digest. This is the dedupe ledger.
    append_jobs(fresh)

    if not selected:
        print("No new jobs passed ranking. Discoveries recorded; no digest sent.")
        return

    print("\nSelected jobs:")
    for idx, job in enumerate(selected, 1):
        print(f"{idx}. {job['title']} — {job['company']} ({job.get('match_score', 0)}/100)")

    if os.getenv("DRY_RUN", "true").lower() == "true":
        print("\nDRY_RUN=true: Telegram message not sent.")
        return

    send_digest(selected)
    print("Telegram digest submitted successfully.")

if __name__ == "__main__":
    main()
