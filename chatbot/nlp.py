"""A small NLP toolkit written from scratch, with no external libraries.

Pipeline steps, in the order the engine uses them:
    clean -> tokens (with stems) -> entities -> sentiment -> split_clauses
plus correct() for typo fixing when no rule matches.
"""
import difflib
import math
import re

MAX_LENGTH = 400

# ---------------------------------------------------------------- cleaning
_CONTRACTIONS = [(re.compile(p, re.I), r) for p, r in [
    (r"\b(what|who|how|that|it|where|there|here|when|why)'s\b", r"\1 is"),
    (r"\bwhats\b", "what is"), (r"\bhows\b", "how is"), (r"\bwhos\b", "who is"),
    (r"\bi'm\b|\bim\b", "I am"), (r"\b(you|they|we)'re\b", r"\1 are"), (r"\byoure\b", "you are"),
    (r"\b(i|you|we|they)'ve\b", r"\1 have"), (r"\b(i|you|we|they|it|he|she)'ll\b", r"\1 will"),
    (r"\b(i|you|we|they|he|she)'d\b", r"\1 would"),
    (r"\bcan'?t\b", "cannot"), (r"\bwon'?t\b", "will not"),
    (r"\b(do|does|did|is|are|was|were|has|have|had|should|would|could)n'?t\b", r"\1 not"),
    (r"\blet's\b", "let us"), (r"\bu\b", "you"), (r"\bur\b", "your"), (r"\br\b", "are"),
    (r"\bpls\b|\bplz\b", "please"), (r"\bthx\b|\bty\b", "thanks"),
]]


def clean(text, expand=True):
    """Trim, collapse spaces, expand contractions, drop end punctuation.

    expand=False keeps the words as typed: games need "r" to stay "r", not become "are".
    """
    text = text[:MAX_LENGTH].replace("’", "'").replace("‘", "'")
    text = re.sub(r"\s+", " ", text).strip()
    if expand:
        for pattern, replacement in _CONTRACTIONS:
            text = pattern.sub(replacement, text)
    return text.rstrip(" ?!.,;:~").strip()


# ---------------------------------------------------------------- tokens and stems
STOPWORDS = set("""a an the is are am was were be been being to of in on at for and or but i me my
mine you your yours it its this that these those do does did please can could would will shall
just so with about from as by some any what which who whom how there here then than too very
really also hey ok okay oh um uh well let us we our they them their he she him her""".split())
NEGATIONS = set("not no never nothing nobody none neither nor cannot without hardly".split())

# Different words, same meaning: used when scoring keywords.
SYNONYMS = {
    "hi": "hello", "hey": "hello", "hiya": "hello", "yo": "hello", "namaste": "hello",
    "vanakkam": "hello", "hola": "hello", "bonjour": "hello", "greetings": "hello",
    "funny": "joke", "laugh": "joke", "pun": "joke", "gag": "joke", "jokes": "joke",
    "trivia": "quiz", "test": "quiz", "maths": "math", "sum": "calculate", "compute": "calculate",
    "solve": "calculate", "memo": "note", "todo": "note", "task": "note", "reminder": "remind",
    "alarm": "timer", "countdown": "timer", "clock": "time", "unhappy": "sad", "depressed": "sad",
    "lonely": "sad", "upset": "sad", "glad": "happy", "cheerful": "happy", "bye": "goodbye",
    "farewell": "goodbye", "cya": "goodbye", "temperature": "weather", "rain": "weather",
    "forecast": "weather", "sunny": "weather", "inspire": "motivate", "motivation": "motivate",
    "creator": "make", "built": "make", "made": "make", "developer": "make", "robot": "bot",
    "human": "bot", "ai": "bot", "machine": "bot", "commands": "help", "menu": "help",
    "features": "help", "abilities": "help", "options": "help",
}


def stem(word):
    """A light suffix-stripping stemmer: jokes, joking and joke all become 'jok'."""
    if len(word) <= 3 or not word.isalpha():
        return word
    for suffix, replacement in (("sses", "ss"), ("ies", "y"), ("ches", "ch"), ("shes", "sh"),
                                ("xes", "x"), ("ing", ""), ("edly", ""), ("ed", ""), ("ness", ""),
                                ("ment", ""), ("ly", ""), ("s", "")):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3 and not word.endswith("ss"):
            word = word[: -len(suffix)] + replacement
            if suffix in ("ing", "ed") and word[-1] == word[-2] and word[-1] not in "lsz":
                word = word[:-1]                     # running -> runn -> run
            break
    return word[:-1] if len(word) > 3 and word.endswith("e") else word


def canonical(word):
    return stem(SYNONYMS.get(word, word))


def tokens(text):
    """Split text into words and numbers, each with its stem and stop-word flag."""
    return [{"t": t, "stem": canonical(t), "stop": t in STOPWORDS or t in NEGATIONS}
            for t in re.findall(r"[a-z]+|\d+(?:\.\d+)?", text.lower())]


def content_stems(text):
    return {tok["stem"] for tok in tokens(text) if not tok["stop"]}


