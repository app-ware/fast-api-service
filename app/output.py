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


def _numbers(text: str) -> set[str]:
    return {n.lstrip("0") or "0" for n in _DIGITS.findall(_PLACEHOLDER.sub(" ", text).translate(_DIGIT_MAP))}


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

    # Placeholders: the model may only reuse those it was given.

    allowed = set(required) if required else set(_PLACEHOLDER.findall(source))
    actual = Counter(_PLACEHOLDER.findall(text))
    if (required and actual != Counter(required)) or re.search(
        r"\[\[|\]\]|[［］]|<[^>]+>|https?://|[\w.+-]+@[\w.-]+", text, re.I
    ):
        raise _fail("unexpected_placeholder", "Invalid suggestion structure.")
    if required and re.search(r"[\[\]]", _PLACEHOLDER.sub("", text)):
        raise _fail("unexpected_placeholder", "Invalid generation markers.")
    if action != Action.draft and (
        actual - Counter(_PLACEHOLDER.findall(source))
        or (action != Action.shorten and set(actual) != allowed)
    ):
        raise _fail("unexpected_placeholder", "Invalid protected values.")
    if any(token not in allowed for token in _PLACEHOLDER.findall(text)):
        raise _fail("unexpected_placeholder", "The suggestion could not be used safely.")

    # Script check: the answer must be in the requested language's script.
    ratio = _arabic_ratio(text)
    if (language == Language.ar and ratio < 0.3) or (language != Language.ar and ratio > 0.5):
        raise _fail("wrong_language", "The suggestion is not in the requested language.")

    # Factual guard for rewrites: no number that the staff text does not contain. (Translation may
    # legitimately reformat times such as 3pm -> 15h, so it is excluded.)
    if action != Action.translate and not _numbers(text) <= _numbers(source):
        raise _fail("unsupported_content", "The suggestion added details that are not in the text.")
    return text
