"""Word list: an SQLite database of clicked words and its export as an Anki deck (.apkg).

An .apkg deck is a zip archive with an SQLite database in Anki's format inside.
It is built with the standard library, so Anki itself is not needed.
"""
import hashlib
import html
import io
import json
import os
import re
import shutil
import sqlite3
import tempfile
import time
import zipfile
from contextlib import closing
from pathlib import Path

import languages

DECK_ID, MODEL_ID = 1766476800001, 1766476800003  # constant, so Anki recognizes them when a deck is imported again
FIELDS = ["Word", "Transcription", "Phrase", "Translation", "Meanings", "PhraseTranslation", "Source", "Image", "Audio"]
FRONT = ('<div class="word">{{Word}}</div><div class="dim">{{Transcription}}</div>'
         '<div class="phrase">{{Phrase}}</div>{{Audio}}<div>{{Image}}</div>')
BACK = ('{{FrontSide}}<hr id="answer"><div class="tr">{{Translation}}</div><div>{{Meanings}}</div>'
        '<div class="phrase">{{PhraseTranslation}}</div><div class="dim">{{Source}}</div>')
CSS = (".card{font-family:arial;font-size:20px;text-align:center}.word{font-size:32px;font-weight:bold}"
       ".tr{font-size:26px;font-weight:bold}.phrase{margin-top:16px}.card img{max-width:100%;max-height:45vh;border-radius:8px;margin-top:14px}.dim{opacity:.6;font-size:16px;margin-top:6px}")


MEDIA_NAME = re.compile(r"movie-[0-9a-f]{16}\.(?:jpg|mp3)")


def deck_name(source):
    return f"{languages.name(source)} from Movies"


class Words:
    COLUMNS = ("word", "source", "target", "form", "ipa", "translation", "meanings", "phrase", "phrase_translated", "title", "image", "audio")
    TABLE = """CREATE TABLE IF NOT EXISTS words (
        id INTEGER PRIMARY KEY AUTOINCREMENT,      -- never reused: Anki tells cards apart by it
        word TEXT NOT NULL COLLATE NOCASE,         -- base form or expression
        source TEXT NOT NULL, target TEXT NOT NULL, -- language codes, for example en and ru
        form TEXT NOT NULL,                        -- as it was in the movie
        ipa TEXT NOT NULL, translation TEXT NOT NULL, meanings TEXT NOT NULL,
        phrase TEXT NOT NULL, phrase_translated TEXT NOT NULL,
        title TEXT NOT NULL,                       -- movie or episode
        image TEXT NOT NULL, audio TEXT NOT NULL,  -- files in the media folder
        clicks INTEGER NOT NULL DEFAULT 1,
        added INTEGER NOT NULL,
        anki INTEGER NOT NULL DEFAULT 0,           -- 1: already sent to Anki
        UNIQUE (word, source, target))"""

    def __init__(self, path):
        self.path = path
        self.media = path.parent / "media"
        self.media.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db, db:
            have = [c["name"] for c in db.execute("PRAGMA table_info(words)")]
            if have and "target" not in have:
                self.upgrade(db, have)
            db.execute(self.TABLE)

    def upgrade(self, db, have):
        """The first versions knew only English and Russian. Everything they saved is kept."""
        db.execute("ALTER TABLE words RENAME TO old_words")
        db.execute(self.TABLE)
        extra = [c if c in have else default for c, default in (("image", "''"), ("audio", "''"), ("anki", "0"))]
        db.execute(f"""INSERT INTO words (id, word, source, target, form, ipa, translation, meanings, phrase, phrase_translated, title, clicks, added, image, audio, anki)
            SELECT id, word, 'en', 'ru', form, ipa, translation, meanings, phrase, phrase_ru, source, clicks, added, {", ".join(extra)} FROM old_words""")
        db.execute("DROP TABLE old_words")

    def connect(self):
        db = sqlite3.connect(str(self.path), timeout=10)
        db.row_factory = sqlite3.Row
        return db

    def add(self, item):
        """Adds a new word. A repeated word only gets its click counter increased."""
        row = [re.sub(r"[ \t]+", " ", str(item.get(c) or "")).strip()[:1000] for c in self.COLUMNS]
        if not row[0] or not row[5]:
            raise ValueError("No word or translation")
        with closing(self.connect()) as db, db:
            db.execute(f"""INSERT INTO words ({",".join(self.COLUMNS)}, added) VALUES ({",".join("?" * (len(self.COLUMNS) + 1))})
                ON CONFLICT(word, source, target) DO UPDATE SET clicks = clicks + 1""", row + [int(time.time())])
            return dict(db.execute("SELECT id, word, clicks FROM words WHERE word = ? AND source = ? AND target = ?", row[:3]).fetchone())

    def has(self, word, source, target):
        with closing(self.connect()) as db:
            return db.execute("SELECT 1 FROM words WHERE word = ? AND source = ? AND target = ?", (word, source, target)).fetchone() is not None

    def not_in_anki(self):
        """New words; "again" marks a spelling already saved for another pair of languages."""
        with closing(self.connect()) as db:
            return [{"id": r["id"], "word": r["word"], "again": bool(r["again"])} for r in db.execute(
                "SELECT id, word, EXISTS (SELECT 1 FROM words o WHERE o.word = w.word AND o.id < w.id) AS again FROM words w WHERE anki = 0 ORDER BY id")]

    def mark_in_anki(self, ids):
        with closing(self.connect()) as db, db:
            db.executemany("UPDATE words SET anki = 1 WHERE id = ?", [(int(i),) for i in ids])

    def all(self):
        with closing(self.connect()) as db:
            return [dict(r) for r in db.execute("SELECT * FROM words ORDER BY id DESC")]

    @staticmethod
    def count_in(path):
        """How many words another player folder has."""
        try:
            with closing(sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True)) as db:
                return db.execute("SELECT count(*) FROM words").fetchone()[0]
        except sqlite3.Error:
            return 0

    def copy_from(self, path):
        """Adds the words of another player folder, with their frames and audio. That folder is only read."""
        with tempfile.TemporaryDirectory() as tmp:
            copy = Path(tmp) / "words.db"
            with closing(sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True)) as src, closing(sqlite3.connect(str(copy))) as dst:
                src.backup(dst)
            theirs = Words(copy).all()  # also understands the first versions of the database
        added = 0
        with closing(self.connect()) as db, db:
            taken = {r[0] for r in db.execute("SELECT id FROM words")}
            for w in theirs:
                for kind in ("image", "audio"):
                    file = Path(path).parent / "media" / w[kind]
                    if not MEDIA_NAME.fullmatch(w[kind]) or not file.is_file():
                        w[kind] = ""
                    elif not (self.media / w[kind]).exists():
                        shutil.copyfile(file, self.media / w[kind])
                if w["id"] in taken:
                    w["id"] = None
            for w in sorted(theirs, key=lambda w: (w["id"] is None, w["id"])):  # first the free numbers, then new ones after them
                added += db.execute(f"INSERT OR IGNORE INTO words ({','.join(w)}) VALUES ({','.join('?' * len(w))})", list(w.values())).rowcount
        return added

    def apkg(self, ids=None):
        return build_apkg(sorted((w for w in self.all() if ids is None or w["id"] in ids), key=lambda w: w["id"]), self.media)


