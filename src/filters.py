import re

def text_of(job):
    return " ".join(str(job.get(k) or "") for k in
                    ["title", "location", "description", "employment_type", "company"]).lower()

def prefilter(jobs, profile):
    accepted = []
    role_terms = [x.lower() for x in profile.get("role_keywords", [])]
    excluded = [x.lower() for x in profile.get("experience_exclude", [])]
    locations = [x.lower() for x in profile.get("locations", [])]
    min_stipend = int(profile.get("internship_min_stipend_inr", 30000))
    allow_unknown = bool(profile.get("allow_salary_unknown", True))

    for job in jobs:
        title = (job.get("title") or "").lower()
        text = text_of(job)
        if any(term in title for term in excluded):
            continue
        if role_terms and not any(term in title for term in role_terms):
            # Let the description rescue a title variant only when it clearly names a relevant role.
            if not any(term in text for term in role_terms):
                continue
        loc_ok = any(loc in (job.get("location") or "").lower() for loc in locations)
        remote_india = "remote" in (job.get("location") or "").lower() and (
            "india" in (job.get("location") or "").lower() or "india" in text
        )
        if locations and not (loc_ok or remote_india):
            continue

        is_intern = any(t in title for t in ["intern", "internship"])
        salary = job.get("salary_min")
        if is_intern and salary is not None and salary < min_stipend:
            # Adzuna may report annual salary. Do not apply a monthly threshold to annual/unknown units.
            # Keep it for AI review rather than incorrectly rejecting it.
            pass

        # Basic fresher/seniority guard. AI stage makes the final eligibility judgment.
        if re.search(r"\b(5|6|7|8|9|10)\+?\s+years?\b", text):
            continue
        job["is_internship"] = is_intern
        job["fte_signal"] = any(t in text for t in [x.lower() for x in profile.get("fte_terms", [])])
        accepted.append(job)
    return accepted
