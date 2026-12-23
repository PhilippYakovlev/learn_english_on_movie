"""Languages the player knows: code for the translators, English name, track tags, script."""

# code: (name, tags used in video tracks and .srt names, Latin script)
LANGUAGES = {
    "ar": ("Arabic", "ara", False), "bg": ("Bulgarian", "bul", False), "ca": ("Catalan", "cat", True),
    "zh-CN": ("Chinese (Simplified)", "zh chi zho chs cmn", False), "zh-TW": ("Chinese (Traditional)", "cht", False),
    "hr": ("Croatian", "hrv scr", True), "cs": ("Czech", "cze ces", True), "da": ("Danish", "dan", True),
    "nl": ("Dutch", "dut nld", True), "en": ("English", "eng", True), "et": ("Estonian", "est", True),
    "fi": ("Finnish", "fin", True), "fr": ("French", "fre fra", True), "ka": ("Georgian", "geo kat", False),
    "de": ("German", "ger deu", True), "el": ("Greek", "gre ell", False), "he": ("Hebrew", "heb iw", False),
    "hi": ("Hindi", "hin", False), "hu": ("Hungarian", "hun", True), "id": ("Indonesian", "ind", True),
    "it": ("Italian", "ita", True), "ja": ("Japanese", "jpn", False), "kk": ("Kazakh", "kaz", False),
    "ko": ("Korean", "kor", False), "lv": ("Latvian", "lav", True), "lt": ("Lithuanian", "lit", True),
    "no": ("Norwegian", "nor nob nb", True), "fa": ("Persian", "per fas", False), "pl": ("Polish", "pol", True),
    "pt": ("Portuguese", "por pob", True), "ro": ("Romanian", "rum ron", True), "ru": ("Russian", "rus", False),
    "sr": ("Serbian", "srp scc", False), "sk": ("Slovak", "slo slk", True), "sl": ("Slovenian", "slv", True),
    "es": ("Spanish", "spa", True), "sv": ("Swedish", "swe", True), "th": ("Thai", "tha", False),
    "tr": ("Turkish", "tur", True), "uk": ("Ukrainian", "ukr", False), "vi": ("Vietnamese", "vie", True),
}
SPACELESS = {"zh-CN", "zh-TW", "ja", "th"}  # words are written without spaces

TAGS = {}
for _code, (_name, _tags, _latin) in LANGUAGES.items():
    for _tag in [_code.lower(), _name.lower(), *_tags.split()]:
        TAGS[_tag] = _code


def name(code):
    return LANGUAGES[code][0]


def from_tag(tag):
    """Language of a video track: "eng", "pt-BR", "zh-Hant". Empty string when the tag says nothing."""
    tag = (tag or "").lower().replace("_", "-")
    if tag.startswith(("zh-hant", "zh-tw", "zh-hk")):
        return "zh-TW"
    return TAGS.get(tag) or TAGS.get(tag.split("-")[0]) or ("" if tag in ("", "und", "unk", "mis") else "?")
