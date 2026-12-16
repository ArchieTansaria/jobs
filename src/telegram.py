import os
import requests

API = "https://api.telegram.org/bot{token}/{method}"

def send_message(text):
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    chat_id = os.environ["TELEGRAM_CHAT_ID"]
    response = requests.post(
        API.format(token=token, method="sendMessage"),
        json={"chat_id": chat_id, "text": text, "disable_web_page_preview": True},
        timeout=30,
    )
    response.raise_for_status()
    payload = response.json()
    if not payload.get("ok"):
        raise RuntimeError(f"Telegram API returned an unsuccessful response: {payload}")
    return payload

def send_digest(jobs):
    if not jobs:
        return []
    messages = []
    header = f"Daily job matches — {len(jobs)} new listing(s)"
    current = header
    for idx, job in enumerate(jobs, 1):
        salary = job.get("stipend_or_salary") or "Pay not disclosed"
        if salary == "unknown":
            salary = "Pay not disclosed"
        fte = job.get("fte_conversion", "not_mentioned")
        block = (
            f"\n\n{idx}. {job.get('title', 'Untitled role')} — {job.get('company', 'Unknown company')}"
            f"\n{job.get('location', 'Location not specified')} | {salary}"
            f"\nMatch: {job.get('match_score', 0)}/100 | FTE: {fte}"
            f"\n{job.get('url', '')}"
        )
        if len(current) + len(block) > 3900:
            messages.append(current)
            current = header + " (continued)" + block
        else:
            current += block
    if current:
        messages.append(current)
    results = []
    for message in messages:
        results.append(send_message(message))
    return results
