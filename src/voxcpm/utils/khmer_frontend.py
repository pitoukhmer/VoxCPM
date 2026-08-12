"""Khmer (km) text-frontend helpers for VoxCPM.

The base ``TextNormalizer`` has no Khmer number/symbol handling: digit runs such
as ``2026`` or ``២០២៦`` are passed straight to the model, which cannot reliably
verbalize them. This module fills that gap:

* ``expand_numbers``      – read Arabic **and** Khmer numerals as spoken Khmer.
* ``expand_symbols``      – common currency/percent/operator symbols.
* ``normalize_khmer``     – the full frontend pass used by ``TextNormalizer``.
* ``segment_words``       – optional word segmentation (khmer-nltk) that inserts
                            zero-width spaces at word boundaries. OFF by default
                            because its effect on prosody is model-dependent and
                            should be A/B tested; exposed so callers can opt in.

Khmer is written without spaces between words, so verbalized number words are
joined without spaces to match native orthography.
"""
import re

# --- numerals -------------------------------------------------------------- #
# Khmer digits ០..៩  (U+17E0..U+17E9)  ->  ASCII 0..9
_KHMER_TO_ARABIC = {ord("០") + i: ord("0") + i for i in range(10)}

_ONES = ["", "មួយ", "ពីរ", "បី", "បួន", "ប្រាំ", "ប្រាំមួយ", "ប្រាំពីរ", "ប្រាំបី", "ប្រាំបួន"]
# Digit-by-digit (used for decimals); index 0 is "zero".
_DIGIT = ["សូន្យ"] + _ONES[1:]
# Tens have irregular, Sanskrit/Thai-derived stems in Khmer.
_TENS = {
    10: "ដប់", 20: "ម្ភៃ", 30: "សាមសិប", 40: "សែសិប", 50: "ហាសិប",
    60: "ហុកសិប", 70: "ចិតសិប", 80: "ប៉ែតសិប", 90: "កៅសិប",
}
# Place-value ladder, descending. Khmer uses myriad units (ម៉ឺន 10^4, សែន 10^5).
_LADDER = [
    (1_000_000, "លាន"),   # million
    (100_000, "សែន"),     # hundred-thousand
    (10_000, "ម៉ឺន"),     # ten-thousand
    (1_000, "ពាន់"),      # thousand
    (100, "រយ"),          # hundred
]
_ZERO = "សូន្យ"
_POINT = "ចុច"   # spoken decimal point
_MINUS = "ដក"    # spoken minus sign


def _two_digit(n: int) -> str:
    """0..99 -> Khmer words (empty string for 0)."""
    if n < 10:
        return _ONES[n]
    return _TENS[(n // 10) * 10] + _ONES[n % 10]


def _read_int(n: int) -> str:
    """Non-negative int -> Khmer words. Returns '' for 0 (caller handles zero)."""
    if n < 100:
        return _two_digit(n)
    for value, word in _LADDER:
        if n >= value:
            return _read_int(n // value) + word + _read_int(n % value)
    return ""  # unreachable


def number_to_words(num_str: str) -> str:
    """Convert a numeric string (Arabic or Khmer digits) to spoken Khmer.

    Handles an optional leading sign, thousands separators, and a decimal part
    (read digit-by-digit after ``ចុច``).
    """
    s = num_str.translate(_KHMER_TO_ARABIC).strip()
    sign = ""
    if s and s[0] in "+-":
        sign = _MINUS if s[0] == "-" else ""
        s = s[1:]
    # Drop thousands separators (commas between digits); keep '.' as decimal.
    s = re.sub(r"(?<=\d),(?=\d)", "", s)
    if "." in s:
        int_part, _, frac_part = s.partition(".")
    else:
        int_part, frac_part = s, ""
    int_part = int_part or "0"
    words = _read_int(int(int_part)) or _ZERO
    if frac_part:
        words += _POINT + "".join(_DIGIT[int(d)] for d in frac_part)
    return sign + words


# A number run: Arabic/Khmer digits with optional internal separators.
_NUMBER_RE = re.compile(r"[-+]?[\d០-៩]+(?:[.,][\d០-៩]+)*")


def expand_numbers(text: str) -> str:
    """Replace every numeric run in ``text`` with spoken Khmer words."""
    return _NUMBER_RE.sub(lambda m: number_to_words(m.group(0)), text)


# --- symbols --------------------------------------------------------------- #
# Currency that conventionally precedes the amount in the source ("$5") but is
# spoken after it in Khmer ("ប្រាំដុល្លារ"): reorder before number expansion.
_CURRENCY_BEFORE = {"$": "ដុល្លារ", "€": "អឺរ៉ូ", "£": "ផោន", "¥": "យ៉េន"}
# Symbols spoken in place.
_SYMBOL_INPLACE = {
    "%": "ភាគរយ", "‰": "ក្នុងមួយពាន់", "&": "និង", "+": "បូក",
    "=": "ស្មើ", "×": "គុណនឹង", "÷": "ចែកនឹង", "°": "ដឺក្រេ",
    "℃": "អង្សាសេ", "°C": "អង្សាសេ",
}


def expand_symbols(text: str) -> str:
    """Verbalize common symbols. Reorders leading currency to follow the amount."""
    for sym, word in _CURRENCY_BEFORE.items():
        # "$5" / "$ ២០" -> "5<word>" so the following number reader keeps order.
        text = re.sub(
            re.escape(sym) + r"\s*([\d០-៩])",
            r"\1" + word,
            text,
        )
    text = text.replace("°C", _SYMBOL_INPLACE["°C"])
    for sym, word in _SYMBOL_INPLACE.items():
        if sym == "°C":
            continue
        text = text.replace(sym, word)
    return text


# --- optional word segmentation ------------------------------------------- #
_ZWSP = "​"
_seg_fn = None  # cached khmer-nltk word_tokenize, or False if unavailable


def _get_segmenter():
    global _seg_fn
    if _seg_fn is None:
        try:
            from khmernltk import word_tokenize
            _seg_fn = word_tokenize
        except Exception:
            _seg_fn = False
    return _seg_fn


def segment_words(text: str, separator: str = _ZWSP) -> str:
    """Insert ``separator`` at Khmer word boundaries via khmer-nltk.

    Returns ``text`` unchanged if khmer-nltk is not installed. OFF by default in
    the normalizer: word boundaries can improve phrasing but their effect is
    model-dependent, so treat this as an opt-in experiment.
    """
    seg = _get_segmenter()
    if not seg:
        return text
    try:
        return separator.join(t for t in seg(text) if t)
    except Exception:
        return text


def normalize_khmer(text: str, segment: bool = False) -> str:
    """Full Khmer frontend pass: symbols -> numbers -> (optional) segmentation."""
    text = expand_symbols(text)
    text = expand_numbers(text)
    text = re.sub(r"\s+", " ", text).strip()
    if segment:
        text = segment_words(text)
    return text
