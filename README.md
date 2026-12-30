# SmartHire

AI-powered resume screening and interview preparation. Applicants upload a PDF or DOCX resume for a posted job. Google Gemini (with Groq as a free fallback) extracts skills, education and experience. It then scores the match out of 100 with a written justification, and recruiters work from a ranked shortlist. The same pipeline writes tailored interview questions, resume feedback and status emails.

This is the implementation of `document.md` (first deliverable, group F26PROJECT01EA3). It uses the stack the document specifies: Flask, SQLite, HTML/CSS/Bootstrap/JavaScript, Gemini + Groq (+ Ollama offline), PyMuPDF and python-docx, APScheduler + Gmail SMTP, and ReportLab + csv.

## Project layout

```
smarthire/
  __init__.py        create_app(): config, database, blueprints, error pages
  config.py          settings from .env (NFR-02: no secrets in code)
  schema.sql         the 10 tables of the Database Design + password reset tokens
  db.py              sqlite3 helpers, parameterised queries only
  security.py        password hashing, login/role guards, CSRF tokens, login rate limit
  cli.py             flask commands: init-db, seed, retry-pending, daily-summary, daily-tasks
  auth/              blueprint: register, login, logout, reset password, account, delete account
  jobs/              blueprint: post/edit/close/delete jobs, browse open jobs
  applications/      blueprint: apply, ranked list + filters, status changes, resume download
  ai/                blueprint + providers (Gemini, Groq, Ollama), prompts, retry/fallback service
  reports/           blueprint: CSV and PDF export
  dashboard/         blueprint: statistics
  services/          resume_text, ocr, analysis pipeline, email, reports, storage, scheduler
  templates/         Jinja2 + Bootstrap 5 pages
  static/            style.css, app.js
tests/               pytest suite: 45 tests covering FR-01 to FR-15 and OCR
wsgi.py              entry point (local run and PythonAnywhere)
```

## Run it on your PC (Windows)

Prerequisites: Python 3.10 or newer.

```powershell
cd "D:\Online Math Learning Project\Smart Hire"
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
Copy-Item .env.example .env        # then edit SECRET_KEY, GEMINI_API_KEY, GROQ_API_KEY
flask --app wsgi seed               # demo recruiter, applicant and 3 jobs
python wsgi.py                      # open http://127.0.0.1:5000
```

Demo accounts after seeding (password `password123`):

- `recruiter@smarthire.dev` is the recruiter.
- `applicant@smarthire.dev` is the applicant.

Without an AI key the app still runs. Applications are saved and marked *Waiting for AI*. They are scored as soon as a key is added and `flask --app wsgi retry-pending` runs, or the recruiter clicks **Analyse now**.

Free API keys:

- Gemini: https://aistudio.google.com/apikey
- Groq: https://console.groq.com/keys

## Scanned resumes (OCR)

A PDF with no text layer (a scan or a phone photo saved as PDF) is accepted and read with OCR before the AI parses it:

1. **Gemini** reads the PDF directly, since it understands scanned pages. This uses your existing `GEMINI_API_KEY`.
2. If Gemini is unavailable (no key, rate limit or outage) or finds no text, **Tesseract** runs on the server. `pypdfium2` renders the first `OCR_MAX_PAGES` pages, and `pytesseract` reads them.
3. If neither engine can run, the application stays *Waiting for AI* and the daily retry tries again. If both run but find no text, the applicant is asked for a clearer scan.

Tesseract is already installed on PythonAnywhere. On Windows it is optional: install it from https://github.com/UB-Mannheim/tesseract/wiki and, if it isn't on PATH, set `TESSERACT_CMD` in `.env`. The recruiter's candidate page shows "Text read by Gemini OCR / Tesseract OCR" for scanned resumes. Set `OCR_ENABLED=false` to reject scanned PDFs instead.

## Tests

```powershell
python -m pytest -q
```

The suite uses a fake AI provider, so it needs no keys or internet.

## Deploy on PythonAnywhere (free)

PythonAnywhere is used instead of Render for three reasons:

1. Its disk is persistent, so the SQLite database and uploaded resumes survive restarts. Render's free tier wipes local files on every restart, redeploy or sleep.
2. `.googleapis.com` (Gemini) and `api.groq.com` are on its free-account allowlist.
3. Gmail is the one SMTP server free accounts may use.

1. Create a free account at https://www.pythonanywhere.com. Your site will be `https://<username>.pythonanywhere.com`.
2. Open a **Bash console** and upload the code. Either `git clone` your GitHub repository, or upload a zip with the Files tab and `unzip` it. Then run:
   ```bash
   cd ~/smarthire
   python3.11 -m venv ~/.venvs/smarthire
   source ~/.venvs/smarthire/bin/activate
   pip install -r requirements.txt
   cp .env.example .env && nano .env
   ```
   In `.env` set these values:
   - `ENVIRONMENT=production`
   - a long random `SECRET_KEY`
   - `APP_URL=https://<username>.pythonanywhere.com`
   - `ANALYSIS_MODE=sync`
   - `ENABLE_SCHEDULER=false`
   - your Gemini and Groq keys
   - Gmail `SMTP_USER` / `SMTP_PASSWORD` (an App Password) and `EMAIL_ENABLED=true`
