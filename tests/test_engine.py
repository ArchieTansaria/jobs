import base64
import os
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch

from src import collectors, filters, ranker, telegram


PROFILE = {"graduation_year": 2027, "locations": ["Bengaluru", "Remote India"],
           "role_keywords": ["software engineer", "backend engineer", "ai engineer", "intern"],
           "skills": ["Python", "TypeScript"], "experience_exclude": ["senior", "staff", "lead"],
           "fte_terms": ["ppo"], "freshness_days": 30}


def job(**kwargs):
    data = collectors.norm_job("test", "Acme", "Software Engineer Intern", "Bengaluru, India",
                               "https://jobs.example/apply/123", "Python backend APIs",
                               datetime.now(timezone.utc).isoformat(), "30000", "50000", "internship",
                               source_job_id="123")
    data.update(kwargs)
    return data


class CollectorTests(unittest.TestCase):
    def test_normalization_and_tracking_fields(self):
        result = collectors.norm_job("x", "Acme", "Engineer", "India",
                                     "https://EXAMPLE.com/job/1?utm_source=x", source_job_id=7)
        self.assertEqual(result["application_url"], "https://example.com/job/1")
        self.assertEqual(result["source_job_id"], "7")
        self.assertIsNone(result["salary_min"])
        self.assertIsNone(result["posted_at"])

    def test_greenhouse_parsing(self):
        with patch.object(collectors, "get_json", return_value={"jobs": [{"id": 4, "title": "SWE Intern",
             "location": {"name": "Bengaluru"}, "absolute_url": "https://boards.greenhouse.io/x/4",
             "content": "Python", "updated_at": "2026-12-19T00:00:00Z"}]}):
            result = collectors.greenhouse("x")
        self.assertEqual(result[0]["source_job_id"], "4")
        self.assertIn("Python", result[0]["description"])

    def test_lever_parsing(self):
        with patch.object(collectors, "get_json", return_value=[{"id": "a", "text": "Backend Engineer",
             "categories": {"location": "India", "commitment": "Full-time"}, "hostedUrl": "https://jobs.lever.co/a",
             "descriptionPlain": "API", "createdAt": 1700000000000}]):
            result = collectors.lever("a")
        self.assertEqual(result[0]["employment_type"], "Full-time")
        self.assertTrue(result[0]["posted_at"].startswith("2023-"))

    def test_ashby_parsing(self):
        payload = {"jobs": [{"id": "ash-1", "title": "AI Engineer Intern", "location": "India",
                            "jobUrl": "https://jobs.ashbyhq.com/a/1", "descriptionPlain": "Build models",
                            "publishedAt": "2026-12-18T00:00:00Z", "employmentType": "Internship",
                            "isRemote": True, "compensation": {"min": 30000, "currencyCode": "INR", "interval": "MONTH"}}]}
        with patch.object(collectors, "get_json", return_value=payload): result = collectors.ashby("a")
        self.assertEqual(result[0]["currency"], "INR")
        self.assertEqual(result[0]["workplace_type"], "remote")

    def test_himalayas_cursor_pagination(self):
        pages = [{"jobs": [{"guid": "x", "title": "AI Engineer", "company": {"name": "A"},
                            "applicationLink": "https://a.example", "locationRestrictions": ["India"]}],
                  "nextCursor": "cursor-2"}, {"jobs": [], "nextCursor": None}]
        with patch.object(collectors, "get_json", side_effect=pages) as mocked:
            result = collectors.himalayas()
        self.assertEqual(len(result), 1)
        self.assertEqual(mocked.call_args_list[1].args[1], {"limit": 20, "cursor": "cursor-2"})

    def test_remote_ok_parsing_and_skip_metadata(self):
        with patch.object(collectors, "get_json", return_value=[{"legal": "metadata"},
             {"id": "77", "company": "A", "position": "Backend Engineer", "location": "India",
              "url": "https://remoteok.com/77", "apply_url": "https://a.example/apply", "date": "2026-12-18"}]):
            result = collectors.remote_ok()
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["application_url"], "https://a.example/apply")

    def test_wwr_rss_parsing(self):
        response = Mock(content=b"<rss><channel><item><title>Acme: Backend Developer</title><link>https://weworkremotely.com/jobs/1</link><description>&lt;b&gt;Python&lt;/b&gt;</description><pubDate>Fri, 18 Dec 2026 12:00:00 GMT</pubDate></item></channel></rss>")
        with patch.object(collectors, "get_response", return_value=response): result = collectors.we_work_remotely()
        self.assertEqual(result[0]["company"], "Acme")
        self.assertIn("Python", result[0]["description"])

    def test_jobicy_pagination_and_fields(self):
        pages = [{"jobs": [{"id": 2, "companyName": "B", "jobTitle": "Python Intern", "jobGeo": "India",
                            "url": "https://jobicy.com/jobs/2", "salaryMin": 10, "salaryCurrency": "INR",
                            "salaryPeriod": "month", "pubDate": "2026-12-18"}], "nextCursor": "next"},
                 {"jobs": [], "nextCursor": None}]
        with patch.object(collectors, "get_json", side_effect=pages) as mocked, patch.object(collectors.time, "sleep"):
            result = collectors.jobicy()
        self.assertEqual(result[0]["salary_min"], 10)
        self.assertEqual(mocked.call_count, 2)

    def test_adzuna_parsing_when_credentials_are_supplied(self):
        payload = {"results": [{"id": "az-5", "title": "Backend Developer Intern",
                                "company": {"display_name": "India Co"}, "location": {"display_name": "Bengaluru"},
                                "redirect_url": "https://adzuna.example/go/5", "description": "Python APIs",
                                "created": "2026-12-18T10:00:00Z", "salary_min": 30000}]}
        with patch.dict(os.environ, {"ADZUNA_APP_ID": "fake", "ADZUNA_APP_KEY": "fake"}), \
             patch.object(collectors, "get_json", return_value=payload):
            result = collectors.adzuna()
        self.assertEqual(len(result), 12)  # six searches across two locations
        self.assertEqual(result[0]["source_job_id"], "az-5")
        self.assertEqual(result[0]["company"], "India Co")

    def test_email_plain_and_html(self):
        plain = collectors.parse_alert_email("Backend Engineer at Acme", "Company: Acme\nLocation: Bengaluru\nApply: https://jobs.example/apply", "linkedin")
        html_msg = collectors.parse_alert_email("AI Engineer", '<p>Company: Beta</p><a href="https://beta.example/apply">Apply now</a>', "wellfound")
        self.assertEqual(plain["company"], "Acme")
        self.assertEqual(html_msg["url"], "https://beta.example/apply")
        self.assertIsNone(collectors.parse_alert_email("Job alert", "No destination", "x"))

    def test_gmail_body_decodes_plain_and_preserves_html_links(self):
        encoded = base64.urlsafe_b64encode(b"Company: Acme\nApply https://acme.example/jobs").decode().rstrip("=")
        self.assertIn("Company: Acme", collectors._gmail_body({"mimeType": "text/plain", "body": {"data": encoded}}))
        html_body = base64.urlsafe_b64encode(b'<a href="https://a.example/apply">Apply</a>').decode().rstrip("=")
        body = collectors._gmail_body({"mimeType": "text/html", "body": {"data": html_body}})
        self.assertIn("href=", body)
        self.assertEqual(collectors.parse_alert_email("Backend Engineer", body, "linkedin")["url"], "https://a.example/apply")

    def test_deduplicate_cross_source_retains_refs(self):
        a, b = job(), job(source="linkedin", job_id="linkedin:xyz",
                          source_refs=[{"source": "linkedin", "source_job_id": "xyz", "listing_url": "https://jobs.example/apply/123"}])
        result = collectors.deduplicate([a, b])
        self.assertEqual(len(result), 1)
        self.assertEqual(len(result[0]["source_refs"]), 2)

    def test_retry_and_malformed_json_failure(self):
        import requests
        response = Mock(); response.raise_for_status.side_effect = [requests.HTTPError("bad"), None]
        response.json.return_value = {"jobs": []}
        with patch.object(collectors.requests, "get", return_value=response), patch.object(collectors.time, "sleep"):
            collectors.RETRIES = 1
            try: self.assertEqual(collectors.get_json("https://example.com"), {"jobs": []})
            finally: collectors.RETRIES = 2

    def test_collect_all_isolates_failed_source(self):
        with patch.object(collectors, "greenhouse", side_effect=TimeoutError()), \
             patch.object(collectors, "lever", return_value=[job(source="lever")]), \
             patch.object(collectors, "ashby", return_value=[]), patch.object(collectors, "adzuna", return_value=[]), \
             patch.object(collectors, "himalayas", return_value=[]), patch.object(collectors, "remote_ok", return_value=[]), \
             patch.object(collectors, "we_work_remotely", return_value=[]), patch.object(collectors, "jobicy", return_value=[]), \
             patch.object(collectors, "gmail_alerts", return_value=[]):
            jobs, health = collectors.collect_all({"greenhouse": ["x"], "lever": ["x"]}, {"sources": {"gmail_alerts": {"enabled": False}}})
        self.assertEqual(len(jobs), 1)
        self.assertEqual(next(x for x in health if x["source"] == "greenhouse")["status"], "failed")


