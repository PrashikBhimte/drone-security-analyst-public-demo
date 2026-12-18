"""Replaceable hosted model adapter; no provider SDK dependency."""

import json
import os
from urllib.request import Request, urlopen


class ProviderError(RuntimeError):
    pass


class GeminiProvider:
    def __init__(self, key=None, model=None):
        self.key = key or os.getenv("LLM_API_KEY")
        self.model = model or os.getenv("LLM_MODEL", "gemini-3.5-flash-lite")
        self.usage = []

    @property
    def available(self):
        return bool(self.key)

    def generate(self, contents, declarations, system):
        if not self.available:
            raise ProviderError("Provider key unavailable")
        body = {"contents": contents,
                "systemInstruction": {"parts": [{"text": system}]},
                "tools": [{"functionDeclarations": declarations}],
                "generationConfig": {"temperature": 0, "maxOutputTokens": 600}}
        request = Request(f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent",
                          data=json.dumps(body).encode(), headers={"Content-Type": "application/json",
                                                                   "x-goog-api-key": self.key}, method="POST")
        try:
            with urlopen(request, timeout=24) as response:
                payload = json.load(response)
            self.usage.append(payload.get("usageMetadata", {}))
            return payload["candidates"][0]["content"]
        except Exception as exc:
            # Never include upstream response bodies, which may contain prompt data.
            raise ProviderError(f"Provider request failed ({type(exc).__name__})") from None
