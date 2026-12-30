-- SmartHire database (SQLite), created straight from the Database Design in document.md.
-- Junction tables JOB_SKILLS and RESUME_SKILLS implement the two many-to-many relationships.

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    user_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name      TEXT    NOT NULL,
    email          TEXT    NOT NULL UNIQUE COLLATE NOCASE,
    password_hash  TEXT    NOT NULL,
    role           TEXT    NOT NULL CHECK (role IN ('Recruiter', 'Applicant')),
    is_active      INTEGER NOT NULL DEFAULT 1,
    created_at     TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS jobs (
    job_id          INTEGER PRIMARY KEY AUTOINCREMENT,
    recruiter_id    INTEGER NOT NULL REFERENCES users (user_id) ON DELETE CASCADE,
    title           TEXT    NOT NULL,
    company         TEXT,
    location        TEXT,
    description     TEXT    NOT NULL,
    min_experience  INTEGER NOT NULL DEFAULT 0,
    status          TEXT    NOT NULL DEFAULT 'Open' CHECK (status IN ('Open', 'Closed')),
    created_at      TEXT    NOT NULL,
    updated_at      TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_jobs_recruiter ON jobs (recruiter_id);

CREATE TABLE IF NOT EXISTS skills (
    skill_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    skill_name  TEXT NOT NULL UNIQUE COLLATE NOCASE
);

CREATE TABLE IF NOT EXISTS job_skills (
    job_id    INTEGER NOT NULL REFERENCES jobs (job_id) ON DELETE CASCADE,
    skill_id  INTEGER NOT NULL REFERENCES skills (skill_id) ON DELETE CASCADE,
    PRIMARY KEY (job_id, skill_id)
);

CREATE TABLE IF NOT EXISTS resumes (
    resume_id          INTEGER PRIMARY KEY AUTOINCREMENT,
    applicant_id       INTEGER NOT NULL REFERENCES users (user_id) ON DELETE CASCADE,
    original_filename  TEXT    NOT NULL,
    stored_filename    TEXT    NOT NULL,
    file_type          TEXT    NOT NULL CHECK (file_type IN ('pdf', 'docx')),
    file_size          INTEGER NOT NULL,
    extracted_text     TEXT,
    -- How the text was obtained: 'text' (PDF/DOCX text layer), 'gemini-ocr' or 'tesseract-ocr'
    -- (scanned PDFs). NULL means a scanned PDF still waiting for OCR.
    text_source        TEXT,
    parsed_json        TEXT,
    parsed_name        TEXT,
    parsed_email       TEXT,
    parsed_phone       TEXT,
    experience_years   REAL,
    uploaded_at        TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_resumes_applicant ON resumes (applicant_id);

CREATE TABLE IF NOT EXISTS resume_skills (
    resume_id  INTEGER NOT NULL REFERENCES resumes (resume_id) ON DELETE CASCADE,
    skill_id   INTEGER NOT NULL REFERENCES skills (skill_id) ON DELETE CASCADE,
    PRIMARY KEY (resume_id, skill_id)
);

CREATE TABLE IF NOT EXISTS applications (
    application_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id               INTEGER NOT NULL REFERENCES jobs (job_id) ON DELETE CASCADE,
    applicant_id         INTEGER NOT NULL REFERENCES users (user_id) ON DELETE CASCADE,
    resume_id            INTEGER NOT NULL REFERENCES resumes (resume_id) ON DELETE CASCADE,
    cover_letter         TEXT,
    status               TEXT    NOT NULL DEFAULT 'Pending'
                         CHECK (status IN ('Pending', 'Shortlisted', 'Rejected', 'On Hold')),
    match_score          REAL,
    score_justification  TEXT,
    matched_skills       TEXT,
    missing_skills       TEXT,
    experience_verdict   TEXT,
    ai_provider          TEXT,
    analysis_status      TEXT    NOT NULL DEFAULT 'queued'
                         CHECK (analysis_status IN ('queued', 'running', 'completed', 'pending', 'failed')),
    analysis_error       TEXT,
    attempts             INTEGER NOT NULL DEFAULT 0,
    applied_at           TEXT    NOT NULL,
    updated_at           TEXT    NOT NULL,
    UNIQUE (job_id, applicant_id)
);
CREATE INDEX IF NOT EXISTS ix_applications_job_score ON applications (job_id, match_score);
CREATE INDEX IF NOT EXISTS ix_applications_analysis ON applications (analysis_status);

CREATE TABLE IF NOT EXISTS interview_questions (
    question_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    application_id  INTEGER NOT NULL REFERENCES applications (application_id) ON DELETE CASCADE,
    category        TEXT    NOT NULL CHECK (category IN ('Technical', 'Behavioral')),
    question_text   TEXT    NOT NULL,
    rationale       TEXT,
    created_at      TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_questions_application ON interview_questions (application_id);

CREATE TABLE IF NOT EXISTS resume_feedback (
    feedback_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    application_id  INTEGER NOT NULL UNIQUE REFERENCES applications (application_id) ON DELETE CASCADE,
    strengths       TEXT,
    improvements    TEXT,
    ai_provider     TEXT,
    created_at      TEXT    NOT NULL
);

-- application_id is NULL for the daily summary, which is not tied to one application.
CREATE TABLE IF NOT EXISTS email_logs (
    email_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER NOT NULL REFERENCES users (user_id) ON DELETE CASCADE,
    application_id  INTEGER REFERENCES applications (application_id) ON DELETE SET NULL,
    email_type      TEXT    NOT NULL,
    recipient       TEXT    NOT NULL,
    subject         TEXT    NOT NULL,
    status          TEXT    NOT NULL,
    error           TEXT,
    sent_at         TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS password_reset_tokens (
    token_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL REFERENCES users (user_id) ON DELETE CASCADE,
    token_hash  TEXT    NOT NULL UNIQUE,
    expires_at  TEXT    NOT NULL,
    used_at     TEXT,
    created_at  TEXT    NOT NULL
);
