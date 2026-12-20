"""Checks a model answer before it leaves the service. Anything doubtful is rejected, never repaired
into something that looks plausible. The Nursery API validates placeholders again before restoring.
"""

import re
from collections import Counter

from app.errors import AIError
from app.fields import MAX_OUTPUT_CHARS, Action, Language
from app.provider import Completion

_PLACEHOLDER = re.compile(r"\[[A-Z][A-Z0-9_]*\]")
_STAFF_TAG = re.compile(r"</?\s*staff_text\s*>", re.IGNORECASE)
_WRAPPING_QUOTES = [('"', '"'), ("“", "”"), ("«", "»"), ("'", "'")]
_ARABIC_LETTER = re.compile(r"[؀-ۿݐ-ݿࢠ-ࣿﭐ-﷿ﹰ-﻿]")
_LETTER = re.compile(r"[^\W\d_]", re.UNICODE)
_DIGITS = re.compile(r"\d+")
_CLOCK = re.compile(r"\b(1[0-2]|0?[1-9])(?::([0-5]\d))?\s*([ap]\.?m|صباحا?|مساءا?)\b", re.I)
_ARABIC_MARKS = re.compile(r"[\u0640\u064b-\u065f\u0670]")
# Narrow evidence checks for invented family involvement. Do not infer it from the audience.
_FAMILY = re.compile(
    r"\b(?:famil(?:y|ies|le|les|ial\w*)|parents?|عائل\w*|العائل\w*|أسر\w*|الأسرة|الأهل|الوالدين)\b", re.I
)
_FAMILY_INVOLVEMENT = re.compile(
    r"\b(?:en famille|avec (?:les|la|sa|votre|nos) familles?|family (?:activity|reading|event|outing)|"
    r"with (?:the |your |our )?famil(?:y|ies)|مع (?:العائلة|الأسرة|الأهل)|برفقة العائلة)\b",
    re.I,
)
_BAD_AGREEMENT = re.compile(r"\b[وف]?س?تكون هناك نشاط\b")
# Arabic-Indic and Extended Arabic-Indic digits -> ASCII, so "٣" and "3" compare equal.
_DIGIT_MAP = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


def _fail(code: str, message: str) -> AIError:
    return AIError(502, code, message)


def _clean(text: str) -> str:
    text = _STAFF_TAG.sub("", text).strip()
    for opening, closing in _WRAPPING_QUOTES:
        if (
            len(text) >= 2
            and text.startswith(opening)
            and text.endswith(closing)
            and text.count(opening) <= 2
        ):
            text = text[len(opening) : -len(closing)].strip()
    return re.sub(r"\n{3,}", "\n\n", text)


def _arabic_ratio(text: str) -> float:
    letters = _LETTER.findall(_PLACEHOLDER.sub(" ", text))
    if not letters:
        return 0.0
    return sum(1 for ch in letters if _ARABIC_LETTER.match(ch)) / len(letters)


def _numbers(text: str) -> Counter[str]:
    # Allow equivalent clock formatting, e.g. 3pm -> 15h.
    def clock(match: re.Match[str]) -> str:
        hour, minute, period = match.groups()
        value = int(hour) % 12 + (12 if period[0].lower() in ("p", "م") else 0)
        return str(value) + (":" + minute if minute else "")

    plain = _PLACEHOLDER.sub(" ", text).translate(_DIGIT_MAP)
    normalized = _CLOCK.sub(clock, _ARABIC_MARKS.sub("", plain))
    normalized = re.sub(r"\b([01]?\d|2[0-3])(?:\s*h\s*|:)00\b", r"\1", normalized, flags=re.I)
    return Counter(n.lstrip("0") or "0" for n in _DIGITS.findall(normalized))


def _check_fidelity(source: str, text: str, language: Language) -> None:
    if _numbers(source) != _numbers(text):
        raise _fail("unsupported_content", "The suggestion changed a number in the original text.")
    plain = " ".join(_ARABIC_MARKS.sub("", text).split())
    if _FAMILY_INVOLVEMENT.search(plain) and not _FAMILY.search(_ARABIC_MARKS.sub("", source)):
        raise _fail("unsupported_content", "The suggestion added unsupported participation.")
    if language == Language.ar and _BAD_AGREEMENT.search(plain):
        raise _fail("output_rejected", "The suggestion could not be verified.")


def validate_output(
    completion: Completion, *, source: str, action: Action, language: Language, required: tuple[str, ...] = ()
) -> str:
    if completion.finish_reason == "length":
        raise _fail("output_truncated", "The suggestion was cut off. Please try again.")
    if completion.finish_reason != "stop":
        raise _fail("output_rejected", "Incomplete suggestion.")
    text = _clean(completion.text)
    if not text:
        raise _fail("empty_output", "The writing model returned an empty suggestion.")
    if len(text) > MAX_OUTPUT_CHARS:
        raise _fail("output_too_long", "The suggestion is too long to use.")

    # Only shortening may omit a protected value along with the removed material.
    expected = Counter(required if action == Action.draft else _PLACEHOLDER.findall(source))
    actual = Counter(_PLACEHOLDER.findall(text))
    if (
        actual - expected
        or (action != Action.shorten and actual != expected)
        or re.search(r"\[\[|\]\]|[［］]|<[^>]+>|https?://|[\w.+-]+@[\w.-]+", text, re.I)
    ):
        raise _fail("unexpected_placeholder", "Invalid suggestion structure.")
    if re.search(r"[\[\]<>]|[\u202a-\u202e\u2066-\u2069]", _PLACEHOLDER.sub("", text)):
        raise _fail("unexpected_placeholder", "Invalid generation markers.")

    # Script check: the answer must be in the requested language's script.
    ratio = _arabic_ratio(text)
    if (language == Language.ar and ratio < 0.3) or (language != Language.ar and ratio > 0.5):
        raise _fail("wrong_language", "The suggestion is not in the requested language.")

    if action != Action.draft:
        _check_fidelity(source, text, language)
    elif _numbers(text):
        raise _fail("unsupported_content", "The suggestion contains unverified numbers.")
    return text
