import os
import io
import csv
import datetime
from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI, Request, Depends, UploadFile, File, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, StreamingResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware
from sqlalchemy.orm import Session
from sqlalchemy import func

from database import Base, engine, get_db
from models import Job, Candidate
import resume_parser
import ai_engine

Base.metadata.create_all(bind=engine)

app = FastAPI(title="ResumeMatch AI")

app.add_middleware(
    SessionMiddleware,
    secret_key=os.getenv("SESSION_SECRET", "dev-secret-change-me"),
)

app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")

UPLOAD_DIR = os.path.join(os.path.dirname(__file__), "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "admin123")


def require_admin(request: Request):
    if not request.session.get("is_admin"):
        raise HTTPException(status_code=303, headers={"Location": "/admin/login"})
    return True


# ---------------------------------------------------------------- public site

@app.get("/", response_class=HTMLResponse)
def home(request: Request, db: Session = Depends(get_db)):
    jobs = db.query(Job).filter(Job.is_active == 1).order_by(Job.created_at.desc()).all()
    total_screened = db.query(Candidate).count()
    return templates.TemplateResponse(
        "index.html",
        {"request": request, "jobs": jobs, "total_screened": total_screened},
    )


@app.get("/jobs/{job_id}/apply", response_class=HTMLResponse)
def apply_page(request: Request, job_id: int, db: Session = Depends(get_db)):
    job = db.query(Job).get(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    return templates.TemplateResponse("upload.html", {"request": request, "job": job, "error": None})


@app.post("/jobs/{job_id}/apply", response_class=HTMLResponse)
async def apply_submit(
    request: Request,
    job_id: int,
    resume: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    job = db.query(Job).get(job_id)
    if not job:
        raise HTTPException(404, "Job not found")

    file_bytes = await resume.read()

    if len(file_bytes) > 8 * 1024 * 1024:
        return templates.TemplateResponse(
            "upload.html",
            {"request": request, "job": job, "error": "File is too large (max 8MB)."},
        )

    try:
        resume_text = resume_parser.extract_text(resume.filename, file_bytes)
    except ValueError as e:
        return templates.TemplateResponse(
            "upload.html", {"request": request, "job": job, "error": str(e)}
        )

    if not resume_text or len(resume_text.strip()) < 30:
        return templates.TemplateResponse(
            "upload.html",
            {
                "request": request,
                "job": job,
                "error": "Couldn't read readable text from that file. Try a different PDF/DOCX export.",
            },
        )

    try:
        result = ai_engine.screen_resume(
            resume_text, job.title, job.description, job.required_skills
        )
    except Exception as e:
        return templates.TemplateResponse(
            "upload.html",
            {"request": request, "job": job, "error": f"AI screening failed: {e}"},
        )

    # Save the uploaded file to disk
    safe_name = f"{job_id}_{int(datetime.datetime.utcnow().timestamp())}_{resume.filename}"
    with open(os.path.join(UPLOAD_DIR, safe_name), "wb") as f:
        f.write(file_bytes)

    candidate = Candidate(
        job_id=job.id,
        name=result["name"],
        email=result["email"],
        phone=result["phone"],
        resume_filename=safe_name,
        resume_text=resume_text,
        skills=", ".join(result["skills"]),
        experience_years=result["experience_years"],
        education=result["education"],
        experience_summary=result["experience_summary"],
        match_score=result["match_score"],
        matched_skills=", ".join(result["matched_skills"]),
        missing_skills=", ".join(result["missing_skills"]),
        ai_summary=result["ai_summary"],
        recommendation=result["recommendation"],
    )
    db.add(candidate)
    db.commit()
    db.refresh(candidate)

    return RedirectResponse(url=f"/result/{candidate.id}", status_code=303)


@app.get("/result/{candidate_id}", response_class=HTMLResponse)
def result_page(request: Request, candidate_id: int, db: Session = Depends(get_db)):
    candidate = db.query(Candidate).get(candidate_id)
    if not candidate:
        raise HTTPException(404, "Result not found")
    return templates.TemplateResponse(
        "result.html", {"request": request, "c": candidate, "job": candidate.job}
    )


# ------------------------------------------------------------------- admin

@app.get("/admin/login", response_class=HTMLResponse)
def admin_login_page(request: Request):
    if request.session.get("is_admin"):
        return RedirectResponse("/admin/dashboard")
    return templates.TemplateResponse("admin/login.html", {"request": request, "error": None})


@app.post("/admin/login", response_class=HTMLResponse)
def admin_login_submit(request: Request, username: str = Form(...), password: str = Form(...)):
    if username == ADMIN_USERNAME and password == ADMIN_PASSWORD:
        request.session["is_admin"] = True
        return RedirectResponse("/admin/dashboard", status_code=303)
    return templates.TemplateResponse(
        "admin/login.html", {"request": request, "error": "Invalid username or password."}
    )


@app.get("/admin/logout")
def admin_logout(request: Request):
    request.session.clear()
    return RedirectResponse("/")


@app.get("/admin/dashboard", response_class=HTMLResponse)
def admin_dashboard(request: Request, db: Session = Depends(get_db), _=Depends(require_admin)):
    jobs = db.query(Job).order_by(Job.created_at.desc()).all()
    total_candidates = db.query(Candidate).count()
    avg_score = db.query(func.avg(Candidate.match_score)).scalar() or 0
    strong_fits = db.query(Candidate).filter(Candidate.recommendation == "Strong Fit").count()
    recent = db.query(Candidate).order_by(Candidate.created_at.desc()).limit(8).all()

    return templates.TemplateResponse(
        "admin/dashboard.html",
        {
            "request": request,
            "jobs": jobs,
            "total_candidates": total_candidates,
            "avg_score": round(avg_score, 1),
            "strong_fits": strong_fits,
            "recent": recent,
        },
    )


@app.get("/admin/jobs/new", response_class=HTMLResponse)
def admin_job_new(request: Request, _=Depends(require_admin)):
    return templates.TemplateResponse("admin/job_form.html", {"request": request, "job": None})


@app.post("/admin/jobs/new")
def admin_job_create(
    request: Request,
    title: str = Form(...),
    department: str = Form(""),
    location: str = Form(""),
    employment_type: str = Form("Full-time"),
    min_experience: int = Form(0),
    description: str = Form(...),
    required_skills: str = Form(""),
    db: Session = Depends(get_db),
    _=Depends(require_admin),
):
    job = Job(
        title=title,
        department=department,
        location=location,
        employment_type=employment_type,
        min_experience=min_experience,
        description=description,
        required_skills=required_skills,
    )
    db.add(job)
    db.commit()
    return RedirectResponse("/admin/dashboard", status_code=303)


@app.get("/admin/jobs/{job_id}/edit", response_class=HTMLResponse)
def admin_job_edit_page(request: Request, job_id: int, db: Session = Depends(get_db), _=Depends(require_admin)):
    job = db.query(Job).get(job_id)
    if not job:
        raise HTTPException(404)
    return templates.TemplateResponse("admin/job_form.html", {"request": request, "job": job})


@app.post("/admin/jobs/{job_id}/edit")
def admin_job_edit_submit(
    request: Request,
    job_id: int,
    title: str = Form(...),
    department: str = Form(""),
    location: str = Form(""),
    employment_type: str = Form("Full-time"),
    min_experience: int = Form(0),
    description: str = Form(...),
    required_skills: str = Form(""),
    is_active: str = Form(None),
    db: Session = Depends(get_db),
    _=Depends(require_admin),
):
    job = db.query(Job).get(job_id)
    if not job:
        raise HTTPException(404)
    job.title = title
    job.department = department
    job.location = location
    job.employment_type = employment_type
    job.min_experience = min_experience
    job.description = description
    job.required_skills = required_skills
    job.is_active = 1 if is_active else 0
    db.commit()
    return RedirectResponse("/admin/dashboard", status_code=303)


@app.post("/admin/jobs/{job_id}/delete")
def admin_job_delete(job_id: int, db: Session = Depends(get_db), _=Depends(require_admin)):
    job = db.query(Job).get(job_id)
    if job:
        db.delete(job)
        db.commit()
    return RedirectResponse("/admin/dashboard", status_code=303)


@app.get("/admin/jobs/{job_id}/candidates", response_class=HTMLResponse)
def admin_job_candidates(request: Request, job_id: int, db: Session = Depends(get_db), _=Depends(require_admin)):
    job = db.query(Job).get(job_id)
    if not job:
        raise HTTPException(404)
    candidates = (
        db.query(Candidate)
        .filter(Candidate.job_id == job_id)
        .order_by(Candidate.match_score.desc())
        .all()
    )
    return templates.TemplateResponse(
        "admin/candidates.html", {"request": request, "job": job, "candidates": candidates}
    )


@app.get("/admin/candidates/{candidate_id}", response_class=HTMLResponse)
def admin_candidate_detail(request: Request, candidate_id: int, db: Session = Depends(get_db), _=Depends(require_admin)):
    candidate = db.query(Candidate).get(candidate_id)
    if not candidate:
        raise HTTPException(404)
    return templates.TemplateResponse(
        "admin/candidate_detail.html", {"request": request, "c": candidate, "job": candidate.job}
    )


@app.post("/admin/candidates/{candidate_id}/status")
def admin_candidate_status(candidate_id: int, status: str = Form(...), db: Session = Depends(get_db), _=Depends(require_admin)):
    candidate = db.query(Candidate).get(candidate_id)
    if candidate:
        candidate.status = status
        db.commit()
    return RedirectResponse(f"/admin/candidates/{candidate_id}", status_code=303)


@app.post("/admin/candidates/{candidate_id}/delete")
def admin_candidate_delete(candidate_id: int, db: Session = Depends(get_db), _=Depends(require_admin)):
    candidate = db.query(Candidate).get(candidate_id)
    job_id = candidate.job_id if candidate else None
    if candidate:
        db.delete(candidate)
        db.commit()
    return RedirectResponse(f"/admin/jobs/{job_id}/candidates" if job_id else "/admin/dashboard", status_code=303)


@app.get("/uploads/{filename}")
def download_resume(filename: str, request: Request, _=Depends(require_admin)):
    path = os.path.join(UPLOAD_DIR, filename)
    if not os.path.isfile(path):
        raise HTTPException(404, "File not found")
    return FileResponse(path, filename=filename)


@app.get("/admin/jobs/{job_id}/export.csv")
def admin_export_csv(job_id: int, db: Session = Depends(get_db), _=Depends(require_admin)):
    job = db.query(Job).get(job_id)
    if not job:
        raise HTTPException(404)
    candidates = (
        db.query(Candidate)
        .filter(Candidate.job_id == job_id)
        .order_by(Candidate.match_score.desc())
        .all()
    )

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        ["Name", "Email", "Phone", "Match Score", "Recommendation", "Status",
         "Experience (yrs)", "Matched Skills", "Missing Skills", "Applied On"]
    )
    for c in candidates:
        writer.writerow(
            [c.name, c.email, c.phone, c.match_score, c.recommendation, c.status,
             c.experience_years, c.matched_skills, c.missing_skills,
             c.created_at.strftime("%Y-%m-%d")]
        )
    buffer.seek(0)
    filename = f"{job.title.replace(' ', '_')}_candidates.csv"
    return StreamingResponse(
        buffer,
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("PORT", 8000))
    uvicorn.run("main:app", host="0.0.0.0", port=port, reload=True)
