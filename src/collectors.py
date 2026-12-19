"""Isolated, documented job source adapters and shared normalization."""
import email
import hashlib
import html
import json
import os
import re
import time
from datetime import datetime, timezone
from email.header import decode_header, make_header
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.parse import quote, urlparse, parse_qsl, urlencode, urlunparse
import xml.etree.ElementTree as ET

import requests

TIMEOUT = float(os.getenv("SOURCE_TIMEOUT_SECONDS", "20"))
RETRIES = max(0, int(os.getenv("SOURCE_RETRIES", "2")))
HEADERS = {"User-Agent": "DailyJobAlerts/2.0 (personal job discovery; contact: owner)"}


def canonical_url(url):
    if not url:
        return ""
    try:
        parts = urlparse(url.strip())
        query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
                 if not k.lower().startswith("utm_") and k.lower() not in {"ref", "source", "trk"}]
        return urlunparse((parts.scheme.lower(), parts.netloc.lower(), parts.path.rstrip("/"), "",
                           urlencode(query), ""))
    except Exception:
        return url.strip()


def norm_job(source, company, title, location, url, description="", posted="", salary_min=None,
             salary_max=None, employment_type="", *, source_job_id=None, source_url=None,
             workplace_type=None, currency=None, pay_period=None, eligibility=None,
             metadata=None, updated=None, company_url=None, verification="unverified"):
    app_url = canonical_url(url)
    raw_id = str(source_job_id or app_url or "|".join(map(str, [company, title, location]))).lower()
    stable_id = hashlib.sha256(raw_id.encode("utf-8")).hexdigest()[:24]
    return {
        "job_id": f"{source}:{stable_id}", "source": source,
        "source_job_id": str(source_job_id) if source_job_id is not None else None,
        "source_refs": [{"source": source, "source_job_id": str(source_job_id) if source_job_id else None,
                         "listing_url": canonical_url(source_url or url)}],
        "company": company or None, "title": title or None, "location": location or None,
        "description": (description or "")[:12000] or None,
        "employment_type": employment_type or None,
        "workplace_type": workplace_type or None,
        "salary_min": salary_min, "salary_max": salary_max,
        "currency": currency, "pay_period": pay_period,
        "url": app_url or None, "application_url": app_url or None,
        "listing_url": canonical_url(source_url or url) or None,
        "company_url": company_url,
        "posted_at": normalize_date(posted), "updated_at": normalize_date(updated),
        "discovered_at": None, "last_seen_at": None, "last_verified_at": None,
        "eligibility": eligibility or None, "verification_status": verification,
        "source_metadata": metadata or {},
    }


def normalize_date(value):
    if not value:
        return None
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(value / (1000 if value > 10_000_000_000 else 1), timezone.utc).isoformat()
        except (ValueError, OSError, OverflowError):
            return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        try:
            parsed = parsedate_to_datetime(str(value))
        except (TypeError, ValueError, OverflowError):
            return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).isoformat()


def get_response(url, params=None, headers=None):
    last = None
    for attempt in range(RETRIES + 1):
        try:
            response = requests.get(url, params=params, headers={**HEADERS, **(headers or {})}, timeout=TIMEOUT)
            response.raise_for_status()
            return response
        except requests.RequestException as exc:
            last = exc
            if attempt < RETRIES:
                time.sleep(min(0.5 * (2 ** attempt), 4))
    raise last


def get_json(url, params=None):
    return get_response(url, params).json()


def greenhouse(board):
    data = get_json(f"https://boards-api.greenhouse.io/v1/boards/{quote(board)}/jobs", {"content": "true"})
    return [norm_job("greenhouse", board, x.get("title"), (x.get("location") or {}).get("name"),
                     x.get("absolute_url"), x.get("content"), None,
                     source_job_id=x.get("id"), source_url=x.get("absolute_url"), updated=x.get("updated_at"),
                     metadata={"board": board}) for x in data.get("jobs", [])]


