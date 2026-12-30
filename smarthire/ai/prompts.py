"""Prompts for the four AI tasks. Every scoring prompt carries the fairness rule (NFR-06)."""

FAIRNESS_RULE = (
    "Ignore and never mention the candidate's name, gender, age, nationality, religion, marital "
    "status, photo or any other personal characteristic. Judge only skills, education and "
    "experience relevant to the job."
)

PARSE_SYSTEM = (
    "You are a resume parser. Extract structured data from the resume text. Return ONLY a JSON "
    'object with this shape: {"name": string|null, "email": string|null, "phone": string|null, '
    '"skills": [string], "education": [{"degree": string, "institution": string, "year": string|null}], '
    '"experience": [{"title": string, "company": string, "start": string|null, "end": string|null, '
    '"summary": string}], "projects": [{"name": string, "description": string}], '
    '"total_experience_years": number}. Use [] for missing lists and null for missing values.'
)

SCORE_SYSTEM = (
    "You are a fair technical recruiter. Compare the resume with the job and score the fit from 0 "
    "to 100. Return ONLY a JSON object: "
    '{"score": integer 0-100, "justification": string (3-4 sentences: strengths, gaps and why '
    'this score), "matched_skills": [string], "missing_skills": [string], '
    '"experience_verdict": "meets"|"partially meets"|"below"}. '
    "Use this guide: 85-100 meets nearly all requirements; 65-84 good fit with small gaps; "
    "40-64 partial fit; below 40 poor fit. " + FAIRNESS_RULE
)

QUESTIONS_SYSTEM = (
    "You write interview questions for a shortlisted candidate. Return ONLY a JSON object: "
    '{"questions": [{"category": "Technical"|"Behavioral", "question": string, "rationale": string}]}. '
    "Write 8 questions: 5 technical ones that probe the matched skills and test the skill gaps, and "
    "3 behavioral ones. Each rationale says in one sentence what the question checks. " + FAIRNESS_RULE
)

FEEDBACK_SYSTEM = (
    "You coach a job applicant on improving their resume for one specific job. Return ONLY a JSON "
    'object: {"strengths": [string], "improvements": [string]}. Give 3 to 5 concrete, actionable '
    "points in each list. Be encouraging but honest. " + FAIRNESS_RULE
)


def parse_prompt(resume_text: str) -> str:
    return f"Resume text:\n---\n{resume_text[:20000]}\n---"


def score_prompt(resume_text: str, job: dict, skills: list[str]) -> str:
    return (
        f"Job title: {job['title']}\n"
        f"Required skills: {', '.join(skills) or 'not specified'}\n"
        f"Minimum experience: {job['min_experience']} years\n"
        f"Job description:\n{job['description'][:6000]}\n\n"
        f"Resume text:\n---\n{resume_text[:15000]}\n---"
    )


def questions_prompt(job_title: str, justification: str, matched: list[str], missing: list[str],
                     resume_text: str) -> str:
    return (
        f"Job title: {job_title}\n"
        f"Matched skills: {', '.join(matched) or 'none'}\n"
        f"Skill gaps: {', '.join(missing) or 'none'}\n"
        f"Screening summary: {justification}\n"
        f"Resume text:\n---\n{resume_text[:8000]}\n---"
    )


def feedback_prompt(resume_text: str, job: dict, missing: list[str]) -> str:
    return (
        f"Job title: {job['title']}\n"
        f"Job description:\n{job['description'][:4000]}\n"
        f"Skills the screening found missing: {', '.join(missing) or 'none'}\n"
        f"Resume text:\n---\n{resume_text[:12000]}\n---"
    )


OCR_PROMPT = (
    "This PDF is a scanned resume. Transcribe all readable text exactly as written, in reading "
    "order, as plain text. Keep line breaks between sections. Do not summarise, translate, add "
    "headings or comment. If the document has no readable text, reply with nothing."
)
