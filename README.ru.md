# Learn English on Movie

[English](README.md) · **Русский**

Бесплатный плеер, чтобы учить язык по фильмам и сериалам. Нажмите на слово в субтитрах и увидите перевод. Фильм встанет на паузу, а слово сохранится.

[![Посмотреть ролик на минуту](docs/demo-ru.jpg)](https://bodhilab.space/ru/experiments/learn-english-on-movie/)

**[▶ Посмотреть ролик, 1 минута](https://bodhilab.space/ru/experiments/learn-english-on-movie/)**

## Скачать приложение

**[⬇ Скачать для Mac или Windows](https://github.com/PhilippYakovlev/learn_english_on_movie/releases/latest)**

- **Mac с M1 и новее:** файл с окончанием `mac-arm64.dmg`. **Mac с Intel:** `mac-x64.dmg`. Нужна macOS 12 или новее.
- **Windows 10 и 11:** `win-x64.exe`. Windows может показать предупреждение, потому что установщик не подписан: нажмите «Подробнее» → «Выполнить в любом случае».

Python и ffmpeg уже внутри, больше ничего ставить не нужно.

## Или запустить в браузере

1. Установите Python 3.8 или новее и ffmpeg:
   - **macOS:** `brew install ffmpeg python`
   - **Windows:** `winget install ffmpeg` и `winget install Python.Python.3.13`
   - **Linux:** `sudo apt install ffmpeg python3`
2. Нажмите на этой странице **Code → Download ZIP** и распакуйте файл.
3. Откройте `start.command` на macOS и Linux или `start.bat` на Windows.
4. Выберите языки и папку с видео.

Версия для браузера проверена на macOS в Chrome, на Windows и Linux пока нет.

## Полезно знать

- **Языки:** 41, и для изучения, и для перевода. Кнопки в самом плеере на английском.
- **Видео:** MP4, MKV, M4V и MOV с текстовыми субтитрами на изучаемом языке: внутри файла или в `.srt` рядом с ним.
- **Anki:** если вы пользуетесь [Anki](https://apps.ankiweb.net), в приложении есть **Words → Export for Anki**. В версии для браузера нажмите **Words → Connect Anki**, и сохранённые слова будут попадать туда сами.
- **Приватность:** видео и сохранённые слова остаются на вашем компьютере. В Google Translate или, как запасной вариант, в MyMemory уходит только текст, который вы переводите.

## Поддержать мои эксперименты

Если плеер вам понравился, можете [угостить меня кофе](https://buymeacoffee.com/bodhiphilipp) ☕

Лицензия: [MIT](LICENSE)