def lever(site):
    data = get_json(f"https://api.lever.co/v0/postings/{quote(site)}", {"mode": "json"})
    out = []
    for x in data if isinstance(data, list) else []:
        cats = x.get("categories") or {}
        location = cats.get("location") or cats.get("allLocations") or ""
        desc = " ".join(filter(None, [x.get("descriptionPlain"), x.get("additionalPlain")]))
        salary = x.get("salaryRange") or {}
        out.append(norm_job("lever", site, x.get("text"), location, x.get("hostedUrl"), desc,
                            x.get("createdAt"), salary.get("min"), salary.get("max"), cats.get("commitment"),
                            source_job_id=x.get("id"), source_url=x.get("hostedUrl"),
                            metadata={"board": site, "salary_raw": salary}))
    return out


def ashby(board):
    data = get_json(f"https://api.ashbyhq.com/posting-api/job-board/{quote(board)}")
    out = []
    for x in data.get("jobs", []):
        comp = x.get("compensation") or {}
        out.append(norm_job("ashby", board, x.get("title"), x.get("location"), x.get("jobUrl"),
                            x.get("descriptionPlain") or x.get("description"), x.get("publishedAt"),
                            comp.get("min"), comp.get("max"), x.get("employmentType"),
                            source_job_id=x.get("id"), source_url=x.get("jobUrl"), updated=x.get("updatedAt"),
                            currency=comp.get("currencyCode"),
                            pay_period=comp.get("interval"), eligibility={"is_remote": x.get("isRemote")},
                            workplace_type=x.get("workplaceType") or ("remote" if x.get("isRemote") else None),
                            metadata={"board": board}, verification="provider_feed"))
    return out


def adzuna():
    app_id, app_key = os.getenv("ADZUNA_APP_ID"), os.getenv("ADZUNA_APP_KEY")
    if not app_id or not app_key:
        return []
    country = os.getenv("ADZUNA_COUNTRY", "in")
    queries = ["software engineer intern", "backend developer", "full stack developer",
               "applied ai engineer", "machine learning engineer", "graduate software engineer"]
    out = []
    for query in queries:
        for where in ["Bengaluru", "India"]:
            try:
                data = get_json(f"https://api.adzuna.com/v1/api/jobs/{country}/search/1", {
                    "app_id": app_id, "app_key": app_key, "results_per_page": 50, "what": query,
                    "where": where, "content-type": "application/json"})
                for x in data.get("results", []):
                    out.append(norm_job("adzuna", (x.get("company") or {}).get("display_name"), x.get("title"),
                                        (x.get("location") or {}).get("display_name"), x.get("redirect_url"),
                                        x.get("description"), x.get("created"), x.get("salary_min"),
                                        x.get("salary_max"), x.get("contract_type"), source_job_id=x.get("id"),
                                        metadata={"contract_time": x.get("contract_time")}))
            except Exception as exc:
                print(f"Adzuna query failed: {type(exc).__name__}")
    return out


def himalayas(max_pages=5):
    out, cursor, seen_cursors = [], None, set()
    for _ in range(max_pages):
        params = {"limit": 20}
        if cursor:
            params["cursor"] = cursor
        data = get_json("https://himalayas.app/jobs/api", params)
        jobs = data.get("jobs", []) if isinstance(data, dict) else []
        for x in jobs:
            out.append(norm_job("himalayas", (x.get("company") or {}).get("name") or x.get("companyName"),
                                x.get("title"), ", ".join(x.get("locationRestrictions") or []) or x.get("location"),
                                x.get("applicationLink") or x.get("url"), x.get("description"),
                                x.get("pubDate") or x.get("publishedAt"), x.get("salaryMin"), x.get("salaryMax"),
                                x.get("employmentType"), source_job_id=x.get("guid") or x.get("id"),
                                source_url=x.get("url"), workplace_type="remote",
                                currency=x.get("currency"), pay_period=x.get("salaryPeriod"),
                                eligibility={"location_restrictions": x.get("locationRestrictions"),
                                             "timezone_restrictions": x.get("timezoneRestrictions"),
                                             "seniority": x.get("seniority")},
                                metadata={"company_slug": x.get("companySlug"), "expired": x.get("isExpired")}))
        next_cursor = data.get("nextCursor") if isinstance(data, dict) else None
        if not jobs or not next_cursor or next_cursor in seen_cursors:
            break
        seen_cursors.add(next_cursor)
        cursor = next_cursor
    return out