def note_fields(w):
    """Card fields: the text is escaped, the word is bold in the phrase."""
    def text(s):
        return html.escape(s, quote=False).replace("\x1f", " ").replace("\n", "<br>")
    phrase = re.sub(r"\s*\n\s*", " ", w["phrase"]) if "\n-" not in w["phrase"] else w["phrase"]
    form = r"\s+".join(re.escape(p) for p in w["form"].split())
    m = re.search(rf"(?<!\w){form}(?!\w)", phrase, re.I) if form else None
    marked = text(phrase) if not m else f"{text(phrase[:m.start()])}<b>{text(m[0])}</b>{text(phrase[m.end():])}"
    if not m and form and w["source"] in languages.SPACELESS:
        m = re.search(form, phrase)
    ipa = f"[{w['ipa']}]" if w["ipa"] else ""
    return [text(w["word"]), text(ipa), marked, text(w["translation"]), text(w["meanings"]), text(w["phrase_translated"]), text(w["title"]),
            f'<img src="{w["image"]}">' if w["image"] else "", f'[sound:{w["audio"]}]' if w["audio"] else ""]


def deck_id(source):
    """English keeps the original id, other languages get their own constant one."""
    return DECK_ID if source == "en" else DECK_ID + 1000000 * (1 + sorted(languages.LANGUAGES).index(source))


