"""Read-only player tools scoped to the teams selected in the app."""
import csv
import gzip
from collections import defaultdict
from pathlib import Path

from pydantic import BaseModel, Field
from typing import Literal


class PlayerQuery(BaseModel):
    metric: Literal["runs", "wickets", "fours", "sixes", "highest_score", "strike_rate"] = "runs"
    scope: Literal["head_to_head", "head_to_head_venue", "venue", "team_form", "opponent"] = "head_to_head"
    team: Literal["both", "team_a", "team_b"] = "both"
    season: int | None = Field(default=None, ge=2008, le=2100)
    player: str | None = Field(default=None, max_length=100)
    opponent: str | None = Field(default=None, max_length=100)
    limit: int = Field(default=5, ge=1, le=10)


class PlayerStats:
    def __init__(self):
        path = Path(__file__).parent / "data/player_innings.csv.gz"
        self.by_team = defaultdict(list)
        self.through = ""
        self.by_player = defaultdict(list)
        self.aliases = defaultdict(set)
        with gzip.open(path, "rt", encoding="utf-8", newline="") as file:
            for row in csv.DictReader(file):
                for field in ("runs", "balls", "fours", "sixes", "wickets"):
                    row[field] = int(row[field])
                self.by_team[row["team"]].append(row)
                self.by_player[row["player_id"]].append(row)
                self.aliases[row["player"].casefold()].add(row["player_id"])
                self.through = max(self.through, row["date"])

    def profile(self, name):
        query = " ".join(name.casefold().split())
        aliases = {"ms dhoni": "ms dhoni", "mahendra singh dhoni": "ms dhoni"}
        query = aliases.get(query, query)
        exact = self.aliases.get(query)
        matches = exact or {
            player_id for alias, ids in self.aliases.items() if query and query in alias
            for player_id in ids
        }
        players = []
        for player_id in sorted(matches)[:5]:
            rows = self.by_player[player_id]
            first = min(rows, key=lambda row: row["date"])
            last = max(rows, key=lambda row: row["date"])
            players.append({
                "name": last["player"], "teams": sorted({row["team"] for row in rows}),
                "matches_with_recorded_activity": len({row["match"] for row in rows}),
                "runs": sum(row["runs"] for row in rows),
                "highest_score": max(row["runs"] for row in rows),
                "wickets": sum(row["wickets"] for row in rows),
                "first_recorded_match": first["date"], "last_recorded_match": last["date"],
            })
        return {"source": "Cricsheet IPL", "query": name, "total_matches_for_name": len(matches),
                "players": players, "data_through": self.through}

    def leaderboard(self, first, second, venue, query):
        teams = {"both": (first, second), "team_a": (first,), "team_b": (second,)}[query.team]
        if query.scope == "opponent":
            if not query.opponent or not query.player:
                raise ValueError("Opponent scope requires an opponent and a player name")
            canonical = next((team for team in self.by_team if team.casefold() == query.opponent.strip().casefold()), None)
            if canonical is None:
                raise ValueError("Unknown IPL opponent")
            teams = tuple(team for team in self.by_team if team != canonical)
        roles = ("bowl",) if query.metric == "wickets" else ("bat",)
        rows = [
            row for team in teams for row in self.by_team.get(team, ())
            if row["role"] in roles and (query.scope != "opponent" or row["opponent"] == canonical) and (
                query.scope not in ("head_to_head", "head_to_head_venue") or {row["team"], row["opponent"]} == {first, second}
            ) and (query.scope not in ("venue", "head_to_head_venue") or row["venue"] == venue)
            and (query.season is None or row["date"].startswith(str(query.season)))
        ]
        if query.scope == "team_form":
            latest = {}
            for team in teams:
                ids = {(row["date"], row["match"]) for row in rows if row["team"] == team}
                latest[team] = {match for _, match in sorted(ids, reverse=True)[:5]}
            rows = [row for row in rows if row["match"] in latest[row["team"]]]
        matches = len({row["match"] for row in rows})
        by_player = defaultdict(list)
        for row in rows:
            by_player[row["player_id"]].append(row)
        leaders = []
        for appearances in by_player.values():
            name = max(appearances, key=lambda row: row["date"])["player"]
            if query.player and not any(query.player.casefold().strip() in row["player"].casefold()
                                        for row in appearances):
                continue
            stats = {key: sum(row[key] for row in appearances)
                     for key in ("runs", "balls", "fours", "sixes", "wickets")}
            stats["highest_score"] = max(row["runs"] for row in appearances)
            stats["strike_rate"] = round(100 * stats["runs"] / stats["balls"], 2) if stats["balls"] else None
            if query.metric == "strike_rate" and stats["balls"] < 30:
                continue
            leaders.append({"player": name, "innings": len(appearances),
                            "matches": len({row["match"] for row in appearances}),
                            "teams": sorted({row["team"] for row in appearances}), **stats})
        leaders.sort(key=lambda row: (-row[query.metric], row["player"]))
        return {"metric": query.metric, "scope": query.scope, "selected_teams": list(teams) if query.scope != "opponent" else [],
                "opponent": canonical if query.scope == "opponent" else None,
                "venue": venue if query.scope in ("venue", "head_to_head_venue") else None, "season": query.season,
                "matches_in_scope": matches, "data_through": self.through,
                "players": leaders[:query.limit], "player_filter": query.player,
                "minimum_balls": 30 if query.metric == "strike_rate" else None}


player_stats = PlayerStats()