# ---------------------------------------------------------------- entities
MONTHS = "january february march april may june july august september october november december".split()
_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*"
CITIES = {
    "london": "Europe/London", "new york": "America/New_York", "tokyo": "Asia/Tokyo",
    "delhi": "Asia/Kolkata", "new delhi": "Asia/Kolkata", "mumbai": "Asia/Kolkata",
    "chennai": "Asia/Kolkata", "hyderabad": "Asia/Kolkata", "bangalore": "Asia/Kolkata",
    "bengaluru": "Asia/Kolkata", "kolkata": "Asia/Kolkata", "india": "Asia/Kolkata",
    "dubai": "Asia/Dubai", "singapore": "Asia/Singapore", "sydney": "Australia/Sydney",
    "melbourne": "Australia/Melbourne", "paris": "Europe/Paris", "berlin": "Europe/Berlin",
    "rome": "Europe/Rome", "madrid": "Europe/Madrid", "amsterdam": "Europe/Amsterdam",
    "zurich": "Europe/Zurich", "moscow": "Europe/Moscow", "istanbul": "Europe/Istanbul",
    "beijing": "Asia/Shanghai", "shanghai": "Asia/Shanghai", "hong kong": "Asia/Hong_Kong",
    "seoul": "Asia/Seoul", "bangkok": "Asia/Bangkok", "jakarta": "Asia/Jakarta",
    "manila": "Asia/Manila", "kuala lumpur": "Asia/Kuala_Lumpur", "karachi": "Asia/Karachi",
    "dhaka": "Asia/Dhaka", "kathmandu": "Asia/Kathmandu", "colombo": "Asia/Colombo",
    "riyadh": "Asia/Riyadh", "tehran": "Asia/Tehran", "cairo": "Africa/Cairo",
    "nairobi": "Africa/Nairobi", "lagos": "Africa/Lagos", "johannesburg": "Africa/Johannesburg",
    "los angeles": "America/Los_Angeles", "san francisco": "America/Los_Angeles",
    "seattle": "America/Los_Angeles", "chicago": "America/Chicago", "toronto": "America/Toronto",
    "mexico city": "America/Mexico_City", "sao paulo": "America/Sao_Paulo",
    "honolulu": "Pacific/Honolulu", "auckland": "Pacific/Auckland", "utc": "UTC", "gmt": "UTC",
}
_UNITS = (r"km|kilomet\w*|m|meters?|metres?|cm|mm|miles?|mi|ft|feet|foot|inch(?:es)?|kg|kilos?|"
          r"kilograms?|g|grams?|lbs?|pounds?|oz|ounces?|c|f|k|celsius|fahrenheit|kelvin|kb|mb|gb|tb|"
          r"l|litres?|liters?|ml|gallons?|cups?|kmh|kph|mph")
_ENTITY_PATTERNS = [(kind, re.compile(p, re.I)) for kind, p in [
    ("email", r"[\w.+-]+@[\w-]+\.[\w.]+"),
    ("url", r"https?://\S+|www\.\S+"),
    ("date", rf"\b\d{{4}}-\d{{2}}-\d{{2}}\b|\b\d{{1,2}}(?:st|nd|rd|th)? {_MONTH}(?: \d{{4}})?\b|"
             rf"\b{_MONTH} \d{{1,2}}(?:st|nd|rd|th)?(?:,? \d{{4}})?\b|\b(?:today|tomorrow|yesterday|tonight)\b|"
             r"\b(?:mon|tues|wednes|thurs|fri|satur|sun)day\b|\b(?:christmas|new year|diwali|republic day|independence day)\b"),
    ("time", r"\b\d{1,2}(?::\d{2})? ?(?:am|pm)\b|\b\d{1,2}:\d{2}\b"),
    ("duration", r"\b\d+(?:\.\d+)? ?(?:seconds?|secs?|minutes?|mins?|hours?|hrs?|days?|weeks?)\b"),
    ("percent", r"\b\d+(?:\.\d+)? ?(?:%|percent\b)"),
    ("quantity", rf"-?\b\d+(?:\.\d+)? ?(?:°|degrees? )?(?:{_UNITS})\b"),
    ("number", r"-?\b\d+(?:\.\d+)?\b"),
]]


def entities(text):
    """Find dates, times, amounts, places and names with regular expressions."""
    found, taken = [], []

    def add(kind, start, end, value=None):
        if any(start < e and s < end for s, e in taken):
            return                                  # an earlier, more specific match owns this text
        taken.append((start, end))
        found.append({"type": kind, "text": text[start:end], "value": value, "start": start})

    name = re.search(r"\b(?:my name is|call me|i am called)\s+([^\W\d_]+(?: [^\W\d_]+)?)", text, re.I)
    if name:
        add("person", name.start(1), name.end(1))
    for city in sorted(CITIES, key=len, reverse=True):
        for m in re.finditer(rf"\b{re.escape(city)}\b", text, re.I):
            add("place", m.start(), m.end(), CITIES[city])
    for kind, pattern in _ENTITY_PATTERNS:
        for m in pattern.finditer(text):
            add(kind, m.start(), m.end())
    return sorted(found, key=lambda e: e["start"])


