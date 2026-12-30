"""Calls the provider chain with retries and normalises the JSON answers (FR-05, FR-06, FR-09, FR-10, FR-15)."""

import json
import logging
import re
import time

from flask import current_app

from . import prompts
from .providers import GeminiProvider, LLMResponse, ProviderError, build_provider, provider_chain

logger = logging.getLogger(__name__)

_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.MULTILINE)


class AIUnavailableError(RuntimeError):
    """No provider produced a usable answer; the work is saved as pending and retried later."""


def extract_json(text: str) -> dict:
    cleaned = _FENCE.sub("", text or "").strip()
    try:
        value = json.loads(cleaned)
    except json.JSONDecodeError:
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start == -1 or end <= start:
            raise AIUnavailableError("The AI answer contained no JSON") from None
        try:
            value = json.loads(cleaned[start : end + 1])
        except json.JSONDecodeError as exc:
            raise AIUnavailableError("The AI answer was not valid JSON") from exc
    if not isinstance(value, dict):
        raise AIUnavailableError("The AI answer was not a JSON object")
    return value


def call_ai(system_prompt: str, user_prompt: str) -> tuple[dict, LLMResponse]:
    """Try each provider; retry rate limits with back-off, then switch to the fallback."""
    config = current_app.config
    errors: list[str] = []
    for provider in provider_chain(config):
        for attempt in range(config["AI_MAX_RETRIES"] + 1):
            try:
                response = provider.generate_json(system_prompt, user_prompt)
                return extract_json(response.text), response
            except ProviderError as exc:
                errors.append(f"{provider.name}: {exc}")
                logger.warning("AI call failed (%s, attempt %s): %s", provider.name, attempt + 1, exc)
                if not exc.retryable or attempt == config["AI_MAX_RETRIES"]:
                    break
                time.sleep(min(2 ** attempt, 8))
            except AIUnavailableError as exc:
                errors.append(f"{provider.name}: {exc}")
                break
    raise AIUnavailableError("; ".join(errors) or "No AI provider is configured")


def _str_list(value) -> list[str]:
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    if isinstance(value, str) and value.strip():
        return [p.strip() for p in value.split(",") if p.strip()]
    return []


def _items(value) -> list[dict]:
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def parse_resume(resume_text: str) -> tuple[dict, LLMResponse]:
    data, response = call_ai(prompts.PARSE_SYSTEM, prompts.parse_prompt(resume_text))
    try:
        years = max(0.0, min(60.0, float(data.get("total_experience_years") or 0)))
    except (TypeError, ValueError):
        years = 0.0
    parsed = {
        "name": (str(data.get("name")).strip() or None) if data.get("name") else None,
        "email": (str(data.get("email")).strip() or None) if data.get("email") else None,
        "phone": (str(data.get("phone")).strip() or None) if data.get("phone") else None,
        "skills": _str_list(data.get("skills")),
        "education": _items(data.get("education")),
        "experience": _items(data.get("experience")),
        "projects": _items(data.get("projects")),
        "total_experience_years": years,
    }
    return parsed, response


def score_candidate(resume_text: str, job: dict, skills: list[str]) -> tuple[dict, LLMResponse]:
    data, response = call_ai(prompts.SCORE_SYSTEM, prompts.score_prompt(resume_text, job, skills))
    try:
        score = float(data.get("score", 0))
    except (TypeError, ValueError):
        score = 0.0
    justification = str(data.get("justification") or data.get("summary") or "").strip()
    if not justification:
        # NFR-06: never store a score without a written justification.
        raise AIUnavailableError("The AI gave a score without a justification")
    verdict = str(data.get("experience_verdict") or "").strip().lower() or None
    return (
        {
            "score": round(max(0.0, min(100.0, score)), 1),
            "justification": justification,
            "matched_skills": _str_list(data.get("matched_skills")),
            "missing_skills": _str_list(data.get("missing_skills")),
            "experience_verdict": verdict,
        },
        response,
    )


def generate_questions(job_title: str, justification: str, matched: list[str], missing: list[str],
                       resume_text: str) -> tuple[list[dict], LLMResponse]:
    data, response = call_ai(
        prompts.QUESTIONS_SYSTEM,
        prompts.questions_prompt(job_title, justification, matched, missing, resume_text),
    )
    questions = []
    for item in _items(data.get("questions")):
        text = str(item.get("question") or "").strip()
        if not text:
            continue
        category = "Behavioral" if str(item.get("category", "")).lower().startswith("behav") else "Technical"
        questions.append({"category": category, "question": text,
                          "rationale": str(item.get("rationale") or "").strip() or None})
    if not questions:
        raise AIUnavailableError("The AI returned no interview questions")
    return questions, response


def generate_feedback(resume_text: str, job: dict, missing: list[str]) -> tuple[dict, LLMResponse]:
    data, response = call_ai(prompts.FEEDBACK_SYSTEM, prompts.feedback_prompt(resume_text, job, missing))
    result = {"strengths": _str_list(data.get("strengths")), "improvements": _str_list(data.get("improvements"))}
    if not result["strengths"] and not result["improvements"]:
        raise AIUnavailableError("The AI returned no feedback")
    return result, response


def ocr_pdf_with_gemini(pdf_bytes: bytes) -> tuple[str, LLMResponse]:
    """OCR a scanned PDF with Gemini, retrying rate limits. Groq cannot read PDFs, so on
    failure the caller falls back to Tesseract on the server (services/ocr.py)."""
    config = current_app.config
    names = [n.strip().lower() for n in (config["AI_PRIMARY"], config["AI_FALLBACK"]) if n]
    if "gemini" not in names:
        raise AIUnavailableError("Gemini is not configured as an AI provider")
    provider = build_provider("gemini", config)
    assert isinstance(provider, GeminiProvider)
    errors: list[str] = []
    for attempt in range(config["AI_MAX_RETRIES"] + 1):
        try:
            response = provider.transcribe_pdf(pdf_bytes, prompts.OCR_PROMPT)
            text = _FENCE.sub("", response.text or "").strip()
            return text, response
        except ProviderError as exc:
            errors.append(f"gemini OCR: {exc}")
            logger.warning("Gemini OCR failed (attempt %s): %s", attempt + 1, exc)
            if not exc.retryable or attempt == config["AI_MAX_RETRIES"]:
                break
            time.sleep(min(2 ** attempt, 8))
    raise AIUnavailableError("; ".join(errors))
