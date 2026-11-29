import json
import os
import unittest
from io import BytesIO
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from analyst import call_agent
from sportmonks import CACHE, lookup

TEAMS = ("Mumbai Indians", "Chennai Super Kings")
VENUE = "Wankhede Stadium, Mumbai"


class FixtureTests(unittest.TestCase):
    def setUp(self):
        CACHE.clear()
        self.addCleanup(CACHE.clear)

    @patch.dict(os.environ, {"SPORTMONKS_API_TOKEN": "test", "SPORTMONKS_IPL_SEASON_IDS": "123"})
    @patch("sportmonks.urlopen")
    def test_lookup(self, http):
        def response(url, timeout):
            parsed = urlsplit(url)
            params = parse_qs(parsed.query)
            if parsed.path.endswith("/fixtures"):
                self.assertEqual(params["filter[season_id]"], ["123"])
                pair = dict(localteam={"name": TEAMS[0]}, visitorteam={"name": TEAMS[1]},
                            venue={"name": VENUE})
                data = [{"id": 1, "starting_at": "2025-04-01T12:00:00Z", "status": "Finished", **pair}]
                if params["page"] == ["2"]:
                    data = [{"id": 2, "starting_at": "2025-05-01T12:00:00Z", "status": "Finished", **pair},
                            {"id": 3, "starting_at": "2099-04-01T12:00:00Z", "status": "NS", **pair}]
                payload = {"data": data, "meta": {"pagination": {"total_pages": 2}}}
            else:
                self.assertIn(parsed.path, ("/api/v2.0/fixtures/2", "/api/v2.0/fixtures/3"))
                payload = {"data": {"batting": [{"batsman_id": 7, "score": 85, "ball": 50}],
                                    "lineup": [{"id": 7, "fullname": "Example Batter"}]}}
            return BytesIO(json.dumps(payload).encode())

        http.side_effect = response
        latest = lookup(*TEAMS, "latest_scorecard")
        self.assertEqual(latest["matches"][0]["fixture_id"], 2)
        self.assertEqual(latest["matches"][0]["top_batting"][0]["player"], "Example Batter")
        self.assertEqual(latest["matches"][0]["top_batting"][0]["score"], 85)
        self.assertEqual(lookup(*TEAMS, "next_fixture")["matches"][0]["fixture_id"], 3)
        self.assertEqual(http.call_count, 4)

    @patch("analyst.sportmonks.lookup")
    @patch("gemini_api.urlopen")
    def test_gemini_receives_external_evidence(self, http, fetch):
        fetch.return_value = {"source": "Sportmonks", "status": "no_match"}
        messages = [
            {"tool_calls": [{"id": "lookup_1", "type": "function", "function": {
                "name": "ipl_fixtures", "arguments": '{"mode":"next_fixture"}',
            }}]},
            {"content": "No matching fixture."},
        ]

        def response(request, timeout):
            message = messages.pop(0)
            if "content" in message:
                tool = json.loads(request.data)["messages"][-1]
                self.assertEqual(json.loads(tool["content"]), fetch.return_value)
            return BytesIO(json.dumps({"choices": [{"message": message}]}).encode())

        http.side_effect = response
        result = call_agent("test-key", *TEAMS, VENUE, "When do they play next?", {})
        fetch.assert_called_once_with(*TEAMS, "next_fixture")
        self.assertEqual(result["source"], "gemini")
        self.assertEqual(result["evidence"]["ipl_fixtures"], fetch.return_value)


if __name__ == "__main__":
    unittest.main()
