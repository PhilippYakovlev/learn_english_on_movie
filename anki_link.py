"""Connection to the Anki app: installs the add-on, starts Anki, keeps its state."""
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
    def __init__(self, port, enabled=True):
        self.port, self.enabled = port, enabled
        self.addon = data_folder() / "addons21" / "learn_english_on_movie"
        self.seen = 0.0      # when the add-on last answered
        self.woken = float("-inf")  # when the player last started Anki by itself
        self.due = None      # how many cards are due
        self.review = 0.0    # when a review was requested
        if enabled and self.addon.exists():
            self.install()   # keep the add-on the same version as the player

    def install(self):
        if not self.enabled:
            raise ValueError("Use Export for Anki instead")
        self.addon.mkdir(parents=True, exist_ok=True)
        for f in ("__init__.py", "manifest.json"):
            shutil.copyfile(HERE / "anki_addon" / f, self.addon / f)
        (self.addon / "player.json").write_text(json.dumps({"port": self.port}), "utf-8")

    def status(self):
        if not self.enabled:
            return {"found": False, "connected": False, "running": False, "due": None}
        running = time.monotonic() - self.seen < 15 if self.seen else False
        return {"found": data_folder().exists(), "connected": self.addon.exists(), "running": running, "due": self.due if running else None}

    def poll(self, data, words, deck):
        # the count may still be for the deck of the previous language
        self.seen, self.due = time.monotonic(), int(data["due"]) if data.get("deck", deck) == deck else None
        review = bool(self.review) and time.monotonic() - self.review < 180
        self.review = 0.0
        return {"words": words, "deck": deck, "review": review}

    def launch(self, front):
        """Starts Anki quietly in the background or in front."""
        if os.environ.get("WORD_PLAYER_NO_ANKI"):
            return
        if sys.platform == "darwin":
            subprocess.Popen(["open"] + ([] if front else ["-g", "-j"]) + ["-a", "Anki"], stderr=subprocess.DEVNULL)
            return
        if self.status()["running"]:
            return  # the add-on will raise the window
        local = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Anki/anki.exe"
        exe = shutil.which("anki") or (str(local) if os.name == "nt" and local.exists() else None)
        if exe:
            subprocess.Popen([exe], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def wake(self):
        """Starts Anki in the background when words are waiting, at most once in half an hour: it may be closed on purpose."""
        status, now = self.status(), time.monotonic()
        if status["connected"] and not status["running"] and now - self.woken > 1800:
            self.woken = now
            self.launch(front=False)

    def start_review(self):
        self.review = time.monotonic()
        self.launch(front=True)
