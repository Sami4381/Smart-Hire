"""AI providers: Google Gemini (primary), Groq (fallback) and Ollama (offline). All are free tiers.

Each provider returns the raw JSON text produced by the model. `requests` honours the
http(s)_proxy environment variables, which PythonAnywhere free accounts need.
"""

from dataclasses import dataclass

import base64

import requests


class ProviderError(Exception):
    """A provider failed. retryable=True for rate limits, timeouts and server errors."""

    def __init__(self, message: str, retryable: bool = True) -> None:
        super().__init__(message)
        self.retryable = retryable


@dataclass
class LLMResponse:
    text: str
    provider: str
    model: str


def _post(url: str, payload: dict, headers: dict, timeout: float, name: str) -> dict:
    try:
        resp = requests.post(url, json=payload, headers=headers, timeout=timeout)
    except requests.Timeout as exc:
        raise ProviderError(f"{name} timed out") from exc
    except requests.RequestException as exc:
        raise ProviderError(f"{name} could not be reached: {exc.__class__.__name__}") from exc
    if resp.status_code == 429 or resp.status_code >= 500:
        # Free-tier rate limit or provider outage: worth retrying / switching (FR-15, NFR-05).
        raise ProviderError(f"{name} returned {resp.status_code}")
    if resp.status_code >= 400:
        raise ProviderError(f"{name} rejected the request ({resp.status_code}): {resp.text[:200]}", retryable=False)
    try:
        return resp.json()
    except ValueError as exc:
        raise ProviderError(f"{name} returned an unreadable response") from exc


class GeminiProvider:
    name = "gemini"

    def __init__(self, api_key: str, model: str, timeout: float) -> None:
        self.api_key, self.model, self.timeout = api_key, model, timeout

    def generate_json(self, system_prompt: str, user_prompt: str) -> LLMResponse:
        if not self.api_key:
            raise ProviderError("GEMINI_API_KEY is not set", retryable=False)
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"},
        }
        data = _post(url, payload, {"x-goog-api-key": self.api_key}, self.timeout, self.name)
        try:
            text = data["candidates"][0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError("gemini returned no answer") from exc
        return LLMResponse(text, self.name, self.model)


    def transcribe_pdf(self, pdf_bytes: bytes, prompt: str) -> LLMResponse:
        """OCR: Gemini reads the PDF itself (including scanned pages) and returns plain text."""
        if not self.api_key:
            raise ProviderError("GEMINI_API_KEY is not set", retryable=False)
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        payload = {
            "contents": [{"role": "user", "parts": [
                {"inline_data": {"mime_type": "application/pdf",
                                 "data": base64.b64encode(pdf_bytes).decode("ascii")}},
                {"text": prompt},
            ]}],
            "generationConfig": {"temperature": 0},
        }
        data = _post(url, payload, {"x-goog-api-key": self.api_key}, max(self.timeout, 60), self.name)
        try:
            parts = data["candidates"][0]["content"].get("parts", [])
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError("gemini returned no answer") from exc
        text = "".join(p.get("text", "") for p in parts if isinstance(p, dict))
        return LLMResponse(text, self.name, self.model)


class GroqProvider:
    name = "groq"

    def __init__(self, api_key: str, model: str, timeout: float) -> None:
        self.api_key, self.model, self.timeout = api_key, model, timeout

    def generate_json(self, system_prompt: str, user_prompt: str) -> LLMResponse:
        if not self.api_key:
            raise ProviderError("GROQ_API_KEY is not set", retryable=False)
        payload = {
            "model": self.model,
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        data = _post(
            "https://api.groq.com/openai/v1/chat/completions",
            payload,
            {"Authorization": f"Bearer {self.api_key}"},
            self.timeout,
            self.name,
        )
        try:
            text = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError("groq returned no answer") from exc
        return LLMResponse(text, self.name, self.model)


class OllamaProvider:
    """Runs a local model with `ollama serve`, for offline demos."""

    name = "ollama"

    def __init__(self, base_url: str, model: str, timeout: float = 120) -> None:
        self.base_url, self.model, self.timeout = base_url.rstrip("/"), model, timeout

    def generate_json(self, system_prompt: str, user_prompt: str) -> LLMResponse:
        payload = {
            "model": self.model,
            "format": "json",
            "stream": False,
            "options": {"temperature": 0.2},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        data = _post(f"{self.base_url}/api/chat", payload, {}, self.timeout, self.name)
        try:
            return LLMResponse(data["message"]["content"], self.name, self.model)
        except (KeyError, TypeError) as exc:
            raise ProviderError("ollama returned no answer") from exc


def build_provider(name: str, config) -> object:
    name = name.strip().lower()
    if name == "gemini":
        return GeminiProvider(config["GEMINI_API_KEY"], config["GEMINI_MODEL"], config["AI_TIMEOUT_SECONDS"])
    if name == "groq":
        return GroqProvider(config["GROQ_API_KEY"], config["GROQ_MODEL"], config["AI_TIMEOUT_SECONDS"])
    if name == "ollama":
        return OllamaProvider(config["OLLAMA_BASE_URL"], config["OLLAMA_MODEL"])
    raise ProviderError(f"Unknown AI provider '{name}'", retryable=False)


def provider_chain(config) -> list:
    """Primary provider first, then the fallback (NFR-05)."""
    chain, seen = [], set()
    for name in (config["AI_PRIMARY"], config["AI_FALLBACK"]):
        if name and name.strip() and name.lower() not in seen:
            seen.add(name.lower())
            chain.append(build_provider(name, config))
    return chain
