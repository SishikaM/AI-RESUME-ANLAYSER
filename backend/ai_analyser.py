"""
ai_analyser.py
--------------
Connects to the Google Gemini API to analyse extracted resume text
against a provided job description and return validated structured JSON.
"""

import json
import os
import re
from pathlib import Path
from typing import Any, Dict, List

from dotenv import load_dotenv
from google import genai
from google.genai import types

# Load environment variables from the project root .env file
PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env", override=True)

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash"

# Expected schema keys and their default values
STRING_FIELDS = (
    "candidate_name",
    "email",
    "phone",
    "summary",
    "ats_evaluation",
    "relevant_experience",
)
INT_FIELDS = ("ats_score", "job_match_percentage")
LIST_FIELDS = (
    "technical_skills",
    "soft_skills",
    "matching_skills",
    "missing_skills",
    "matching_keywords",
    "missing_keywords",
    "strengths",
    "weaknesses",
    "recommendations",
)


class AIAnalysisError(Exception):
    """Raised when the Gemini API call fails or returns invalid data."""


def is_api_key_configured() -> bool:
    """Return True if a non-placeholder GEMINI_API_KEY is present in the environment."""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    return bool(api_key) and api_key != ""


def build_analysis_prompt(resume_text: str, job_description: str) -> str:
    """
    Build a clear, structured prompt for Gemini containing:
    1. Extracted resume text
    2. Job description
    3. Strict JSON output and honesty instructions
    """
    return f"""
You are a Senior Technical Recruiter, Career Coach, and Applicant Tracking System (ATS) Specialist.
Analyse the following candidate resume against the target job description.

CRITICAL RULES:
1. Return ONLY a valid JSON object matching the exact schema below. Do not include markdown fences or extra text.
2. NEVER invent, guess, or fabricate candidate details (such as name, email, phone number, companies, or skills not in the resume).
   If candidate_name, email, or phone is not found in the resume, set that field to "Not provided".
3. Both "ats_score" and "job_match_percentage" are ESTIMATED compatibility scores (0 to 100) based on text alignment, keywords, skills, and experience relevance.
   In "ats_evaluation", clearly state that this is an estimated compatibility score for guidance and does not represent an actual employer's ATS decision.
4. Keep "summary" concise (2-4 sentences), grounded strictly in the resume.
5. Keep "relevant_experience" concise (2-3 sentences) comparing the candidate's work/project history to the job requirements.
6. Provide specific, actionable items in "strengths", "weaknesses", and "recommendations" (3 to 6 bullet items each).

REQUIRED JSON SCHEMA:
{{
  "candidate_name": "",
  "email": "",
  "phone": "",
  "summary": "",
  "ats_score": 0,
  "ats_evaluation": "",
  "technical_skills": [],
  "soft_skills": [],
  "matching_skills": [],
  "missing_skills": [],
  "matching_keywords": [],
  "missing_keywords": [],
  "relevant_experience": "",
  "strengths": [],
  "weaknesses": [],
  "recommendations": [],
  "job_match_percentage": 0
}}

--- EXTRACTED RESUME TEXT ---
{resume_text[:18000]}

--- TARGET JOB DESCRIPTION ---
{job_description[:8000]}
""".strip()


def _strip_code_fences(raw_text: str) -> str:
    """Remove optional ```json ... ``` markdown wrappers from model output."""
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def _normalize_score(value: Any) -> int:
    """Convert a score value into a safe integer clamped between 0 and 100."""
    try:
        numeric = int(round(float(value)))
    except (TypeError, ValueError):
        return 0
    return max(0, min(100, numeric))


def _normalize_string_list(value: Any) -> List[str]:
    """Ensure a field is a clean list of non-empty strings."""
    if not isinstance(value, list):
        return []
    result: List[str] = []
    for item in value:
        text = str(item).strip()
        if text:
            result.append(text)
    return result


def validate_analysis_result(raw_payload: Any) -> Dict[str, Any]:
    """
    Validate and normalize the JSON returned by Gemini (or submitted for PDF export).
    Ensures every expected field exists with the proper data type.
    """
    if isinstance(raw_payload, str):
        cleaned = _strip_code_fences(raw_payload)
        try:
            data = json.loads(cleaned)
        except json.JSONDecodeError as exc:
            raise AIAnalysisError(
                "The AI returned an invalid response format. Please try analysing again."
            ) from exc
    elif isinstance(raw_payload, dict):
        data = raw_payload
    else:
        raise AIAnalysisError("Invalid analysis data structure.")

    if not isinstance(data, dict):
        raise AIAnalysisError("Analysis response must be a JSON object.")

    validated: Dict[str, Any] = {}

    for field in STRING_FIELDS:
        raw_val = data.get(field, "")
        text_val = str(raw_val).strip() if raw_val is not None else ""
        if field in ("candidate_name", "email", "phone") and not text_val:
            text_val = "Not provided"
        validated[field] = text_val

    for field in INT_FIELDS:
        validated[field] = _normalize_score(data.get(field, 0))

    for field in LIST_FIELDS:
        validated[field] = _normalize_string_list(data.get(field, []))

    # Provide a safe fallback evaluation note if the model left it blank
    if not validated["ats_evaluation"]:
        validated["ats_evaluation"] = (
            f"Estimated compatibility score of {validated['ats_score']}/100 based on "
            "resume structure, skills alignment, and job keyword coverage. "
            "This is an AI estimate for guidance only, not an actual employer ATS decision."
        )

    if not validated["relevant_experience"]:
        validated["relevant_experience"] = (
            "Review the matching and missing skills alongside your work and project "
            "descriptions to strengthen alignment with the target role."
        )

    return validated


def analyse_resume(resume_text: str, job_description: str) -> Dict[str, Any]:
    """
    Send the resume text and job description to the Google Gemini API
    and return a validated analysis dictionary.
    """
    if not is_api_key_configured():
        raise AIAnalysisError(
            "Gemini API key is not configured. Please add GEMINI_API_KEY to your .env file."
        )

    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    model_name = os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL
    prompt = build_analysis_prompt(resume_text, job_description)

    try:
        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(
            model=model_name,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.2,
            ),
        )
    except Exception as exc:
        error_msg = str(exc)
        if "API_KEY_INVALID" in error_msg or "API key not valid" in error_msg:
            raise AIAnalysisError(
                "Your Gemini API key appears invalid. Please check GEMINI_API_KEY in .env."
            ) from exc
        if "RESOURCE_EXHAUSTED" in error_msg or "429" in error_msg:
            raise AIAnalysisError(
                "Gemini API rate limit or quota reached. Please wait a moment and try again."
            ) from exc
        raise AIAnalysisError(
            f"Failed to communicate with Gemini API: {error_msg}"
        ) from exc

    response_text = getattr(response, "text", None)
    if not response_text:
        raise AIAnalysisError(
            "Gemini API returned an empty response. Please try again."
        )

    return validate_analysis_result(response_text)
