"""Language codes: two letters (browsers), three letters (libraries), English name."""

import re

_LANGUAGES = """
ar ara Arabic
bg bul Bulgarian
ca cat Catalan
cs cze Czech
da dan Danish
de ger German
el gre Greek
en eng English
es spa Spanish
et est Estonian
fa per Persian
fi fin Finnish
fr fre French
he heb Hebrew
hi hin Hindi
hr hrv Croatian
hu hun Hungarian
is ice Icelandic
it ita Italian
ja jpn Japanese
ko kor Korean
la lat Latin
lt lit Lithuanian
lv lav Latvian
nl dut Dutch
no nor Norwegian
pl pol Polish
pt por Portuguese
ro rum Romanian
ru rus Russian
sk slo Slovak
sl slv Slovenian
sr srp Serbian
sv swe Swedish
tr tur Turkish
uk ukr Ukrainian
zh chi Chinese
"""
_ROWS = [line.split() for line in _LANGUAGES.strip().splitlines()]
_NAMES = {library: name for _, library, name in _ROWS}
_NAMES_BY_BROWSER_CODE = {browser: name for browser, _, name in _ROWS}


def name(library_code: str | None) -> str | None:
    """ger -> German. Unknown codes are returned unchanged."""
    return _NAMES.get(library_code, library_code) if library_code else None


def library_code(browser_code: str) -> str | None:
    """de -> ger"""
    return next((library for browser, library, _ in _ROWS if browser == browser_code), None)


def name_from_tag(tag: str) -> str | None:
    """de-DE or ger -> German, None if unknown"""
    code = re.split(r"[-_]", tag.strip().lower())[0]
    return _NAMES_BY_BROWSER_CODE.get(code) or _NAMES.get(code)


def rank(name: str | None, browser_code: str) -> int:
    """Sort key: the browser's language first, then English, then everything else."""
    if name and name == _NAMES_BY_BROWSER_CODE.get(browser_code):
        return 0
    return 1 if name == "English" else 2


def preferred(accept_language: str) -> str:
    """The first language of an Accept-Language header, such as "de"."""
    match = re.match(r"\s*([a-zA-Z]{2})\b", accept_language)
    return match[1].lower() if match else "en"