def build_apkg(words, media):
    now = int(time.time())
    decks = {deck_id(w["source"]): deck_name(w["source"]) for w in words} or {DECK_ID: deck_name("en")}
    fd, path = tempfile.mkstemp(suffix=".anki2")
    os.close(fd)
    try:
        with closing(sqlite3.connect(path)) as db, db:
            db.executescript("""
                CREATE TABLE col (id integer primary key, crt integer not null, mod integer not null, scm integer not null,
                    ver integer not null, dty integer not null, usn integer not null, ls integer not null, conf text not null,
                    models text not null, decks text not null, dconf text not null, tags text not null);
                CREATE TABLE notes (id integer primary key, guid text not null, mid integer not null, mod integer not null,
                    usn integer not null, tags text not null, flds text not null, sfld integer not null, csum integer not null,
                    flags integer not null, data text not null);
                CREATE TABLE cards (id integer primary key, nid integer not null, did integer not null, ord integer not null,
                    mod integer not null, usn integer not null, type integer not null, queue integer not null, due integer not null,
                    ivl integer not null, factor integer not null, reps integer not null, lapses integer not null, left integer not null,
                    odue integer not null, odid integer not null, flags integer not null, data text not null);
                CREATE TABLE revlog (id integer primary key, cid integer not null, usn integer not null, ease integer not null,
                    ivl integer not null, lastIvl integer not null, factor integer not null, time integer not null, type integer not null);
                CREATE TABLE graves (usn integer not null, oid integer not null, type integer not null);
                CREATE INDEX ix_notes_usn on notes (usn);
                CREATE INDEX ix_cards_usn on cards (usn);
                CREATE INDEX ix_revlog_usn on revlog (usn);
                CREATE INDEX ix_cards_nid on cards (nid);
                CREATE INDEX ix_cards_sched on cards (did, queue, due);
                CREATE INDEX ix_revlog_cid on revlog (cid);
                CREATE INDEX ix_notes_csum on notes (csum);""")
            db.execute("INSERT INTO col VALUES (1,?,?,?,11,0,0,0,?,?,?,?,'{}')", (
                now - now % 86400, now * 1000, now * 1000, json.dumps(CONF), json.dumps({str(MODEL_ID): model(now)}),
                json.dumps({"1": deck(1, "Default", now), **{str(i): deck(i, n, now) for i, n in decks.items()}}), json.dumps({"1": DCONF})))
            for n, w in enumerate(words):
                fields = note_fields(w)
                pair = "word-player:" if (w["source"], w["target"]) == ("en", "ru") else f"word-player:{w['source']}:{w['target']}:"
                guid = hashlib.sha1((pair + w["word"].lower()).encode()).hexdigest()[:16]
                note_id = DECK_ID + 1000 + w["id"]  # constant and unique
                csum = int(hashlib.sha1(html.unescape(fields[0]).encode()).hexdigest()[:8], 16)
                db.execute("INSERT INTO notes VALUES (?,?,?,?,-1,'',?,?,?,0,'')",
                           (note_id, guid, MODEL_ID, w["added"], "\x1f".join(fields), html.unescape(fields[0]), csum))
                db.execute("INSERT INTO cards VALUES (?,?,?,0,?,-1,0,0,?,0,0,0,0,0,0,0,0,'')", (note_id, note_id, deck_id(w["source"]), now, n + 1))
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(path, "collection.anki2")
            files = [f for w in words for f in (w["image"], w["audio"]) if f and (media / f).is_file()]
            for n, name in enumerate(files):
                z.write(media / name, str(n), zipfile.ZIP_STORED)
            z.writestr("media", json.dumps({str(n): name for n, name in enumerate(files)}))
        return out.getvalue()
    finally:
        os.unlink(path)


def deck(deck_id, name, now):
    return {"id": deck_id, "name": name, "mod": now, "usn": -1, "conf": 1, "desc": "", "dyn": 0, "collapsed": False,
            "browserCollapsed": False, "extendNew": 0, "extendRev": 0,
            "newToday": [0, 0], "revToday": [0, 0], "lrnToday": [0, 0], "timeToday": [0, 0]}


def model(now):
    return {"id": MODEL_ID, "name": "Word from a movie", "type": 0, "mod": now, "usn": -1, "sortf": 0, "did": DECK_ID,
            "tags": [], "vers": [], "css": CSS, "req": [[0, "any", [0]]],
            "latexPre": "\\documentclass{article}\\begin{document}", "latexPost": "\\end{document}",
            "flds": [{"name": f, "ord": i, "font": "Arial", "size": 20, "media": [], "rtl": False, "sticky": False} for i, f in enumerate(FIELDS)],
            "tmpls": [{"name": "Word", "ord": 0, "qfmt": FRONT, "afmt": BACK, "bqfmt": "", "bafmt": "", "did": None}]}


CONF = {"nextPos": 1, "estTimes": True, "activeDecks": [1], "sortType": "noteFld", "timeLim": 0, "sortBackwards": False,
        "addToCur": True, "curDeck": 1, "newBury": True, "newSpread": 0, "dueCounts": True, "curModel": str(MODEL_ID), "collapseTime": 1200}
DCONF = {"id": 1, "name": "Default", "mod": 0, "usn": 0, "maxTaken": 60, "autoplay": True, "timer": 0, "replayq": True, "dyn": False,
         "new": {"delays": [1, 10], "ints": [1, 4, 7], "initialFactor": 2500, "order": 1, "perDay": 20, "bury": True, "separate": True},
         "rev": {"perDay": 200, "ease4": 1.3, "fuzz": 0.05, "ivlFct": 1, "maxIvl": 36500, "minSpace": 1, "bury": True},
         "lapse": {"delays": [10], "mult": 0, "minInt": 1, "leechFails": 8, "leechAction": 0}}
