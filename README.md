# Learn English on Movie

**English** · [Русский](README.ru.md)

A free video player for learning a language from films and TV series. Click a word in the subtitles to see its translation. The film pauses, and the word is saved.

[![Watch the one-minute demo](docs/demo-en.jpg)](https://github.com/PhilippYakovlev/learn_english_on_movie/blob/main/docs/demo-en.mp4)

**[▶ Watch the demo, 1 minute](https://github.com/PhilippYakovlev/learn_english_on_movie/blob/main/docs/demo-en.mp4)**

The video shows the new desktop app with built-in flashcards. Its installers are not published yet. The version below runs in your browser.

## How to start

1. Install Python 3.8 or newer and ffmpeg:
   - **macOS:** `brew install ffmpeg python`
   - **Windows:** `winget install ffmpeg` and `winget install Python.Python.3.13`
   - **Linux:** `sudo apt install ffmpeg python3`
2. Press **Code → Download ZIP** on this page and unpack the file.
3. Open `start.command` on macOS and Linux or `start.bat` on Windows.
4. Choose your languages and the folder with your videos.

Tested on macOS with Chrome. Windows and Linux have not been tested yet.

## Good to know

- **Languages:** 41, for both learning and translation.
- **Videos:** MP4, MKV, M4V and MOV with text subtitles in the language you are learning, inside the file or in an `.srt` next to it.
- **Anki:** if you use [Anki](https://apps.ankiweb.net), you can connect it in **My words → Connect Anki**, and saved words will go there.
- **Privacy:** videos and saved words stay on your computer. Only the text you translate is sent to Google Translate or, as a backup, MyMemory.

## Support my experiments

If you like the player, you can [buy me a coffee](https://buymeacoffee.com/bodhiphilipp) ☕

License: [MIT](LICENSE)
