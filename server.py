#!/usr/bin/env python3
"""Локальный плеер: английские субтитры, перевод слова по клику.

Запуск: python3 server.py [--open] [папка с видео]
Папку можно выбрать и на самой странице. Исходные видео и субтитры только
читаются. Всё своё лежит в ./cache.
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
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from anki_link import Anki
from words import Words

HERE = Path(__file__).resolve().parent
CACHE = HERE / "cache"
WORDS_DB = HERE / "data" / "words.db"  # отдельно от cache: его можно удалять, слова нельзя
SETTINGS = CACHE / "settings.json"
PORT = int(os.environ.get("WORD_PLAYER_PORT", "8765"))
KEEP_VIDEOS = 3    # сколько подготовленных серий держать на диске
MAX_VIDEOS = 500   # больше из одной папки не показываем
SCAN_SECONDS = 5   # сколько искать видео во вложенных папках
SKIP_DIRS = {"Library", "node_modules", "Windows", "Program Files", "Program Files (x86)", "AppData"}
BUNDLES = {".app", ".photoslibrary", ".imovielibrary", ".fcpbundle", ".bundle", ".framework"}
VIDEO_EXT = {".mp4", ".mkv", ".m4v", ".mov"}
LANGS = {"en": "en", "eng": "en", "english": "en", "ru": "ru", "rus": "ru", "russian": "ru"}


def tool(name):
    """ffmpeg из PATH или из обычных мест: при запуске двойным щелчком PATH бывает урезан."""
    places = [HERE, HERE / "bin", Path("/opt/homebrew/bin"), Path("/usr/local/bin")]
    return shutil.which(name) or next(
        (hit for p in places if (hit := shutil.which(name, path=str(p)))), None)


# Python с python.org не видит системные сертификаты macOS, поэтому указываем их явно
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
jobs = {}      # id -> "working" | "ready" | текст ошибки
library = {}   # id -> описание серии
probed = {}    # id -> дорожки файла


# ---------- серии ----------

def probe(path):
    out = subprocess.run(
        [tool("ffprobe"), "-v", "error", "-show_entries",
         "stream=index,codec_type,codec_name:stream_tags=language", "-of", "json", str(path)],
        capture_output=True, check=True).stdout
    return json.loads(out)["streams"]


def pick(streams, kind, lang):
    for s in streams:
        if s["codec_type"] == kind and s.get("tags", {}).get("language", "").startswith(lang):
            if kind != "subtitle" or s["codec_name"] in TEXT_SUBS:
                return s
    return None


def library_folder():
    try:
        folder = json.loads(SETTINGS.read_text("utf-8"))["folder"]
        return Path(folder) if Path(folder).is_dir() else None
    except (OSError, ValueError, KeyError):
        return None


def save_folder(folder):
    SETTINGS.write_text(json.dumps({"folder": str(folder)}, ensure_ascii=False), "utf-8")


def find_videos(folder):
    """Видео в папке и вложенных: сначала ближние. Поиск ограничен по времени, чтобы не зависать на целом диске."""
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
    side = sidecars(path, alone)
    return {"id": key, "path": path, "title": title(path), "folder": path.parent.name, "video": video,
            "audio": pick(streams, "audio", "en") or next((s for s in streams if s["codec_type"] == "audio"), None),
            "en": pick(streams, "subtitle", "en") or side.get("en"),
            "ru": pick(streams, "subtitle", "ru") or side.get("ru")}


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


# ---------- субтитры отдельным файлом ----------

def read_text(path):
    raw = path.read_bytes()
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16", "replace")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1251", "replace")


def sidecar_lang(path, rest):
    """Язык .srt: по пометке в имени (movie.en.srt), иначе по самому тексту."""
    tokens = [t for t in re.split(r"[^a-z]+", rest.lower()) if t]
    for t in tokens:
        if t in LANGS:
            return LANGS[t]
    if set(tokens) - {"forced", "sdh", "hi", "cc", "full"}:
        return None  # другой язык или двуязычный файл
    text = re.sub(r"<[^>]+>|\{\\[^}]*\}", "", read_text(path))
    ru, latin = len(re.findall("[а-яё]", text, re.I)), len(re.findall("[a-z]", text, re.I))
    if ru > 3 * latin:
        return "ru"
    # английский отличаем от других языков на латинице по самым частым словам
    common = len(re.findall(r"\b(?:the|you|and|is|what|that)\b", text, re.I))
    return "en" if latin > 20 * ru and common > 0.03 * len(re.findall(r"\w+", text)) else None


def sidecars(path, alone):
    """.srt рядом с видео; если видео в папке одно, подходят любые имена и папка Subs."""
    found = {}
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
            if lang and lang not in found:
                found[lang] = {"file": f}
    except OSError:
        pass
    return found


# ---------- выбор папки ----------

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


def video_file(key):
    return CACHE / f"{key}.mp4"


def prepare(item):
    """Копия серии с одной английской звуковой дорожкой: Chrome не умеет переключать дорожки."""
    key, out = item["id"], video_file(item["id"])
    part = out.with_suffix(".part")
    cmd = [tool("ffmpeg"), "-v", "error", "-nostdin", "-y", "-i", str(item["path"]), "-map", f"0:{item['video']['index']}"]
    if item["audio"]:
        cmd += ["-map", f"0:{item['audio']['index']}"]
    cmd += ["-c:v", "copy", "-c:a", "copy" if (item["audio"] or {}).get("codec_name") == "aac" else "aac"]
    if item["video"]["codec_name"] == "hevc":
        cmd += ["-tag:v", "hvc1"]
    cmd += ["-map_chapters", "-1", "-f", "mp4", str(part)]
    try:
        res = subprocess.run(cmd, capture_output=True, encoding="utf-8", errors="replace")
        if res.returncode:
            part.unlink(missing_ok=True)
            jobs[key] = "Could not prepare the video: " + res.stderr.strip()[-300:]
            return
        part.replace(out)
        old = sorted(CACHE.glob("*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True)
        for p in old[KEEP_VIDEOS:]:
            try:
                p.unlink()
            except OSError:
                pass  # Windows не удаляет файл, который сейчас открыт
        jobs[key] = "ready"
    except OSError as e:
        jobs[key] = f"Could not prepare the video: {e}"


def start_prepare(item):
    key = item["id"]
    with lock:
        if video_file(key).exists():
            os.utime(video_file(key))
            jobs[key] = "ready"
        elif jobs.get(key) != "working":
            jobs[key] = "working"
            threading.Thread(target=prepare, args=(item,), daemon=True).start()
        return jobs[key]


def read_subs(item, lang):
    source = item[lang]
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


def subtitles(item):
    """Английские реплики; к каждой приложен русский текст, который звучит в то же время."""
    en, ru = read_subs(item, "en"), read_subs(item, "ru")
    for cue in en:
        parts = []
        for r in ru:
            common = min(cue["e"], r["e"]) - max(cue["s"], r["s"])
            if common > 0.35 * min(cue["e"] - cue["s"], r["e"] - r["s"]):
                parts.append(r["t"])
        cue["ru"] = "\n".join(parts)
    return en


def clip(item, start, end, at):
    """Кадр и английский звук реплики для карточки. Без них карточка тоже годится, поэтому ошибки не мешают."""
    start, end = max(0.0, start - 0.2), min(end + 0.3, start + 20)
    name = "movie-" + hashlib.sha1(f"{item['id']}|{start:.2f}|{at:.1f}".encode()).hexdigest()[:16]
    base = [tool("ffmpeg"), "-v", "error", "-nostdin", "-y"]
    source, made = str(item["path"]), {"image": "", "audio": ""}
    jobs_ = {"image": (name + ".jpg", ["-ss", f"{at:.3f}", "-i", source, "-map", f"0:{item['video']['index']}", "-frames:v", "1", "-vf", "scale='min(640,iw)':-2", "-q:v", "4"])}
    if item["audio"]:
        jobs_["audio"] = (name + ".mp3", ["-ss", f"{start:.3f}", "-t", f"{end - start:.3f}", "-i", source, "-map", f"0:{item['audio']['index']}", "-ac", "1", "-b:a", "96k"])
    for kind, (file, args) in jobs_.items():
        out = words.media / file
        try:
            subprocess.run(base + args + ["-map_metadata", "-1", str(out)], capture_output=True, check=True, timeout=20)
            made[kind] = file if out.stat().st_size else ""
        except (OSError, subprocess.SubprocessError):
            out.unlink(missing_ok=True)
    return made


# ---------- перевод ----------

class Dictionary:
    """Слова и фразы из Google Переводчика, запасной источник MyMemory; найденное хранится на диске."""

    def __init__(self):
        self.file = CACHE / "dictionary.json"
        try:
            self.data = json.loads(self.file.read_text("utf-8"))
        except (OSError, ValueError):
            self.data = {}

    def get(self, text):
        if text in self.data:
            return self.data[text]
        try:
            res = self.google(text)
        except OSError:
            # запасной вариант без словарной статьи; на диск не пишем, чтобы позже получить полный ответ
            res = self.data[text] = self.mymemory(text)
            return res
        with lock:
            self.data[text] = res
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

    def mymemory(self, text):
        raw = self.fetch("https://api.mymemory.translated.net/get?" + urllib.parse.urlencode({"q": text, "langpair": "en|ru"}))
        main = html.unescape((raw.get("responseData") or {}).get("translatedText") or "").strip()
        # при ошибке или без перевода сервис возвращает английский текст
        if str(raw.get("responseStatus")) != "200" or not re.search("[а-яё]", main, re.I):
            raise OSError("the translator did not answer")
        return {"main": main, "ipa": "", "dict": [], "spare": True}

    def google(self, text):
        query = urllib.parse.urlencode(
            [("client", "gtx"), ("sl", "en"), ("tl", "ru"), ("dt", "t"), ("dt", "bd"), ("dt", "rm"), ("dj", "1"), ("q", text)])
        raw = self.fetch("https://translate.googleapis.com/translate_a/single?" + query)
        sentences = raw.get("sentences", [])
        return {"main": "".join(s.get("trans", "") for s in sentences).strip(),
               "ipa": next((s["src_translit"] for s in sentences if s.get("src_translit")), ""),
               "dict": [{"pos": d.get("pos", ""),
                         "terms": [e["word"] for i, e in enumerate(d.get("entry", [])) if i < 6 and (i < 2 or e.get("score", 0) > 1e-4)]}
                        for d in raw.get("dict", [])]}


def base_forms(word):
    """Возможные начальные формы: tore → tear, stories → story."""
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
    a, b = a.lower().replace("ё", "е"), b.lower().replace("ё", "е")
    n = len(os.path.commonprefix([a, b]))
    tail = max(len(a), len(b)) - n
    # короткие слова (зима, зимой) отличаются только окончанием, у длинных хвост может быть больше
    return a == b or (n == 3 and tail <= 2) or (n >= 4 and tail <= 4 and n >= 0.55 * min(len(a), len(b)))


def translate(text, line, ru):
    text = re.sub(r"\s+", " ", text).strip()
    line = re.sub(r"\s+", " ", line).strip()
    bases = base_forms(text) if " " not in text else []
    with ThreadPoolExecutor(5) as pool:
        main = pool.submit(dictionary.get, text)
        extra = [(b, pool.submit(dictionary.get, b)) for b in bases]
        phrase = pool.submit(dictionary.get, line) if line and line.lower() != text.lower() else None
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
            # начальная форма настоящая, если у неё есть словарная статья
            if found["dict"]:
                # у tore, warned, running глагол важнее, чем «слеза» у tear
                verb = not text.endswith("s")
                base, res["dict"] = b, sorted(found["dict"], key=lambda d: verb and d["pos"] != "verb")
                break
    # значение, которое есть в русской реплике, важнее первого по словарю
    ru_words = re.findall(r"[а-яё]+", ru, re.I)
    terms = [res["main"]] + [t for d in res["dict"] for t in d["terms"]]
    hit, marked = "", []
    if len(text) > 2:
        for t in terms:
            if t and " " not in t:
                marked = [w for w in ru_words if same_root(t, w)]
                if marked:
                    hit = t
                    break
    return {"text": text, "base": base, "ipa": res["ipa"], "main": hit or res["main"],
            "other": res["main"] if hit and hit.lower() != res["main"].lower() else "",
            "dict": res["dict"], "literal": literal, "marked": marked[:1]}


# ---------- HTTP ----------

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
        if name:
            self.send_header("Content-Disposition", f'attachment; filename="{name}"')
        self.end_headers()
        self.wfile.write(body)

    def local(self):
        """Чужие сайты в браузере не должны добираться до этого сервера."""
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
                media = {"image": "", "audio": ""}  # имена файлов задаёт только сервер
                if item and not words.has(str(data.get("word", "")).strip()):
                    media = clip(item, float(data["start"]), float(data["end"]), float(data["at"]))
                return self.send(words.add({**data, **media}))
            if self.path == "/api/anki/poll":
                return self.send(anki.poll(data["due"], words.not_in_anki()))
            if self.path == "/api/anki/done":
                words.mark_in_anki(data["ids"])
                return self.send({"ok": True})
            if self.path == "/api/anki/connect":
                anki.install()
                return self.send(anki.status())
            if self.path == "/api/anki/review":
                anki.start_review()
                return self.send({"ok": True})
            if self.path != "/api/folder":
                return self.send({"error": "Not found"}, code=404)
            folder = browse(data["path"])["path"]
            save_folder(folder)
            self.send({"folder": folder})
        except (OSError, KeyError, ValueError, TypeError, AttributeError, sqlite3.Error) as e:
            self.send({"error": str(e)}, code=400)

    def do_GET(self):
        # саму страницу можно открыть и по ссылке с другого сайта
        if not self.local() and not (self.path == "/" and self.headers.get("Host") in (f"127.0.0.1:{PORT}", f"localhost:{PORT}")):
            return self.send({"error": "forbidden"}, code=403)
        url = urllib.parse.urlsplit(self.path)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(url.query).items()}
        try:
            if url.path == "/":
                return self.send((HERE / "player.html").read_bytes(), "text/html; charset=utf-8")
            if url.path == "/api/ping":
                return self.send({"app": "word-player"})
            if url.path == "/api/library":
                folder = library_folder()
                ready = bool(tool("ffmpeg") and tool("ffprobe"))
                items, complete = scan() if ready and folder else ([], True)
                return self.send({"folder": str(folder or ""), "ffmpeg": ready, "limit": not complete,
                                  "items": [{"id": i["id"], "title": i["title"], "folder": i["folder"], "subs": bool(i["en"])} for i in items]})
            if url.path == "/api/browse":
                return self.send(browse(q.get("path", "")))
            if url.path == "/api/phrase":
                return self.send({"text": dictionary.get(re.sub(r"\s+", " ", q["text"][:500]).strip())["main"]})
            if url.path == "/api/words":
                return self.send(words.all())
            if url.path == "/words.apkg":
                ids = {int(i) for i in q["ids"].split(",")} if "ids" in q else None
                return self.send(words.apkg(ids), "application/octet-stream", name="words.apkg")
            if url.path == "/api/anki":
                return self.send({**anki.status(), "words": len(words.all())})
            if url.path == "/api/translate":
                return self.send(translate(q["text"][:200], q.get("line", "")[:500], q.get("ru", "")[:500]))
            item = library.get(q.get("id", ""))
            if not item and url.path in ("/api/prepare", "/api/subs", "/api/title", "/video"):
                scan()
                item = library.get(q.get("id", ""))
            if item and url.path == "/api/prepare":
                if q.get("anki") and anki.status()["connected"] and not anki.status()["running"]:
                    anki.launch(front=False)
                return self.send({"state": start_prepare(item)})
            if item and url.path == "/api/title":
                return self.send({"title": item["title"]})
            if item and url.path == "/api/subs":
                return self.send(subtitles(item))
            if item and url.path == "/video" and video_file(item["id"]).exists():
                return self.send_video(video_file(item["id"]))
            self.send({"error": "Not found"}, code=404)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except (OSError, KeyError, ValueError, sqlite3.Error, subprocess.CalledProcessError) as e:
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
                # браузер закрывает соединение при каждой перемотке
                self.close_connection = True


def running(port):
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=1) as r:
            return json.load(r).get("app") == "word-player"
    except (OSError, ValueError):
        return False


class Server(ThreadingHTTPServer):
    daemon_threads = True
    # в Windows иначе можно молча занять порт, на котором уже работает другая программа
    allow_reuse_address = os.name != "nt"


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--open"]
    show = "--open" in sys.argv
    CACHE.mkdir(exist_ok=True)
    if args:
        save_folder(Path(args[0]).expanduser().resolve())
    server = None
    for PORT in range(PORT, PORT + 10):
        if running(PORT):
            break
        try:
            server = Server(("127.0.0.1", PORT), Handler)
            break
        except OSError:
            continue  # порт занят другой программой
    else:
        sys.exit("No free port found")
    address = f"http://127.0.0.1:{PORT}/"
    if server:
        for p in CACHE.glob("*.part"):
            p.unlink()
        dictionary = Dictionary()
        words = Words(WORDS_DB)
        anki = Anki(PORT)
        print(f"The player is running: {address}\nTo stop it, close this window.", flush=True)
    if show:
        webbrowser.open(address)
    if server:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
