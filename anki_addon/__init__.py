"""Anki add-on for the Learn English on Movie player.

Every few seconds it asks the player on this computer for new words and adds them
to a deck. When the player asks, it opens the review of that deck.
"""
import json
import os
import tempfile
import urllib.request
from pathlib import Path

from anki.collection import ImportAnkiPackageOptions, ImportAnkiPackageRequest
from anki.utils import field_checksum, strip_html
from aqt import gui_hooks, mw
from aqt.operations import CollectionOp
from aqt.qt import QTimer

TYPE = "Word from a movie"
SETTINGS = Path(__file__).with_name("player.json")
deck = "English from Movies"  # the player tells which deck is in use
busy = False


def ask(path, data=None):
    port = json.loads(SETTINGS.read_text("utf-8"))["port"]
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", headers={"Content-Type": "application/json"},
                                 data=None if data is None else json.dumps(data).encode())
    # no system proxy: the player runs on this computer
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=5) as r:
        return r.read()


def due():
    """How many cards of the deck Anki offers today."""
    deck_id = mw.col.decks.id_for_name(deck)
    if not deck_id:
        return 0
    node = mw.col.decks.find_deck_in_tree(mw.col.sched.deck_due_tree(), deck_id)
    return node.new_count + node.learn_count + node.review_count if node else 0


def exists(col, word):
    """The word is already the first field of some note, even in another deck."""
    rows = col.db.list("select flds from notes where csum = ?", field_checksum(word))
    return any(strip_html(f.split("\x1f")[0]).strip().lower() == word.lower() for f in rows)


def poll():
    global busy
    if busy or not mw.col:
        return
    busy = True
    state = {"due": due(), "deck": deck}
    mw.taskman.run_in_background(lambda: json.loads(ask("/api/anki/poll", state)), answered, uses_collection=False)


def answered(future):
    global busy, deck
    try:
        reply = future.result()
    except Exception:  # the player is not running
        busy = False
        return
    deck = reply.get("deck", deck)
    if not mw.col:
        busy = False
    elif reply["words"]:
        add(reply)
    else:
        finish(reply)


def add(reply):
    ids = [w["id"] for w in reply["words"]]

    def work(col):
        # "again": the same spelling was saved for another pair of languages, so it needs its own card
        new = [str(w["id"]) for w in reply["words"] if w.get("again") or not exists(col, w["word"])]
        fd, path = tempfile.mkstemp(suffix=".apkg")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(ask("/words.apkg?ids=" + (",".join(new) or "0")))
            return col.import_anki_package(ImportAnkiPackageRequest(package_path=path, options=ImportAnkiPackageOptions()))
        finally:
            os.unlink(path)

    def done(_result):
        mw.taskman.run_in_background(lambda: ask("/api/anki/done", {"ids": ids}), lambda f: (f.exception(), finish(reply)), uses_collection=False)

    CollectionOp(mw, work).success(done).failure(failed).run_in_background()


def failed(error):
    global busy
    busy = False
    print("learn_english_on_movie:", error)


def finish(reply):
    global busy
    busy = False
    deck_id = mw.col and mw.col.decks.id_for_name(deck)
    if reply["review"] and deck_id:
        mw.col.decks.select(deck_id)
        mw.moveToState("review")
        mw.showNormal()
        mw.raise_()
        mw.activateWindow()


def rename_old(col):
    """Names from the first versions, which were in Russian. Cards and their schedule stay in place."""
    old_deck, old_type = "\u0410\u043d\u0433\u043b\u0438\u0439\u0441\u043a\u0438\u0439 \u0438\u0437 \u0444\u0438\u043b\u044c\u043c\u043e\u0432", "\u0421\u043b\u043e\u0432\u043e \u0438\u0437 \u0444\u0438\u043b\u044c\u043c\u0430"
    changed = False
    deck_id = col.decks.id_for_name(old_deck)
    if deck_id and not col.decks.id_for_name("English from Movies"):
        col.decks.rename(deck_id, "English from Movies")
        changed = True
    kind = col.models.by_name(TYPE) or col.models.by_name(old_type)
    if kind and (kind["name"] != TYPE or any(f["name"] == "PhraseRu" for f in kind["flds"])):
        kind["name"], kind["tmpls"][0]["name"] = TYPE, "Word"
        for f in kind["flds"]:
            if f["name"] == "PhraseRu":
                f["name"] = "PhraseTranslation"
        col.models.update_dict(kind)
        changed = True
    return changed


def opened():
    if rename_old(mw.col):
        mw.reset()
    timer.start(2000)


timer = QTimer(mw)
timer.timeout.connect(poll)
gui_hooks.profile_did_open.append(opened)
gui_hooks.profile_will_close.append(timer.stop)