def remote_ok():
    data = get_json("https://remoteok.com/api")
    out = []
    for x in data[1:] if isinstance(data, list) and data else []:  # first row is feed metadata
        out.append(norm_job("remoteok", x.get("company"), x.get("position"), x.get("location") or "Remote",
                            x.get("apply_url") or x.get("url"), x.get("description"), x.get("date"),
                            x.get("salary_min"), x.get("salary_max"), x.get("job_type"),
                            source_job_id=x.get("id"), source_url=x.get("url"), workplace_type="remote",
                            currency=x.get("salary_currency"), eligibility={"country_restrictions": x.get("location")},
                            metadata={"tags": x.get("tags", [])}))
    return out


class _Text(HTMLParser):
    def __init__(self):
        super().__init__(); self.parts = []
    def handle_data(self, data): self.parts.append(data)


def _plain(value):
    parser = _Text(); parser.feed(value or "")
    return re.sub(r"\s+", " ", html.unescape(" ".join(parser.parts))).strip()


def we_work_remotely():
    response = get_response("https://weworkremotely.com/remote-jobs.rss")
    root = ET.fromstring(response.content)
    out = []
    for item in root.findall(".//item"):
        title = item.findtext("title", "")
        company, _, role = title.partition(":")
        link = item.findtext("link", "")
        description = _plain(item.findtext("description", ""))
        guid = item.findtext("guid", link)
        out.append(norm_job("weworkremotely", company.strip(), role.strip() or title,
                            "Remote (country eligibility unspecified)", link, description,
                            item.findtext("pubDate"), source_job_id=guid, source_url=link,
                            workplace_type="remote", metadata={"attribution": "We Work Remotely"}))
    return out


def jobicy():
    out, cursor = [], None
    for page in range(3):
        params = {"count": 50, "geo": "india"}
        if cursor: params["cursor"] = cursor
        data = get_json("https://jobicy.com/api/jobs", params)
        for x in data.get("jobs", []) if isinstance(data, dict) else []:
            out.append(norm_job("jobicy", x.get("companyName"), x.get("jobTitle"),
                                x.get("jobGeo"), x.get("url"), x.get("jobDescription") or x.get("jobExcerpt"),
                                x.get("pubDate"), x.get("salaryMin"), x.get("salaryMax"), x.get("jobType"),
                                source_job_id=x.get("id"), source_url=x.get("url"), workplace_type="remote",
                                currency=x.get("salaryCurrency"), pay_period=x.get("salaryPeriod"),
                                eligibility={"geo": x.get("jobGeo"), "level": x.get("jobLevel")},
                                metadata={"company_logo": x.get("companyLogo"), "attribution": "Jobicy"}))
        cursor = data.get("nextCursor") if isinstance(data, dict) else None
        if not cursor or page == 2: break
        time.sleep(1)  # Jobicy requests at least one second between pages.
    return out


def _decode_payload(payload):
    import base64
    return base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)).decode("utf-8", errors="replace")


def _gmail_body(payload):
    texts = []
    def walk(part):
        mime = part.get("mimeType", "")
        body = part.get("body", {})
        if body.get("data") and mime in {"text/plain", "text/html"}:
            texts.append((mime, _decode_payload(body["data"])))
        for child in part.get("parts", []) or []: walk(child)
    walk(payload)
    return next((t for m, t in texts if m == "text/plain"), next((t for m, t in texts if m == "text/html"), ""))


