"""Дополнение Anki для плеера Learn English on Movie.

Раз в несколько секунд спрашивает у плеера на этом же компьютере новые слова
и добавляет их в колоду. По просьбе плеера открывает повторение этой колоды.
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

DECK = "English from Movies"
TYPE = "Word from a movie"
OLD_DECK, OLD_TYPE = "Английский из фильмов", "Слово из фильма"
SETTINGS = Path(__file__).with_name("player.json")
busy = False


def ask(path, data=None):
    port = json.loads(SETTINGS.read_text("utf-8"))["port"]
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", headers={"Content-Type": "application/json"},
                                 data=None if data is None else json.dumps(data).encode())
    # без системного прокси: плеер работает на этом же компьютере
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=5) as r:
        return r.read()


def due():
    """Сколько карточек колоды Anki предлагает сегодня."""
    deck_id = mw.col.decks.id_for_name(DECK)
    if not deck_id:
        return 0
    node = mw.col.decks.find_deck_in_tree(mw.col.sched.deck_due_tree(), deck_id)
    return node.new_count + node.learn_count + node.review_count if node else 0


def exists(col, word):
    """Слово уже есть первым полем какой-нибудь карточки, пусть и в другой колоде."""
    rows = col.db.list("select flds from notes where csum = ?", field_checksum(word))
    return any(strip_html(f.split("\x1f")[0]).strip().lower() == word.lower() for f in rows)


def poll():
    global busy
    if busy or not mw.col:
        return
    busy = True
    state = {"due": due()}
    mw.taskman.run_in_background(lambda: json.loads(ask("/api/anki/poll", state)), answered, uses_collection=False)


def answered(future):
    global busy
    try:
        reply = future.result()
    except Exception:  # плеер не запущен
        busy = False
        return
    if not mw.col:
        busy = False
    elif reply["words"]:
        add(reply)
    else:
        finish(reply)


def add(reply):
    ids = [w["id"] for w in reply["words"]]

    def work(col):
        new = [str(w["id"]) for w in reply["words"] if not exists(col, w["word"])]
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
    deck_id = mw.col and mw.col.decks.id_for_name(DECK)
    if reply["review"] and deck_id:
        mw.col.decks.select(deck_id)
        mw.moveToState("review")
        mw.showNormal()
        mw.raise_()
        mw.activateWindow()


def rename_old(col):
    """Русские названия первой версии меняем на английские; карточки и расписание остаются на месте."""
    deck, kind = col.decks.id_for_name(OLD_DECK), col.models.by_name(OLD_TYPE)
    if deck and not col.decks.id_for_name(DECK):
        col.decks.rename(deck, DECK)
    if kind and not col.models.by_name(TYPE):
        kind["name"], kind["tmpls"][0]["name"] = TYPE, "Word"
        col.models.update_dict(kind)
    return bool(deck or kind)


def opened():
    if rename_old(mw.col):
        mw.reset()
    timer.start(2000)


timer = QTimer(mw)
timer.timeout.connect(poll)
gui_hooks.profile_did_open.append(opened)
gui_hooks.profile_will_close.append(timer.stop)
