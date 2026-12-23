"""Связь плеера с программой Anki: установка дополнения, запуск, состояние."""
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent


def data_folder():
    if os.environ.get("ANKI_BASE"):
        return Path(os.environ["ANKI_BASE"])
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/Anki2"
    if os.name == "nt":
        return Path(os.environ.get("APPDATA", Path.home())) / "Anki2"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "Anki2"


class Anki:
    def __init__(self, port):
        self.port = port
        self.addon = data_folder() / "addons21" / "learn_english_on_movie"
        self.seen = 0.0      # когда дополнение отзывалось в последний раз
        self.due = None      # сколько карточек ждёт повторения
        self.review = 0.0    # когда попросили открыть повторение
        if self.addon.exists():
            self.install()   # обновить дополнение вместе с плеером

    def install(self):
        self.addon.mkdir(parents=True, exist_ok=True)
        for f in ("__init__.py", "manifest.json"):
            shutil.copyfile(HERE / "anki_addon" / f, self.addon / f)
        (self.addon / "player.json").write_text(json.dumps({"port": self.port}), "utf-8")

    def status(self):
        running = time.monotonic() - self.seen < 15 if self.seen else False
        return {"found": data_folder().exists(), "connected": self.addon.exists(), "running": running, "due": self.due if running else None}

    def poll(self, due, words):
        self.seen, self.due = time.monotonic(), int(due)
        review = bool(self.review) and time.monotonic() - self.review < 180
        self.review = 0.0
        return {"words": [{"id": w["id"], "word": w["word"]} for w in words], "review": review}

    def launch(self, front):
        """Запустить Anki: незаметно в фоне или на переднем плане."""
        if os.environ.get("WORD_PLAYER_NO_ANKI"):
            return
        if sys.platform == "darwin":
            subprocess.Popen(["open"] + ([] if front else ["-g", "-j"]) + ["-a", "Anki"], stderr=subprocess.DEVNULL)
            return
        if self.status()["running"]:
            return  # окно поднимет дополнение
        local = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Anki/anki.exe"
        exe = shutil.which("anki") or (str(local) if os.name == "nt" and local.exists() else None)
        if exe:
            subprocess.Popen([exe], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def start_review(self):
        self.review = time.monotonic()
        self.launch(front=True)