3. Create the database and demo data:
   ```bash
   flask --app wsgi init-db
   flask --app wsgi seed      # optional
   ```
4. On the **Web** tab:
   1. Click **Add a new web app**, choose **Manual configuration** and pick the same Python version.
   2. Set **Virtualenv** to `/home/<username>/.venvs/smarthire`.
   3. Map **Static files**: URL `/static/` to directory `/home/<username>/smarthire/smarthire/static`.
   4. Open the **WSGI configuration file** and replace its contents with:
      ```python
      import sys
      path = "/home/<username>/smarthire"
      if path not in sys.path:
          sys.path.insert(0, path)
      from wsgi import application
      ```
   5. Click **Reload**.
5. On the **Tasks** tab, add the free daily scheduled task. It sends the recruiters' daily summary (FR-12) and retries analyses that failed while the AI was busy (NFR-05):
   ```
   cd /home/<username>/smarthire && /home/<username>/.venvs/smarthire/bin/flask --app wsgi daily-tasks
   ```
   Task times are in UTC: 03:00 UTC is 08:00 in Pakistan.

Free-tier notes for the report's limitations section:

- Web apps cannot run background threads, so each resume is analysed during the upload. This takes about 10 to 20 seconds, and a spinner is shown while it runs.
- **Analyse now** handles 5 pending applications per click.
- You must log in about once every three months and click **Run until 3 months from today** to keep the site running.

## Automatic deployment (CI/CD)

`.github/workflows/deploy.yml` runs on every push to `main`:

1. **Test:** the pytest suite runs on Python 3.10 and 3.12.
2. **Deploy:** only if every test passes, `scripts/deploy_pythonanywhere.py` uploads the files changed since the last successful deploy through the PythonAnywhere API and reloads the website. It waits and retries when the API rate limit is hit. **Run workflow** on the Actions tab re-uploads every file. `.env`, the database and uploaded resumes on PythonAnywhere are never touched.

One-time setup:

1. Do the first deployment by hand (the steps above), so the virtualenv, `.env` and web app exist.
2. On PythonAnywhere, open **Account → API Token** and create a token.
3. On GitHub, open the repo's **Settings → Secrets and variables → Actions** and add two repository secrets:
   - `PA_USERNAME`: your PythonAnywhere user name.
   - `PA_API_TOKEN`: the token from step 2.
4. Optional repository **variables**: `PA_HOST` (`eu.pythonanywhere.com` for an EU account), `PA_APP_DIR` (if the code is not in `/home/<username>/smarthire`), and `PA_DOMAIN` (for a custom domain).

After this, `git push` deploys automatically. Watch it in the repo's **Actions** tab.

If `requirements.txt` changes, the workflow shows a warning. Then run `pip install -r requirements.txt` once in a PythonAnywhere Bash console with the virtualenv active, and click **Reload**. Do not `git pull` on PythonAnywhere once automatic deploys are on, because the uploaded files would conflict with it.

## Requirements mapping

| Requirement | Where |
| --- | --- |
| FR-01 user management | `auth/routes.py`, `security.py` |
| FR-02 job management | `jobs/routes.py` |
| FR-03 apply with upload | `applications/routes.py::apply` |
| FR-04 text extraction | `services/resume_text.py`; scanned PDFs via `services/ocr.py` (Gemini OCR, Tesseract fallback) |
| FR-05 AI parsing, FR-06 match score | `services/analysis.py`, `ai/service.py`, `ai/prompts.py` |
| FR-07 ranking and filters | `applications/routes.py::ranked` |
| FR-08 status changes | `applications/routes.py::update_status`, `templates/applications/mine.html` |
| FR-09 interview questions | `ai/routes.py::generate_questions` |
| FR-10 resume feedback | `ai/routes.py::generate_feedback` |
| FR-11 status emails | `services/email.py` |
| FR-12 daily summary | `services/email.py::send_daily_summaries`, `cli.py daily-tasks`, `services/scheduler.py` |
| FR-13 CSV / PDF reports | `reports/routes.py`, `services/reports.py` |
| FR-14 dashboard | `dashboard/routes.py` |
| FR-15 validation, retry, fallback | `services/resume_text.py::detect_type`, `ai/service.py::call_ai`, `services/analysis.py::retry_pending` |
| NFR-02 security | salted hashes, role guards, CSRF tokens, parameterised SQL, rate limit, secrets in `.env` |
| NFR-03 privacy | owner/recruiter-only access, only resume text sent to AI (a scanned PDF is sent to Gemini once for OCR), account deletion removes files |
| NFR-06 fairness | `FAIRNESS_RULE` in every prompt; a score without a justification is rejected |
| NFR-08 maintainability | six Flask blueprints, comments, this README, Git |
