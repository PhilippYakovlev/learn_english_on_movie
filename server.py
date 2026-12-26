#!/usr/bin/env python3
"""Local video player: click a subtitle word to translate it.

Usage: python3 server.py [--open] [folder with videos]
The folder and the languages can also be chosen on the page. Videos and subtitles
are only read. Everything the player creates is in ./cache and ./data.

The desktop app (./desktop) runs the same server with WORD_PLAYER_HOME set: cache and data
are then in that folder, and the server stops together with the app.
"""
import hashlib
import html
import json
import os
import re
import shutil
import sqlite3
import ssl
import string
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import languages
from anki_link import Anki
from cards import Cards
from words import MEDIA_NAME, Words, deck_name

HERE = Path(__file__).resolve().parent
APP = bool(os.environ.get("WORD_PLAYER_HOME"))
HOME = Path(os.environ["WORD_PLAYER_HOME"]) if APP else HERE
CACHE = HOME / "cache"
WORDS_DB = HOME / "data" / "words.db"  # not in cache: the cache may be deleted, the words may not
SETTINGS = CACHE / "settings.json"
PORT = int(os.environ.get("WORD_PLAYER_PORT", "8765"))
KEEP_VIDEOS = 3    # how many prepared videos to keep on disk
MAX_VIDEOS = 500   # show no more than this from one folder
SCAN_SECONDS = 5   # how long to look for videos in subfolders
SKIP_DIRS = {"Library", "node_modules", "Windows", "Program Files", "Program Files (x86)", "AppData"}
BUNDLES = {".app", ".photoslibrary", ".imovielibrary", ".fcpbundle", ".bundle", ".framework"}
VIDEO_EXT = {".mp4", ".mkv", ".m4v", ".mov"}


def tool(name):
    """ffmpeg from PATH or the usual places: PATH can be short after a double-click start."""
    if os.environ.get("WORD_PLAYER_BIN"):
        return shutil.which(name, path=os.environ["WORD_PLAYER_BIN"])
    places = [HERE, HERE / "bin", Path("/opt/homebrew/bin"), Path("/usr/local/bin")]
    return shutil.which(name) or next(
        (hit for p in places if (hit := shutil.which(name, path=str(p)))), None)


# Python from python.org does not see the macOS certificates, so name them explicitly
TLS = ssl.create_default_context(cafile="/etc/ssl/cert.pem" if os.path.exists("/etc/ssl/cert.pem") else None)
TEXT_SUBS = {"mov_text", "subrip", "ass", "ssa", "webvtt"}

IRREGULAR = {}
for row in """be am is are was were been|become became|begin began begun|bend bent|bet bet|bind bound|bite bit bitten
bleed bled|blow blew blown|break broke broken|breed bred|bring brought|build built|burn burnt|buy bought|catch caught
choose chose chosen|cling clung|come came|creep crept|deal dealt|dig dug|do does did done|draw drew drawn|dream dreamt
drink drank drunk|drive drove driven|eat ate eaten|fall fell fallen|feed fed|feel felt|fight fought|find found|flee fled
fling flung|fly flew flown|forbid forbade forbidden|forget forgot forgotten|forgive forgave forgiven|freeze froze frozen
get got gotten|give gave given|go goes went gone|grind ground|grow grew grown|hang hung|have has had|hear heard|hide hid hidden
hold held|keep kept|kneel knelt|know knew known|lay laid|lead led|leave left|lend lent|lie lay lain|light lit|lose lost
make made|mean meant|meet met|pay paid|ride rode ridden|ring rang rung|rise rose risen|run ran|say said|see saw seen
seek sought|sell sold|send sent|shake shook shaken|shine shone|shoot shot|show shown|shrink shrank shrunk|sing sang sung
sink sank sunk|sit sat|slay slew slain|sleep slept|slide slid|speak spoke spoken|spend spent|spin spun|spring sprang sprung
stand stood|steal stole stolen|stick stuck|sting stung|strike struck stricken|strive strove striven|swear swore sworn
sweep swept|swim swam swum|swing swung|take took taken|teach taught|tear tore torn|tell told|think thought|throw threw thrown
understand understood|wake woke woken|wear wore worn|weave wove woven|weep wept|win won|write wrote written
man men|woman women|child children|foot feet|tooth teeth|mouse mice|wolf wolves|knife knives|life lives|wife wives""".replace("\n", "|").split("|"):
    base, *forms = row.split()
    for form in forms:
        if form != base:
            IRREGULAR.setdefault(form, base)

lock = threading.Lock()
settings_lock = threading.Lock()
jobs = {}      # id -> "working" | "ready" | error text
percent = {}   # id -> how much of the video is prepared
library = {}   # id -> video description
probed = {}    # id -> tracks of the file


# ---------- videos ----------

def probe(path):
    out = subprocess.run(
        [tool("ffprobe"), "-v", "error", "-show_entries",
         "format=duration:stream=index,codec_type,codec_name,channels:stream_tags=language,title,handler_name", "-of", "json", str(path)],
        capture_output=True, check=True).stdout
    data = json.loads(out)
    for t in data["streams"]:
        t["length"] = float(data.get("format", {}).get("duration") or 0)
    return data["streams"]


