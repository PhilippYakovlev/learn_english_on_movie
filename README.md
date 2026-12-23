# Learn English with movies: click a subtitle word, get a translation and an Anki card

[Инструкция на русском](README.ru.md)

**Learn English on Movie** is a free video player for Russian speakers who learn English from films and TV series. It runs on your own computer and opens in the browser. Click any word in the English subtitles, and the player pauses, shows the Russian translation, and saves the word for Anki. Press Space, and it shows the translation of the whole phrase.

![Player paused on an English subtitle with the Russian translation of "gave up"](docs/word-translation.png)

## What it does

| You do | The player does |
|---|---|
| Click a word in the subtitles | Pauses, shows the translation, dictionary meanings and transcription |
| Drag across several words | Translates the whole expression, for example "gave up" |
| Press Space | Pauses and shows the whole phrase in Russian |
| Miss a word and pause late | Shows the previous line too, and its words are clickable |
| Keep Anki open | Adds every clicked word to Anki automatically, with a video frame and the audio of the phrase |
| Start a new episode | Offers a short optional review of your Anki cards first |

Every translated word is saved with the phrase it came from, the Russian line and the episode name. Clicking a word again does not create a duplicate. A word that is already in your Anki collection is not added twice.

The interface is in Russian, and translation works from English to Russian only.

## How to install

You need Python 3.8 or newer and ffmpeg. There are no Python packages to install.

1. Install Python and ffmpeg:
   - **macOS** (with [Homebrew](https://brew.sh)): `brew install ffmpeg python`
   - **Windows**: `winget install ffmpeg` and `winget install Python.Python.3.13`
   - **Linux** (Debian, Ubuntu): `sudo apt install ffmpeg python3`
2. Download this repository: **Code → Download ZIP**, then unpack it.
3. Start the player:
   - **macOS**: double-click `start.command`. If macOS blocks the downloaded file, allow it in System Settings → Privacy & Security.
   - **Windows**: double-click `start.bat`
   - **Linux**: run `./start.command`
4. Choose your video folder on the page and click an episode.

The player has been tested on macOS with Chrome. Windows and Linux launchers are included but have not been tested yet.

## Which videos work

- **Formats:** MP4, MKV, M4V and MOV, including files in subfolders. The browser must support the video codec; H.264 works.
- **English subtitles are required:** a text track inside the video with a language tag, or an `.srt` file next to it, such as `Movie.srt` or `Movie.en.srt`.
- **Russian subtitles are optional.** Without them, phrases are translated online.
- **Audio:** the player picks the English track. If there is none, it plays the first one.

The repository contains no films or subtitles. Use your own files.

## Keyboard shortcuts

| Key | Action |
|---|---|
| Space | Pause and translate the phrase, or continue |
| ← → | Jump 5 seconds |
| ↑ | Repeat the current line |
| F | Full screen |

## Questions and answers

### How do I turn movie subtitles into Anki flashcards?

Connect Anki once, then just click unknown words while you watch:

1. Install [Anki](https://apps.ankiweb.net) and open it once.
2. In the player, open **Мои слова** and press **Подключить Anki**. This puts a small add-on from the `anki_addon` folder into Anki.
3. Restart Anki.

While Anki is open, new words appear in the deck «Английский из фильмов» within a few seconds. Words clicked while Anki is closed are added the next time it opens. The front of each card has the English word, the phrase with that word in bold, the original audio of the phrase and a frame from the video. The back has the translation, other meanings, the Russian phrase and the episode name.

Without the add-on, press **Скачать для Anki** and open the downloaded `words.apkg` file in Anki. Tested with Anki 26.11 on macOS.

### Where are my words stored?

In an SQLite database on your computer: `data/words.db`, table `words`. Frames and audio clips are in `data/media`. The player does not upload them anywhere. If you use AnkiWeb sync, Anki syncs the cards like any others.

### Does it work offline?

Playback, subtitles and saved words work offline. Translating a new word needs the internet.

### What is sent to the internet?

Only the text you ask to translate: the word and the subtitle line. It goes to Google Translate through an unofficial address, which may stop working one day. MyMemory is the backup. Your videos stay on your computer, and other devices cannot open the player.

### Does the player change my video files?

No. It makes a temporary copy with English audio in the `cache` folder and keeps the last three. You can delete `cache` at any time. Do not delete `data`: your words are there.

## How it works

| File | Purpose |
|---|---|
| `server.py` | Local web server: finds videos, reads subtitles with ffmpeg, translates words |
| `words.py` | SQLite word list and Anki deck export |
| `anki_link.py`, `anki_addon/` | Connection to Anki and the Anki add-on |
| `player.html` | The player page |
| `start.command`, `start.bat` | Launchers |

To use another port or folder: `WORD_PLAYER_PORT=9000 python3 server.py --open /path/to/videos`
