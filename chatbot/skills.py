"""Skills: rules whose reply is worked out in code (maths, dates, notes, games...).

A handler gets the bot and the regex match. It returns a string, a dict made
with out(), or None to say "not mine after all" so later rules can try.
"""
import ast
import difflib
import math
import operator
import re
import secrets
import string
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import games
from .nlp import CITIES, MONTHS
from .personas import PERSONAS, resolve as resolve_persona


def out(text, card=None, action=None, suggest=None):
    return {"text": text, "card": card, "action": action, "suggest": suggest}


def plural(n, word, many=None):
    return f"{n} {word if n == 1 else many or word + 's'}"


def number(value):
    """Show 4.0 as 4 and hide floating-point noise such as 0.30000000000000004."""
    if isinstance(value, float) and not value.is_integer():
        return f"{value:.10g}"
    return f"{int(value):,}" if abs(value) >= 10000 else str(int(value))


# ================================================================ calculator
OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
       ast.Div: operator.truediv, ast.Mod: operator.mod, ast.Pow: operator.pow,
       ast.FloorDiv: operator.floordiv, ast.USub: operator.neg, ast.UAdd: operator.pos}
FUNCS = {"sqrt": math.sqrt, "sin": lambda x: math.sin(math.radians(x)),
         "cos": lambda x: math.cos(math.radians(x)), "tan": lambda x: math.tan(math.radians(x)),
         "log": math.log10, "ln": math.log, "abs": abs, "round": round, "factorial": math.factorial}
CONSTS = {"pi": math.pi, "e": math.e}
LIMIT = 10 ** 15


def _evaluate(node):
    """Walk the syntax tree by hand. Unlike eval(), only arithmetic can run."""
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        result = node.value
    elif isinstance(node, ast.Name) and node.id in CONSTS:
        result = CONSTS[node.id]
    elif isinstance(node, ast.UnaryOp) and type(node.op) in OPS:
        result = OPS[type(node.op)](_evaluate(node.operand))
    elif isinstance(node, ast.BinOp) and type(node.op) in OPS:
        left, right = _evaluate(node.left), _evaluate(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 100:
            raise OverflowError
        result = OPS[type(node.op)](left, right)
    elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in FUNCS
          and len(node.args) == 1 and not node.keywords):
        arg = _evaluate(node.args[0])
        if node.func.id == "factorial" and not (float(arg).is_integer() and 0 <= arg <= 170):
            raise ValueError("factorial needs a whole number from 0 to 170")
        result = FUNCS[node.func.id](int(arg) if node.func.id == "factorial" else arg)
    else:
        raise ValueError("not arithmetic")
    if isinstance(result, complex):
        raise ValueError("no real answer")
    if abs(result) > LIMIT and not isinstance(node, ast.Call):
        raise OverflowError
    return result


SMALL = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve "
                                    "thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split())}
