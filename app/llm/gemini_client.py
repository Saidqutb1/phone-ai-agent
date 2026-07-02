import json
from typing import Any

import httpx

from app.config import get_settings


class GeminiClientError(RuntimeError):
    """Raised when Gemini request or response parsing fails."""


class GeminiClient:
    def __init__(self) -> None:
        self._settings = get_settings()
        self._base_url = "https://generativelanguage.googleapis.com/v1beta"

    async def generate_json(self, system_prompt: str, prompt: str) -> dict[str, Any]:
        if not self._settings.gemini_api_key:
            raise GeminiClientError("GEMINI_API_KEY is not configured")

        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.2,
                "responseMimeType": "application/json",
            },
        }
        url = (
            f"{self._base_url}/models/{self._settings.gemini_model}:generateContent"
            f"?key={self._settings.gemini_api_key}"
        )

        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(url, json=payload)

        try:
            response.raise_for_status()
            data = response.json()
            text = data["candidates"][0]["content"]["parts"][0]["text"]
            return json.loads(self._extract_json(text))
        except (httpx.HTTPError, KeyError, IndexError, ValueError, TypeError) as exc:
            raise GeminiClientError("Failed to parse Gemini response") from exc

    @staticmethod
    def _extract_json(content: str) -> str:
        cleaned = content.strip()
        if cleaned.startswith("```"):
            lines = cleaned.splitlines()
            if len(lines) >= 3:
                cleaned = "\n".join(lines[1:-1]).strip()
        return cleaned