def parse_alert_email(subject, body, source, received_at=None):
    """Conservative parser shared by configurable Gmail platform alert rules."""
    raw_body = body or ""
    links = re.findall(r"href=[\"'](https?://[^\"']+)[\"']", raw_body, flags=re.I)
    body = _plain(raw_body) if re.search(r"<\w+[ >]", raw_body) else html.unescape(raw_body)
    links.extend(re.findall(r"https?://[^\s<>\"']+", body or ""))
    title = company = location = ""
    for line in (subject + "\n" + body).splitlines():
        s = line.strip()
        match = re.match(r"(?:job title|position|role)\s*:\s*(.+)", s, re.I)
        if match and not title: title = match.group(1)
        match = re.match(r"company\s*:\s*(.+)", s, re.I)
        if match and not company: company = match.group(1)
        match = re.match(r"location\s*:\s*(.+)", s, re.I)
        if match and not location: location = match.group(1)
    if not title:
        title = re.sub(r"^(new job|job alert|jobs? matching your search)\s*[:|-]?\s*", "", subject, flags=re.I).strip()
    apply_url = next((u.rstrip(".,);]") for u in links if re.search(r"(apply|job|career|workatastartup|wellfound|cutshort|naukri|linkedin|instahyre|hirist|foundit)", u, re.I)), None)
    if not apply_url or not title: return None
    return norm_job(source, company, title, location or None, apply_url, body[:8000], received_at,
                    source_job_id=hashlib.sha256((source + apply_url).encode()).hexdigest()[:20],
                    source_url=apply_url, metadata={"email_received_at": normalize_date(received_at), "subject": subject})


def gmail_alerts(rules=None):
    required = ["GMAIL_CLIENT_ID", "GMAIL_CLIENT_SECRET", "GMAIL_REFRESH_TOKEN"]
    if not all(os.getenv(key) for key in required):
        raise RuntimeError("Gmail OAuth configuration is missing")
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    credentials = Credentials(None, refresh_token=os.environ["GMAIL_REFRESH_TOKEN"],
                              token_uri="https://oauth2.googleapis.com/token",
                              client_id=os.environ["GMAIL_CLIENT_ID"], client_secret=os.environ["GMAIL_CLIENT_SECRET"],
                              scopes=["https://www.googleapis.com/auth/gmail.readonly"])
    api = build("gmail", "v1", credentials=credentials, cache_discovery=False)
    default_rules = {"linkedin": "from:(linkedin.com) newer_than:14d", "wellfound": "from:(wellfound.com) newer_than:14d",
                     "cutshort": "from:(cutshort.io) newer_than:14d", "naukri": "from:(naukri.com) newer_than:14d",
                     "instahyre": "from:(instahyre.com) newer_than:14d", "hirist": "from:(hirist.com) newer_than:14d",
                     "foundit": "from:(foundit.in) newer_than:14d", "indeed": "from:(indeed.com) newer_than:14d",
                     "yc_work_at_a_startup": "from:(ycombinator.com) newer_than:14d"}
    default_rules.update(rules or {})
    out = []
    for source, query in default_rules.items():
        page = None
        for _ in range(5):
            result = api.users().messages().list(userId="me", q=query, maxResults=100, pageToken=page).execute()
            for stub in result.get("messages", []):
                msg = api.users().messages().get(userId="me", id=stub["id"], format="full").execute()
                headers = {h["name"].lower(): h["value"] for h in msg.get("payload", {}).get("headers", [])}
                subject = str(make_header(decode_header(headers.get("subject", ""))))
                date = normalize_date(headers.get("date"))
                parsed = parse_alert_email(subject, _gmail_body(msg.get("payload", {})), source, date)
                if parsed: out.append(parsed)
            page = result.get("nextPageToken")
            if not page: break
    return out