TENS = {w: 10 * i for i, w in enumerate("_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()) if w != "_"}
_NUMBER_WORDS = "|".join(list(SMALL) + list(TENS) + ["hundred", "thousand"])


def words_to_numbers(text):
    """'twenty five plus three' -> '25 plus 3'"""
    def convert(m):
        total = current = 0
        for word in re.split(r"[ -]", m[0].lower()):
            if word in SMALL:
                current += SMALL[word]
            elif word in TENS:
                current += TENS[word]
            elif word == "hundred":
                current = (current or 1) * 100
            elif word == "thousand":
                total, current = total + (current or 1) * 1000, 0
        return str(total + current)
    return re.sub(rf"\b(?:{_NUMBER_WORDS})(?:[ -](?:{_NUMBER_WORDS}))*\b", convert, text, flags=re.I)


WORDS = [
    (r"square root of (\S+)", r"sqrt(\1)"), (r"cube root of (\S+)", r"(\1)**(1/3)"),
    (r"(\d+(?:\.\d+)?)\s*(?:%|percent) of (\d+(?:\.\d+)?)", r"(\1/100*\2)"),
    (r"(\d+)\s*!", r"factorial(\1)"), (r"factorial of (\d+)", r"factorial(\1)"),
    (r"\bto the power of\b|\^", "**"), (r"\bsquared\b", "**2"), (r"\bcubed\b", "**3"),
    (r"\bplus\b|\badd\b", "+"), (r"\bminus\b|\bsubtract\b", "-"),
    (r"\b(?:times|multiplied by|into)\b|×|(?<=\d)\s*x\s*(?=[\d(])", "*"),
    (r"\b(?:divided by|over)\b|÷", "/"), (r"\bmod(?:ulo)?\b", "%"), (r"π", "pi"),
    (r"(?<=\d),(?=\d{3}\b)", ""),
]
_MATH_CHARS = re.compile(r"(?:[\d\s.+\-*/()%]|sqrt|sin|cos|tan|log|ln|abs|round|factorial|pi|\be\b)+")


def to_math(raw):
    """Turn words into symbols. Returns the expression, or None if this isn't maths."""
    expr = words_to_numbers(raw)
    for pattern, symbol in WORDS:
        expr = re.sub(pattern, symbol, expr, flags=re.I)
    expr = expr.strip().lower()
    if not _MATH_CHARS.fullmatch(expr) or not re.search(r"\d", expr):
        return None
    if not re.search(r"[+\-*/%]|\w\(", expr):
        return None                                  # a lone number is not a sum
    return expr


def calculate(bot, m):
    raw = m["expr"].strip().rstrip(" =")
    expr = to_math(raw)
    if expr is None:
        return None
    try:
        value = _evaluate(ast.parse(expr, mode="eval").body)
    except ZeroDivisionError:
        return "Dividing by zero has no answer. Try a different number."
    except OverflowError:
        return "That result is too large for me. Try smaller numbers."
    except (SyntaxError, ValueError, TypeError, RecursionError, MemoryError):
        return "I couldn't work that out. Check the brackets and symbols, then try again."
    shown = number(value)
    bot.context["last_answer"] = value
    return out(f"{raw} = **{shown}**", {"type": "calc", "expression": raw, "parsed": expr, "result": shown},
               suggest=["Add 10 to that", "Square root of 144"])


def calc_followup(bot, m):
    if "last_answer" not in bot.context:
        return out("There's no previous answer yet. Try a sum first, like `25 * 4`.", suggest=["25 * 4"])
    last, op, n = bot.context["last_answer"], m["op"].lower(), float(m["n"])
    try:
        value = {"add": last + n, "plus": last + n, "subtract": last - n, "minus": last - n,
                 "multiply": last * n, "times": last * n, "divide": last / n}[op]
    except ZeroDivisionError:
        return "Dividing by zero has no answer."
    bot.context["last_answer"] = value
    expr = f"{number(last)} {'+' if op in ('add', 'plus') else '-' if op in ('subtract', 'minus') else '*' if op in ('multiply', 'times') else '/'} {number(n)}"
    return out(f"{expr} = **{number(value)}**", {"type": "calc", "expression": expr, "parsed": expr, "result": number(value)})


# ================================================================ unit conversion
UNITS = {}
for kind, factor, names in [
    ("length", 1000, "km kms kilometer kilometers kilometre kilometres"),
    ("length", 1, "m meter meters metre metres"),
    ("length", .01, "cm centimeter centimeters centimetre centimetres"),
    ("length", .001, "mm millimeter millimeters millimetre millimetres"),
    ("length", 1609.344, "mile miles mi"), ("length", .3048, "ft foot feet"),
    ("length", .0254, "in inch inches"), ("length", .9144, "yd yard yards"),
    ("weight", 1, "kg kgs kilogram kilograms kilo kilos"), ("weight", .001, "g gram grams"),
    ("weight", .45359237, "lb lbs pound pounds"), ("weight", .028349523125, "oz ounce ounces"),
    ("weight", 1000, "tonne tonnes ton tons"),
    ("volume", 1, "l litre litres liter liters"), ("volume", .001, "ml millilitre millilitres milliliter milliliters"),
    ("volume", 3.785411784, "gallon gallons gal"), ("volume", .24, "cup cups"),
    ("speed", 1, "kmh kph km/h kmph"), ("speed", 1.609344, "mph"), ("speed", 3.6, "m/s mps"),
    ("time", 1, "second seconds sec secs s"), ("time", 60, "minute minutes min mins"),
    ("time", 3600, "hour hours hr hrs h"), ("time", 86400, "day days"), ("time", 604800, "week weeks"),
    ("time", 31557600, "year years"),
    ("data", 1, "kb kilobyte kilobytes"), ("data", 1024, "mb megabyte megabytes"),
    ("data", 1024 ** 2, "gb gigabyte gigabytes"), ("data", 1024 ** 3, "tb terabyte terabytes"),
    ("temperature", "c", "c celsius centigrade"), ("temperature", "f", "f fahrenheit"),
    ("temperature", "k", "k kelvin"),
]:
    for name in names.split():
        UNITS[name] = (kind, factor)
SHORT = {"c": "°C", "f": "°F", "k": "K", "kb": "KB", "mb": "MB", "gb": "GB", "tb": "TB"}


def _convert(bot, value, source, target):
    source, target = source.lower(), target.lower()
    if source not in UNITS or target not in UNITS:
        return None
    (kind, a), (kind2, b) = UNITS[source], UNITS[target]
    if kind != kind2:
        return f"I can't convert {kind} to {kind2}. Try units of the same kind, like km to miles."
    if kind == "temperature":
        celsius = {"c": value, "f": (value - 32) * 5 / 9, "k": value - 273.15}[a]
        if celsius < -273.15:
            return "That is below absolute zero, the coldest possible temperature."
        result = {"c": celsius, "f": celsius * 9 / 5 + 32, "k": celsius + 273.15}[b]
        formula = {"cf": "× 9/5 + 32", "fc": "− 32, then × 5/9", "ck": "+ 273.15", "kc": "− 273.15",
                   "fk": "− 32, × 5/9, + 273.15", "kf": "− 273.15, × 9/5 + 32"}.get(a + b, "same unit")
    else:
        result = value * a / b
        formula = f"× {float(f'{a / b:.6g}'):g}"
    bot.context["conversion"] = (value, source)
    result = float(f"{result:.6g}")
    left, right = f"{number(value)} {SHORT.get(source, source)}", f"{number(result)} {SHORT.get(target, target)}"
    card = {"type": "convert", "kind": kind, "from": number(value), "from_unit": SHORT.get(source, source),
            "to": number(result), "to_unit": SHORT.get(target, target), "formula": formula}
    others = [u for u, (k, _) in UNITS.items() if k == kind and u not in (source, target) and len(u) <= 5][:2]
    return out(f"{left} = **{right}**", card, suggest=[f"and in {u}" for u in others])


def convert(bot, m):
    return _convert(bot, float(m["value"].replace(",", "")), m["source"], m["target"])


def convert_again(bot, m):
    if "conversion" not in bot.context:
        return None
    return _convert(bot, *bot.context["conversion"], m["target"])


# ================================================================ dates and times
FESTIVALS = {"christmas": "25 december", "new year": "1 january", "new years": "1 january",
             "new year's day": "1 january", "independence day": "15 august",
             "republic day": "26 january", "valentines day": "14 february", "valentine's day": "14 february",
             "halloween": "31 october", "children's day": "14 november", "teachers day": "5 september"}


def parse_date(text, today, future=True):
    """Read '25 Dec', 'December 25th 2027', '2027-01-05', 'tomorrow' or a festival name."""
    text = text.lower().strip().removeprefix("the ")
    if text in ("today", "tomorrow", "yesterday"):
        return today + timedelta(days={"today": 0, "tomorrow": 1, "yesterday": -1}[text])
    days = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
    m = re.fullmatch(r"(?:next |this )?(\w+day)", text)
    if m and m[1] in days:
        ahead = (days.index(m[1]) - today.weekday()) % 7 or 7
        return today + timedelta(days=ahead)
    text = FESTIVALS.get(text, text)
    text = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", text).replace(",", "")
    for fmt in ("%d %B %Y", "%d %b %Y", "%B %d %Y", "%b %d %Y", "%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        for value, has_year in ((text, True), (f"{text} {today.year}", False)):
            try:
                found = datetime.strptime(value, fmt).date()
            except ValueError:
                continue
            if not has_year and future and found < today:
                try:
                    found = date(found.year + 1, found.month, found.day)
                except ValueError:
                    return None
            return found
    return None


def tell_time(bot, m):
    now = bot.now()
    return out(f"It is **{now:%I:%M %p}**.", {"type": "clock", "city": "Your time", "tz": None},
               ["Time in London", "Time in Tokyo"])


def world_time(bot, m):
    place = m["city"].lower().strip()
    tz_name = CITIES.get(place)
    if not tz_name:
        close = difflib.get_close_matches(place, CITIES, n=1, cutoff=0.8)
        if not close:
            return None
        place, tz_name = close[0], CITIES[close[0]]
    try:
        zone = ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        return f"I don't have time zone data for {place.title()} on this computer."
    local = bot.now().astimezone()
    there = local.astimezone(zone)
    diff = (there.utcoffset() - local.utcoffset()).total_seconds() / 3600
    if diff == 0:
        relation = "the same time as you"
    else:
        hours, minutes = divmod(abs(diff) * 60, 60)
        span = f"{int(hours)}h" + (f" {int(minutes)}m" if minutes else "")
        relation = f"{span} {'ahead of' if diff > 0 else 'behind'} you"
    day = "" if there.date() == local.date() else (" tomorrow" if there.date() > local.date() else " yesterday")
    name = "UTC" if place in ("utc", "gmt") else place.title()
    return out(f"In {name} it is **{there:%I:%M %p}**{day}, {relation}.",
               {"type": "clock", "city": name, "tz": tz_name, "relation": relation},
               ["Time in New York", "Time in Sydney"])


def tell_date(bot, m):
    word = next((w for w in ("tomorrow", "yesterday") if w in m.string.lower()), "today")
    day = bot.now() + timedelta(days={"today": 0, "tomorrow": 1, "yesterday": -1}[word])
    year_day = day.timetuple().tm_yday
    return out(f"{word.capitalize()} {'was' if word == 'yesterday' else 'is'} **{day:%A}, {day.day} {day:%B %Y}**.",
               {"type": "date", "weekday": f"{day:%A}", "day": day.day, "month": f"{day:%B}", "year": day.year,
                "week": day.isocalendar().week, "year_day": year_day,
                "year_left": (date(day.year, 12, 31) - day.date()).days},
               ["Days until Christmas", "What time is it?"])


def days_until(bot, m):
    today = bot.now().date()
    target = parse_date(m["when"], today)
    if not target:
        return "I couldn't read that date. Try 'days until 25 December' or 'days until 2027-03-01'."
    n = (target - today).days
    when = f"{target.day} {target:%B %Y}"
    if n == 0:
        text = f"{when} is today!"
    elif n > 0:
        text = f"**{plural(n, 'day')}** until {when} ({target:%A})."
    else:
        text = f"{when} was **{plural(-n, 'day')}** ago."
    return out(text, {"type": "countdown", "days": n, "label": m["when"].strip().title(), "date": when,
                      "weeks": abs(n) // 7, "weekday": f"{target:%A}"}, ["Days until new year"])


def age(bot, m):
    today = bot.now().date()
    born = parse_date(m["d"], today, future=False)
    if not born or born > today:
        return "I couldn't read that birth date. Try 'I was born on 14 May 2003'."
    years = today.year - born.year - ((today.month, today.day) < (born.month, born.day))
    if years > 130:
        return "That's older than anyone on record. Check the year?"
    try:
        next_birthday = born.replace(year=today.year)
    except ValueError:                              # born on 29 February
        next_birthday = date(today.year, 3, 1)
    if next_birthday < today:
        next_birthday = next_birthday.replace(year=today.year + 1) if born.day != 29 or born.month != 2 else date(today.year + 1, 3, 1)
    until = (next_birthday - today).days
    lived = (today - born).days
    text = (f"You are **{years} years old**. You were born on a {born:%A}, and have lived "
            f"{lived:,} days.")
    text += " Happy birthday!" if until == 0 else f" Your next birthday is in {plural(until, 'day')}."
    return out(text, {"type": "age", "years": years, "days": lived, "weekday": f"{born:%A}", "next": until})


# ================================================================ health and tools
def bmi(bot, m):
    s = m.string.lower()
    w = re.search(r"(\d+(?:\.\d+)?)\s*(kg|kgs|kilos?|kilograms?|lbs?|pounds?)\b", s)
    h_cm = re.search(r"(\d+(?:\.\d+)?)\s*(cm|m|meters?|metres?)\b", s)
    h_ft = re.search(r"(\d)\s*(?:ft|feet|foot|')\s*(\d{1,2})?\s*(?:in|inches|\")?", s)
    if not w or not (h_cm or h_ft):
        return out("Tell me your weight and height, for example `bmi 70 kg 175 cm`.", suggest=["bmi 70 kg 175 cm"])
    kg = float(w[1]) * (0.45359237 if w[2].startswith(("lb", "pound")) else 1)
    if h_cm:
        metres = float(h_cm[1]) / (100 if h_cm[2] == "cm" else 1)
    else:
        metres = (int(h_ft[1]) * 12 + int(h_ft[2] or 0)) * 0.0254
    if not (20 <= kg <= 400 and 0.8 <= metres <= 2.6):
        return "Those numbers look out of range. Check the weight and height units."
    value = kg / metres ** 2
    category = ("underweight" if value < 18.5 else "a healthy weight" if value < 25
                else "overweight" if value < 30 else "obese")
    return out(f"Your BMI is **{value:.1f}**, which counts as {category}. BMI is only a rough guide; "
               "a doctor can give proper advice.",
               {"type": "bmi", "value": round(value, 1), "category": category})


def password(bot, m):
    n = int(m["n"]) if m["n"] else 16
    if not 8 <= n <= 64:
        return "Choose a length from 8 to 64 characters."
    alphabet = string.ascii_letters + string.digits + "!@#$%^&*-_=+?"
    while True:
        pw = "".join(secrets.choice(alphabet) for _ in range(n))
        if (any(c.islower() for c in pw) and any(c.isupper() for c in pw)
                and any(c.isdigit() for c in pw) and any(not c.isalnum() for c in pw)):
            break
    bits = round(n * math.log2(len(alphabet)))
    return out(f"Here's a {n}-character password (about {bits} bits of entropy). It isn't saved in your history.",
               {"type": "password", "value": pw, "bits": bits, "length": n, "sensitive": True},
               suggest=["Generate a 24 character password"])


def choose(bot, m):
    options = [o.strip(" ?.") for o in re.split(r",\s*(?:or\s+)?|\s+or\s+", m["opts"]) if o.strip(" ?.")]
    if len(options) < 2:
        return None
    pick = bot.rng.randrange(len(options))
    return out(f"I pick **{options[pick]}**.", {"type": "choose", "options": options, "pick": pick},
               ["Pick again"])


def random_number(bot, m):
    low, high = int(m["a"] or 1), int(m["b"] or 100)
    if low > high:
        low, high = high, low
    if high - low > 10 ** 12:
        return "That range is too wide. Try something smaller."
    value = bot.rng.randint(low, high)
    return out(f"Your random number from {low} to {high} is **{value}**.",
               {"type": "dice", "values": [value], "sides": None})


def flip(bot, m):
    side = bot.rng.choice(["heads", "tails"])
    return out(f"The coin landed on **{side}**.", {"type": "coin", "side": side})


def roll(bot, m):
    count, sides = int(m["n"] or 1), int(m["s"] or 6)
    if not (1 <= count <= 10 and 2 <= sides <= 100):
        return "I can roll 1 to 10 dice, each with 2 to 100 sides."
    values = [bot.rng.randint(1, sides) for _ in range(count)]
    total = f" Total: **{sum(values)}**." if count > 1 else ""
    return out(f"You rolled {', '.join(map(str, values))}.{total}",
               {"type": "dice", "values": values, "sides": sides})


def text_tool(bot, m):
    action, s = m["action"].lower(), m["s"].strip().strip("\"'")
    if action in ("count", "how many"):
        words, letters = len(s.split()), sum(c.isalpha() for c in s)
        return out(f"That has **{plural(words, 'word')}**, {plural(len(s), 'character')} and "
                   f"{plural(letters, 'letter')}.", {"type": "stats", "items": [
                       ["Words", words], ["Characters", len(s)], ["Letters", letters],
                       ["Vowels", sum(c in "aeiouAEIOU" for c in s)]]})
    if action == "reverse":
        return f"Reversed: `{s[::-1]}`"
    if action in ("uppercase", "upper case"):
        return f"`{s.upper()}`"
    if action in ("lowercase", "lower case"):
        return f"`{s.lower()}`"
    return f"`{s.title()}`"


def palindrome(bot, m):
    s = m["s"].strip("\"' ")
    letters = re.sub(r"[^a-z0-9]", "", s.lower())
    if len(letters) < 2:
        return None
    yes = letters == letters[::-1]
    return f"{'Yes' if yes else 'No'}, `{s}` {'is' if yes else 'is not'} a palindrome."


def glossary_key(glossary, raw):
    term = re.sub(r"^(?:an?|the)\s+", "", raw.lower().strip())
    if term in glossary:
        return term
    if term.rstrip("s") in glossary:
        return term.rstrip("s")
    close = difflib.get_close_matches(term, glossary, n=1, cutoff=0.85)
    return close[0] if close else None


def define(bot, m):
    glossary = bot.glossary
    key = glossary_key(glossary, m["term"])
    if not key:
        return None
    entry = glossary[key]
    return out(entry["text"], {"type": "definition", "term": entry["title"], "text": entry["text"]},
               [f"What is {t}" for t in entry["related"]])


# ================================================================ memory: name, notes, rules
def set_name(bot, m):
    name = m["name"].strip().title()[:30]
    if name.lower() in ("pico", "bot", "you", "not", "fine", "good", "here"):
        return None
    bot.memory["name"] = name
    return out(f"Nice to meet you, {name}! I'll remember your name, even after a restart.",
               suggest=["What can you do?", "Tell me a joke"])


def get_name(bot, m):
    name = bot.memory.get("name")
    return f"Your name is **{name}**." if name else "You haven't told me yet. Say 'my name is ...'."


def forget_name(bot, m):
    bot.memory["name"] = None
    return "Done. I've forgotten your name."


def _notes_card(bot):
    return {"type": "notes", "items": bot.memory.setdefault("notes", [])}


def add_note(bot, m):
    notes = bot.memory.setdefault("notes", [])
    if len(notes) >= 50:
        return "Your list is full at 50 items. Delete some first."
    text = m["note"].strip()
    notes.append({"text": text, "done": False, "added": bot.now().strftime("%d %b")})
    return out(f"Added to your list: **{text}** (item {len(notes)}).", _notes_card(bot),
               ["Show my notes", f"done {len(notes)}"])


def show_notes(bot, m):
    notes = bot.memory.get("notes") or []
    if not notes:
        return out("Your list is empty. Add something with `note buy milk`.", suggest=["note buy milk"])
    open_count = sum(not n["done"] for n in notes)
    lines = "\n".join(f"{i}. {'[x]' if n['done'] else '[ ]'} {n['text']}" for i, n in enumerate(notes, 1))
    return out(f"You have {plural(open_count, 'open item')}:\n{lines}", _notes_card(bot),
               ["clear completed"] if open_count < len(notes) else None)


def _note_index(bot, raw):
    notes, i = bot.memory.get("notes") or [], int(raw)
    return (i - 1) if 1 <= i <= len(notes) else None


def tick_note(bot, m):
    i = _note_index(bot, m["n"])
    if i is None:
        return f"There is no item {m['n']}. Say 'show notes' to see the list."
    undo = m["verb"].lower() in ("undo", "untick", "reopen")
    item = bot.memory["notes"][i]
    item["done"] = not undo
    return out(f"{'Reopened' if undo else 'Done'}: {item['text']}.", _notes_card(bot))


def delete_note(bot, m):
    i = _note_index(bot, m["n"])
    if i is None:
        return f"There is no item {m['n']}. Say 'show notes' to see the list."
    item = bot.memory["notes"].pop(i)
    return out(f"Deleted: {item['text']}.", _notes_card(bot))


def clear_notes(bot, m):
    if m["which"]:
        bot.memory["notes"] = [n for n in bot.memory.get("notes", []) if not n["done"]]
        return out("Cleared the completed items.", _notes_card(bot))
    bot.memory["notes"] = []
    return "All notes cleared."


def teach(bot, m):
    # Re-read the reply from the text as typed, so "Sleep well!" keeps its "!" and "I'm" stays "I'm".
    m = m.re.search(bot.raw_text) or m
    trigger = re.sub(r"\s+", " ", m["t"].strip(" \"'“”,.").lower())
    response = m["r"].strip(" \"'“”")
    if not 2 <= len(trigger) <= 80 or not 1 <= len(response) <= 300:
        return "Keep the phrase under 80 characters and the reply under 300."
    if re.match(r"(when|if) i say|learn|teach", trigger):
        return "That phrase looks like a teaching command itself. Try a different phrase."
    rule = bot.store.add_rule(trigger, response)
    return out(f"Got it. When you say “{trigger}”, I'll reply “{response}”.",
               {"type": "rule", "trigger": trigger, "response": response, "id": rule["id"]},
               [trigger, "Show my rules"])


def list_rules(bot, m):
    rules = bot.store.rules()
    if not rules:
        return out("You haven't taught me anything yet. Try `when I say ping reply pong`.",
                   suggest=["when I say ping reply pong"])
    lines = "\n".join(f"{i}. “{r['trigger']}” → {r['response']}" for i, r in enumerate(rules, 1))
    return out(f"Rules you've taught me:\n{lines}", {"type": "rules", "items": rules})


def forget_rule(bot, m):
    rules, target = bot.store.rules(), m["t"].strip(" \"'“”").lower()
    rule = None
    if target.isdigit() and 1 <= int(target) <= len(rules):
        rule = rules[int(target) - 1]
    else:
        rule = next((r for r in rules if r["trigger"] == target), None)
    if not rule:
        return f"I don't have a taught rule for “{target}”. Say 'show my rules' to see them."
    bot.store.delete_rule(rule["id"])
    return f"Forgotten. I won't reply to “{rule['trigger']}” with that any more."


# ================================================================ timers
SECONDS = {"s": 1, "sec": 1, "second": 1, "m": 60, "min": 60, "minute": 60, "h": 3600, "hr": 3600, "hour": 3600}


def _duration(n, unit):
    unit = unit.lower().rstrip("s") or "s"
    return int(float(n) * SECONDS.get(unit, SECONDS.get(unit[:3], 60)))


def _timer(bot, seconds, label):
    if not 1 <= seconds <= 86400:
        return "Timers can run from 1 second to 24 hours."
    label = (label or "Time's up").strip().rstrip(".")
    mins, secs = divmod(seconds, 60)
    hours, mins = divmod(mins, 60)
    span = " ".join(p for p in (f"{hours}h" if hours else "", f"{mins}m" if mins else "",
                                f"{secs}s" if secs else "") if p)
    when = (bot.now() + timedelta(seconds=seconds)).strftime("%I:%M %p")
    return out(f"Timer set for **{span}** (until {when}). I'll remind you: {label}.",
               {"type": "timer", "seconds": seconds, "label": label},
               action={"type": "timer", "seconds": seconds, "label": label})


def timer(bot, m):
    return _timer(bot, _duration(m["n"], m["u"]), m.groupdict().get("what") or "Timer finished")


def remind_at(bot, m):
    now = bot.now()
    hour, minute = int(m["h"]), int(m["min"] or 0)
    if m["ampm"]:
        hour = hour % 12 + (12 if m["ampm"].lower() == "pm" else 0)
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return "That time doesn't look right. Try 'remind me at 5:30 pm to call home'."
    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if target <= now:
        target += timedelta(days=1)
    return _timer(bot, int((target - now).total_seconds()), m["what"])


# ================================================================ conversation tools
def greet(bot, m):
    hour = bot.now().hour
    part = "morning" if hour < 12 else "afternoon" if hour < 17 else "evening"
    persona = PERSONAS[bot.persona]
    name = bot.memory.get("name")
    if name:
        return out(f"Good {part}, {name}! What can I do for you?", suggest=["What can you do?", "Tell me a joke", "Start quiz"])
    bot.context["flow"] = {"type": "name"}
    return out(f"Good {part}! I'm {persona['name']}. What should I call you?", suggest=["skip"])


def show_help(bot, m):
    groups = {}
    for item in bot.catalog():
        if item["examples"] and item["category"] not in ("Safety",):
            groups.setdefault(item["category"], []).extend(item["examples"][:2])
    lines = "\n".join(f"• **{cat}**: {', '.join(ex[:4])}" for cat, ex in groups.items())
    return out(f"Here's what I can do. Tap any example to try it.\n{lines}",
               {"type": "help", "groups": [{"name": k, "examples": v[:6]} for k, v in groups.items()]})


def set_persona(bot, m):
    key = resolve_persona(m["p"] or m["p2"] or "")
    if not key:
        return None
    bot.persona = key
    persona = PERSONAS[key]
    return out(persona["hello"], {"type": "persona", "key": key, "name": persona["name"]},
               action={"type": "persona", "persona": key}, suggest=["Tell me a joke", "What can you do?"])


def summary(bot, m):
    topics = [t for t in bot.context.get("topics", []) if t not in ("fallback", "empty")]
    if not topics:
        return "We've only just started. Ask me anything!"
    names = {item["intent"]: item["category"] + ": " + item["description"].lower() for item in bot.catalog()}
    counts = {}
    for t in topics:
        counts[t] = counts.get(t, 0) + 1
    top = sorted(counts.items(), key=lambda kv: -kv[1])[:5]
    lines = "\n".join(f"• {names.get(t, t.replace('_', ' ').capitalize())} ({c}×)" for t, c in top)
    mood = bot.context.get("mood", [])
    feel = ""
    if mood:
        avg = sum(mood) / len(mood)
        feel = f"\nOverall mood: {'positive' if avg > .15 else 'negative' if avg < -.15 else 'neutral'}."
    return f"In this chat you've sent {plural(len(topics), 'request')}. Main topics:\n{lines}{feel}"


# ================================================================ the rule table
NUM = r"-?\d[\d,]*(?:\.\d+)?"
GREETING = r"(?:hi+|hello+|hey+|hiya|yo|namaste|vanakkam|hola|bonjour|greetings|good (?:morning|afternoon|evening|day))"
TIME_UNIT = r"(?P<u>s|secs?|seconds?|m|mins?|minutes?|h|hrs?|hours?)"


def S(intent, category, description, patterns, handler, keywords="", examples=(), meta=False):
    return {"intent": intent, "category": category, "description": description,
            "patterns": [re.compile(p, re.I) for p in ([patterns] if isinstance(patterns, str) else patterns)],
            "handler": handler, "keywords": keywords.split(), "examples": list(examples), "meta": meta}


# Order matters: the first rule whose pattern matches (and whose handler agrees) wins.
SKILLS = [
    # Meta rules run before taught rules, so teaching "hello" doesn't swallow "when I say hello".
    S("teach", "Teach me", "Learns a new reply from you",
      [r"^(?:when|if|whenever) i say\s+(?P<t>.+?),?\s+(?:you )?(?:should )?(?:say|reply|respond|answer)(?: with)?\s+(?P<r>.+)$",
       r"^(?:learn|teach(?: you)?)[: ]+(?P<t>.+?)\s*(?:=>|->|=|:)\s*(?P<r>.+)$"],
      teach, "teach learn", ["when I say ping reply pong"], meta=True),
    S("rules_list", "Teach me", "Lists the rules you taught", r"\b(?:show|list|see)(?: me)? (?:all )?(?:my |the )?(?:learned |taught |custom )?rules\b|\bwhat have you learned\b",
      list_rules, "rule", ["Show my rules"], meta=True),
    S("rules_forget", "Teach me", "Forgets a taught rule", r"^(?:forget|delete|remove) (?:the )?rule (?:for |about |number |#)?(?P<t>.+)$",
      forget_rule, "", ["Forget rule ping"], meta=True),
    S("help", "Help", "Shows what Pico can do", r"^(help|menu|commands|options|features)( me)?$|\bwhat (can|do) you do\b|\bwhat are your (features|skills)\b",
      show_help, "help", ["What can you do?"]),
    S("greeting", "Small talk", "Greets you by time of day", rf"^{GREETING}( there| pico| bot| buddy| friend)?$",
      greet, "hello", ["Hello"]),
    S("persona", "Personas", "Switches Pico's personality",
      [r"\b(?:switch to|change to|use|be|become|talk like|speak like|act like|turn on)\s+(?:a |an |the )?(?P<p>pirate|captain|formal|professor|friendly|pico|normal|default)(?: mode| persona| voice)?$",
       r"^(?:persona|mode|personality)[: ]+(?P<p2>\w+)$"],
      set_persona, "persona pirate formal", ["Talk like a pirate", "Be formal", "Be friendly"]),
    S("name_forget", "Memory", "Forgets your name", r"\bforget my name\b", forget_name, "", ["Forget my name"]),
    S("name_get", "Memory", "Recalls your name", r"\b(what is my name|who am i|do you (know|remember) my name)\b",
      get_name, "", ["What's my name?"]),
    S("name_set", "Memory", "Remembers your name", r"\b(?:my name is|call me|i am called)\s+(?P<name>[^\W\d_]+(?: [^\W\d_]+)?)$",
      set_name, "name", ["My name is Asha"]),
    S("note_add", "Notes", "Adds an item to your list",
      [r"^(?:please )?(?:add |take |make |save |create )?(?:a )?(?:note|todo|to-do|task|remember)(?: to| that)?[: ]+(?P<note>.+)$",
       r"^add (?P<note>.+?) to (?:my |the )?(?:list|notes|todo list|to-do list|todos)$"],
      add_note, "note", ["Note buy milk", "Add call mum to my list"]),
    S("notes_show", "Notes", "Shows your list", r"^(?:show|list|view|see|read|what are|open)( me)?( all)?( my)? (?:notes|list|todos|to-dos|tasks)$|^(my )?(notes|todos|to-dos|list)$",
      show_notes, "note list", ["Show my notes"]),
    S("note_done", "Notes", "Ticks off an item", r"^(?P<verb>done|complete|finish|tick|check|undo|untick|reopen)(?: off)? (?:note |item |task |#)?(?P<n>\d{1,3})$",
      tick_note, "", ["done 1"]),
    S("note_delete", "Notes", "Deletes an item", r"^(?:delete|remove) (?:note |item |task |#)?(?P<n>\d{1,3})$",
      delete_note, "", ["delete 1"]),
    S("notes_clear", "Notes", "Clears your list", r"^(?:clear|delete|remove)(?: all)?(?: my| the)? (?P<which>completed |done |finished )?(?:notes|list|todos|items|tasks)$|^clear (?P<which2>completed|done)$",
      lambda bot, m: clear_notes(bot, {"which": m["which"] or m["which2"]}), "", ["Clear completed"]),
    S("timer", "Timers", "Sets a countdown timer",
      [rf"\bremind me (?:in|after) (?P<n>\d+(?:\.\d+)?) ?{TIME_UNIT}\b(?: to| that| about)?\s*(?P<what>.*)$",
       rf"\bremind me to (?P<what>.+?) in (?P<n>\d+(?:\.\d+)?) ?{TIME_UNIT}$",
       rf"\b(?:set |start )?(?:a |an )?(?:timer|alarm|countdown)(?: for| of)? (?P<n>\d+(?:\.\d+)?) ?{TIME_UNIT}$",
       rf"^(?P<n>\d+(?:\.\d+)?) ?{TIME_UNIT} (?:timer|countdown)$"],
      timer, "timer remind", ["Set a timer for 5 minutes", "Remind me in 10 minutes to stretch"]),
    S("remind_at", "Timers", "Reminds you at a clock time",
      [r"\bremind me (?:at|by) (?P<h>\d{1,2})(?::(?P<min>\d{2}))? ?(?P<ampm>am|pm)?(?: to| that| about)? (?P<what>.+)$",
       r"\bremind me to (?P<what>.+?) at (?P<h>\d{1,2})(?::(?P<min>\d{2}))? ?(?P<ampm>am|pm)?$"],
      remind_at, "", ["Remind me at 6 pm to call home"]),
    S("convert", "Converter", "Converts units and temperatures",
      rf"^(?:convert |what is |how much is |how many )?(?P<value>{NUM})\s*(?:°|degrees? )?(?P<source>[a-z/]+) (?:to|in|into|as|is how many) (?:°|degrees? )?(?P<target>[a-z/]+)$",
      convert, "convert", ["10 km to miles", "30 C to F", "5 kg in lbs"]),
    S("convert_question", "Converter", "Answers 'how many X in a Y'",
      rf"^how many (?P<target>[a-z/]+) (?:are )?(?:in|per) (?:an? |one |(?P<value>{NUM}) )?(?P<source>[a-z/]+)$",
      lambda bot, m: _convert(bot, float((m["value"] or "1").replace(",", "")), m["source"], m["target"]),
      "", ["How many feet in a mile"]),
    S("convert_followup", "Converter", "Converts the last value again", r"^(?:and |what about |now )?(?:in|to|into) (?P<target>[a-z/]+)$",
      convert_again, "", ["and in feet"]),
    S("calc_followup", "Calculator", "Continues from the last answer", r"^(?P<op>add|plus|subtract|minus|multiply|times|divide)(?: it| that)?(?: by| to| from)? (?P<n>-?\d+(?:\.\d+)?)(?: (?:to|from|by) (?:it|that))?$",
      calc_followup, "", ["Add 10 to that"]),
    S("calculate", "Calculator", "Does maths safely, without eval",
      r"^(?:what is |what's |calculate |compute |solve |evaluate |how much is )?(?P<expr>.+)$",
      calculate, "calculate math", ["25 * (4 + 2)", "15% of 240", "Square root of 144", "sin(30)"]),
    S("world_time", "Clock", "Tells the time in another city",
      r"\b(?:what(?: is)?(?: the)? )?time(?: is it| now)? in (?P<city>[a-z][a-z .']+)$|^(?P<city2>[a-z][a-z .']+?) time$",
      lambda bot, m: world_time(bot, {"city": m["city"] or m["city2"]}), "", ["Time in Tokyo", "Time in London"]),
    S("time", "Clock", "Tells the time", r"\bwhat (is the )?time\b|\btime (is it|now|please)\b|\bcurrent time\b|^time$|\bwhat time\b",
      tell_time, "time", ["What time is it?"]),
    S("date", "Calendar", "Tells today's date", r"\bwhat (day|date)\b|\bwhat is (the |today'?s? )?(date|day)\b|\btoday'?s date\b|^date$|\bwhat is (tomorrow|yesterday)\b|\bwhich day\b",
      tell_date, "date day today", ["What's the date?", "What day is tomorrow?"]),
    S("days_until", "Calendar", "Counts days to a date", r"\b(?:how many )?days (?:until|till|til|to|before|left until|left till) (?P<when>.+)$|\bhow long (?:until|till) (?P<when2>.+)$",
      lambda bot, m: days_until(bot, {"when": m["when"] or m["when2"]}), "", ["Days until Christmas", "Days until 1 March"]),
    S("age", "Calendar", "Works out your age",
      r"\b(?:i was born (?:on |in )?|my (?:birthday|date of birth|dob|birth date) is |how old am i[, ]*(?:if )?(?:i was born )?(?:on )?|age (?:from|for|of) |calculate my age[, ]*(?:born )?(?:on )?)(?P<d>(?:\d|[a-z]).+)$",
      age, "age born birthday", ["I was born on 14 May 2003"]),
    S("bmi", "Tools", "Calculates body mass index", r"\bbmi\b|\bbody mass index\b", bmi, "bmi", ["BMI 70 kg 175 cm"]),
    S("password", "Tools", "Generates a strong password",
      r"\b(?:generate|make|create|give me|new)?\s*(?:a |an )?(?:strong |random |secure )?password(?: of| with)?(?: (?P<n>\d+))?(?: char\w*| letters?| long)?$|^(?:generate|give me|make) (?:a |an )?(?P<n2>\d+)[ -]char\w* password$",
      lambda bot, m: password(bot, {"n": m["n"] or m["n2"]}), "password", ["Generate a password"]),
    S("choose", "Tools", "Picks between options for you",
      [r"^(?:choose|pick|decide)(?: (?:between|from|for me))?[: ]+(?P<opts>.+)$", r"^should i (?P<opts>.+ or .+)$"],
      choose, "choose pick decide", ["Choose pizza, pasta or biryani"]),
    S("random", "Tools", "Gives a random number", rf"\brandom number(?: (?:between|from) (?P<a>-?\d+) (?:and|to|-) (?P<b>-?\d+))?$",
      random_number, "random", ["Random number between 1 and 10"]),
    S("text_tools", "Text tools", "Counts, reverses or changes case",
      r"^(?P<action>count|how many(?= (?:words|characters|letters))|reverse|uppercase|upper case|lowercase|lower case|title case|capitali[sz]e)(?: the)?(?: words| characters| letters)?(?: in| of)?[: ]+(?P<s>.+)$",
      text_tool, "count reverse uppercase", ["Count words in the quick brown fox", "Reverse hello world"]),
    S("palindrome", "Text tools", "Checks for palindromes", r"^is (?P<s>.+?) a palindrome$", palindrome, "palindrome", ["Is racecar a palindrome?"]),
    S("coin", "Games", "Flips a coin", r"\b(flip|toss)( a| the)? coin\b|\bheads or tails\b", flip, "coin flip", ["Flip a coin"]),
    S("dice", "Games", "Rolls dice", r"\broll (?:a |an |the |some )?(?:(?P<n>\d+) )?(?:dice|die|d(?P<s>\d+))\b(?: with (?P<s2>\d+) sides)?",
      lambda bot, m: roll(bot, {"n": m["n"], "s": m["s"] or m["s2"]}), "dice roll", ["Roll a dice", "Roll 2 dice", "Roll a d20"]),
    S("quiz", "Games", "Starts a scored quiz", r"\b(?:start |play |take |give me )?(?:an? )?(?:(?P<cat>python|nlp|science|general|mixed)\s+)?quiz(?: (?:on|about) (?P<cat2>python|nlp|science|general))?\b",
      lambda bot, m: games.start_quiz(bot, _Groups(cat=m["cat"] or m["cat2"])), "quiz", ["Start quiz", "Python quiz", "Science quiz"]),
    S("guess_game", "Games", "Starts number guessing", r"\bguess(ing)?( the| a)? (number|game)\b|\bnumber game\b",
      games.start_guess, "guess number", ["Guess the number"]),
    S("rps", "Games", "Plays rock, paper, scissors", r"\brock,? paper,? (?:and |or )?scissors?\b|\brps\b", games.start_rps, "rock paper scissor", ["Rock paper scissors"]),
    S("riddle", "Games", "Asks a riddle", r"\briddles?\b|\bbrain ?teaser\b", games.start_riddle, "riddle puzzl", ["Tell me a riddle"]),
    S("hangman", "Games", "Starts hangman", r"\bhang ?man\b|\bword game\b", games.start_hangman, "hangman", ["Play hangman"]),
    S("summary", "Memory", "Summarises this chat", r"\bwhat (did|have) we (talk|chat)(ted|ed)? about\b|\bsummar(y|ise|ize)( of)?( this| our| the)? (chat|conversation)\b",
      summary, "summary", ["Summarise this chat"]),
    S("define", "Learn", "Explains computing and NLP terms",
      r"^(?:what is|what are|define|explain|meaning of|tell me about|what does)\s+(?P<term>[a-z0-9 +#.'-]{2,40}?)(?: mean| stand for)?$",
      define, "define explain mean", ["What is NLP?", "Explain stemming", "What is regex?", "Define recursion"]),
]


class _Groups(dict):
    """A dict that also works like a regex match for groupdict()."""
    def groupdict(self):
        return self
