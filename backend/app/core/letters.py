"""Letter families (by bare skeleton, ignoring dots) and joining behaviour."""
import unicodedata

FAMILIES = ["alef", "beh", "hah", "dal", "reh", "seen", "sad", "tah", "ain", "feh",
            "kaf", "lam", "meem", "noon", "heh", "waw", "yeh"]
FAM_AR = dict(alef="ا", beh="ب", hah="ح", dal="د", reh="ر", seen="س", sad="ص", tah="ط", ain="ع", feh="ف",
              kaf="ك", lam="ل", meem="م", noon="ن", heh="ه", waw="و", yeh="ى")

_BASE = {
    **dict.fromkeys("اأإآٱ", "alef"), **dict.fromkeys("بتثپ", "beh"), **dict.fromkeys("جحخچ", "hah"),
    **dict.fromkeys("دذ", "dal"), **dict.fromkeys("رزژ", "reh"), **dict.fromkeys("سش", "seen"),
    **dict.fromkeys("صض", "sad"), **dict.fromkeys("طظ", "tah"), **dict.fromkeys("عغ", "ain"),
    **dict.fromkeys("فقڤ", "feh"), **dict.fromkeys("كکگ", "kaf"), "ل": "lam", "م": "meem", "ن": "noon",
    **dict.fromkeys("هةہھۀ", "heh"), **dict.fromkeys("وؤ", "waw"), **dict.fromkeys("يىئی", "yeh"), "ء": "hamza",
}
RIGHT_ONLY = set("اأإآٱدذرزژوؤةى") - {"ى"}
NON_JOIN = {"ء"}


def is_letter(ch: str) -> bool:
    return ch in _BASE


def family(ch: str, final: bool) -> str:
    """noon and yeh look exactly like a beh tooth unless they end the word-part."""
    f = _BASE[ch]
    if f in ("noon", "yeh") and not final:
        return "beh"
    return f


def clean(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    return "".join(ch for ch in text if ch in _BASE or ch.isspace())


def word_parts(word: str) -> list[str]:
    """Split a word where the script itself breaks the connection."""
    parts, cur = [], ""
    for ch in word:
        if ch in NON_JOIN:
            if cur:
                parts.append(cur)
            parts.append(ch); cur = ""
            continue
        cur += ch
        if ch in RIGHT_ONLY:
            parts.append(cur); cur = ""
    if cur:
        parts.append(cur)
    return parts
