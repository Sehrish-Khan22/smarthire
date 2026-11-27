import json
import os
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


def _build_prompt(job_title: str, job_description: str, required_skills: str, min_experience: int, resume_text: str) -> str:
    return f"""
You are an expert technical recruiter and career coach. Analyze the applicant's resume against the job posting below.

JOB DETAILS:
- Title: {job_title}
- Required Skills: {required_skills}
- Minimum Experience: {min_experience} year(s)
- Description: {job_description}

APPLICANT RESUME TEXT:
{resume_text[:12000]}

Return accurate, fair, and practical evaluation details matching the required structure.
"""


def _analyze_with_gemini(prompt: str, api_key: str) -> ResumeAnalysis:
    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(
        model="gemini-3.8-flash",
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
        model="llama-3.3-70b-versatile",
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

def analyze_resume(
    job_title: str = "",
    job_description: str = "",
    required_skills: str = "",
    min_experience: int = 0,
    experience_level: str = "",
    resume_text: str = "",
    **kwargs,
) -> dict:
    prompt = (
        f"Job Title: {job_title}\n"
        f"Job Description: {job_description}\n"
        f"Experience Level: {experience_level}\n"
        f"Required Skills: {required_skills}\n"
        f"Minimum Experience (years): {min_experience}\n\n"
        f"Resume Text:\n{resume_text[:12000]}"
    )

    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    if gemini_key:
        try:
            result = _analyze_with_gemini(prompt, gemini_key)
            payload = result.model_dump()
            payload["provider"] = "Gemini"
            return payload
        except Exception as exc:
            gemini_err = str(exc)
    else:
        gemini_err = "GEMINI_API_KEY not set"

    groq_key = os.getenv("GROQ_API_KEY", "").strip()
    if groq_key:
        try:
            result = _analyze_with_groq(prompt, groq_key)
            payload = result.model_dump()
            payload["provider"] = "Groq"
            return payload
        except Exception as exc:
            groq_err = str(exc)
    else:
        groq_err = "GROQ_API_KEY not set"

    if "_local_fallback_analysis" in globals():
        return _local_fallback_analysis(
            job_title=job_title,
            required_skills=required_skills,
            min_experience=min_experience,
            resume_text=resume_text,
        )

    raise RuntimeError(
        f"Set GEMINI_API_KEY or GROQ_API_KEY in your environment. "
        f"Gemini error: {gemini_err} | Groq error: {groq_err}"
    )


def _local_fallback_analysis(
    job_title: str,
    required_skills: str,
    min_experience: int,
    resume_text: str,
) -> dict:
    resume_lower = resume_text.lower()
    skills_list = [s.strip() for s in required_skills.split(",") if s.strip()]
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
    feedback = (
        [f"Highlight hands-on experience with: {', '.join(missing)}." for _ in [0] if missing]
        + ["Quantify impact and outcomes in your recent role bullet points."]
    )

    return {
        "candidate_name": "Not specified",
        "extracted_skills": matched,
        "estimated_experience_years": float(min_experience),
        "match_score": score,
        "summary": summary,
        "interview_questions": questions,
        "resume_feedback": feedback,
        "provider": "Local Fallback",
    }
    prompt = _build_prompt(
        job_title=job_title,
        job_description=job_description,
        required_skills=required_skills,
        min_experience=min_experience,
        resume_text=resume_text,
    )

    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
    groq_key = os.environ.get("GROQ_API_KEY", "").strip()

    errors = []

    if gemini_key:
        try:
            result = _analyze_with_gemini(prompt, gemini_key)
            payload = result.model_dump()
            payload["provider"] = "Google Gemini"
            payload["match_score"] = max(0, min(100, int(payload["match_score"])))
            return payload
        except Exception as exc:
            errors.append(f"Gemini error: {exc}")

    if groq_key:
        try:
            result = _analyze_with_groq(prompt, groq_key)
            payload = result.model_dump()
            payload["provider"] = "Groq"
            payload["match_score"] = max(0, min(100, int(payload["match_score"])))
            return payload
        except Exception as exc:
            errors.append(f"Groq error: {exc}")

    raise RuntimeError(
        "AI analysis unavailable. Set GEMINI_API_KEY or GROQ_API_KEY in your environment. "
        + (" | ".join(errors) if errors else "")
    )