def tracks(streams, kind):
    """First track of each language. Untagged subtitle tracks are under an empty string."""
    found = {}
    for t in streams:
        if t["codec_type"] == kind and (kind != "subtitle" or t["codec_name"] in TEXT_SUBS):
            found.setdefault(languages.from_tag(t.get("tags", {}).get("language")), t)
    return found


def settings():
    try:
        data = json.loads(SETTINGS.read_text("utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_settings(**changes):
    SETTINGS.write_text(json.dumps({**settings(), **changes}, ensure_ascii=False), "utf-8")


def pair():
    """The language being learned and the language to translate into."""
    data = settings()
    source, target = data.get("source", "en"), data.get("target", "ru")
    return (source, target) if source in languages.LANGUAGES and target in languages.LANGUAGES else ("en", "ru")


def library_folder():
    folder = settings().get("folder")
    return Path(folder) if folder and Path(folder).is_dir() else None


def same_folder(a, b):
    try:
        return a == b or os.path.samefile(a, b)
    except OSError:
        return False


def favorites():
    """The folders saved by the person. One on a disconnected drive stays in the list."""
    now, saved = library_folder(), settings().get("favorites", [])
    return [{"path": f, "name": Path(f).name or f, "parent": Path(f).parent.name, "found": Path(f).is_dir(),
             "open": bool(now) and same_folder(f, str(now))} for f in saved]


def set_favorite(path, on):
    with settings_lock:
        saved = settings().get("favorites", [])
        if not on:
            saved = [f for f in saved if f != path]
        else:
            path = browse(path)["path"]
            if not any(same_folder(f, path) for f in saved):
                saved.append(path)
        save_settings(favorites=saved)


def find_videos(folder):
    """Videos in the folder and below, nearest first. Time-limited, so a whole disk does not hang the player."""
    out, queue, deadline = [], deque([str(folder)]), time.monotonic() + SCAN_SECONDS
    while queue:
        if time.monotonic() > deadline or len(out) >= MAX_VIDEOS:
            return sorted(out[:MAX_VIDEOS]), False
        try:
            entries = list(os.scandir(queue.popleft()))
        except OSError:
            continue
        for e in entries:
            try:
                if e.name.startswith((".", "$")):
                    continue
                if e.is_dir(follow_symlinks=False):
                    if e.name not in SKIP_DIRS and Path(e.name).suffix.lower() not in BUNDLES:
                        queue.append(e.path)
                elif Path(e.name).suffix.lower() in VIDEO_EXT:
                    out.append(Path(e.path))
            except OSError:
                continue
    return sorted(out), True


def describe(path, alone):
    try:
        st = path.stat()
        key = hashlib.sha1(f"{path}|{st.st_size}|{int(st.st_mtime)}".encode("utf-8", "replace")).hexdigest()[:16]
        streams = probed[key] = probed.get(key) or probe(path)
        video = next(s for s in streams if s["codec_type"] == "video")
    except (OSError, subprocess.CalledProcessError, ValueError, KeyError, StopIteration):
        return None
    files = sidecars(path, alone)
    return {"id": key, "path": path, "title": title(path), "folder": path.parent.name, "video": video,
            "audio": tracks(streams, "audio"), "subs": {**{f["lang"]: f for f in reversed(files) if f["lang"]}, **tracks(streams, "subtitle")},
            "streams": streams, "files": files}


def source_subs(item, source):
    """Subtitles in the language being learned; unlabelled ones are given the benefit of the doubt."""
    return item["subs"].get(source) or item["subs"].get("") or (source != "en" and languages.LANGUAGES[source][2] and item["subs"].get("latin")) or None


def audio_track(item, source, chosen=None):
    """The audio track picked in the player, otherwise the one in the language being learned."""
    for t in item["streams"]:
        if t["codec_type"] == "audio" and str(t["index"]) == chosen:
            return t
    return item["audio"].get(source) or next(iter(sorted(item["audio"].values(), key=lambda t: t["index"])), None)


def scan():
    folder = library_folder()
    videos, complete = find_videos(folder) if folder else ([], True)
    per_folder = {}
    for v in videos:
        per_folder[v.parent] = per_folder.get(v.parent, 0) + 1
    with ThreadPoolExecutor(4) as pool:
        items = [i for i in pool.map(lambda v: describe(v, per_folder[v.parent] == 1), videos) if i]
    with lock:
        library.clear()
        library.update((i["id"], i) for i in items)
    return items, complete


def track_label(track, code, stem=""):
    """For example "Russian · Dub Kravets"."""
    tags = track.get("tags", {})
    note = tags.get("title") or tags.get("handler_name") or ""
    if "file" in track:
        name = track["file"].name
        note = name[len(stem):].lstrip("._- ") if name.startswith(stem) and len(name) > len(stem) + 5 else name
    elif note.lower().replace(" ", "") in ("soundhandler", "subtitlehandler", "videohandler") or note.startswith(("GPAC", "Core Media")):
        note = ""
    known = languages.name(code) if code in languages.LANGUAGES else ""
    return " · ".join(x for x in (known, note) if x) or f"Track {track.get('index', '')}"


def choices(item, source, target, audio=None, sub=None):
    """Tracks for the player menu and what is chosen now. The languages follow the chosen subtitles."""
    texts = {str(t["index"]): (t, languages.from_tag(t.get("tags", {}).get("language")))
             for t in item["streams"] if t["codec_type"] == "subtitle" and t["codec_name"] in TEXT_SUBS}
    texts.update((f"file:{f['file'].name}", (f, f["lang"])) for f in item["files"])
    sounds = [(str(t["index"]), t, languages.from_tag(t.get("tags", {}).get("language"))) for t in item["streams"] if t["codec_type"] == "audio"]
    if sub != "off" and sub not in texts:
        default = source_subs(item, source)
        sub = next((k for k, (t, _) in texts.items() if t is default), "off")
    code = texts[sub][1] if sub in texts else ""
    if code in languages.LANGUAGES and code != source:
        # subtitles in the translation language are translated back into the language being learned
        source, target = code, source if code == target else target
    playing = audio_track(item, pair()[0], audio)
    return {"audio": [{"id": i, "label": track_label(t, c)} for i, t, c in sounds], "audioNow": str(playing["index"]) if playing else "",
            "subs": [{"id": i, "label": track_label(t, c, item["path"].stem)} for i, (t, c) in texts.items()], "subsNow": sub,
            "source": source, "target": target, "track": texts[sub][0] if sub in texts else None}


# ---------- subtitle files next to the video ----------

def read_text(path):
    raw = path.read_bytes()
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16", "replace")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1251", "replace")


def sidecar_lang(path, rest):
    """Language of an .srt file: from its name (movie.en.srt), otherwise from the text itself."""
    tokens = [t for t in re.split(r"[^a-z]+", rest.lower()) if t]
    for n, t in enumerate(tokens):
        # two letters may be an ordinary word, so they count only at the end; "hi" there means "hearing impaired"
        if t in languages.TAGS and (len(t) > 2 or n == len(tokens) - 1) and t != "hi":
            return languages.TAGS[t]
    if set(tokens) - {"forced", "sdh", "hi", "cc", "full"}:
        return None  # unknown label, for example a bilingual file
    text = re.sub(r"<[^>]+>|\{\\[^}]*\}", "", read_text(path))
    cyrillic, latin = len(re.findall("[\u0400-\u04ff]", text)), len(re.findall("[a-z]", text, re.I))
    if cyrillic > 3 * latin:
        return "uk" if re.search("[\u0456\u0457\u0454\u0491]", text, re.I) else "ru"
    if latin <= 20 * cyrillic:
        return None
    # English differs from other Latin-script languages by its most common words
    common = len(re.findall(r"\b(?:the|you|and|is|what|that)\b", text, re.I))
    return "en" if common > 0.03 * len(re.findall(r"\w+", text)) else "latin"


def sidecars(path, alone):
    """.srt files next to the video. If it is the only video there, any name and a Subs folder will do."""
    found = []
    try:
        files = [f for f in path.parent.iterdir() if f.suffix.lower() == ".srt"]
        if alone:
            for sub in path.parent.iterdir():
                if sub.name.lower() in ("subs", "subtitles") and sub.is_dir():
                    files += [f for f in sub.iterdir() if f.suffix.lower() == ".srt"]
        for f in sorted(files, key=lambda f: ("forced" in f.name.lower(), len(f.name), f.name)):
            same = f.stem.lower().startswith(path.stem.lower())
            if f.name.startswith(".") or not (same or alone):
                continue
            lang = sidecar_lang(f, f.stem[len(path.stem):] if same else f.stem)
            found.append({"file": f, "lang": lang})
    except OSError:
        pass
    return found


# ---------- choosing a folder ----------

def browse(where):
    home = Path.home()
    folder = Path(where).expanduser() if where else (library_folder() or home)
    if not folder.is_absolute() or not folder.is_dir():
        raise ValueError("There is no such folder")
    folder = folder.resolve()
    try:
        entries = [e for e in os.scandir(folder) if not e.name.startswith((".", "$"))]
    except PermissionError:
        raise ValueError("The system does not allow access to this folder") from None
    dirs, videos = [], []
    for e in entries:
        try:
            if e.is_dir():
                if Path(e.name).suffix.lower() in BUNDLES:
                    continue
                dirs.append({"name": e.name, "path": e.path})
            elif Path(e.name).suffix.lower() in VIDEO_EXT:
                videos.append(e.name)
        except OSError:
            continue
    places = [("Home", home), ("Downloads", home / "Downloads"), ("Movies", home / "Movies"), ("Videos", home / "Videos"),
              ("Drives", Path("/Volumes")), ("Drives", Path("/media"))]
    if os.name == "nt":
        places += [(f"Drive {d}:", Path(f"{d}:\\")) for d in string.ascii_uppercase]
    return {"path": str(folder), "parent": str(folder.parent) if folder.parent != folder else "",
            "dirs": sorted(dirs, key=lambda d: d["name"].lower()), "videos": sorted(videos)[:MAX_VIDEOS],
            "places": [{"name": n, "path": str(p)} for n, p in places if p.is_dir()]}


def title(path):
    m = re.match(r"(.+?)[. _]+s(\d+)e(\d+)[. _]*(.*)", path.stem, re.I)
    if not m:
        return path.stem.replace(".", " ")
    name = re.split(r"[. _](?:BDRip|BluRay|WEB|HDTV|HDRip|DVDRip|\d{3,4}p|x26[45])", m[4], maxsplit=1, flags=re.I)[0]
    return f"{m[1].replace('.', ' ')} · {int(m[2])}×{int(m[3]):02d} · {name.replace('.', ' ')}".rstrip(" ·")


def video_file(item, source, audio=None):
    track = audio_track(item, source, audio)
    return CACHE / f"{item['id']}-{track['index'] if track else 0}.mp4"


def prepare(item, source, chosen):
    """A copy with one audio track, in the language being learned: browsers cannot switch tracks."""
    out, audio = video_file(item, source, chosen), audio_track(item, source, chosen)
    key = out.name
    part = out.with_suffix(".part")
    cmd = [tool("ffmpeg"), "-v", "error", "-nostdin", "-y", "-i", str(item["path"]), "-map", f"0:{item['video']['index']}"]
    if audio:
        cmd += ["-map", f"0:{audio['index']}"]
    cmd += ["-c:v", "copy"]
    if (audio or {}).get("codec_name") == "aac":
        cmd += ["-c:a", "copy"]
    elif audio:
        # surround sound becomes stereo: with the fast coder a long film takes a minute instead of five
        cmd += ["-c:a", "aac", "-aac_coder", "fast", "-b:a", "192k"] + (["-ac", "2"] if audio.get("channels", 2) > 2 else [])
    if item["video"]["codec_name"] == "hevc":
        cmd += ["-tag:v", "hvc1"]
    cmd += ["-map_chapters", "-1", "-progress", "pipe:1", "-f", "mp4", str(part)]
    try:
        with tempfile.TemporaryFile() as errors:  # a damaged file can give more errors than a pipe holds
            with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=errors, encoding="utf-8", errors="replace") as run:
                for line in run.stdout:
                    m = re.match(r"out_time_us=(\d+)", line)
                    if m and item["video"]["length"]:
                        percent[key] = min(99, int(int(m[1]) / 1e4 / item["video"]["length"]))
            errors.seek(0)
            message = errors.read().decode("utf-8", "replace").strip()[-300:]
        if run.returncode:
            part.unlink(missing_ok=True)
            jobs[key] = "Could not prepare the video: " + message
            return
        part.replace(out)
        old = sorted(CACHE.glob("*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True)
        for p in old[KEEP_VIDEOS:]:
            try:
                p.unlink()
            except OSError:
                pass  # Windows does not delete a file that is open
        jobs[key] = "ready"
    except OSError as e:
        jobs[key] = f"Could not prepare the video: {e}"


def start_prepare(item, source, audio=None):
    out = video_file(item, source, audio)
    key = out.name
    with lock:
        if out.exists():
            os.utime(out)
            jobs[key] = "ready"
        elif jobs.get(key) != "working":
            jobs[key] = "working"
            percent[key] = 0
            threading.Thread(target=prepare, args=(item, source, audio), daemon=True).start()
        return {"state": jobs[key], "percent": percent.get(key, 0)}


def read_subs(item, source):
    if not source:
        return []
    if "file" in source:
        srt = read_text(source["file"])
    else:
        srt = subprocess.run(
            [tool("ffmpeg"), "-v", "error", "-nostdin", "-i", str(item["path"]), "-map", f"0:{source['index']}", "-f", "srt", "-"],
            capture_output=True, check=True).stdout.decode("utf-8", "replace")
    cues = []
    stamp = r"(\d+):(\d+):(\d+)[,.](\d+)"
    for block in re.split(r"\n\s*\n", srt.replace("\r", "")):
        m = re.search(stamp + r"\s*-->\s*" + stamp + r"[^\n]*\n(.*)", block, re.S)
        if not m:
            continue
        n = [int(x) for x in m.groups()[:8]]
        text = re.sub(r"<[^>]+>|\{\\[^}]*\}", "", m[9]).strip()
        if text:
            cues.append({"s": n[0] * 3600 + n[1] * 60 + n[2] + n[3] / 1000,
                         "e": n[4] * 3600 + n[5] * 60 + n[6] + n[7] / 1000, "t": text})
    return sorted(cues, key=lambda c: c["s"])


def subtitles(item, track, target):
    """Lines in the language being learned, each with the translated line that is on screen at the same time."""
    lines, translated = read_subs(item, track), read_subs(item, item["subs"].get(target))
    for cue in lines:
        parts = []
        for t in translated:
            common = min(cue["e"], t["e"]) - max(cue["s"], t["s"])
            if common > 0.35 * min(cue["e"] - cue["s"], t["e"] - t["s"]):
                parts.append(t["t"])
        cue["tr"] = "\n".join(parts)
    return lines


def add_bases(lines):
    """English base forms of the words in each line, so that saved "make" is also marked in "makes"."""
    for cue in lines:
        tokens = re.findall(r"[^\W_]+(?:['\u2019\-][^\W_]+)*", cue["t"].lower().replace("\u2019", "'"))
        cue["bases"] = {t: b for t in tokens if (b := base_forms(t))}
    return lines


def clip(item, source_lang, start, end, at):
    """A frame and the audio of the line for the card. The card is fine without them, so errors do not matter."""
    audio = audio_track(item, source_lang)
    start, end = max(0.0, start - 0.2), min(end + 0.3, start + 20)
    name = "movie-" + hashlib.sha1(f"{item['id']}|{source_lang}|{start:.2f}|{at:.1f}".encode()).hexdigest()[:16]
    base = [tool("ffmpeg"), "-v", "error", "-nostdin", "-y"]
    source, made = str(item["path"]), {"image": "", "audio": ""}
    jobs_ = {"image": (name + ".jpg", ["-ss", f"{at:.3f}", "-i", source, "-map", f"0:{item['video']['index']}", "-frames:v", "1", "-vf", "scale='min(640,iw)':-2", "-q:v", "4"])}
    if audio:
        jobs_["audio"] = (name + ".mp3", ["-ss", f"{start:.3f}", "-t", f"{end - start:.3f}", "-i", source, "-map", f"0:{audio['index']}", "-ac", "1", "-b:a", "96k"])
    for kind, (file, args) in jobs_.items():
        out = words.media / file
        try:
            subprocess.run(base + args + ["-map_metadata", "-1", str(out)], capture_output=True, check=True, timeout=20)
            made[kind] = file if out.stat().st_size else ""
        except (OSError, subprocess.SubprocessError):
            out.unlink(missing_ok=True)
    return made


thumbs = threading.Semaphore(2)


def thumbnail(item):
    """A small frame for the list of videos."""
    out = CACHE / "thumbs" / f"{item['id']}.jpg"
    with thumbs:
        for at in ("240", "20", "0"):  # a short video has no fourth minute
            if out.exists():
                break
            out.parent.mkdir(exist_ok=True)
            subprocess.run([tool("ffmpeg"), "-v", "error", "-nostdin", "-y", "-ss", at, "-i", str(item["path"]), "-map", f"0:{item['video']['index']}",
                            "-frames:v", "1", "-vf", "scale=480:-2", "-q:v", "5", "-map_metadata", "-1", str(out)], capture_output=True, timeout=30)
    return out.read_bytes()


def old_players():
    """Folders of the browser version in the home folder, to offer their words in the app.
    Documents, Desktop and similar are skipped: macOS would ask for access to them."""
    found = []
    for folder in Path.home().iterdir():
        db = folder / "data" / "words.db"
        try:
            if folder.name not in ("Desktop", "Documents", "Downloads", "Library", "Movies", "Music", "Pictures", "Public") and not folder.name.startswith(".") \
                    and db.is_file() and (folder / "player.html").is_file():
                found.append(db)
        except OSError:
            continue
    return found


# ---------- translation ----------

class Dictionary:
    """Words and phrases from Google Translate, with MyMemory as a backup. Results are kept on disk."""

    def __init__(self):
        self.file = CACHE / "dictionary.json"
        try:
            self.data = json.loads(self.file.read_text("utf-8"))
        except (OSError, ValueError):
            self.data = {}

    def get(self, text, source, target):
        key = text if (source, target) == ("en", "ru") else f"{source}|{target}|{text}"
        if key in self.data:
            return self.data[key]
        try:
            res = self.google(text, source, target)
        except OSError:
            # the backup has no dictionary entry; not written to disk, so that a full answer can replace it later
            res = self.data[key] = self.mymemory(text, source, target)
            return res
        with lock:
            self.data[key] = res
            tmp = self.file.with_suffix(".tmp")
            full = {k: v for k, v in self.data.items() if not v.get("spare")}
            tmp.write_text(json.dumps(full, ensure_ascii=False), "utf-8")
            tmp.replace(self.file)
        return res

    @staticmethod
    def fetch(url):
        req = urllib.request.Request(url, headers={"User-Agent": "word-player"})
        with urllib.request.urlopen(req, timeout=8, context=TLS) as r:
            return json.load(r)

    def mymemory(self, text, source, target):
        raw = self.fetch("https://api.mymemory.translated.net/get?" + urllib.parse.urlencode({"q": text, "langpair": f"{source}|{target}"}))
        main = html.unescape((raw.get("responseData") or {}).get("translatedText") or "").strip()
        # on an error, or without a translation, the service returns the original text or a warning
        same = main.lower() == text.lower() and (" " in text or not languages.LANGUAGES[target][2])
        if str(raw.get("responseStatus")) != "200" or not main or same or main.startswith("MYMEMORY WARNING"):
            raise OSError("the translator did not answer")
        return {"main": main, "ipa": "", "dict": [], "spare": True}

    def google(self, text, source, target):
        query = urllib.parse.urlencode(
            [("client", "gtx"), ("sl", source), ("tl", target), ("dt", "t"), ("dt", "bd"), ("dt", "rm"), ("dj", "1"), ("q", text)])
        raw = self.fetch("https://translate.googleapis.com/translate_a/single?" + query)
        sentences = raw.get("sentences", [])
        return {"main": "".join(s.get("trans", "") for s in sentences).strip(),
               "ipa": next((s["src_translit"] for s in sentences if s.get("src_translit")), ""),
               "dict": [{"pos": d.get("pos", ""),
                         "terms": [e["word"] for i, e in enumerate(d.get("entry", [])) if i < 6 and (i < 2 or e.get("score", 0) > 1e-4)]}
                        for d in raw.get("dict", [])]}


def base_forms(word):
    """Possible base forms of an English word: tore → tear, stories → story."""
    if word in IRREGULAR:
        return [IRREGULAR[word]]
    out = []
    if word.endswith("'s"):
        out.append(word[:-2])
    elif word.endswith("ies") and len(word) > 4:
        out.append(word[:-3] + "y")
    elif word.endswith("ied") and len(word) > 4:
        out.append(word[:-3] + "y")
    elif word.endswith("s") and not word.endswith(("ss", "us", "is")) and len(word) > 3:
        out.append(word[:-1])
        if word.endswith(("ses", "xes", "zes", "ches", "shes", "oes")):
            out.append(word[:-2])
    else:
        for end in ("ing", "ed"):
            stem = word[:-len(end)]
            if word.endswith(end) and len(stem) > 2 and re.search("[aeiouy]", stem):
                out += [stem, stem + "e"]
                if stem[-1] == stem[-2]:
                    out.insert(0, stem[:-1])
    return out


def same_root(a, b):
    a, b = a.lower().replace("\u0451", "\u0435"), b.lower().replace("\u0451", "\u0435")
    n = len(os.path.commonprefix([a, b]))
    tail = max(len(a), len(b)) - n
    # short words may differ only in the ending, long ones may have a longer tail
    return a == b or (n == 3 and tail <= 2) or (n >= 4 and tail <= 4 and n >= 0.55 * min(len(a), len(b)))


def translate(text, line, translated, source, target):
    text = re.sub(r"\s+", " ", text).strip()
    line = re.sub(r"\s+", " ", line).strip()
    bases = base_forms(text) if source == "en" and " " not in text else []
    with ThreadPoolExecutor(5) as pool:
        main = pool.submit(dictionary.get, text, source, target)
        extra = [(b, pool.submit(dictionary.get, b, source, target)) for b in bases]
        phrase = pool.submit(dictionary.get, line, source, target) if line and line.lower() != text.lower() else None
        res = dict(main.result())
        literal = ""
        try:
            literal = phrase.result()["main"] if phrase else ""
        except OSError:
            pass
        base = ""
        for b, job in extra:
            try:
                found = job.result()
            except OSError:
                continue
            # a base form is real if it has a dictionary entry
            if found["dict"]:
                # for tore, warned, running the verb matters more than the noun "tear"
                verb = not text.endswith("s")
                base, res["dict"] = b, sorted(found["dict"], key=lambda d: verb and d["pos"] != "verb")
                break
    # a meaning found in the translated line beats the first one in the dictionary
    line_words = re.findall(r"[^\W\d_]+", translated)
    terms = [res["main"]] + [t for d in res["dict"] for t in d["terms"]]
    hit, marked = "", []
    if target in languages.SPACELESS:
        hit = next((t for t in terms if t and t in translated), "")
        marked = [hit] if hit else []
    elif len(text) > 2 or source in languages.SPACELESS:
        for t in terms:
            if t and " " not in t:
                marked = [w for w in line_words if same_root(t, w)]
                if marked:
                    hit = t
                    break
    return {"text": text, "base": base, "ipa": res["ipa"], "main": hit or res["main"],
            "other": res["main"] if hit and hit.lower() != res["main"].lower() else "",
            "dict": res["dict"], "literal": literal, "marked": marked[0] if marked else ""}


# ---------- HTTP ----------

def page_version():
    """Changes when player.html does, so an open page can tell that the player was updated."""
    return str((HERE / "player.html").stat().st_mtime_ns)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def send(self, body, ctype="application/json; charset=utf-8", code=200, name=""):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Page", page_version())
        if name:
            self.send_header("Content-Disposition", f'attachment; filename="{name}"')
        self.end_headers()
        self.wfile.write(body)

    def local(self):
        """Other websites in the browser must not reach this server."""
        hosts = (f"127.0.0.1:{PORT}", f"localhost:{PORT}")
        origin = self.headers.get("Origin")
        return (self.headers.get("Host") in hosts and self.headers.get("Sec-Fetch-Site") != "cross-site"
                and (origin is None or origin in [f"http://{h}" for h in hosts]))

    def do_POST(self):
        body = self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 10000))
        if not self.local() or self.headers.get("Content-Type") != "application/json":
            return self.send({"error": "forbidden"}, code=403)
        try:
            data = json.loads(body)
            if self.path == "/api/words":
                item = library.get(data.get("video", ""))
                media = {"image": "", "audio": ""}  # only the server names the files
                if "target" not in data:  # a page opened before the player had a choice of languages
                    data = {**data, "title": data.get("source"), "phrase_translated": data.get("phrase_ru"), **dict(zip(("source", "target"), pair()))}
                source, target = data["source"], data["target"]
                if source not in languages.LANGUAGES or target not in languages.LANGUAGES:
                    raise ValueError("Unknown language")
                if item and not words.has(str(data.get("word", "")).strip(), source, target):
                    media = clip(item, source, float(data["start"]), float(data["end"]), float(data["at"]))
                saved = words.add({**data, **media})
                anki.wake()
                return self.send(saved)
            if self.path == "/api/anki/poll":
                return self.send(anki.poll(data, words.not_in_anki(), deck_name(pair()[0])))
            if self.path == "/api/anki/done":
                words.mark_in_anki(data["ids"])
                return self.send({"ok": True})
            if self.path == "/api/anki/connect":
                anki.install()
                return self.send(anki.status())
            if self.path == "/api/anki/review":
                anki.start_review()
                return self.send({"ok": True})
            if self.path == "/api/cards/answer":
                cards.answer(int(data["id"]), int(data["rating"]), int(data["reps"]))
                return self.send(cards.next(pair()[0], int(data.get("extra", 0))))
            if self.path == "/api/cards/hide":
                cards.hide(int(data["id"]), bool(data["hidden"]))
                return self.send(cards.next(pair()[0], int(data.get("extra", 0))))
            if self.path == "/api/import":
                added = 0
                for db in old_players() if APP and data["yes"] else []:
                    added += words.copy_from(db)
                    try:  # the same languages and folder as there
                        old = json.loads((db.parent.parent / "cache" / "settings.json").read_text("utf-8"))
                        save_settings(**{k: old[k] for k in ("source", "target", "folder") if k in old and (k != "folder" or not library_folder())})
                    except (OSError, ValueError):
                        pass
                save_settings(imported=True)
                return self.send({"added": added})
            if self.path == "/api/languages":
                if data["source"] not in languages.LANGUAGES or data["target"] not in languages.LANGUAGES:
                    raise ValueError("Unknown language")
                if data["source"] == data["target"]:
                    raise ValueError("Choose two different languages")
                save_settings(source=data["source"], target=data["target"])
                anki.due = None
                return self.send({"ok": True})
            if self.path == "/api/favorites":
                set_favorite(str(data["path"]), bool(data["on"]))
                return self.send({"ok": True})
            if self.path != "/api/folder":
                return self.send({"error": "Not found"}, code=404)
            folder = browse(data["path"])["path"]
            save_settings(folder=str(folder))
            self.send({"folder": folder})
        except (OSError, KeyError, ValueError, TypeError, AttributeError, sqlite3.Error) as e:
            self.send({"error": str(e)}, code=400)

    def do_GET(self):
        # the page itself may be opened from a link on another site
        if not self.local() and not (self.path == "/" and self.headers.get("Host") in (f"127.0.0.1:{PORT}", f"localhost:{PORT}")):
            return self.send({"error": "forbidden"}, code=403)
        url = urllib.parse.urlsplit(self.path)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(url.query).items()}
        source, target = pair()
        try:
            if url.path == "/":
                return self.send((HERE / "player.html").read_bytes(), "text/html; charset=utf-8")
            if url.path == "/api/ping":
                return self.send({"app": "word-player"})
            if url.path == "/api/library":
                folder = library_folder()
                ready = bool(tool("ffmpeg") and tool("ffprobe"))
                items, complete = scan() if ready and folder else ([], True)
                return self.send({"folder": str(folder or ""), "favorites": favorites(), "source": source, "target": target, "chosen": "target" in settings(),
                                  "languages": [{"code": c, "name": v[0]} for c, v in sorted(languages.LANGUAGES.items(), key=lambda x: x[1][0])],
                                  "ffmpeg": ready, "limit": not complete,
                                  "items": [{"id": i["id"], "title": i["title"], "folder": i["folder"], "subs": bool(source_subs(i, source))} for i in items]})
            if url.path == "/api/browse":
                return self.send(browse(q.get("path", "")))
            if q.get("source") in languages.LANGUAGES and q.get("target") in languages.LANGUAGES:
                source, target = q["source"], q["target"]  # the chosen subtitles may be in another language
            if url.path == "/api/phrase":
                return self.send({"text": dictionary.get(re.sub(r"\s+", " ", q["text"][:500]).strip(), source, target)["main"]})
            if url.path == "/api/words":
                off = set(cards.hidden())
                return self.send([{**w, "hidden": w["id"] in off} for w in words.all()])
            if url.path == "/api/cards":
                return self.send(cards.next(source, int(q.get("extra", 0))))
            if url.path == "/api/import":  # words of the browser version, offered once
                count = 0 if not APP or settings().get("imported") else sum(words.count_in(db) for db in old_players())
                return self.send({"words": count})
            if url.path.startswith("/media/") and MEDIA_NAME.fullmatch(url.path[7:]):
                return self.send((words.media / url.path[7:]).read_bytes(), "image/jpeg" if url.path.endswith("jpg") else "audio/mpeg")
            if url.path == "/words.apkg":
                ids = {int(i) for i in q["ids"].split(",")} if "ids" in q else None
                return self.send(words.apkg(ids), "application/octet-stream", name="words.apkg")
            if url.path == "/api/anki":
                return self.send({**anki.status(), "words": sum(w["source"] == source for w in words.all())})
            if url.path == "/api/translate":
                return self.send(translate(q["text"][:200], q.get("line", "")[:500], q.get("tr", "")[:500], source, target))
            item = library.get(q.get("id", ""))
            if not item and url.path in ("/api/prepare", "/api/subs", "/api/title", "/api/tracks", "/api/thumb", "/video"):
                scan()
                item = library.get(q.get("id", ""))
            if item and url.path == "/api/prepare":
                if q.get("anki") and anki.status()["connected"] and not anki.status()["running"]:
                    anki.launch(front=False)
                return self.send(start_prepare(item, source, q.get("audio")))
            if item and url.path == "/api/thumb":
                return self.send(thumbnail(item), "image/jpeg")
            if item and url.path == "/api/title":
                return self.send({"title": item["title"]})
            if item and url.path == "/api/subs":
                now = choices(item, source, target, sub=q.get("sub"))
                lines = subtitles(item, now["track"], now["target"])
                return self.send(add_bases(lines) if now["source"] == "en" else lines)
            if item and url.path == "/api/tracks":
                now = choices(item, source, target, q.get("audio"), q.get("sub"))
                return self.send({k: v for k, v in now.items() if k != "track"})
            if item and url.path == "/video" and video_file(item, q.get("lang", source), q.get("audio")).exists():
                return self.send_video(video_file(item, q.get("lang", source), q.get("audio")))
            self.send({"error": "Not found"}, code=404)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except (OSError, KeyError, ValueError, sqlite3.Error, subprocess.SubprocessError) as e:
            self.send({"error": str(e)}, code=502)

    def send_video(self, path):
        size = path.stat().st_size
        m = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range", ""))
        start = int(m[1]) if m else 0
        end = min(int(m[2]), size - 1) if m and m[2] else size - 1
        if start > end:
            self.send_response(416)
            self.send_header("Content-Range", f"bytes */{size}")
            self.send_header("Content-Length", "0")
            return self.end_headers()
        self.send_response(206 if m else 200)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        if m:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        with open(path, "rb") as f:
            f.seek(start)
            left = end - start + 1
            try:
                while left > 0 and (chunk := f.read(min(1 << 20, left))):
                    self.wfile.write(chunk)
                    left -= len(chunk)
            except OSError:
                # the browser closes the connection on every seek
                self.close_connection = True