def _merge_duplicate(target, duplicate):
    refs = target.setdefault("source_refs", [])
    for ref in duplicate.get("source_refs", []):
        if ref not in refs: refs.append(ref)
    for key in ("description", "posted_at", "employment_type", "salary_min", "salary_max", "currency", "eligibility"):
        if not target.get(key) and duplicate.get(key): target[key] = duplicate[key]


def deduplicate(jobs):
    result, indexes = [], {}
    for job in jobs:
        url = canonical_url(job.get("application_url") or job.get("url"))
        title = re.sub(r"[^a-z0-9]+", " ", (job.get("title") or "").lower()).strip()
        company = re.sub(r"[^a-z0-9]+", " ", (job.get("company") or "").lower()).strip()
        location = re.sub(r"[^a-z0-9]+", " ", (job.get("location") or "").lower()).strip()
        keys = (["url:" + url] if url else []) + (["job:" + str(job.get("source_job_id"))] if job.get("source_job_id") else [])
        keys.append("tuple:" + "|".join([company, title, location]))
        hit = next((indexes[k] for k in keys if k in indexes), None)
        if hit is not None:
            _merge_duplicate(result[hit], job)
            continue
        idx = len(result); result.append(job)
        for key in keys: indexes[key] = idx
    return result


def collect_all(companies, source_config=None, gmail_rules=None):
    """Run enabled collectors independently and return normalized jobs plus health metrics."""
    config = (source_config or {}).get("sources", source_config or {})
    specs = [("greenhouse", lambda: _boards("greenhouse", companies, greenhouse)),
             ("lever", lambda: _boards("lever", companies, lever)),
             ("ashby", lambda: _boards("ashby", companies, ashby)),
             ("adzuna", adzuna), ("himalayas", lambda: himalayas(int(config.get("himalayas", {}).get("pages", 5)))), ("remoteok", remote_ok),
             ("we_work_remotely", we_work_remotely), ("jobicy", jobicy),
             ("gmail_alerts", lambda: gmail_alerts(gmail_rules or config.get("gmail_alerts", {}).get("alert_rules")))]
    all_jobs, health = [], []
    for name, collector in specs:
        settings = config.get(name, {}) if isinstance(config, dict) else {}
        if settings.get("enabled") is False: continue
        if name == "gmail_alerts" and not settings.get("enabled", False): continue
        if name == "adzuna" and not (os.getenv("ADZUNA_APP_ID") and os.getenv("ADZUNA_APP_KEY")):
            health.append({"source": name, "status": "skipped", "fetched": 0, "parsed": 0,
                           "rejected": 0, "duplicates": 0, "accepted": 0, "duration_seconds": 0,
                           "error": "credentials_not_configured"})
            continue
        started = time.monotonic()
        try:
            jobs = collector() or []
            all_jobs.extend(jobs)
            health.append({"source": name, "status": "success", "fetched": len(jobs), "parsed": len(jobs),
                           "rejected": 0, "duplicates": 0, "accepted": len(jobs),
                           "duration_seconds": round(time.monotonic()-started, 3), "error": None})
        except Exception as exc:
            health.append({"source": name, "status": "failed", "fetched": 0, "parsed": 0, "rejected": 0,
                           "duplicates": 0, "accepted": 0, "duration_seconds": round(time.monotonic()-started, 3),
                           "error": type(exc).__name__})
    jobs = deduplicate(all_jobs)
    accepted_by_source = {}
    for job in jobs:
        for ref in job.get("source_refs", []):
            accepted_by_source[ref.get("source")] = accepted_by_source.get(ref.get("source"), 0) + 1
    for item in health:
        item["accepted"] = accepted_by_source.get(item["source"], 0)
        item["duplicates"] = max(0, item["parsed"] - item["accepted"])
    return jobs, health


def _boards(provider, companies, fn):
    out = []
    for board in companies.get(provider, []) or []:
        out.extend(fn(board))
    return out
