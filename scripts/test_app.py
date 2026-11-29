import json
import os
import unittest
from io import BytesIO
from unittest.mock import patch

from fastapi import HTTPException
from agent import preview
from app import Match, Question, analyst, evaluation, health, match_preview, options


class PredictorTests(unittest.TestCase):
    def test_health(self):
        self.assertEqual(health()["status"], "ok")
        self.assertGreater(evaluation()["matches"], 0)

    @patch.dict(os.environ, {"GEMINI_API_KEY": ""})
    def test_preview_and_reversal(self):
        teams, venues = options()["latest_season_teams"], options()["venues"]
        match = Match(team_a=teams[0], team_b=teams[1], venue=venues[0])
        first = match_preview(match)
        second = match_preview(Match(team_a=teams[1], team_b=teams[0], venue=venues[0]))
        self.assertAlmostEqual(first["team_a_percent"] + first["team_b_percent"], 100)
        self.assertAlmostEqual(first["team_a_percent"], second["team_b_percent"], places=1)
        self.assertEqual(first["explanation_source"], "stats")
        self.assertEqual(len(first["factors"]), 3)

    @patch.dict(os.environ, {"GEMINI_API_KEY": "test", "GEMINI_MODEL": "gemini-4-hydrogen"})
    @patch("gemini_api.urlopen")
    def test_preview_uses_gemini(self, http):
        class FakePredictor:
            data_through = "2026-05-31"

            @staticmethod
            def predict(*_):
                return 0.6, [{
                    "name": "Recent form", "impact": 0.2,
                    "team_a": {"wins": 3, "matches": 4},
                    "team_b": {"wins": 2, "matches": 4},
                }]

        def response(request, timeout):
            self.assertEqual(
                request.full_url,
                "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
            )
            self.assertEqual(request.get_header("Authorization"), "Bearer test")
            self.assertEqual(json.loads(request.data)["model"], "gemini-4-hydrogen")
            return BytesIO(json.dumps({"choices": [{"message": {
                "content": "Recent form favors Mumbai.",
            }}]}).encode())

        http.side_effect = response
        result = preview(FakePredictor(), "Mumbai Indians", "Chennai Super Kings", "Wankhede Stadium")
        self.assertEqual(result["explanation_source"], "gemini")

    def test_invalid_match(self):
        with self.assertRaises(HTTPException) as failure:
            match_preview(Match(team_a="Same", team_b="Same", venue="Unknown"))
        self.assertEqual(failure.exception.status_code, 422)

    @patch.dict(os.environ, {"GEMINI_API_KEY": ""})
    def test_analyst_requires_gemini(self):
        teams, venue = options()["latest_season_teams"], options()["venues"][0]
        question = Question(
            team_a=teams[0], team_b=teams[1], venue=venue, question="Who is Dhoni?"
        )
        with self.assertRaises(HTTPException) as failure:
            analyst(question)
        self.assertEqual(failure.exception.status_code, 503)
        self.assertIn("GEMINI_API_KEY", failure.exception.detail)


if __name__ == "__main__":
    unittest.main()
