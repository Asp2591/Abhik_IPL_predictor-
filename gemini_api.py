"""Shared Gemini OpenAI-compatible REST client."""
import json
import random
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
RETRYABLE_STATUSES = {408, 429, 500, 502, 503, 504}
MAX_RETRIES = 2


def post_json(key, body, timeout=30, user_agent=None, retries=MAX_RETRIES, retry_network_errors=True):
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    if user_agent:
        headers["User-Agent"] = user_agent
    request = Request(ENDPOINT, data=json.dumps(body).encode(), headers=headers)
    for attempt in range(retries + 1):
        try:
            with urlopen(request, timeout=timeout) as response:
                return json.load(response)
        except HTTPError as exc:
            if exc.code not in RETRYABLE_STATUSES or attempt == retries:
                raise
            retry_after = exc.headers.get("Retry-After") if exc.headers else None
            try:
                delay = float(retry_after) if retry_after is not None else 2 ** attempt
            except ValueError:
                delay = 2 ** attempt
            if exc.fp is not None:
                exc.close()
            time.sleep(min(max(delay, 0), 5) + random.uniform(0, 0.25))
        except (TimeoutError, URLError):
            if not retry_network_errors or attempt == retries:
                raise
            time.sleep(2 ** attempt + random.uniform(0, 0.25))
