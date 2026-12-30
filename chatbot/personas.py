"""Personas: the same answer, restyled by word-substitution rules.

Text inside `backticks` and “curly quotes” (code, user content) is never changed.
"""
import re

PERSONAS = {
    "pico": {"name": "Pico", "role": "Friendly helper", "hello": "Back to my usual self. How can I help?"},
    "professor": {"name": "Professor Pico", "role": "Formal and precise",
                  "hello": "Good day. I shall answer formally and precisely from now on."},
    "captain": {"name": "Captain Pico", "role": "Talks like a pirate",
                "hello": "Ahoy, matey! Captain Pico at yer service. What be yer orders?"},
}
ALIASES = {"pirate": "captain", "captain": "captain", "formal": "professor", "professor": "professor",
           "friendly": "pico", "pico": "pico", "normal": "pico", "default": "pico"}


def resolve(word):
    return ALIASES.get(word.lower().strip())


_PROTECTED = re.compile(r"(`[^`]*`|“[^”]*”|\*\*[^*]*\*\*|https?://\S+)")

_FORMAL = [(re.compile(p, re.I if flags else 0), r) for p, r, flags in [
    (r"\bI'm\b", "I am", 0), (r"\bdon't\b", "do not", 1), (r"\bcan't\b", "cannot", 1),
    (r"\bwon't\b", "will not", 1), (r"\bisn't\b", "is not", 1), (r"\baren't\b", "are not", 1),
    (r"\bdoesn't\b", "does not", 1), (r"\bdidn't\b", "did not", 1), (r"\bhaven't\b", "have not", 1),
    (r"\byou're\b", "you are", 0), (r"\bYou're\b", "You are", 0), (r"\bit's\b", "it is", 0),
    (r"\bIt's\b", "It is", 0), (r"\bthat's\b", "that is", 0), (r"\bThat's\b", "That is", 0),
    (r"\bI'll\b", "I shall", 0), (r"\bI've\b", "I have", 0), (r"\bLet's\b", "Let us", 0),
    (r"\bhere's\b", "here is", 0), (r"\bHere's\b", "Here is", 0), (r"\bwhat's\b", "what is", 0),
    (r"\bGreat\b", "Excellent", 0), (r"\bOkay\b", "Very well", 0), (r"\bSure\b", "Certainly", 0),
    (r"\bThanks\b", "Thank you", 0), (r"\bHappy to help\b", "It is my pleasure", 0),
    (r"\bGlad\b", "Pleased", 0), (r"\bnope\b", "no", 1), (r"\byeah\b", "yes", 1),
    (r"\bstuff\b", "material", 1), (r"\bGood (morning|afternoon|evening)!", r"Good \1.", 0),
    (r"!", ".", 0),
]]

_PIRATE_WORDS = {
    "hello": "ahoy", "hi": "ahoy", "you": "ye", "your": "yer", "you're": "ye be", "my": "me",
    "is": "be", "are": "be", "am": "be", "friend": "matey", "friends": "hearties", "yes": "aye",
    "no": "nay", "the": "th'", "for": "fer", "of": "o'", "and": "an'", "money": "doubloons",
    "great": "mighty fine", "good": "fine", "hey": "ahoy", "stop": "avast", "wow": "blimey",
    "think": "reckon", "everyone": "all hands", "quickly": "smartly", "treasure": "booty",
    "goodbye": "fair winds", "boss": "cap'n", "computer": "ship's brain", "sorry": "beggin' yer pardon",
}
_PIRATE_RE = re.compile(r"\b(" + "|".join(sorted(map(re.escape, _PIRATE_WORDS), key=len, reverse=True)) + r")\b", re.I)
_PIRATE_TAGS = ["Arr!", "Yo ho!", "Shiver me timbers!", "Arr, matey."]


def _keep_case(original, new):
    if original.isupper() and len(original) > 1:
        return new.upper()
    return new[0].upper() + new[1:] if original[0].isupper() else new


def _restyle(text, persona, rng):
    if persona == "professor":
        for pattern, replacement in _FORMAL:
            text = pattern.sub(replacement, text)
        return text
    if persona == "captain":
        return _PIRATE_RE.sub(lambda m: _keep_case(m[0], _PIRATE_WORDS[m[0].lower()]), text)
    return text


def style(text, persona, rng):
    """Apply a persona's rules to everything outside protected spans."""
    if persona not in PERSONAS or persona == "pico":
        return text
    parts = _PROTECTED.split(text)
    styled = "".join(p if i % 2 else _restyle(p, persona, rng) for i, p in enumerate(parts))
    if persona == "captain" and rng.random() < 0.4:
        styled = styled.rstrip() + " " + rng.choice(_PIRATE_TAGS)
    return styled
