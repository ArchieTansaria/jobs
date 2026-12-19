"""Plain-text Telegram digest formatting and safe message splitting."""
import os
from datetime import datetime, timezone

import requests

API = "https://api.telegram.org/bot{token}/{method}"
LIMIT = 3900


def send_message(text):
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    chat_id = os.environ["TELEGRAM_CHAT_ID"]
    response = requests.post(API.format(token=token, method="sendMessage"),
        json={"chat_id": chat_id, "text": text, "disable_web_page_preview": True}, timeout=30)
    response.raise_for_status()
    payload = response.json()
    if not payload.get("ok"):
        raise RuntimeError("Telegram API returned an unsuccessful response")
    return payload


def _digest_parts(jobs, date=None):
    stamp = date or datetime.now(timezone.utc).strftime("%Y-%m-%d UTC")
    header = f"Daily job matches — {stamp} — {len(jobs)} shortlisted"
    blocks = []
    for idx, job in enumerate(jobs, 1):
        salary = job.get("stipend_or_salary")
        if salary in (None, "", "unknown"): salary = "Pay not disclosed"
        elif job.get("currency") and job.get("salary_min"):
            salary = f"{job.get('currency')} {job.get('salary_min')}–{job.get('salary_max') or job.get('salary_min')} ({job.get('pay_period') or 'period not specified'})"
        role_type = "Internship" if job.get("is_internship") or "intern" in (job.get("title") or "").lower() else "Full-time / entry-level"
        posted = job.get("posted_at") or "Not stated"
        reason = job.get("match_reason") or "Relevant role and technical background match"
        blocks.append(f"{idx}. {job.get('title') or 'Untitled role'} — {job.get('company') or 'Company not specified'}"
                      f"\n{job.get('location') or 'Location not specified'} | {role_type} | {salary}"
                      f"\nSource: {job.get('source') or 'Unknown'} | Posted: {posted}"
                      f"\nWhy it matches: {reason}"
                      f"\nApplication: {job.get('application_url') or job.get('url') or 'Link unavailable'}")
    messages, current, current_jobs = [], header, []
    for block in blocks:
        if len(current) + len(block) + 2 > LIMIT:
            messages.append((current, current_jobs))
            current, current_jobs = header + " (continued)", []
        current += "\n\n" + block
        current_jobs.append(jobs[len(current_jobs) + sum(len(items) for _, items in messages)])
    if current: messages.append((current, current_jobs))
    return messages


def format_digest(jobs, date=None):
    return [message for message, _ in _digest_parts(jobs, date)]


def send_digest(jobs, on_sent=None):
    results = []
    for message, sent_jobs in _digest_parts(jobs):
        results.append(send_message(message))
        if on_sent: on_sent(sent_jobs)
    return results
