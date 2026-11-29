from pathlib import Path
from time import perf_counter
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from pydantic import Field
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel

from agent import preview
from analyst import AnalystUnavailable, answer
from metrics import LATENCY, PREVIEWS, REQUESTS
from upgrades import Comparison
from predictor import Predictor

app = FastAPI(title="IPL Match Predictor")
predictor = Predictor()
comparison = Comparison(predictor.rows)


class Match(BaseModel):
    team_a: str
    team_b: str
    venue: str


class TossMatch(Match):
    toss_winner: str
    toss_decision: Literal["bat", "field"]


class Question(Match):
    question: str = Field(min_length=1, max_length=500)


@app.get("/")
def home():
    return FileResponse(Path(__file__).with_name("index.html"))


@app.get("/health")
def health():
    return {"status": "ok", "data_through": predictor.data_through}


@app.get("/api/options")
def options():
    return {"teams": predictor.teams, "venues": predictor.venues,
            "latest_season_teams": predictor.latest_season_teams}


@app.get("/api/evaluation")
def evaluation():
    return predictor.evaluation


def validate_match(match):
    if match.team_a == match.team_b:
        raise HTTPException(422, "Select two different teams.")
    if any(team not in predictor.teams for team in (match.team_a, match.team_b)):
        raise HTTPException(422, "Unknown team.")
    if match.venue not in predictor.venues:
        raise HTTPException(422, "Unknown venue.")


@app.post("/api/preview")
def match_preview(match: Match):
    validate_match(match)
    result = preview(predictor, match.team_a, match.team_b, match.venue)
    PREVIEWS.labels(result["explanation_source"]).inc()
    return result


@app.post("/api/post-toss")
def post_toss(match: TossMatch):
    validate_match(match)
    if match.toss_winner not in (match.team_a, match.team_b):
        raise HTTPException(422, "Select one of the two teams as toss winner.")
    pre, _ = predictor.predict(match.team_a, match.team_b, match.venue)
    post = comparison.predict(predictor.history, match.team_a, match.team_b, match.venue,
                              match.toss_winner, match.toss_decision)
    pre_percent = round(pre * 100, 1)
    post_percent = round(post * 100, 1)
    return {"team_a": match.team_a, "team_b": match.team_b,
            "pre_toss": [pre_percent, round(100 - pre_percent, 1)],
            "post_toss": [post_percent, round(100 - post_percent, 1)]}


@app.post("/api/analyst")
def analyst(match: Question):
    validate_match(match)
    if not match.question.strip():
        raise HTTPException(422, "Enter a question.")
    try:
        return answer(predictor, match.team_a, match.team_b, match.venue, match.question)
    except AnalystUnavailable as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc


@app.get("/api/performance")
def performance():
    return {"seasons": comparison.seasons, "data_through": predictor.data_through}


@app.get("/metrics", include_in_schema=False)
def metrics():
    return Response(generate_latest(), headers={"Content-Type": CONTENT_TYPE_LATEST})


@app.middleware("http")
async def measure(request, call_next):
    started = perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    finally:
        route = getattr(request.scope.get("route"), "path", "unmatched")
        if route != "/metrics":
            REQUESTS.labels(route, str(status)).inc()
            LATENCY.labels(route).observe(perf_counter() - started)

