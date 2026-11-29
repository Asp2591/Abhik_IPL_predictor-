from collections import defaultdict
from itertools import groupby

from sklearn.metrics import brier_score_loss, log_loss

from predictor import History, features, fit


def toss_features(first, winner, decision):
    direction = 1 if first == winner else -1
    return [direction, direction if decision == "bat" else -direction]


class Comparison:
    def __init__(self, rows):
        self.examples = defaultdict(list)
        history = History()
        for day, group in groupby(rows, key=lambda row: row["date"]):
            matches = list(group)
            for row in matches:
                first, second, venue = (row[key] for key in ("first", "second", "venue"))
                winner, decision = row.get("toss_winner"), row.get("toss_decision")
                if winner in (first, second) and decision in ("bat", "field"):
                    vector = features(history.evidence(first, second, venue))
                    self.examples[int(day[:4])].append(
                        (day, vector + toss_features(first, winner, decision), int(first == row["winner"]))
                    )
            for row in matches:
                history.record(row)
        self.model = fit([example for rows in self.examples.values() for example in rows])
        self.seasons = self.evaluate()

    def evaluate(self):
        seasons = []
        training = []
        for year, matches in sorted(self.examples.items()):
            if len(training) >= 100:
                pre = fit([(day, vector[:3], y) for day, vector, y in training])
                post = fit(training)
                vectors = [vector for _, vector, _ in matches]
                outcomes = [y for _, _, y in matches]
                forecasts = {
                    "baseline": [0.5] * len(matches),
                    "pre_toss": pre.predict_proba([vector[:3] for vector in vectors])[:, 1],
                    "post_toss": post.predict_proba(vectors)[:, 1],
                }
                seasons.append({"year": year, "matches": len(matches), "scores": {
                    name: {
                        "log_loss": round(log_loss(outcomes, probabilities, labels=[0, 1]), 4),
                        "brier": round(brier_score_loss(outcomes, probabilities), 4),
                        "calibration": [
                            {"predicted": round(sum(p for p, _ in bucket) / len(bucket), 4),
                             "observed": round(sum(y for _, y in bucket) / len(bucket), 4),
                             "matches": len(bucket)}
                            for index in range(10)
                            if (bucket := [(p, y) for p, y in zip(probabilities, outcomes)
                                           if min(int(p * 10), 9) == index])
                        ],
                    } for name, probabilities in forecasts.items()
                }})
            training.extend(matches)
        return seasons

    def predict(self, history, first, second, venue, winner, decision):
        vector = features(history.evidence(first, second, venue))
        return float(self.model.predict_proba([vector + toss_features(first, winner, decision)])[0, 1])