def running(port):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=1) as r:
            return json.load(r).get("app") == "word-player"
    except (OSError, ValueError):
        return False


class Server(ThreadingHTTPServer):
    daemon_threads = True
    # otherwise Windows may silently share a port with another program
    allow_reuse_address = os.name != "nt"


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--open"]
    show = "--open" in sys.argv
    CACHE.mkdir(parents=True, exist_ok=True)
    if args:
        save_settings(folder=str(Path(args[0]).expanduser().resolve()))
    server = None
    for PORT in range(PORT, PORT + 10):
        if not APP and running(PORT):
            break
        try:
            server = Server(("127.0.0.1", PORT), Handler)
            break
        except OSError:
            continue  # the port belongs to another program
    else:
        sys.exit("No free port found")
    address = f"http://127.0.0.1:{PORT}/"
    if server:
        for p in CACHE.glob("*.part"):
            p.unlink()
        dictionary = Dictionary()
        words = Words(WORDS_DB)
        cards = Cards(words)
        anki = Anki(PORT, enabled=not APP)  # the add-on in Anki belongs to the browser version
        if APP:
            # the app holds the other end of stdin: when it is gone, even after a crash, stop too
            threading.Thread(target=lambda: (sys.stdin.buffer.read(), os._exit(0)), daemon=True).start()
        print(f"The player is running: {address}\nTo stop it, close this window.", flush=True)
    if show:
        webbrowser.open(address)
    if server:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
