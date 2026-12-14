import os, requests

def send_template(text):
    token = os.environ["WHATSAPP_TOKEN"]
    phone_id = os.environ["WHATSAPP_PHONE_NUMBER_ID"]
    recipient = os.environ["WHATSAPP_TO"]
    template = os.getenv("WHATSAPP_TEMPLATE_NAME") or "daily_job_digest"
    language = os.getenv("WHATSAPP_TEMPLATE_LANGUAGE") or "en_US"
    # Pin a currently supported Graph API version in your own deployment and update it deliberately.
    version = os.getenv("WHATSAPP_GRAPH_API_VERSION") or "v27.0"
    url = f"https://graph.facebook.com/{version}/{phone_id}/messages"
    payload = {
        "messaging_product": "whatsapp",
        "to": recipient,
        "type": "template",
        "template": {
            "name": template,
            "language": {"code": language},
            "components": [{
                "type": "body",
                "parameters": [{"type": "text", "text": text[:1024]}]
            }]
        }
    }
    if len(text) > 1024:
        raise ValueError(f"WhatsApp template body parameter is {len(text)} characters; split the digest into smaller batches.")
    r = requests.post(url, headers={"Authorization": f"Bearer {token}",
                                    "Content-Type": "application/json"},
                      json=payload, timeout=30)
    r.raise_for_status()
    return r.json()

def send_digest(jobs):
    chunks = [jobs[i:i+2] for i in range(0, len(jobs), 2)]
    for chunk_index, chunk in enumerate(chunks, 1):
        lines = [f"Job matches ({chunk_index}/{len(chunks)}):"]
        for i, job in enumerate(chunk, 1):
            salary = job.get("stipend_or_salary") or "Pay not disclosed"
            if salary == "unknown": salary = "Pay not disclosed"
            fte = job.get("fte_conversion", "not_mentioned")
            lines.append(
                f"{i}. {job['title']} — {job['company']}\n"
                f"{job.get('location','')} | {salary} | Match {job.get('match_score',0)}/100\n"
                f"FTE: {fte}\n{job.get('url','')}"
            )
        message = "\n\n".join(lines)
        result = send_template(message)
        print(f"WhatsApp batch {chunk_index} accepted: {result}")
