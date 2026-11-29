"""Smoke-test the running app and monitoring endpoint."""
import json
import os
from urllib.error import HTTPError
from urllib.request import Request, urlopen

BASE = os.getenv("IPL_TEST_URL", "http://127.0.0.1:8000")


def get(path):
    with urlopen(BASE + path, timeout=20) as response:
        return json.load(response)


def post(path, payload):
    request = Request(BASE + path, json.dumps(payload).encode(), {"Content-Type": "application/json"})
    with urlopen(request, timeout=20) as response:
        return json.load(response)


assert get("/health")["status"] == "ok"
options = get("/api/options")
a, b = options["latest_season_teams"][:2]
match = {"team_a": a, "team_b": b, "venue": options["venues"][0]}
preview = post("/api/preview", match)
toss = {**match, "toss_winner": a, "toss_decision": "bat"}
result = post("/api/post-toss", toss)
assert result["pre_toss"][0] == preview["team_a_percent"]
assert abs(sum(result["post_toss"]) - 100) < 1e-9
reverse = post("/api/post-toss", {**toss, "team_a": b, "team_b": a})
assert result["post_toss"] == reverse["post_toss"][::-1]
try:
    post("/api/post-toss", {**toss, "toss_winner": "Unknown"})
except HTTPError as error:
    assert error.code == 422
else:
    raise AssertionError("An invalid toss winner was accepted")
try:
    post("/api/analyst", {**match, "question": "What is the recent form?"})
except HTTPError as error:
    assert error.code == 503
    assert "GEMINI_API_KEY" in error.read().decode()
else:
    raise AssertionError("The analyst should require Gemini credentials in this smoke test.")
seasons = get("/api/performance")["seasons"]
assert len(seasons) > 1
assert all(sum(point["matches"] for point in scores["calibration"]) == season["matches"]
           for season in seasons for scores in season["scores"].values())
with urlopen(BASE + "/metrics", timeout=20) as response:
    data = response.read().decode()
assert 'ipl_http_requests_total{route="/api/post-toss",status="200"}' in data
assert "ipl_http_duration_seconds_bucket" in data
print(f"Verified post-toss, analyst, {len(seasons)} evaluation seasons, and metrics.")