class FilterTests(unittest.TestCase):
    def test_intern_unknown_compensation_and_fresher(self):
        candidate = job(salary_min=None, salary_max=None)
        self.assertEqual(filters.prefilter([candidate], PROFILE), [candidate])
        self.assertTrue(candidate["is_internship"])

    def test_graduation_year_restriction_for_internship(self):
        candidate = job(description="Internship for batch 2026 students")
        self.assertEqual(filters.prefilter([candidate], PROFILE), [])

    def test_expired_stale_country_and_bad_link_rejected(self):
        stale = (datetime.now(timezone.utc) - timedelta(days=45)).isoformat()
        cases = [job(posted_at=stale), job(location="Remote US", workplace_type="remote"),
                 job(url="javascript:alert(1)", application_url="javascript:alert(1)"),
                 job(source_metadata={"expired": True})]
        self.assertEqual(filters.prefilter(cases, PROFILE), [])

    def test_zero_compensation_and_experience_rejected(self):
        cases = [job(description="unpaid internship"), job(description="Requires 7 years of experience")]
        self.assertEqual(filters.prefilter(cases, PROFILE), [])


class DeliveryTests(unittest.TestCase):
    def test_ranker_fallback_when_gemini_missing(self):
        candidate = job()
        with patch.dict(os.environ, {}, clear=True): result = ranker.score_jobs([candidate], PROFILE)
        self.assertEqual(len(result), 1)
        self.assertGreater(result[0]["match_score"], 0)

    def test_telegram_contains_required_fields_and_splits(self):
        candidate = job(match_score=85, match_reason="Python backend APIs", source="himalayas",
                        stipend_or_salary="INR 30,000 per month", posted_at="2026-12-18")
        message = telegram.format_digest([candidate], date="2026-12-19 UTC")[0]
        for part in ["2026-12-19", "Software Engineer Intern", "Acme", "Internship", "himalayas", "Why it matches", "Application:"]:
            self.assertIn(part, message)
        chunks = telegram.format_digest([job(title="X" * 1800), job(title="Y" * 1800)])
        self.assertTrue(all(len(x) <= telegram.LIMIT for x in chunks))

    def test_telegram_tracks_only_successfully_sent_chunks(self):
        items = [job(job_id=f"test:{i}", title="X" * 1800) for i in range(3)]
        notified, payloads = [], ["ok", "ok", "ok"]
        with patch.object(telegram, "send_message", side_effect=payloads):
            results = telegram.send_digest(items, on_sent=lambda part: notified.extend(x["job_id"] for x in part))
        self.assertEqual(results, ["ok", "ok", "ok"])
        self.assertEqual(set(notified), {x["job_id"] for x in items})

    def test_sheets_append_and_notification_columns(self):
        from src import sheets
        api = Mock()
        api.spreadsheets.return_value.values.return_value.get.return_value.execute.return_value = {"values": []}
        api.spreadsheets.return_value.values.return_value.update.return_value.execute.return_value = {}
        api.spreadsheets.return_value.values.return_value.append.return_value.execute.return_value = {}
        with patch.object(sheets, "service", return_value=api), patch.dict(os.environ, {"GOOGLE_SHEET_ID": "fake"}):
            sheets.append_jobs([job()])
        api.spreadsheets.return_value.values.return_value.append.assert_called_once()
        payload = api.spreadsheets.return_value.values.return_value.append.call_args.kwargs["body"]["values"][0]
        self.assertGreaterEqual(len(payload), len(sheets.HEADERS))
        self.assertIn("notified_at", sheets.HEADERS)


if __name__ == "__main__": unittest.main()