# ---------------------------------------------------------------- sentiment
LEXICON = {word: score for score, words in {
    3: "love loved amazing awesome excellent fantastic wonderful brilliant perfect thrilled delighted outstanding",
    2: "great good happy glad nice cool fun enjoy enjoyed excited beautiful helpful thanks thank smart best kind lovely proud yay relieved",
    1: "ok okay fine like liked interesting calm better hope sure",
    -1: "meh bored boring tired confused slow hard difficult worried weird",
    -2: "bad sad upset unhappy angry annoyed stressed lonely anxious hate wrong worse poor useless stupid dumb frustrated hurt sick scared afraid disappointed",
    -3: "terrible awful horrible worst depressed miserable furious disgusting hopeless devastated",
}.items() for word in words.split()}
EMOJI = {":)": 1.5, ":-)": 1.5, ":D": 2, "\U0001F60A": 2, "\U0001F600": 2, "\U0001F602": 2,
         "❤": 3, "\U0001F44D": 1.5, ":(": -1.5, ":-(": -1.5, "\U0001F622": -2,
         "\U0001F62D": -2.5, "\U0001F621": -2.5, "\U0001F44E": -1.5}
INTENSIFIERS = {"very": 1.5, "really": 1.4, "so": 1.4, "extremely": 1.8, "super": 1.5, "too": 1.3,
                "totally": 1.5, "absolutely": 1.6, "quite": 1.2, "slightly": .6, "somewhat": .7,
                "kinda": .7, "bit": .7, "little": .7}


def sentiment(text):
    """Lexicon-based sentiment with negation, intensifiers, emoji and exclamation marks.

    Returns a score from -1 (very negative) to +1 (very positive).
    """
    words = re.findall(r"[a-z]+", text.lower())
    total, hits = 0.0, []
    for i, word in enumerate(words):
        if word not in LEXICON:
            continue
        score = LEXICON[word]
        if i and words[i - 1] in INTENSIFIERS:
            score *= INTENSIFIERS[words[i - 1]]
        negated = any(w in NEGATIONS for w in words[max(0, i - 3):i])
        if negated:
            score *= -0.6                           # "not good" is mildly negative, not the opposite of good
        total += score
        hits.append({"word": ("not " if negated else "") + word, "score": round(score, 2)})
    for emoji, score in EMOJI.items():
        count = text.count(emoji)
        if count:
            total += score * count
            hits.append({"word": emoji, "score": score * count})
    if total:
        total += math.copysign(0.3 * min(text.count("!"), 3), total)
    score = total / math.sqrt(total * total + 15)   # squash to the range -1..1
    label = "positive" if score >= 0.2 else "negative" if score <= -0.2 else "neutral"
    return {"score": round(score, 3), "label": label, "words": hits}


# ---------------------------------------------------------------- typo fixing
# Real words that look like command words; never "fix" these.
COMMON = set("""quit quite quick late gate data same game fame nice rice role rolls five there then
than that them their want when went where were sell tall shown chart more mile smile moan dates times
facts played word words work night might like live long learn learning note notes have here time
mean name rule rules been best tell well will with your this from what show stop start okay done
about after again also back come could down even first find give good great into just know last
make many most much must need only other over said should some such take than that them they thing
think those through under very want water while would year""".split())


def correct(text, vocabulary):
    """Replace unknown words with the closest known command word, if one is close enough."""
    changes = []

    def fix(m):
        word = m[0].lower()
        if len(word) < 4 or word in vocabulary or word in COMMON:
            return m[0]
        close = difflib.get_close_matches(word, vocabulary, n=1, cutoff=0.75)
        if not close:
            return m[0]
        changes.append({"from": word, "to": close[0]})
        return close[0]

    return re.sub(r"[A-Za-z]+", fix, text), changes


# ---------------------------------------------------------------- multi-intent
_SPLIT = re.compile(
    r"\s*(?:;|,? and then\b|,? and also\b|,? then\b|,? also\b|,? and (?=(?:what|who|how|tell|show|give|"
    r"flip|toss|roll|convert|calculate|start|set|remind|play|define|explain|pick|choose|generate)\b))\s*", re.I)
_NO_SPLIT = re.compile(r"^(?:note|add|remember|remind|learn|teach|when i say|if i say|count|reverse|"
                       r"uppercase|lowercase|choose|pick|decide|should i)\b", re.I)


def can_split(text):
    """Notes, taught rules and choices may contain "and" as part of their own text."""
    return not _NO_SPLIT.match(text)


def split_clauses(text):
    """'tell me a joke and what is the time' -> two separate requests (at most three)."""
    if not can_split(text):
        return [text]
    parts = [p.strip(" ,") for p in _SPLIT.split(text) if p and p.strip(" ,")]
    return parts[:3] if len(parts) > 1 else [text]
