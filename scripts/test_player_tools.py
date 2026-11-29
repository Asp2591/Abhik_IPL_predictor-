import json
import os
import unittest
from io import BytesIO
from unittest.mock import patch
from urllib.error import HTTPError

from analyst import AnalystUnavailable, answer, call_agent
from app import predictor

FIRST, SECOND = "Mumbai Indians", "Chennai Super Kings"
VENUE = next(venue for venue in predictor.venues if venue.startswith("Wankhede"))


class PlayerAgentTests(unittest.TestCase):
    @patch.dict(os.environ, {"GEMINI_API_KEY": "test"})
    @patch("gemini_api.urlopen")
    def test_agent_selects_player_opponent_tool(self, http):
        def response(request, timeout):
            body = json.loads(request.data)
            self.assertEqual(
                request.full_url,
                "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
            )
            self.assertEqual(body["model"], "gemini-4-hydrogen")
            self.assertEqual(request.get_header("Authorization"), "Bearer test-key")
            if body.get("tool_choice") == "auto":
                message = {"tool_calls": [{"id": "call_1", "type": "function", "function": {
                    "name": "player_leaderboard",
                    "arguments": json.dumps({
                        "metric": "runs", "scope": "opponent",
                        "opponent": SECOND, "player": "Pollard", "limit": 1,
                    }),
                }}]}
            else:
                details = json.loads(body["messages"][-1]["content"])
                self.assertEqual(details["players"][0]["player"], "KA Pollard")
                message = {"content": f"Pollard scored {details['players'][0]['runs']} runs against CSK."}
            return BytesIO(json.dumps({"choices": [{"message": message}]}).encode())

        http.side_effect = response
        result = call_agent(
            "test-key", FIRST, SECOND, VENUE,
            "How many runs Pollard scored against CSK?", {},
        )
        self.assertEqual(result["source"], "gemini")
        self.assertEqual(result["tools"], ["player_leaderboard"])
        self.assertEqual(result["evidence"]["player_leaderboard"]["players"][0]["player"], "KA Pollard")

    @patch("gemini_api.urlopen")
    def test_agent_answers_general_history_without_local_lookup(self, http):
        def response(request, timeout):
            body = json.loads(request.data)
            self.assertEqual(body["tool_choice"], "auto")
            return BytesIO(json.dumps({"choices": [{"message": {
                "content": "Chennai Super Kings have won five IPL titles.",
            }}]}).encode())

        http.side_effect = response
        result = call_agent(
            "test-key", FIRST, SECOND, VENUE,
            "How many times has CSK won the IPL final?", {},
        )
        self.assertEqual(result, {
            "answer": "Chennai Super Kings have won five IPL titles.",
            "source": "gemini", "tools": [], "evidence": {},
        })

    @patch.dict(os.environ, {"GEMINI_API_KEY": ""})
    def test_missing_key_returns_unavailable_without_fallback(self):
        with self.assertRaises(AnalystUnavailable) as failure:
            answer(predictor, FIRST, SECOND, VENUE, "How many runs did Pollard score?")
        self.assertEqual(failure.exception.status_code, 503)

    @patch.dict(os.environ, {"GEMINI_API_KEY": "test"})
    @patch.dict(os.environ, {"GEMINI_MODEL": "gemini-4-hydrogen"})
    @patch("gemini_api.urlopen", side_effect=HTTPError(
        "https://generativelanguage.googleapis.com", 403, "", {},
        BytesIO(json.dumps({"error": {"message": "Gemini model access denied."}}).encode()),
    ))
    def test_gemini_403_returns_upstream_error_without_fallback(self, http):
        with self.assertRaises(AnalystUnavailable) as failure:
            answer(predictor, FIRST, SECOND, VENUE, "How many runs did Pollard score?")
        self.assertEqual(failure.exception.status_code, 502)
        self.assertIn("HTTP 403", str(failure.exception))
        self.assertIn("gemini-4-hydrogen", str(failure.exception))
        self.assertIn("GEMINI_API_KEY", str(failure.exception))
        self.assertIn("Gemini model access denied.", str(failure.exception))

    @patch.dict(os.environ, {"GEMINI_API_KEY": "test"})
    @patch("gemini_api.urlopen", side_effect=HTTPError(
        "https://generativelanguage.googleapis.com", 401, "", {}, None
    ))
    def test_gemini_401_identifies_api_key_error(self, http):
        with self.assertRaises(AnalystUnavailable) as failure:
            answer(predictor, FIRST, SECOND, VENUE, "How many runs did Pollard score?")
        self.assertIn("GEMINI_API_KEY", str(failure.exception))

    @patch.dict(os.environ, {"GEMINI_API_KEY": "test"})
    @patch("gemini_api.urlopen")
    @patch("gemini_api.time.sleep")
    def test_gemini_retries_transient_503(self, sleep, http):
        http.side_effect = [
            HTTPError("https://generativelanguage.googleapis.com", 503, "", {}, BytesIO(b"")),
            BytesIO(json.dumps({"choices": [{"message": {
                "content": "The data suggests a close match.",
            }}]}).encode()),
        ]
        result = answer(predictor, FIRST, SECOND, VENUE, "Summarize this match.")
        self.assertEqual(result["source"], "gemini")
        self.assertEqual(http.call_count, 2)
        sleep.assert_called_once()

    @patch.dict(os.environ, {"GEMINI_API_KEY": "test"})
    @patch("gemini_api.urlopen", side_effect=[
        TimeoutError("request timed out"),
        BytesIO(json.dumps({"choices": [{"message": {
            "content": "The data suggests a close match.",
        }}]}).encode()),
    ])
    @patch("gemini_api.time.sleep")
    def test_gemini_retries_network_timeout(self, sleep, http):
        result = answer(predictor, FIRST, SECOND, VENUE, "Summarize this match.")
        self.assertEqual(result["source"], "gemini")
        self.assertEqual(http.call_count, 2)
        sleep.assert_called_once()


if __name__ == "__main__":
    unittest.main()
