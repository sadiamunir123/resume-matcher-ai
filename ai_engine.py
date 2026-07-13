"""All calls to the AI model live here: resume extraction + job matching.

Supports two providers, switchable via the AI_PROVIDER env var:
  - AI_PROVIDER=gemini     -> uses Google Gemini (has a free tier, great for testing)
  - AI_PROVIDER=anthropic  -> uses Claude (what this project was originally built for)

Whichever you pick, the rest of the app (main.py, templates) doesn't change at all —
they just call screen_resume() and get the same JSON shape back either way.
"""
import os
import json
import re

PROVIDER = os.getenv("AI_PROVIDER", "gemini").strip().lower()

GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-sonnet-5")

_client = None  # lazily created SDK client (Anthropic or Gemini)


def _strip_json_fences(text: str) -> str:
    text = text.strip()
    text = re.sub(r"^```(json)?", "", text).strip()
    text = re.sub(r"```$", "", text).strip()
    return text


SYSTEM_PROMPT = """You are an expert technical recruiter and resume screening assistant.
You read a candidate's resume text and a job description, then return a single,
strict JSON object (no markdown, no commentary, no code fences) with this exact shape:

{
  "name": string,
  "email": string,
  "phone": string,
  "skills": [string, ...],
  "experience_years": number,
  "education": string,
  "experience_summary": string (2-3 sentences),
  "match_score": number (0-100, how well this resume fits the job),
  "matched_skills": [string, ...] (skills from the job requirements found in the resume),
  "missing_skills": [string, ...] (important skills from the job requirements NOT found in the resume),
  "ai_summary": string (3-4 sentences explaining the score, tailored to this specific job),
  "recommendation": one of "Strong Fit", "Possible Fit", "Not a Fit"
}

Scoring guide: 80-100 Strong Fit, 50-79 Possible Fit, below 50 Not a Fit.
Be honest and specific. If contact info is missing from the resume, return empty strings for it.
Return ONLY the JSON object."""


def _build_user_prompt(resume_text: str, job_title: str, job_description: str, required_skills: str) -> str:
    return f"""JOB TITLE: {job_title}

JOB DESCRIPTION:
{job_description}

REQUIRED SKILLS: {required_skills}

RESUME TEXT:
{resume_text[:12000]}
"""


# ------------------------------------------------------------- Claude backend

def _call_claude(user_prompt: str) -> str:
    from anthropic import Anthropic

    global _client
    if _client is None:
        api_key = os.getenv("ANTHROPIC_API_KEY")
        if not api_key:
            raise RuntimeError("ANTHROPIC_API_KEY is not set. Add it to your .env file.")
        _client = Anthropic(api_key=api_key)

    response = _client.messages.create(
        model=CLAUDE_MODEL,
        max_tokens=1500,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": user_prompt}],
    )
    return "".join(block.text for block in response.content if block.type == "text")


# ------------------------------------------------------------- Gemini backend

def _call_gemini(user_prompt: str) -> str:
    import google.generativeai as genai

    global _client
    if _client is None:
        api_key = os.getenv("GEMINI_API_KEY")
        if not api_key:
            raise RuntimeError("GEMINI_API_KEY is not set. Add it to your .env file.")
        genai.configure(api_key=api_key)
        _client = genai.GenerativeModel(
            model_name=GEMINI_MODEL,
            system_instruction=SYSTEM_PROMPT,
        )

    response = _client.generate_content(
        user_prompt,
        generation_config={"response_mime_type": "application/json"},
    )
    return response.text


# ------------------------------------------------------------------- shared

def screen_resume(resume_text: str, job_title: str, job_description: str, required_skills: str) -> dict:
    """Send resume + job info to the configured AI provider and get back structured screening results."""
    user_prompt = _build_user_prompt(resume_text, job_title, job_description, required_skills)

    if PROVIDER == "gemini":
        raw_text = _call_gemini(user_prompt)
    elif PROVIDER == "anthropic":
        raw_text = _call_claude(user_prompt)
    else:
        raise RuntimeError(
            f"Unknown AI_PROVIDER '{PROVIDER}'. Set it to 'gemini' or 'anthropic' in your .env file."
        )

    cleaned = _strip_json_fences(raw_text)

    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if not match:
            raise ValueError("The AI did not return valid JSON:\n" + raw_text)
        data = json.loads(match.group(0))

    data.setdefault("name", "")
    data.setdefault("email", "")
    data.setdefault("phone", "")
    data.setdefault("skills", [])
    data.setdefault("experience_years", 0)
    data.setdefault("education", "")
    data.setdefault("experience_summary", "")
    data.setdefault("match_score", 0)
    data.setdefault("matched_skills", [])
    data.setdefault("missing_skills", [])
    data.setdefault("ai_summary", "")
    data.setdefault("recommendation", "Possible Fit")

    data["match_score"] = max(0, min(100, int(data["match_score"])))
    return data
