"""Replaceable hosted model adapter; no provider SDK dependency."""

import json
import os
from urllib.error import HTTPError, URLError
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
                "generationConfig": {"temperature": 0, "maxOutputTokens": 600}}
        if declarations:
            body["tools"] = [{"functionDeclarations": declarations}]
        else:
            body["generationConfig"]["responseMimeType"] = "application/json"
        request = Request(f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent",
                          data=json.dumps(body).encode(), headers={"Content-Type": "application/json",
                                                                   "x-goog-api-key": self.key}, method="POST")
        try:
            with urlopen(request, timeout=24) as response:
                payload = json.load(response)
            self.usage.append(payload.get("usageMetadata", {}))
            return payload["candidates"][0]["content"]
        except HTTPError as exc:
            # Do not read or log upstream bodies: they can echo prompt content.
            reason = "rate_limit" if exc.code == 429 else "provider_5xx" if exc.code >= 500 else "provider_4xx"
            raise ProviderError(reason) from None
        except TimeoutError:
            raise ProviderError("timeout") from None
        except URLError:
            raise ProviderError("network_error") from None
        except (KeyError, IndexError, TypeError, ValueError):
            raise ProviderError("malformed_provider_response") from None
