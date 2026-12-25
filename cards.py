"""Built-in flashcards: when to show each saved word again.

The schedule is FSRS-6, the algorithm of the Anki app, with its default parameters
(https://github.com/open-spaced-repetition/py-fsrs, MIT). tests/test_cards.py checks it against that library.
"""
import math
import time
from contextlib import closing
from datetime import datetime, timedelta

W = (0.212, 1.2931, 2.3065, 8.2956, 6.4133, 0.8334, 3.0194, 0.001, 1.8722, 0.1666, 0.796, 1.4835, 0.0614, 0.2629, 1.6483,
     0.6014, 1.8729, 0.5425, 0.0912, 0.0658, 0.1542)
DECAY = -W[20]
FACTOR = 0.9 ** (1 / DECAY) - 1
RETENTION = 0.9          # how likely a word is remembered on the day it is shown
STEPS = {"learning": (60, 600), "relearning": (600,)}  # seconds between the first repetitions
AGAIN, HARD, GOOD, EASY = 1, 2, 3, 4
NEW_PER_DAY = 20
DAY = 86400
AHEAD = 1200             # with nothing else to show, a word due within 20 minutes is shown now


def days_between(a, b):
    """Calendar days: a word answered in the evening counts as a day old the next morning."""
    return (datetime.fromtimestamp(b).date() - datetime.fromtimestamp(a).date()).days


def first_difficulty(rating):
    return W[4] - math.exp(W[5] * (rating - 1)) + 1


def next_difficulty(d, rating):
    moved = d + (10 - d) * -W[6] * (rating - 3) / 9
    return min(max(W[7] * first_difficulty(EASY) + (1 - W[7]) * moved, 1), 10)


def next_stability(s, d, rating, days):
    if days < 1:
        grow = math.exp(W[17] * (rating - 3 + W[18])) * s ** -W[19]
        return s * (grow if rating == AGAIN else max(grow, 1))
    r = (1 + FACTOR * days / s) ** DECAY
    if rating == AGAIN:
        return min(W[11] * d ** -W[12] * ((s + 1) ** W[13] - 1) * math.exp((1 - r) * W[14]), s / math.exp(W[17] * W[18]))
    return s * (1 + math.exp(W[8]) * (11 - d) * s ** -W[9] * (math.exp((1 - r) * W[10]) - 1)
                * (W[15] if rating == HARD else 1) * (W[16] if rating == EASY else 1))


def answer(card, rating, now):
    """The card after an answer. A new card is None."""
    if card is None:
        state, step, s, d = "learning", 0, W[rating - 1], min(max(first_difficulty(rating), 1), 10)
    else:
        state, step = card["state"], card["step"]
        s = next_stability(card["stability"], card["difficulty"], rating, max(0, days_between(card["last"], now)))
        d = next_difficulty(card["difficulty"], rating)
    s = max(s, 0.001)
    if state == "review" and rating == AGAIN:
        state, step, wait = "relearning", 0, STEPS["relearning"][0]
    else:
        steps = STEPS.get(state, ())
        if rating == AGAIN:
            step, wait = 0, steps[0]
        elif rating == HARD and steps:
            wait = steps[step] if step else (steps[0] + steps[1]) / 2 if len(steps) > 1 else steps[0] * 1.5
        elif rating == GOOD and step + 1 < len(steps):
            step, wait = step + 1, steps[step + 1]
        else:
            state, step = "review", 0
            wait = DAY * min(max(round(s / FACTOR * (RETENTION ** (1 / DECAY) - 1)), 1), 36500)
    return {"state": state, "step": step, "stability": s, "difficulty": d, "last": now, "due": now + wait}


