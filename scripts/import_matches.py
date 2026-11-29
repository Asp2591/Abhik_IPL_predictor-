"""Convert a Cricsheet IPL JSON archive to match-level CSV."""
import csv
import json
import sys
from pathlib import Path
from zipfile import ZipFile

from team_names import canonical_team

root = Path(__file__).resolve().parents[1]

with ZipFile(sys.argv[1]) as archive:
    rows = []
    for name in archive.namelist():
        if not name.endswith(".json"):
            continue
        info = json.loads(archive.read(name))["info"]
        winner = info["outcome"].get("winner")
        if not winner or "method" in info["outcome"]:
            continue
        first, second = (canonical_team(team) for team in info["teams"])
        toss = info.get("toss", {})
        toss_winner = toss.get("winner")
        rows.append((
            info["dates"][0], first, second, info["venue"], canonical_team(winner),
            canonical_team(toss_winner), toss.get("decision"),
        ))
    with (root / "data/matches.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(("date", "first", "second", "venue", "winner", "toss_winner", "toss_decision"))
        writer.writerows(sorted(rows))
