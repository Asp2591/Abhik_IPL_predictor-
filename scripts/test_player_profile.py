import json
import os
import unittest
from io import BytesIO
from unittest.mock import patch
from urllib.error import HTTPError

from analyst import AnalystUnavailable, answer
from app import predictor

MATCH = ("Mumbai Indians", "Gujarat Titans", predictor.venues[0])
QUESTION = "Who is Dhoni?"


class ProfileTests(unittest.TestCase):
    @patch.dict(os.environ, {"GEMINI_API_KEY": "test"})
    @patch("gemini_api.urlopen")
    def test_gemini_profile(self, http):
        def response(request, timeout):
            body = json.loads(request.data)
            if "tools" not in body:
                evidence = json.loads(body["messages"][-1]["content"])
                self.assertEqual(evidence["players"][0]["name"], "MS Dhoni")
                self.assertIn("Chennai Super Kings", evidence["players"][0]["teams"])
                message = {"content": "MS Dhoni played for Chennai Super Kings."}
            else:
                message = {"tool_calls": [{"id": "profile", "type": "function", "function": {
                    "name": "player_profile", "arguments": '{"name":"Dhoni"}',
                }}]}
            return BytesIO(json.dumps({"choices": [{"message": message}]}).encode())

        http.side_effect = response
        result = answer(predictor, *MATCH, QUESTION)
        self.assertEqual(result["source"], "gemini")
        self.assertEqual(result["tools"], ["player_profile"])

    @patch.dict(os.environ, {"GEMINI_API_KEY": "test"})
    @patch("gemini_api.urlopen", side_effect=HTTPError(
        "https://generativelanguage.googleapis.com", 401, "", {}, None
    ))
    def test_failed_gemini_returns_upstream_error(self, http):
        with self.assertRaises(AnalystUnavailable) as failure:
            answer(predictor, *MATCH, QUESTION)
        self.assertEqual(failure.exception.status_code, 502)
        self.assertIn("HTTP 401", str(failure.exception))


if __name__ == "__main__":
    unittest.main()
