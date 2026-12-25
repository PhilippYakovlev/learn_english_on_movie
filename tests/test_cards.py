"""python3 -m unittest discover tests   (the comparison with the library needs: pip install fsrs)"""
import random
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import cards  # noqa: E402
from words import Words  # noqa: E402

NOON = int(datetime(2026, 6, 1, 12).timestamp())


def word(name, **more):
    return {"word": name, "source": "en", "target": "ru", "form": name, "translation": "x", "phrase": name, **more}


class Schedule(unittest.TestCase):
    def test_same_as_library(self):
        try:
            import fsrs
        except ImportError:
            self.skipTest("fsrs is not installed")
        rnd, sched = random.Random(1), fsrs.Scheduler(enable_fuzzing=False)
        for _ in range(500):
            mine, ref, now = None, fsrs.Card(), NOON
            for _ in range(15):
                rating = rnd.choice([1, 2, 3, 3, 3, 4])
                mine = cards.answer(mine, rating, now)
                ref, _log = sched.review_card(ref, fsrs.Rating(rating), datetime.fromtimestamp(now, timezone.utc))
                self.assertEqual(mine["state"], ref.state.name.lower())
                self.assertAlmostEqual(mine["stability"], ref.stability, places=6)
                self.assertAlmostEqual(mine["difficulty"], ref.difficulty, places=6)
                self.assertAlmostEqual(mine["due"], ref.due.timestamp(), places=3)
                # whole days, so that calendar days and 24-hour days agree
                now += cards.DAY * rnd.choice([0, 1, 1, 3, 10, 40])


class Queue(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.words = Words(Path(self.dir.name) / "words.db")
        self.cards = cards.Cards(self.words)

    def tearDown(self):
        self.dir.cleanup()

    def test_day(self):
        for n in range(25):
            self.words.add(word(f"w{n}"))
        self.words.add(word("wort", source="de"))
        q = self.cards.next("en", now=NOON)
        self.assertEqual((q["new"], q["more"], q["card"]["word"], q["card"]["reps"]), (20, 5, "w24", 0))
        self.cards.answer(q["card"]["id"], 4, 0, NOON)
        self.cards.answer(q["card"]["id"], 4, 0, NOON)  # sent twice
        q = self.cards.next("en", now=NOON)
        self.assertEqual((q["new"], q["answered"], q["card"]["word"]), (19, 1, "w23"))
        self.assertEqual(self.cards.next("en", extra=5, now=NOON)["new"], 24)
        self.assertEqual(self.cards.next("de", now=NOON)["total"], 1)

    def test_steps_then_done(self):
        self.words.add(word("one"))
        now = NOON
        self.cards.answer(1, 3, 0, now)
        q = self.cards.next("en", now=now)      # nothing else, so the step comes early
        self.assertEqual((q["card"]["word"], q["learning"]), ("one", 1))
        self.cards.answer(1, 3, 1, now)
        q = self.cards.next("en", now=now)
        self.assertIsNone(q["card"])
        self.assertEqual(self.cards.next("en", now=now + 2 * cards.DAY - 6 * 3600)["review"], 1)  # from the morning of the day

    def test_hide(self):
        self.words.add(word("one"))
        self.cards.hide(1, True)
        self.assertIsNone(self.cards.next("en", now=NOON)["card"])
        self.cards.hide(1, False)
        self.assertEqual(self.cards.next("en", now=NOON)["card"]["word"], "one")


class Import(unittest.TestCase):
    def test_copy(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b:
            old, new = Words(Path(a) / "words.db"), Words(Path(b) / "words.db")
            (old.media / "movie-0123456789abcdef.jpg").write_bytes(b"jpg")
            old.add(word("one", image="movie-0123456789abcdef.jpg"))
            old.add(word("two", image="../../etc/passwd"))
            new.add(word("two"))
            for n in range(5):
                old.add(word(f"w{n}"))
            new.add(word("three"))
            self.assertEqual(new.copy_from(old.path), 6)
            self.assertEqual(new.copy_from(old.path), 0)
            self.assertEqual({w["word"]: w["image"] for w in new.all() if w["word"] in ("one", "two")}, {"one": "movie-0123456789abcdef.jpg", "two": ""})
            self.assertTrue((new.media / "movie-0123456789abcdef.jpg").exists())
            self.assertEqual(len(old.all()), 7)
            self.assertEqual(len(new.all()), 8)


if __name__ == "__main__":
    unittest.main()
