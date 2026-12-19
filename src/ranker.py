import os, json, requests

def fallback_score(job, profile):
    text = " ".join(str(job.get(k) or "") for k in ["title", "description", "employment_type"]).lower()
    skills = [s for s in profile.get("skills", []) if s.lower() in text]
    score = 45 + min(30, len(skills) * 5)
    title = job.get("title", "").lower()
    if "intern" in title: score += 12
    if any(x in title for x in ["applied ai", "ai engineer", "llm", "backend", "software engineer"]): score += 8
    if job.get("fte_signal"): score += 5
    return min(score, 100), skills

def score_jobs(jobs, profile):
    api_key = os.getenv("GEMINI_API_KEY")
    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    scored = []
    for job in jobs:
        base, skills = fallback_score(job, profile)
        if not api_key:
            job["match_score"] = base
            job["match_reason"] = "Keyword-based score; Gemini API key not configured."
            job["matched_skills"] = ", ".join(skills)
            scored.append(job)
            continue
        prompt = {
            "task": "Evaluate this job for a 2027 graduating fresher in India. Be conservative. Do not assume eligibility, stipend, or FTE conversion unless the listing says so.",
            "candidate": {
                "graduation_year": profile.get("graduation_year"),
                "locations": profile.get("locations"),
                "skills": profile.get("skills"),
                "target_roles": profile.get("role_keywords"),
                "minimum_preferred_internship_stipend_inr": profile.get("internship_min_stipend_inr")
            },
            "job": {k: job.get(k) for k in ["title","company","location","description","salary_min","salary_max","employment_type","posted_at","url"]},
            "return_json": {
                "score": "integer 0-100",
                "eligible_for_2027_fresher": "yes/no/unclear",
                "role_fit": "short string",
                "reasons": ["up to 3 concise reasons"],
                "concerns": ["up to 2 concerns"],
                "stipend_or_salary": "stated amount or unknown",
                "fte_conversion": "explicit/possible/not_mentioned",
                "matched_skills": ["skills actually mentioned in listing"]
            }
        }
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
            r = requests.post(url, params={"key": api_key},
                              json={"contents":[{"parts":[{"text":json.dumps(prompt)}]}],
                                    "generationConfig":{"responseMimeType":"application/json"}},
                              timeout=35)
            r.raise_for_status()
            raw = r.json()["candidates"][0]["content"]["parts"][0]["text"]
            result = json.loads(raw)
            if result.get("eligible_for_2027_fresher") == "no":
                continue
            job["match_score"] = int(result.get("score", base))
            job["match_reason"] = "; ".join(result.get("reasons", []))
            job["concerns"] = "; ".join(result.get("concerns", []))
            job["fte_conversion"] = result.get("fte_conversion", "not_mentioned")
            job["stipend_or_salary"] = result.get("stipend_or_salary", "unknown")
            job["matched_skills"] = ", ".join(result.get("matched_skills", []))
            scored.append(job)
        except Exception as e:
            # HTTP exception strings may include the API key query parameter.
            print(f"Gemini scoring failed for {job.get('job_id')}: {type(e).__name__}; using fallback.")
            job["match_score"] = base
            job["match_reason"] = "Fallback keyword match; AI scoring failed."
            job["matched_skills"] = ", ".join(skills)
            scored.append(job)
    return scored