class Cards:
    """Kept in the same database as the words. A word without a row here is new."""

    def __init__(self, words):
        self.words = words
        with closing(words.connect()) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS cards (
                word_id INTEGER PRIMARY KEY, state TEXT NOT NULL, step INTEGER NOT NULL, stability REAL NOT NULL, difficulty REAL NOT NULL,
                last INTEGER NOT NULL, due INTEGER NOT NULL, first INTEGER NOT NULL, reps INTEGER NOT NULL)""")
            db.execute("CREATE TABLE IF NOT EXISTS hidden (word_id INTEGER PRIMARY KEY)")
            db.execute("CREATE TABLE IF NOT EXISTS answers (word_id INTEGER NOT NULL, rating INTEGER NOT NULL, at INTEGER NOT NULL)")

    def next(self, source, extra=0, now=None):
        """The word to show now and how many are left today. "extra" adds new words above the daily number."""
        now = int(now or time.time())
        midnight = datetime.fromtimestamp(now).replace(hour=0, minute=0, second=0, microsecond=0)
        today, tomorrow = int(midnight.timestamp()), int((midnight + timedelta(days=1)).timestamp())
        with closing(self.words.connect()) as db:
            rows = [dict(r) for r in db.execute("""SELECT w.id, c.state, c.due, c.first, c.reps FROM words w LEFT JOIN cards c ON c.word_id = w.id
                WHERE w.source = ? AND w.id NOT IN (SELECT word_id FROM hidden)""", (source,))]
            answered = db.execute("SELECT count(*) FROM answers a JOIN words w ON w.id = a.word_id WHERE a.at >= ? AND w.source = ?", (today, source)).fetchone()[0]
            started = sum((r["first"] or 0) >= today for r in rows)
            unseen = sorted((r for r in rows if r["state"] is None), key=lambda r: -r["id"])  # the latest movie first
            new = unseen[:max(0, NEW_PER_DAY + extra - started)]
            steps = sorted((r for r in rows if r["state"] in STEPS), key=lambda r: r["due"])
            review = sorted((r for r in rows if r["state"] == "review" and r["due"] < tomorrow), key=lambda r: r["due"])
            pick = next(iter([r for r in steps if r["due"] <= now] or review or new or [r for r in steps if r["due"] <= now + AHEAD]), None)
            out = {"new": len(new), "learning": len(steps), "review": len(review), "answered": answered, "total": len(rows),
                   "more": len(unseen) - len(new), "card": None, "wait": max(0, steps[0]["due"] - now) if steps and not pick else 0}
            if pick:
                out["card"] = dict(db.execute("SELECT * FROM words WHERE id = ?", (pick["id"],)).fetchone())
                card = self.get(db, pick["id"])
                out["card"].update(reps=pick["reps"] or 0, state=pick["state"] or "new",
                                   intervals=[answer(card, r, now)["due"] - now for r in (AGAIN, HARD, GOOD, EASY)])
            return out

    @staticmethod
    def get(db, word_id):
        row = db.execute("SELECT * FROM cards WHERE word_id = ?", (word_id,)).fetchone()
        return dict(row) if row else None

    def answer(self, word_id, rating, reps, now=None):
        """"reps" is what the page saw: the same answer sent twice counts once."""
        now = int(now or time.time())
        if rating not in (AGAIN, HARD, GOOD, EASY):
            raise ValueError("Unknown answer")
        with closing(self.words.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            old = self.get(db, word_id)
            if (old["reps"] if old else 0) != reps or not db.execute("SELECT 1 FROM words WHERE id = ?", (word_id,)).fetchone():
                return
            c = answer(old, rating, now)
            db.execute("INSERT OR REPLACE INTO cards VALUES (?,?,?,?,?,?,?,?,?)", (
                word_id, c["state"], c["step"], c["stability"], c["difficulty"], now, int(c["due"]), old["first"] if old else now, reps + 1))
            db.execute("INSERT INTO answers VALUES (?,?,?)", (word_id, rating, now))

    def hide(self, word_id, hidden):
        with closing(self.words.connect()) as db, db:
            db.execute("INSERT OR IGNORE INTO hidden VALUES (?)" if hidden else "DELETE FROM hidden WHERE word_id = ?", (word_id,))

    def hidden(self):
        with closing(self.words.connect()) as db:
            return [r[0] for r in db.execute("SELECT word_id FROM hidden")]
