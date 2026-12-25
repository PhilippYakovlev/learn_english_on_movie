# Learn English on Movie

**English** · [Русский](README.ru.md)

A free video player for learning a language from films and TV series. Click a word in the subtitles to see its translation. The film pauses, and the word is saved.

[![Watch the one-minute demo](docs/demo-en.jpg)](https://bodhilab.space/experiments/learn-english-on-movie/)

**[▶ Watch the demo, 1 minute](https://bodhilab.space/experiments/learn-english-on-movie/)**

## Download the app

**[⬇ Download for Mac or Windows](https://github.com/PhilippYakovlev/learn_english_on_movie/releases/latest)**

- **Mac with M1 or newer:** the file ending in `mac-arm64.dmg`. **Mac with Intel:** `mac-x64.dmg`. macOS 12 or newer.
- **Windows 10 or 11:** `win-x64.exe`. Windows may show a warning because the installer is not signed: press **More info → Run anyway**.

Python and ffmpeg are inside, there is nothing else to install.

## Or run it in your browser

1. Install Python 3.8 or newer and ffmpeg:
   - **macOS:** `brew install ffmpeg python`
   - **Windows:** `winget install ffmpeg` and `winget install Python.Python.3.13`
   - **Linux:** `sudo apt install ffmpeg python3`
2. Press **Code → Download ZIP** on this page and unpack the file.
3. Open `start.command` on macOS and Linux or `start.bat` on Windows.
4. Choose your languages and the folder with your videos.

The browser version has been tested on macOS with Chrome, not yet on Windows and Linux.

## Good to know

- **Languages:** 41, for both learning and translation.
- **Videos:** MP4, MKV, M4V and MOV with text subtitles in the language you are learning, inside the file or in an `.srt` next to it.
- **Anki:** if you use [Anki](https://apps.ankiweb.net), the app has **Words → Export for Anki**. In the browser version, press **Words → Connect Anki**, and saved words will go there by themselves.
- **Privacy:** videos and saved words stay on your computer. Only the text you translate is sent to Google Translate or, as a backup, MyMemory.

## Support my experiments

If you like the player, you can [buy me a coffee](https://buymeacoffee.com/bodhiphilipp) ☕

License: [MIT](LICENSE)
