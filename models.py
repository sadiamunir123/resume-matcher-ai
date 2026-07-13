"""ORM models: Job postings and Candidate screening results."""
import datetime
from sqlalchemy import Column, Integer, String, Text, Float, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from database import Base


class Job(Base):
    __tablename__ = "jobs"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(200), nullable=False)
    department = Column(String(120), default="")
    location = Column(String(120), default="")
    employment_type = Column(String(60), default="Full-time")
    min_experience = Column(Integer, default=0)
    description = Column(Text, nullable=False)
    required_skills = Column(Text, default="")  # comma separated
    is_active = Column(Integer, default=1)  # 1 = open, 0 = closed
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    candidates = relationship(
        "Candidate", back_populates="job", cascade="all, delete-orphan"
    )


class Candidate(Base):
    __tablename__ = "candidates"

    id = Column(Integer, primary_key=True, index=True)
    job_id = Column(Integer, ForeignKey("jobs.id"), nullable=False)

    # Contact / identity (as extracted by AI, editable fallback)
    name = Column(String(200), default="")
    email = Column(String(200), default="")
    phone = Column(String(60), default="")

    resume_filename = Column(String(300), default="")
    resume_text = Column(Text, default="")

    # AI extracted fields
    skills = Column(Text, default="")             # comma separated, all skills found
    experience_years = Column(Float, default=0)
    education = Column(Text, default="")
    experience_summary = Column(Text, default="")

    # AI matching results
    match_score = Column(Integer, default=0)       # 0-100
    matched_skills = Column(Text, default="")       # comma separated
    missing_skills = Column(Text, default="")       # comma separated
    ai_summary = Column(Text, default="")
    recommendation = Column(String(40), default="") # Strong Fit / Possible Fit / Not a Fit

    status = Column(String(40), default="New")     # New / Shortlisted / Rejected / Hired
    created_at = Column(DateTime, default=datetime.datetime.utcnow)

    job = relationship("Job", back_populates="candidates")
