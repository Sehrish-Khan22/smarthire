
import json
import os
import re
from typing import List
from pydantic import BaseModel, Field
from google import genai
from google.genai import types
from groq import Groq


class ResumeAnalysis(BaseModel):
    candidate_name: str = Field(description="Candidate full name or 'Not specified'")
    extracted_skills: List[str] = Field(description="Key technical and soft skills found in the resume")
    estimated_experience_years: float = Field(description="Estimated years of relevant experience")
    match_score: int = Field(description="Match score from 0 to 100 against the job requirements")
    summary: str = Field(description="Brief 2-3 sentence evaluation of candidate fit")
    interview_questions: List[str] = Field(description="3 to 5 tailored interview questions for this candidate")
    resume_feedback: List[str] = Field(description="3 to 4 actionable suggestions to improve the resume for this role")


def _build_prompt(
    job_title: str,
    job_description: str,
    required_skills: str,
    min_experience: int,
    resume_text: str,
    experience_level: str = "",
) -> str:
    return f"""
You are an expert technical recruiter and career coach. Analyze the applicant's resume against the job posting below.

JOB DETAILS:
- Title: {job_title}
- Experience Level: {experience_level}
- Required Skills: {required_skills}
- Minimum Experience: {min_experience} year(s)
- Description: {job_description}

APPLICANT RESUME TEXT:
{(resume_text or "")[:12000]}

Return accurate, fair, and practical evaluation details matching the required structure.
""".strip()


def _analyze_with_gemini(prompt: str, api_key: str) -> ResumeAnalysis:
    client = genai.Client(api_key=api_key)
    model_name = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
    response = client.models.generate_content(
        model=model_name,
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=ResumeAnalysis,
            temperature=0.2,
        ),
    )
    if response.parsed:
        return response.parsed
    data = json.loads(response.text)
    return ResumeAnalysis(**data)


def _analyze_with_groq(prompt: str, api_key: str) -> ResumeAnalysis:
    client = Groq(api_key=api_key)
    schema_json = json.dumps(ResumeAnalysis.model_json_schema())
    completion = client.chat.completions.create(
        model=os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"),
        messages=[
            {
                "role": "system",
                "content": (
                    "You are a precise hiring assistant. Respond ONLY with valid JSON "
                    f"matching this schema: {schema_json}"
                ),
            },
            {"role": "user", "content": prompt},
        ],
        response_format={"type": "json_object"},
        temperature=0.2,
    )
    content = completion.choices[0].message.content
    data = json.loads(content)
    return ResumeAnalysis(**data)


def _local_fallback_analysis(
    job_title: str,
    required_skills: str,
    min_experience: int,
    resume_text: str,
) -> dict:
    resume_lower = (resume_text or "").lower()
    skills_list = [s.strip() for s in (required_skills or "").split(",") if s.strip()]
    matched = [s for s in skills_list if s.lower() in resume_lower]
    score = int((len(matched) / len(skills_list)) * 100) if skills_list else 50
    score = max(10, min(95, score))

    missing = [s for s in skills_list if s.lower() not in resume_lower]
    summary = (
        f"Fallback evaluation for {job_title} (min {min_experience} yr(s)): matched "
        f"{len(matched)} of {len(skills_list) or 1} listed skill(s)."
    )
    questions = [
        f"Can you walk through a project where you used {matched[0] if matched else job_title}?",
        f"How do your {min_experience}+ years of experience align with the {job_title} role?",
        "Which part of your recent work are you most proud of, and why?",
    ]
    feedback = [f"Highlight hands-on experience with: {', '.join(missing)}."] if missing else []
    feedback.append("Quantify impact and outcomes in your recent role bullet points.")

    return {
        "candidate_name": "Not specified",
        "extracted_skills": matched,
        "estimated_experience_years": float(min_experience or 0),
        "match_score": score,
        "summary": summary,
        "interview_questions": questions,
        "resume_feedback": feedback,
        "provider": "Local Fallback",
    }


