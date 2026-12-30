"""The rule engine.

For every message:
    clean -> tokens -> entities -> sentiment -> split into clauses
and for every clause, the first of these that answers wins:
    1. safety rule          5. skills, then intents (regular expressions, in order)
    2. game in progress     6. retry without an opening greeting
    3. "again"              7. retry after fixing typos
    4. rules you taught     8. keyword scoring, then a clarifying question, then fallback
"""
import difflib
import json
import random
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from time import perf_counter

from . import games, nlp, skills
from .personas import PERSONAS, style
from .storage import MemoryStore

HERE = Path(__file__).parent
AUTO_ANSWER, CLARIFY = 0.5, 0.3                      # keyword-score thresholds
STOP = re.compile(r"^(stop|cancel|quit|exit|end|leave|enough)( the)?( game| quiz| playing)?$", re.I)
AGAIN = re.compile(r"^(again|another( one)?|one more|more|repeat|next|pick again|another riddle)( please)?$", re.I)
LEADING_GREETING = re.compile(rf"^{skills.GREETING}(?: there| pico)?[,!. ]+(?=\w)", re.I)
NO_EMPATHY = {"mood_negative", "crisis", "insult", "fallback", "empty"}
# Skills whose first example can run as-is when only keywords matched ("trivia time" -> start a quiz).
NEEDS_NOTHING = {"quiz", "guess_game", "rps", "riddle", "hangman", "coin", "dice", "help", "greeting",
                 "password", "time", "date", "notes_show", "summary", "rules_list"}


def _load():
    intents = json.loads((HERE / "intents.json").read_text("utf-8"))
    for intent in intents["intents"]:
        intent["compiled"] = [re.compile(p, re.I) for p in intent["patterns"]]
    knowledge = json.loads((HERE / "knowledge.json").read_text("utf-8"))
    glossary, entries = {}, list(knowledge["glossary"].items())
    for i, (keys, text) in enumerate(entries):
        aliases = keys.split("|")
        related = [entries[(i + k) % len(entries)][0].split("|")[0] for k in (1, 2)]
        for alias in aliases:
            glossary[alias] = {"title": aliases[0].upper() if len(aliases[0]) <= 4 else aliases[0].title(),
                               "text": text, "related": related}
    return intents, knowledge, glossary


INTENTS, KNOWLEDGE, GLOSSARY = _load()
RULES = INTENTS["intents"]
CRISIS = next(r for r in RULES if r["intent"] == "crisis")
# Keyword index: intent -> set of canonical stems
KEYWORDS = {r["intent"]: {nlp.canonical(k) for k in r["keywords"]} for r in RULES if r["keywords"]}
KEYWORDS.update({s["intent"]: {nlp.canonical(k) for k in s["keywords"]} for s in skills.SKILLS if s["keywords"]})
EXAMPLES = {r["intent"]: r["examples"] for r in RULES} | {s["intent"]: s["examples"] for s in skills.SKILLS}
# Words the typo fixer may correct towards
# Command words the typo fixer may correct towards. Only these: correcting towards
# example text ("pizza", or a phrase you taught) would turn ordinary words into commands.
VOCABULARY = sorted(set("""hello weather joke jokes quiz start notes note timer remind reminder hangman riddle
convert calculate password define explain motivate motivation persona pirate formal summary help
tell show what time date today tomorrow christmas fact facts funny game guess number dice coin flip
roll rock paper scissors teach rules name thanks goodbye awesome feeling stressed happy minutes
hours seconds miles kilometres celsius fahrenheit square root percent palindrome reverse count words
random choose pick python regex stemming sentiment chatbot""".split()))
REPEATABLE = {r["intent"] for r in RULES if r.get("repeat")} | {"coin", "dice", "choose", "riddle", "random"}


@dataclass
class Clause:
    text: str
    intent: str
    source: str             # safety, game, context, learned, skill, rule, keyword, clarify, fallback
    confidence: float
    pattern: str = ""
    matched: str = ""
    corrected: str = ""
    rules_checked: int = 0


@dataclass
class Response:
    text: str
    clauses: list
    cards: list = field(default_factory=list)
    actions: list = field(default_factory=list)
    suggestions: list = field(default_factory=list)
    persona: str = "pico"
    analysis: dict = field(default_factory=dict)

    @property
    def intent(self):
        return self.clauses[0].intent

    @property
    def source(self):
        return self.clauses[0].source

    @property
    def confidence(self):
        return min(c.confidence for c in self.clauses)

    def to_dict(self):
        data = asdict(self)
        data.update(intent=self.intent, source=self.source, confidence=self.confidence)
        return data


