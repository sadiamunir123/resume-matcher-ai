# ResumeMatch AI

An AI-powered Resume Screener & Job-Matcher web app. Candidates upload their
resume against an open job, and **Claude** reads it like a recruiter would —
scoring the match (0-100), pulling out contact info/skills/experience,
flagging missing skills, and writing a short recommendation. Recruiters get
a full admin panel to post jobs, review every candidate ranked by score,
change candidate status, and export results to CSV.

Built with: **FastAPI + SQLite + SQLAlchemy + Claude API + Jinja2**, no
frontend framework needed — just clean HTML/CSS/JS, so it's simple to deploy
anywhere that runs Python (Render, Railway, Fly.io, etc.).

---

## ✨ Features

**Candidate-facing**
- Browse open job postings on the homepage
- Upload a resume (PDF / DOCX / TXT) for any job
- Claude extracts name, email, phone, skills, experience, education
- Instant match score (0–100%) with a "Strong Fit / Possible Fit / Not a Fit" verdict
- Matched vs. missing skills shown as tags
- AI-written summary explaining the score

**Recruiter / Admin panel** (`/admin/login`)
- Simple username + password login
- Dashboard with stats: total jobs, resumes screened, average score, strong fits found
- Create / edit / close job postings, with required skills & min experience
- Per-job candidate list, sorted by match score, with status (New / Shortlisted / Rejected / Hired)
- Full candidate detail page: AI summary, extracted profile, matched/missing skills, raw resume text, original file download
- Export all candidates for a job as a CSV file

---

## 🗂 Project structure

```
resume-matcher/
├── main.py              # FastAPI app & all routes
├── database.py           # SQLAlchemy engine/session
├── models.py              # Job + Candidate tables
├── ai_engine.py            # Claude API calls (parsing + scoring)
├── resume_parser.py         # PDF/DOCX/TXT text extraction
├── seed_data.py               # optional: adds 3 sample jobs
├── requirements.txt
├── .env.example
├── templates/                # Jinja2 HTML templates
│   ├── base.html, index.html, upload.html, result.html
│   └── admin/ (login, dashboard, job_form, candidates, candidate_detail)
├── static/
│   ├── css/style.css          # dark "ATS scanner" themed design
│   └── js/main.js             # dropzone + submit UX
└── uploads/                   # uploaded resume files land here
```

---

## 🚀 Run it locally

**1. Install Python 3.10+ and clone/download this folder.**

**2. Create a virtual environment and install dependencies:**
```bash
cd resume-matcher
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

**3. Set up your environment variables:**
```bash
cp .env.example .env
```
Then open `.env` and fill in:
- `ANTHROPIC_API_KEY` — get one at https://console.anthropic.com
- `ADMIN_USERNAME` / `ADMIN_PASSWORD` — your recruiter login
- `SESSION_SECRET` — any long random string (used to sign login cookies)

**4. (Optional) Seed a few sample jobs so the homepage isn't empty:**
```bash
python seed_data.py
```

**5. Run the server:**
```bash
uvicorn main:app --reload
```
Open **http://127.0.0.1:8000** — that's the candidate-facing site.
Open **http://127.0.0.1:8000/admin/login** to log in as a recruiter.

---

## ☁️ Deploying (Render / Railway)

Both work the same way since this is a plain FastAPI app:

1. Push this folder to a GitHub repo.
2. On Render/Railway, create a new **Web Service** from that repo.
3. **Build command:** `pip install -r requirements.txt`
4. **Start command:** `uvicorn main:app --host 0.0.0.0 --port $PORT`
5. Add the environment variables from `.env.example` in the dashboard's
   "Environment" tab (`ANTHROPIC_API_KEY`, `ADMIN_USERNAME`,
   `ADMIN_PASSWORD`, `SESSION_SECRET`, `CLAUDE_MODEL`).
6. Deploy. On first visit, log into `/admin/login` and post your first job
   (or run `python seed_data.py` once via the platform's shell/console).

⚠️ **Note on storage:** SQLite (`data.db`) and uploaded resumes live on disk.
On Render's free tier the disk is **not persistent across deploys** — for a
portfolio demo this is fine, but for real production use, either attach a
persistent disk (Render supports this on paid plans) or swap SQLite for a
hosted Postgres (e.g. via Supabase, which you've already used before) and
resume storage for an S3-compatible bucket.

---

## 🧠 How the AI matching works

Each screening sends **one** request to Claude (`ai_engine.py`) containing
the job title, job description, required skills, and the resume text. Claude
is instructed to return strict JSON with the extracted profile plus a
`match_score`, `matched_skills`, `missing_skills`, and a short `ai_summary`.
That JSON is parsed and saved straight into the `Candidate` row — no separate
extraction + matching calls, so it stays fast and cheap (~1 request per
resume).

You can change the model used via the `CLAUDE_MODEL` env var (default:
`claude-sonnet-5`).

---

## 🔒 Notes on the admin login

This uses a simple single-account username/password login stored in
environment variables — good enough for a portfolio project or a small
internal tool. If you ever turn this into something with multiple recruiters,
you'd want to move to a proper `User` table with hashed passwords instead.