def analyze_resume(
    job_title: str = "",
    job_description: str = "",
    required_skills: str = "",
    min_experience: int = 0,
    experience_level: str = "",
    resume_text: str = "",
    **kwargs,
) -> dict:
    prompt = _build_prompt(
        job_title=job_title,
        job_description=job_description,
        required_skills=required_skills,
        min_experience=min_experience,
        resume_text=resume_text,
        experience_level=experience_level,
    )

    errors = []

    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    if gemini_key:
        try:
            result = _analyze_with_gemini(prompt, gemini_key)
            payload = result.model_dump()
            payload["provider"] = "Google Gemini"
            payload["match_score"] = max(0, min(100, int(payload["match_score"])))
            return payload
        except Exception as exc:
            errors.append(f"Gemini error: {exc}")

    groq_key = os.getenv("GROQ_API_KEY", "").strip()
    if groq_key:
        try:
            result = _analyze_with_groq(prompt, groq_key)
            payload = result.model_dump()
            payload["provider"] = "Groq"
            payload["match_score"] = max(0, min(100, int(payload["match_score"])))
            return payload
        except Exception as exc:
            errors.append(f"Groq error: {exc}")

    return _local_fallback_analysis(
        job_title=job_title,
        required_skills=required_skills,
        min_experience=min_experience,
        resume_text=resume_text,
    )


def _extract_json_object(text: str) -> dict:
    if not text:
        return {"technical": [], "behavioral": []}
    cleaned = re.sub(r"```(?:json)?|```", "", text).strip()
    try:
        data = json.loads(cleaned)
        if isinstance(data, dict):
            return {
                "technical": [str(x).strip() for x in data.get("technical", []) if str(x).strip()],
                "behavioral": [str(x).strip() for x in data.get("behavioral", []) if str(x).strip()],
            }
    except Exception:
        pass
    return {"technical": [], "behavioral": [cleaned]}


def generate_interview_questions(
    job_title: str,
    job_description: str = "",
    required_skills: str = "",
    resume_text: str = "",
    ai_summary: str = "",
) -> dict:
    prompt = f"""
You are a senior technical recruiter. Generate tailored interview questions for a shortlisted applicant.

Job Title: {job_title}
Required Skills: {required_skills}
Job Description: {job_description}
AI Resume Summary: {ai_summary}
Resume Excerpt: {(resume_text or "")[:2500]}

Return STRICT JSON only in this exact schema:
{{
  "technical": [
    "question 1",
    "question 2",
    "question 3",
    "question 4",
    "question 5"
  ],
  "behavioral": [
    "question 1",
    "question 2",
    "question 3"
  ]
}}
""".strip()

    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    if gemini_key:
        try:
            client = genai.Client(api_key=gemini_key)
            resp = client.models.generate_content(
                model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
                contents=prompt,
            )
            parsed = _extract_json_object(getattr(resp, "text", "") or "")
            if parsed["technical"] or parsed["behavioral"]:
                return parsed
        except Exception:
            pass

    groq_key = os.getenv("GROQ_API_KEY", "").strip()
    if groq_key:
        try:
            client = Groq(api_key=groq_key)
            completion = client.chat.completions.create(
                model=os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"),
                messages=[{"role": "user", "content": prompt}],
                temperature=0.4,
            )
            content = completion.choices[0].message.content or ""
            parsed = _extract_json_object(content)
            if parsed["technical"] or parsed["behavioral"]:
                return parsed
        except Exception:
            pass

    skills_label = required_skills or job_title or "the core stack"
    return {
        "technical": [
            f"Walk through a project where you applied {skills_label} under real constraints.",
            f"How do you debug production issues in a {job_title or 'role'} stack?",
            "Which trade-offs did you make in your most recent system design?",
            "How do you verify data integrity and handle edge cases in your code?",
            "What automated tests or checks do you run before shipping?",
        ],
        "behavioral": [
            "Tell me about a time you disagreed with a teammate on technical direction.",
            "Describe a deadline crunch where scope changed mid-sprint.",
            "What feedback improved your engineering habits the most?",
        ],
    }