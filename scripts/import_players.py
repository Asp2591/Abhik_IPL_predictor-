"""Aggregate Cricsheet IPL ball-by-ball data into per-player innings records."""
import csv
import gzip
import json
import sys
from collections import defaultdict
from pathlib import Path
from zipfile import ZipFile

from team_names import canonical_team

CREDITED = {"bowled", "caught", "caught and bowled", "lbw", "stumped", "hit wicket"}
OUTPUT = Path(__file__).resolve().parents[1] / "data/player_innings.csv.gz"


def collect(archive):
    for name in sorted(archive.namelist()):
        if not name.endswith(".json"):
            continue
        match = json.loads(archive.read(name))
        info = match["info"]
        teams = list(map(canonical_team, info["teams"]))
        people = info["registry"]["people"]
        for innings in match["innings"]:
            if innings.get("super_over"):
                continue
            team = canonical_team(innings["team"])
            opponent = next(other for other in teams if other != team)
            batting, bowling = defaultdict(lambda: [0, 0, 0, 0]), defaultdict(lambda: [0, 0])
            for over in innings["overs"]:
                for delivery in over["deliveries"]:
                    batter = batting[delivery["batter"]]
                    bowler = bowling[delivery["bowler"]]
                    runs = delivery["runs"]["batter"]
                    extras = delivery.get("extras", {})
                    batter[0] += runs
                    batter[1] += "wides" not in extras
                    if not delivery.get("non_boundary"):
                        batter[2] += runs == 4
                        batter[3] += runs == 6
                    bowler[0] += "wides" not in extras and "noballs" not in extras
                    bowler[1] += sum(wicket["kind"] in CREDITED for wicket in delivery.get("wickets", ()))
            prefix = (name.removesuffix(".json"), info["dates"][0], info["venue"])
            for player, (runs, balls, fours, sixes) in batting.items():
                yield (*prefix, team, opponent, people[player], player, "bat", runs, balls, fours, sixes, 0)
            for player, (balls, wickets) in bowling.items():
                yield (*prefix, opponent, team, people[player], player, "bowl", 0, balls, 0, 0, wickets)


if __name__ == "__main__":
    with ZipFile(sys.argv[1]) as archive, gzip.open(OUTPUT, "wt", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(("match", "date", "venue", "team", "opponent", "player_id", "player", "role",
                         "runs", "balls", "fours", "sixes", "wickets"))
        writer.writerows(collect(archive))
