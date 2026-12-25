# Programs inside the app

The player itself is under the MIT license, see `player/LICENSE`. The app also contains:

| Program | License | Source |
|---|---|---|
| Electron 45.8.2 and Chromium | MIT, BSD and others, see `LICENSES.chromium.html` of Electron | https://github.com/electron/electron |
| Python 3.13.18 (python-build-standalone 20261215) | PSF License | https://github.com/astral-sh/python-build-standalone |
| FFmpeg 9.1, `bin/ffmpeg` and `bin/ffprobe` | LGPL 2.1 or later on macOS, LGPL 3 on Windows | https://ffmpeg.org/releases/ and https://github.com/BtbN/FFmpeg-Builds |
| LAME 3.100, inside FFmpeg | LGPL 2 or later | https://lame.sourceforge.io |

FFmpeg is a separate program that the player starts. You may replace the files in the `bin` folder with your own build.
How the macOS build is made: `desktop/scripts/vendor.sh` in https://github.com/PhilippYakovlev/learn_english_on_movie

The flashcard schedule follows FSRS-6 by Open Spaced Repetition (py-fsrs, MIT).
