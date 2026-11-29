"""External IPL fixtures and scorecards for the selected matchup."""
import json
import os
from datetime import datetime, timezone
from threading import Lock
from time import monotonic
from urllib.parse import urlencode
from urllib.request import urlopen

BASE = "https://cricket.sportmonks.com/api/v2.0"
CACHE = {}
LOCK = Lock()
TEAM_NAMES = {
    "royal challengers bangalore": "royal challengers bengaluru",
    "kings xi punjab": "punjab kings",
    "delhi daredevils": "delhi capitals",
    "rising pune supergiants": "rising pune supergiant",
}


def team_key(name):
    normalized = " ".join(name.casefold().split())
    return TEAM_NAMES.get(normalized, normalized)


def request(path, params):
    key = (path, tuple(sorted(params.items())))
    with LOCK:
        cached = CACHE.get(key)
        if cached and cached[0] > monotonic():
            return cached[1]
    with urlopen(f"{BASE}/{path}?{urlencode(params)}", timeout=5) as response:
        payload = json.load(response)
    if not isinstance(payload, dict) or "data" not in payload:
        raise ValueError("Sportmonks returned unexpected data")
    with LOCK:
        if len(CACHE) >= 256:
            CACHE.clear()
        CACHE[key] = (monotonic() + 120, payload)
    return payload


def starts(fixture):
    value = datetime.fromisoformat(fixture["starting_at"].replace("Z", "+00:00"))
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def fixtures(token, season):
    for page in range(1, 13):
        payload = request("fixtures", {
            "api_token": token, "filter[season_id]": season, "page": page,
            "include": "localteam,visitorteam,venue",
        })
        if not isinstance(payload["data"], list):
            raise ValueError("Invalid fixture list")
        yield from payload["data"]
        pagination = payload.get("meta", {}).get("pagination", {})
        if not pagination.get("links", {}).get("next") and page >= pagination.get("total_pages", page):
            return
    raise ValueError("Fixture pagination limit reached")


def player_name(player):
    return player.get("fullname") or " ".join(
        name for name in (player.get("firstname"), player.get("lastname")) if name
    )


def scorecard(fixture_id, token):
    payload = request(f"fixtures/{int(fixture_id)}", {
        "api_token": token, "include": "batting,bowling,lineup",
    })
    return payload["data"]


def leaders(rows, players, player_field, stat, secondary):
    ranking = []
    for row in rows:
        player = row.get(player_field) or players.get(row.get(f"{player_field}_id")) or {}
        name = player_name(player)
        if not name and row.get(f"{player_field}_id") is not None:
            name = f"Player ID {row[f'{player_field}_id']}"
        if not name or row.get(stat) is None:
            continue
        item = {"player": name, stat: int(row[stat]), "innings": row.get("scoreboard")}
        if secondary and row.get(secondary) is not None:
            item[secondary] = row[secondary]
        ranking.append(item)
    return sorted(ranking, key=lambda row: (-row[stat], row["player"]))[:8]


def lookup(first, second, mode):
    token = os.getenv("SPORTMONKS_API_TOKEN", "").strip()
    seasons = os.getenv("SPORTMONKS_IPL_SEASON_IDS", "").replace(" ", "").split(",")
    result = {"source": "Sportmonks", "lookup": mode, "selected_teams": [first, second]}
    if not token or not 1 <= len(seasons) <= 3 or not all(season.isascii() and season.isdigit() for season in seasons):
        return {**result, "status": "unconfigured",
                "detail": "Configure SPORTMONKS_API_TOKEN and one to three SPORTMONKS_IPL_SEASON_IDS."}
    try:
        now = datetime.now(timezone.utc)
        target = {team_key(first), team_key(second)}
        candidates = {}
        for season in dict.fromkeys(seasons):
            for fixture in fixtures(token, season):
                local = fixture.get("localteam") or {}
                visitor = fixture.get("visitorteam") or {}
                if {team_key(local.get("name", "")), team_key(visitor.get("name", ""))} != target:
                    continue
                status = fixture["status"].casefold()
                scheduled = mode == "next_fixture"
                if scheduled and (status not in {"ns", "not started", "scheduled"} or starts(fixture) <= now):
                    continue
                if not scheduled and status != "finished":
                    continue
                candidates[fixture["id"]] = fixture
        selected = sorted(candidates.values(), key=starts, reverse=mode != "next_fixture")
        if not selected:
            return {**result, "status": "no_match", "seasons_checked": seasons, "matches": []}
        matches = []
        for fixture in selected[:3 if mode == "recent_scorecards" else 1]:
            detail = scorecard(fixture["id"], token)
            lineup = detail.get("lineup") or []
            players = {player["id"]: player for player in lineup if "id" in player}
            matches.append({
                "fixture_id": fixture["id"], "starting_at": starts(fixture).isoformat(),
                "venue": (fixture.get("venue") or {}).get("name"), "match_status": fixture["status"],
                "result": fixture.get("note"), "local_team": fixture["localteam"]["name"],
                "visitor_team": fixture["visitorteam"]["name"],
                "top_batting": leaders(detail.get("batting") or [], players, "batsman", "score", "ball"),
                "top_bowling": leaders(detail.get("bowling") or [], players, "bowler", "wickets", "runs"),
                "listed_players": [
                    {"player": player_name(player), "team_id": (player.get("lineup") or {}).get("team_id")}
                    for player in lineup if player_name(player)
                ],
            })
        return {**result, "status": "ok", "seasons_checked": seasons, "matches": matches}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {**result, "status": "unavailable",
                "detail": "The provider could not return complete IPL data. Check season IDs, token access, quota, or connectivity."}


def summarize(result):
    if result["status"] != "ok":
        return result.get("detail", "No matching IPL fixture was found in the configured Sportmonks seasons.")
    lines = []
    for match in result["matches"]:
        date = match["starting_at"].replace("T", " ").replace("+00:00", " UTC")
        line = f"{match['local_team']} vs {match['visitor_team']} — {date}"
        if match["venue"]:
            line += f" at {match['venue']}"
        if match["result"]:
            line += f". {match['result']}"
        if match["top_batting"]:
            leader = match["top_batting"][0]
            line += f". Top scorer: {leader['player']} ({leader['score']} runs)"
        if match["top_bowling"]:
            leader = match["top_bowling"][0]
            line += f". Most wickets: {leader['player']} ({leader['wickets']})"
        lines.append(line.rstrip(".") + ".")
    return " ".join(lines) + " Source: Sportmonks."
