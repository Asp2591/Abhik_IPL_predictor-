"""Bounded match-preview workflow driven by the prediction and evidence."""
import json
import logging
import os
from gemini_api import post_json
from metrics import GEMINI

DEFAULT_GEMINI_MODEL = "gemini-4-hydrogen"


def summarize(first, second, factors):
    best = next((factor for factor in factors if abs(factor["impact"]) > 0.0001), None)
    if best is None:
        return "The available historical factors give both teams an even estimate."
    a, b = best["team_a"], best["team_b"]
    favored = first if best["impact"] > 0 else second
    text = (
        f"{best['name']} had the largest influence and moved the estimate toward {favored}. "
        f"{first} won {a['wins']} of {a['matches']} matches in this sample, "
        f"and {second} won {b['wins']} of {b['matches']}."
    )
    if min(a["matches"], b["matches"]) < 3:
        text += " At least one team has fewer than three matches in this sample."
    return text


def preview(predictor, first, second, venue):
    probability, factors = predictor.predict(first, second, venue)
    percent = round(probability * 100, 1)
    result = {
        "team_a": first, "team_b": second, "venue": venue, "team_a_percent": percent,
        "team_b_percent": round(100 - percent, 1), "factors": factors,
        "data_through": predictor.data_through,
        "explanation": summarize(first, second, factors),
        "explanation_source": "stats",
    }
    key = os.getenv("GEMINI_API_KEY")
    sufficient_evidence = all(
        factors[0][team]["matches"] >= 3 for team in ("team_a", "team_b")
    )
    if not key or not sufficient_evidence:
        return result
    body = {
        "model": os.getenv("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL,
        "messages": [
            {"role": "system", "content": (
                "Write a concise cricket preview in two sentences from the supplied JSON. "
                "Use only supplied evidence. Do not introduce new facts or probabilities. "
                "A positive impact favors team_a and a negative impact favors team_b."
            )},
            {"role": "user", "content": json.dumps(result)},
        ],
        "max_tokens": 512,
    }
    try:
        content = post_json(
            key, body, timeout=8, user_agent="IPL-Predictor/1.0",
            retries=0, retry_network_errors=False,
        )[
            "choices"
        ][0]["message"]["content"]
        if isinstance(content, str) and content.strip():
            result.update(explanation=content.strip(), explanation_source="gemini")
            GEMINI.labels("preview", "success").inc()
            return result
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        logging.warning("Gemini preview unavailable. Using the statistical explanation.")
    GEMINI.labels("preview", "fallback").inc()
    return result