class ChatBot:
    """One conversation. Profile data (name, notes, taught rules) lives in the store."""

    def __init__(self, store=None, rng=None, now=None, persona="pico", context=None):
        self.store = store or MemoryStore()
        self.rng = rng or random.Random()
        self.now = now or datetime.now
        self.persona = persona if persona in PERSONAS else "pico"
        self.context = context or {}
        self.context.setdefault("flow", None)
        self.context.setdefault("topics", [])
        self.context.setdefault("mood", [])
        self.knowledge, self.glossary = KNOWLEDGE, GLOSSARY
        self.last_text = None
        self.raw_text = ""                         # the message as typed, for skills that keep exact wording
        self._hits = []                            # taught rules used in this message

    @property
    def memory(self):
        return self.store.profile

    @property
    def rule_count(self):
        return len(skills.SKILLS) + len(RULES) + len(self.store.rules())

    # ------------------------------------------------------------ public API
    def respond(self, message):
        timings, start = {}, perf_counter()

        def lap(name):
            nonlocal start
            now = perf_counter()
            timings[name] = round((now - start) * 1000, 3)
            start = now

        in_flow = bool(self.context["flow"]) and self.context["flow"]["type"] in games.FLOWS
        cleaned = nlp.clean(message, expand=not in_flow)
        lap("clean")
        tokens = nlp.tokens(cleaned)
        lap("tokenise")
        entities = nlp.entities(cleaned)
        lap("entities")
        mood = nlp.sentiment(cleaned)
        lap("sentiment")
        self.raw_text = re.sub(r"\s+", " ", message[:nlp.MAX_LENGTH]).strip()
        parts = [cleaned] if in_flow else self._split(cleaned)
        results = [self._decide(part) for part in parts]
        candidates = self._rank(cleaned)
        lap("match")

        clauses = [c for c, _ in results]
        outs = [o for _, o in results]
        texts = [style(o["text"], self.persona, self.rng) for o in outs]
        text = "\n\n".join(texts)
        first = clauses[0]
        if mood["score"] <= -0.45 and first.intent not in NO_EMPATHY and first.source not in ("game", "safety"):
            text = "Sorry things feel rough. " + text
        cards = [o["card"] for o in outs if o.get("card")]
        actions = [o["action"] for o in outs if o.get("action")]
        suggestions = self._suggest(clauses[-1], outs[-1])
        lap("respond")

        for clause in clauses:
            self.context["topics"] = (self.context["topics"] + [clause.intent])[-50:]
            if clause.intent in REPEATABLE:
                self.context["repeat"] = clause.corrected or clause.text
        if cleaned:
            self.context["mood"] = (self.context["mood"] + [mood["score"]])[-50:]
        self.last_text = text
        for rule_id in self._hits:
            self.store.hit(rule_id)
        self._hits = []
        self.store.save_profile()

        if first.source in ("rule", "skill", "learned") and first.confidence == 1:
            top = {"intent": first.intent, "score": 1.0}
            candidates = [top] + [c for c in candidates if c["intent"] != first.intent][:3]
        analysis = {
            "original": message[:nlp.MAX_LENGTH], "cleaned": cleaned, "tokens": tokens,
            "entities": entities, "sentiment": mood, "candidates": candidates[:4],
            "clauses": [asdict(c) for c in clauses], "timings": timings,
            "total_ms": round(sum(timings.values()), 3), "rule_count": self.rule_count,
            "memory": {"name": self.memory.get("name"), "notes": len(self.memory.get("notes") or []),
                       "taught": len(self.store.rules()), "game": (self.context["flow"] or {}).get("type")},
        }
        return Response(text, clauses, cards, actions, suggestions, self.persona, analysis)

    def analyse(self, message):
        """Inspect a message without running any rule (used by Rule Studio)."""
        cleaned = nlp.clean(message)
        match = self._first_pattern(cleaned)
        fixed, changes = nlp.correct(cleaned, VOCABULARY)
        return {"cleaned": cleaned, "tokens": nlp.tokens(cleaned), "entities": nlp.entities(cleaned),
                "sentiment": nlp.sentiment(cleaned), "clauses": self._split(cleaned),
                "first_pattern": match, "candidates": self._rank(cleaned)[:5],
                "corrections": changes, "corrected": fixed if changes else ""}

    def catalog(self):
        items = [{"intent": s["intent"], "category": s["category"], "description": s["description"],
                  "examples": s["examples"], "kind": "skill", "patterns": [p.pattern for p in s["patterns"]]}
                 for s in skills.SKILLS]
        items += [{"intent": r["intent"], "category": r["category"], "description": r["description"],
                   "examples": r["examples"], "kind": "rule", "patterns": r["patterns"]} for r in RULES]
        return items

    # ------------------------------------------------------------ decision steps
    def _decide(self, text):
        if not text:
            return Clause(text, "empty", "context", 1.0), {"text": "Type a message, or tap a suggestion."}
        # 1. Safety first, even in the middle of a game.
        m = next((m for p in CRISIS["compiled"] if (m := p.search(text))), None)
        if m:
            self.context["flow"] = None
            return (Clause(text, "crisis", "safety", 1.0, m.re.pattern, m[0], rules_checked=1),
                    {"text": CRISIS["responses"][0]})
        # 2. A game or question in progress.
        flow = self.context["flow"]
        if flow and flow["type"] in games.FLOWS:
            if STOP.match(text):
                self.context["flow"] = None
                return Clause(text, "stop_game", "context", 1.0, STOP.pattern, text), {"text": "Okay, game stopped. What next?"}
            reply = games.FLOWS[flow["type"]](self, text, flow)
            return Clause(text, flow["type"] + "_move", "game", 1.0, matched=text), reply
        if flow and flow["type"] == "name":
            self.context["flow"] = None
            answer = self._name_answer(text)
            if answer:
                return answer
        # 3. "Again" means: repeat the last repeatable request.
        if AGAIN.match(text) and self.context.get("repeat"):
            clause, reply = self._decide(self.context["repeat"])
            clause.text = text
            return clause, reply
        # 4-5. Taught rules, skills and intents.
        found = self._match(text)
        if found:
            return found
        # 6. "hi, what is the time" -> "what is the time"
        shorter = LEADING_GREETING.sub("", text)
        if shorter != text:
            found = self._match(shorter)
            if found:
                found[0].confidence = 0.95
                return found
        # 7. Fix typos and try again.
        fixed, changes = nlp.correct(shorter, VOCABULARY)
        if changes:
            found = self._match(fixed)
            if found:
                found[0].corrected, found[0].confidence = fixed, 0.85
                return found
        # 8. Score keywords.
        ranked = self._rank(fixed)
        if ranked and ranked[0]["score"] >= AUTO_ANSWER:
            answer = self._by_keyword(ranked[0], text)
            if answer:
                return answer
        options = [c for c in ranked if c["score"] >= CLARIFY and EXAMPLES.get(c["intent"])][:3]
        if options:
            examples = [EXAMPLES[c["intent"]][0] for c in options]
            return (Clause(text, "clarify", "clarify", options[0]["score"], rules_checked=self.rule_count),
                    {"text": "I'm not sure what you meant. Did you mean one of these?", "suggest": examples})
        return (Clause(text, "fallback", "fallback", 0.0, rules_checked=self.rule_count),
                {"text": self._pick(INTENTS["fallback"])})

    def _all_patterns(self):
        for s in skills.SKILLS:
            for p in s["patterns"]:
                yield "skill", s["intent"], p
        for r in RULES:
            for p in r["compiled"]:
                yield "rule", r["intent"], p

    def _first_pattern(self, text):
        """The first built-in rule that matches, without running it."""
        for kind, name, pattern in self._all_patterns():
            m = pattern.search(text)
            # Catch-all patterns only count when their skill would accept the text.
            if m and name == "calculate" and skills.to_math(m["expr"]) is None:
                continue
            if m and name == "define" and not skills.glossary_key(self.glossary, m["term"]):
                continue
            if m:
                return {"intent": name, "kind": kind, "pattern": pattern.pattern, "matched": m[0]}
        return None

    def _split(self, text):
        """Separate requests in one message (at most three)."""
        parts = []
        for part in nlp.split_clauses(text):
            parts += self._split_on_joiner(part)
        return parts[:3]

    def _split_on_joiner(self, text):
        """'15% of 240 and time in Tokyo': split at "and" or a comma only if both halves match a rule by themselves."""
        if not nlp.can_split(text):
            return [text]
        for m in re.finditer(r",? and |, ", text, re.I):
            left, right = text[:m.start()].strip(), text[m.end():].strip()
            a, b = self._first_pattern(left), self._first_pattern(right)
            # "I'm sad and tired" is one feeling, but "time in Tokyo and time in London" is two questions.
            # A greeting before a comma ("hi, what time is it") is just politeness.
            if a and b and not (m[0] == ", " and a["intent"] == "greeting") and (a["intent"] != b["intent"] or a["kind"] == "skill"):
                return [left] + self._split_on_joiner(right)
        return [text]

    def _match(self, text):
        checked = 0
        for skill in [s for s in skills.SKILLS if s["meta"]]:
            checked += 1
            found = self._run_skill(skill, text, checked)
            if found:
                return found
        low = text.lower()
        for rule in self.store.rules():
            checked += 1
            trigger = rule["trigger"]
            exact = re.search(rf"(?<!\w){re.escape(trigger)}(?!\w)", low)
            ratio = difflib.SequenceMatcher(None, low, trigger).ratio()
            if exact or ratio >= 0.88:
                self._hits.append(rule["id"])          # saved after timing, so disk writes don't count as "match" time
                return (Clause(text, "taught", "learned", 1.0 if exact else round(ratio, 2),
                               f"taught: “{trigger}”", exact[0] if exact else text, rules_checked=checked),
                        {"text": rule["response"]})
        for skill in [s for s in skills.SKILLS if not s["meta"]]:
            checked += 1
            found = self._run_skill(skill, text, checked)
            if found:
                return found
        for rule in RULES[1:]:
            checked += 1
            for pattern in rule["compiled"]:
                m = pattern.search(text)
                if m:
                    return (Clause(text, rule["intent"], "rule", 1.0, pattern.pattern, m[0], rules_checked=checked),
                            {"text": self._fill(self._pick(rule["responses"])), "suggest": rule.get("followups")})
        return None

    def _run_skill(self, skill, text, checked):
        for pattern in skill["patterns"]:
            m = pattern.search(text)
            if not m:
                continue
            reply = skill["handler"](self, m)
            if reply is None:
                continue
            if isinstance(reply, str):
                reply = {"text": reply}
            return Clause(text, skill["intent"], "skill", 1.0, pattern.pattern, m[0], rules_checked=checked), reply
        return None

    def _rank(self, text):
        """Score intents by keyword overlap. Returns [{intent, score}] best first."""
        words = nlp.content_stems(text)
        if not words:
            return []
        scores = []
        for intent, keys in KEYWORDS.items():
            hits = len(words & keys)
            if hits:
                score = 0.6 * hits / len(words) + 0.4 * min(hits, 2) / 2
                scores.append({"intent": intent, "score": round(score, 3)})
        return sorted(scores, key=lambda s: -s["score"])

    def _by_keyword(self, best, text):
        rule = next((r for r in RULES if r["intent"] == best["intent"]), None)
        clause = Clause(text, best["intent"], "keyword", best["score"], rules_checked=self.rule_count)
        if rule:
            return clause, {"text": self._fill(self._pick(rule["responses"])), "suggest": rule.get("followups")}
        skill = next(s for s in skills.SKILLS if s["intent"] == best["intent"])
        if not skill["examples"]:
            return None
        # A skill needs details (numbers, dates...) that keywords can't supply, so ask for them.
        try_this = skill["examples"][0]
        if skill["intent"] in NEEDS_NOTHING:
            found = self._run_skill(skill, try_this, self.rule_count)
            if found:
                return clause, found[1]
        clause.source = "clarify"
        return clause, {"text": f"It sounds like you want me to {skill['description'][0].lower()}"
                                f"{skill['description'][1:].rstrip('.')}. Try something like: `{try_this}`",
                        "suggest": skill["examples"][:3]}

    def _name_answer(self, text):
        """The greeting asked for a name: a bare word or two is the answer."""
        if re.fullmatch(r"(no|nope|skip|no thanks|later)", text, re.I):
            return Clause(text, "name_skip", "context", 1.0, matched=text), {"text": "No problem. What can I do for you?"}
        m = re.fullmatch(r"(?:(?:i am|it is|this is|call me|my name is) )?(?P<name>[^\W\d_]+(?: [^\W\d_]+)?)", text, re.I)
        # Catch-all patterns (calculator, glossary) match any text, so they don't count here.
        taken = any(p.search(text) for _, name, p in self._all_patterns() if name not in ("calculate", "define"))
        if not m or taken or (len(text.split()) > 1 and nlp.correct(text, VOCABULARY)[1]):
            return None
        reply = skills.set_name(self, m)
        if reply is None:
            return None
        return Clause(text, "name_answer", "context", 1.0, m.re.pattern, m["name"]), reply

    # ------------------------------------------------------------ helpers
    def _fill(self, text):
        name = self.memory.get("name")
        return text.replace("{name}", f", {name}" if name else "")

    def _pick(self, options):
        """Choose at random, avoiding the reply given last time."""
        fresh = [o for o in options if o not in (self.last_text or "")]
        return self.rng.choice(fresh or options)

    def _suggest(self, clause, reply):
        flow = self.context["flow"]
        if flow:
            return reply.get("suggest") or games.SUGGEST.get(flow["type"], ["stop"])
        if reply.get("suggest") is not None:
            return [s for s in reply["suggest"] if s][:4]
        if clause.intent == "crisis":
            return []
        return ["What can you do?", "Tell me a joke", "Start quiz"]
