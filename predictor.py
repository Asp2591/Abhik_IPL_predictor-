import csv
from collections import defaultdict
from datetime import date
from itertools import groupby
from pathlib import Path

from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, log_loss


def rate(results):
    """Smooth win rates towards 50% when the sample is small."""
    return (sum(results) + 2) / (len(results) + 4)


class History:
    def __init__(self):
        self.team = defaultdict(list)
        self.venue = defaultdict(list)
        self.duel = defaultdict(list)

    def record(self, row):
        first, second, venue, winner = (row[key] for key in ("first", "second", "venue", "winner"))
        for team, opponent in ((first, second), (second, first)):
            won = int(team == winner)
            self.team[team].append(won)
            self.venue[team, venue].append(won)
            self.duel[team, opponent].append(won)

    def evidence(self, first, second, venue):
        return {
            "Recent form": (self.team.get(first, [])[-5:], self.team.get(second, [])[-5:]),
            "Venue record": (self.venue.get((first, venue), []), self.venue.get((second, venue), [])),
            "Head-to-head": (self.duel.get((first, second), [])[-10:], self.duel.get((second, first), [])[-10:]),
        }


def features(evidence):
    return [rate(first) - rate(second) for first, second in evidence.values()]


def fit(examples):
    x = [vector for _, vector, _ in examples]
    y = [target for _, _, target in examples]
    return LogisticRegression(fit_intercept=False).fit(x, y)


class Predictor:
    def __init__(self):
        path = Path(__file__).parent / "data/matches.csv"
        with path.open(encoding="utf-8", newline="") as file:
            self.rows = sorted(csv.DictReader(file), key=lambda row: row["date"])
        self.history = History()
        examples = []
        for day, group in groupby(self.rows, key=lambda row: row["date"]):
            matches = list(group)
            for row in matches:
                evidence = self.history.evidence(row["first"], row["second"], row["venue"])
                examples.append((day, features(evidence), int(row["first"] == row["winner"])))
            for row in matches:
                self.history.record(row)
        self.data_through = self.rows[-1]["date"]
        self.teams = sorted(self.history.team)
        self.venues = sorted({row["venue"] for row in self.rows})
        self.latest_season_teams = sorted({
            row[key] for row in self.rows if row["date"][:4] == self.data_through[:4]
            for key in ("first", "second")
        })
        self.model = fit(examples)
        last_year = date.fromisoformat(self.data_through).year - 1
        start, end = str(last_year), str(last_year + 1)
        evaluation = fit([example for example in examples if example[0] < start])
        held_out = [example for example in examples if start <= example[0] < end]
        actual = [target for _, _, target in held_out]
        probabilities = evaluation.predict_proba([vector for _, vector, _ in held_out])[:, 1]
        self.evaluation = {
            "year": last_year, "matches": len(actual),
            "log_loss": round(log_loss(actual, probabilities), 4),
            "brier_score": round(brier_score_loss(actual, probabilities), 4),
            "baseline_log_loss": round(log_loss(actual, [0.5] * len(actual)), 4),
            "calibration": [
                {
                    "matches": len(bucket),
                    "mean_prediction": round(sum(p for p, _ in bucket) / len(bucket), 3),
                    "observed_win_rate": round(sum(y for _, y in bucket) / len(bucket), 3),
                }
                for low, high in zip((0, 0.2, 0.4, 0.6, 0.8), (0.2, 0.4, 0.6, 0.8, 1))
                if (bucket := [(p, y) for p, y in zip(probabilities, actual) if low <= p < high])
            ],
        }

    def predict(self, first, second, venue):
        evidence = self.history.evidence(first, second, venue)
        vector = features(evidence)
        probability = float(self.model.predict_proba([vector])[0, 1])
        factors = [
            {
                "name": name,
                "team_a": {"wins": sum(a), "matches": len(a)},
                "team_b": {"wins": sum(b), "matches": len(b)},
                "impact": float(weight * value),
            }
            for (name, (a, b)), weight, value in zip(evidence.items(), self.model.coef_[0], vector)
        ]
        factors.sort(key=lambda factor: abs(factor["impact"]), reverse=True)
        return probability, factors
