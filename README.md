# Learn English with movies: click a subtitle word, get a translation and an Anki card

**Learn English on Movie** is a free video player for people who learn a language from films and TV series. It runs on your own computer and opens in the browser. Click any word in the subtitles, and the player pauses, shows the translation, and saves the word for Anki. Press Space, and it shows the translation of the whole phrase.

English is only the default. You choose both languages: the one you are learning and the one to translate into. The list has 41 languages, including Spanish, German, French, Japanese, Chinese, Arabic and Russian.

![Player paused on an English subtitle with a translation card for "gave up", here into Russian](docs/word-translation.png)

## What it does

| You do | The player does |
|---|---|
| Click a word in the subtitles | Pauses, shows the translation, dictionary meanings and transcription |
| Drag across several words | Translates the whole expression, for example "gave up" |
| Press Space | Pauses and shows the translation of the whole phrase |
| Miss a word and pause late | Shows the previous line too, and its words are clickable |
| Keep [Anki](#how-to-set-up-anki-flashcards) open | Adds every clicked word to Anki automatically, with a video frame and the audio of the phrase |
| Open the ⚙ menu | Lets you choose the audio track, the subtitle track and the speed, from 0.5× to 2× |
| Meet a word you saved before | Shows it in mint color in the subtitles, so you notice it in a new context |
| Start a new episode | Offers a short optional review of your Anki cards first |

Words you have already saved are shown in mint color in the subtitles of any video, so you recognize them in a new context. In English, saving "make" also colors "makes".

![Subtitles with saved words shown in mint color](docs/saved-words.png)

Every translated word is saved with the phrase it came from, its translation and the episode name. Clicking a word again does not create a duplicate. A word that is already in your Anki collection is not added twice.

## How to choose languages

At the top of the start page, set **I'm learning** and **Translate into**. The player remembers the choice and uses it for everything:

- **Audio:** it plays the track in the language you are learning. If there is none, it plays the first track.
- **Subtitles:** it shows the track in the language you are learning. Videos without one are greyed out.
- **Translation:** if the video also has subtitles in your language, the phrase is taken from them. Otherwise it is translated online.
- **Anki:** each language you learn gets its own deck, for example "English from Movies" or "Spanish from Movies".

![Start page with a list of saved words and the two language menus](docs/my-words.png)

To use another track in one video, open the ⚙ menu in the player. The player remembers the choice for that video. If you pick subtitles in a different language, words are translated from that language. Switching the audio takes a few seconds, because the player makes a copy of the video with that track.

Base forms of words, such as "tear" for "tore", are found for English only. In other languages the word is saved as it appears in the subtitles. The buttons and messages of the player are in English.

## Flashcards inside the player

Every word you click becomes a flashcard with the phrase, its original sound and the video frame. Open **Cards** and press **Review**, or accept the offer before a new episode. Try to remember the translation, press Space, then rate yourself: Again, Hard, Good or Easy (keys 1 to 4). The player shows the word again just before you are likely to forget it. It uses FSRS-6, the scheduling algorithm Anki uses, and adds up to 20 new words a day.

If you prefer Anki, nothing changes: connect it as described [below](#how-to-set-up-anki-flashcards), and the offer before an episode opens Anki instead.

## Desktop app

The app for macOS and Windows contains everything the player needs, including Python and ffmpeg. It keeps its own word list. If the browser version is in your home folder, the app offers once to copy its words. In the app, words go to Anki through **Words → Export for Anki**; the live connection to Anki works only in the browser version.

To build it on a Mac: `cd desktop && npm install && npm run vendor && npm run mac && npm run win`

## How to install the browser version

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
4. Choose your languages and your video folder on the page, then click an episode.

The player has been tested on macOS with Chrome. Windows and Linux launchers are included but have not been tested yet.

## How to set up Anki flashcards

[Anki](https://apps.ankiweb.net) is a separate free program that shows you flashcards at the right time to remember them. The player does not include it, so install it first.

1. Download Anki for your computer from [apps.ankiweb.net](https://apps.ankiweb.net), install it and open it once.
2. In the player, open **Words** and press **Connect Anki**. This puts a small add-on from the `anki_addon` folder into Anki.
3. Close Anki and open it again.
4. Play an episode and click a word you don't know. Within a few seconds the card appears in the Anki deck "English from Movies".

**What is on a card.** Front: the word, the phrase with that word in bold, the original audio of the phrase and a frame from the video. Back: the translation, other meanings, the translated phrase and the episode name.

**How to review.** When you start a new episode, the player shows how many cards are due today. Press **Review in Anki** to review them or **Skip and watch** to skip. In Anki, recall the translation, press **Show Answer**, then choose how well you remembered it. You can also open the deck in Anki at any time.

**If Anki is closed**, clicked words wait in the player and are added the next time Anki opens. On macOS the player starts Anki in the background when you open an episode or save a word.

**Without the add-on**, open **Words**, press **Export for Anki** and open the downloaded `words.apkg` file in Anki.

The connection has been tested with Anki 26.11 on macOS.

## Which videos work

- **Formats:** MP4, MKV, M4V and MOV, including files in subfolders. The browser must support the video codec; H.264 works.
- **Subtitles in the language you are learning are required:** a text track inside the video, or an `.srt` file next to it, such as `Movie.en.srt` or `Movie.es.srt`. Picture-based subtitles do not work.
- **Subtitles in your own language are optional.** Without them, phrases are translated online.

The repository contains no films or subtitles. Use your own files.

## Keyboard shortcuts

| Key | Action |
|---|---|
| Space | Pause and translate the phrase, or continue |
| ← → | Jump 2 seconds |
| ↑ | Repeat the current line |
| [ ] | Slower or faster |
| F | Full screen |

## Questions and answers

### How do I turn movie subtitles into Anki flashcards?

[Install Anki and connect it to the player](#how-to-set-up-anki-flashcards) once. After that, every subtitle word you click becomes an Anki card with the phrase, its audio and a video frame.

### Can I learn a language other than English?

Yes. Choose it in **I'm learning**. The video needs subtitles in that language. The player has been tested with English, German, Spanish and Japanese subtitles; other languages in the list use the same code but have not been tried one by one.

### Do I need Anki to use the player?

No. Watching, translation and the saved word list work without Anki. The player has its own [flashcards](#flashcards-inside-the-player).

### Where are my words stored?

In an SQLite database on your computer: `data/words.db`, table `words`. Frames and audio clips are in `data/media`. The player does not upload them anywhere. If you use AnkiWeb sync, Anki syncs the cards like any others.

### Does it work offline?

Playback, subtitles and saved words work offline. Translating a new word needs the internet.

### What is sent to the internet?

Only the text you ask to translate: the word and the subtitle line. It goes to Google Translate through an unofficial address, which may stop working one day. MyMemory is the backup. Your videos stay on your computer, and other devices cannot open the player.

### Does the player change my video files?

No. It makes a temporary copy with one audio track in the `cache` folder and keeps the last three. You can delete `cache` at any time. Do not delete `data`: your words are there.

## How it works

| File | Purpose |
|---|---|
| `server.py` | Local web server: finds videos, reads subtitles with ffmpeg, translates words |
| `languages.py` | Languages the player knows |
| `words.py` | SQLite word list and Anki deck export |
| `cards.py` | Built-in flashcards and their schedule |
| `desktop/` | The app for macOS and Windows |
| `anki_link.py`, `anki_addon/` | Connection to Anki and the Anki add-on |
| `player.html` | The player page |
| `start.command`, `start.bat` | Launchers |

To use another port or folder: `WORD_PLAYER_PORT=9000 python3 server.py --open /path/to/videos`

## License

[MIT](LICENSE). You may use, change and share the code if you keep the copyright notice.
