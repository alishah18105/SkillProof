"""Standalone backend diagnostic script for Gemini API connectivity.

Security:
- Backend-only CLI script (NOT exposed as an HTTP endpoint).
- Reads GEMINI_API_KEY, GEMINI_MODEL (default: gemini-3.5-flash-lite), timeout, and retry settings from backend/.env.
- Never prints or logs the API key.

Run from workspace root:
    backend\\.venv\\Scripts\\python.exe backend\\scripts\\test_gemini.py
Or from backend/:
    python scripts/test_gemini.py
"""

import sys
import time
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import settings

PROMPT = "Reply with exactly: SkillProof Gemini connection successful."
EXPECTED_RESPONSE = "SkillProof Gemini connection successful."


def _redact(message: str, secret: str) -> str:
    if secret and len(secret) >= 6:
        return message.replace(secret, "[REDACTED]")
    return message


def _classify_error(exc: Exception, api_key: str) -> str:
    code = getattr(exc, "code", None)
    status = str(getattr(exc, "status", "") or "").upper()
    msg = _redact(str(exc), api_key)
    upper = f"{status} {msg}".upper()

    if code in (401, 403) or "API_KEY_INVALID" in upper or "UNAUTHENTICATED" in upper or "PERMISSION_DENIED" in upper:
        return f"AUTHENTICATION ERROR (HTTP {code or '401/403'}): Check GEMINI_API_KEY validity and API restrictions. Details: {msg}"
    if code == 400 or "INVALID_ARGUMENT" in upper:
        return f"INVALID REQUEST ERROR (HTTP {code or 400}): Check prompt and config compatibility. Details: {msg}"
    if code == 404 or "NOT_FOUND" in upper or ("MODEL" in upper and "NOT" in upper and ("FOUND" in upper or "SUPPORT" in upper)):
        return f"INVALID/UNAVAILABLE MODEL ERROR (HTTP {code or 404}): Requested model may not exist or be enabled for this key. Details: {msg}"
    if code == 429 or "RESOURCE_EXHAUSTED" in upper or "QUOTA" in upper or "RATE_LIMIT" in upper:
        return f"QUOTA / RATE-LIMIT ERROR (HTTP {code or 429}): Quota exhausted or rate limited. Details: {msg}"
    if code == 503 or "UNAVAILABLE" in upper:
        return f"SERVICE UNAVAILABLE (HTTP {code or 503}): Model is temporarily overloaded. Details: {msg}"
    if code == 504 or "DEADLINE_EXCEEDED" in upper or "TIMEOUT" in upper or "TIMED OUT" in upper or isinstance(exc, TimeoutError):
        return f"TIMEOUT ERROR (HTTP {code or 'timeout'}): Gemini API request timed out / deadline exceeded. Details: {msg}"
    if any(k in upper for k in ("CONNECTERROR", "NAME RESOLUTION", "GETADDRINFO", "NETWORK", "CONNECTION")):
        return f"NETWORK ERROR: Could not reach the Gemini API endpoint. Details: {msg}"
    return f"GEMINI API ERROR ({type(exc).__name__}, code={code}): {msg}"


def main() -> int:
    api_key = settings.GEMINI_API_KEY.strip()
    model = settings.GEMINI_MODEL.strip() or "gemini-3.5-flash-lite"
    timeout_s = max(1.0, float(settings.GEMINI_TIMEOUT_SECONDS))
    timeout_ms = int(timeout_s * 1000)

    print(f"Configured model: {model}")
    print(f"Configured timeout: {timeout_s:.1f}s")
    print(f"Configured max retries: {settings.GEMINI_MAX_RETRIES}")
    if settings.GEMINI_FALLBACK_MODELS.strip():
        print(f"Configured fallback models (not used by single-model probe): {settings.GEMINI_FALLBACK_MODELS.strip()}")
    print(f"GEMINI_API_KEY configured: {bool(api_key)}")

    if not api_key:
        print("ERROR: GEMINI_API_KEY is not set in backend/.env or environment.")
        return 1

    try:
        from google import genai
        from google.genai import errors as genai_errors
        from google.genai import types
    except ImportError:
        print("ERROR: Official SDK 'google-genai' is not installed. Run: pip install google-genai")
        return 1

    try:
        client = genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(
                timeout=timeout_ms,
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )
        # Read-only model check (does not switch models)
        t0 = time.perf_counter()
        model_info = client.models.get(model=model)
        resolved_name = getattr(model_info, "name", None)
        if resolved_name:
            print(f"Verified model metadata: {resolved_name} ({time.perf_counter() - t0:.2f}s)")

        t1 = time.perf_counter()
        response = client.models.generate_content(
            model=model,
            contents=PROMPT,
            config=types.GenerateContentConfig(
                thinking_config=types.ThinkingConfig(
                    thinking_level=types.ThinkingLevel.MINIMAL
                ),
                max_output_tokens=64,
            ),
        )
        elapsed = time.perf_counter() - t1
    except genai_errors.APIError as exc:
        print(_classify_error(exc, api_key))
        return 1
    except Exception as exc:
        print(_classify_error(exc, api_key))
        return 1

    text = (getattr(response, "text", None) or "").strip()
    model_version = getattr(response, "model_version", None)

    print(f"Requested model: {model}")
    if model_version:
        print(f"Reported model_version: {model_version}")
    print(f"Elapsed: {elapsed:.2f}s")
    print(f"Response text: {text!r}")

    if not text:
        print("ERROR: Gemini returned an empty response.")
        return 1

    if text == EXPECTED_RESPONSE:
        print("RESULT: PASS — exact expected response received.")
        return 0

    print("RESULT: WARNING — valid response received, but did not match exact expected string.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
