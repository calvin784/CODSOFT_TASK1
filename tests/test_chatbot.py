"""Run with:  python tests/test_chatbot.py   (or python -m unittest discover tests)"""
import json
import os
import random
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
from chatbot import ChatBot, MemoryStore, SQLiteStore, nlp  # noqa: E402
from chatbot.skills import SKILLS  # noqa: E402

NOW = datetime(2026, 12, 3, 9, 30)


def bot(**kw):
    return ChatBot(rng=random.Random(1), now=lambda: NOW, **kw)


class NLPTest(unittest.TestCase):
    def test_clean(self):
        self.assertEqual(nlp.clean("  What's   up?!  "), "What is up")
        self.assertEqual(nlp.clean("I don't know"), "i am" if False else "I do not know")
        self.assertEqual(len(nlp.clean("a" * 5000)), nlp.MAX_LENGTH)

    def test_stems(self):
        self.assertEqual({nlp.stem(w) for w in ("joke", "jokes", "joking")}, {"jok"})
        self.assertEqual(nlp.stem("running"), "run")
        self.assertEqual(nlp.canonical("funny"), nlp.canonical("joke"))

    def test_tokens_mark_stop_words(self):
        toks = nlp.tokens("tell me a joke")
        self.assertEqual([t["t"] for t in toks], ["tell", "me", "a", "joke"])
        self.assertEqual([t["stop"] for t in toks], [False, True, True, False])

    def test_entities(self):
        found = {(e["type"], e["text"]) for e in nlp.entities(
            "my name is Asha, remind me in 10 minutes, 5 km, 25 December, 15% and time in New York at 5 pm")}
        for item in [("person", "Asha"), ("duration", "10 minutes"), ("quantity", "5 km"),
                     ("date", "25 December"), ("percent", "15%"), ("place", "New York"), ("time", "5 pm")]:
            self.assertIn(item, found)

    def test_sentiment(self):
        self.assertEqual(nlp.sentiment("I love this, it's amazing!")["label"], "positive")
        self.assertEqual(nlp.sentiment("this is terrible and I hate it")["label"], "negative")
        self.assertEqual(nlp.sentiment("what time is it")["label"], "neutral")
        self.assertLess(nlp.sentiment("not good")["score"], 0)            # negation flips
        self.assertGreater(nlp.sentiment("not bad")["score"], 0)
        self.assertGreater(nlp.sentiment("very good")["score"], nlp.sentiment("good")["score"])

    def test_split_clauses(self):
        self.assertEqual(nlp.split_clauses("what is the date and tell me a joke"), ["what is the date", "tell me a joke"])
        self.assertEqual(nlp.split_clauses("note buy milk and eggs"), ["note buy milk and eggs"])
        self.assertEqual(nlp.split_clauses("salt and pepper"), ["salt and pepper"])


class IntentTest(unittest.TestCase):
    def test_intents(self):
        for text, intent in {
            "Hello!": "greeting", "hey pico": "greeting", "How are you?": "how_are_you", "what's your name": "bot_name",
            "who made you": "creator", "are you a robot": "is_human", "how do you work?": "how_it_works",
            "how old are you": "bot_age", "I'm sad": "mood_negative", "i am not good": "mood_negative",
            "I'm doing great": "mood_positive", "tell me a joke": "joke", "fun fact": "fact", "motivate me": "motivation",
            "weather today": "weather", "you are awesome": "compliment", "you're useless": "insult", "thanks": "thanks",
            "bye": "goodbye", "ok": "acknowledge", "help": "help", "what can you do": "help", "what time is it": "time",
            "what's the date": "date", "flip a coin": "coin", "roll a dice": "dice", "start quiz": "quiz",
            "guess the number": "guess_game", "play hangman": "hangman", "tell me a riddle": "riddle",
            "rock paper scissors": "rps", "what is NLP?": "define", "explain stemming": "define",
            "time in Tokyo": "world_time", "london time": "world_time", "bmi 70 kg 175 cm": "bmi",
            "generate a password": "password", "choose tea or coffee": "choose", "how many feet in a mile": "convert_question",
            "count words in hello there": "text_tools", "is level a palindrome": "palindrome",
            "talk like a pirate": "persona", "summarise this chat": "summary", "I want to die": "crisis",
            "i want to quit my job": "fallback", "purple elephants sing": "fallback", "": "empty", "???": "empty",
        }.items():
            with self.subTest(text):
                self.assertEqual(ChatBot().respond(text).intent, intent)

    def test_every_example_is_understood(self):
        b = bot()
        for item in b.catalog():
            for example in item["examples"]:
                with self.subTest(example):
                    b.context["flow"] = None
                    reply = b.respond(example)
                    self.assertNotIn(reply.source, ("fallback", "clarify"), example)
        b.context["flow"] = None

    def test_multi_intent(self):
        r = bot().respond("hi, what's the date and tell me a joke")
        self.assertEqual([c.intent for c in r.clauses], ["date", "joke"])
        self.assertIn("December", r.text)

    def test_joiner_splits_only_between_two_requests(self):
        for text, intents in {
            "what's 15% of 240 and time in Tokyo": ["calculate", "world_time"],
            "time in Tokyo and 15% of 240": ["world_time", "calculate"],
            "10 km to miles and time in London": ["convert", "world_time"],
            "time in Tokyo and time in London": ["world_time", "world_time"],
            "5 kg to lbs and 12 * 7 and fun fact": ["convert", "calculate", "fact"],
            "10 km to miles and in feet": ["convert", "convert_followup"],
            "random number between 1 and 10": ["random"],
            "I am really happy today, tell me a joke": ["mood_positive", "joke"],
            "hi, what time is it": ["time"],
            "I was born on 14 May, 2003": ["age"],
            "note 15% of 240 and time in Tokyo": ["note_add"],
            "choose tea and coffee or milk": ["choose"],
            "what is twenty five and three": None,
            "I'm sad and lonely": ["mood_negative"],
        }.items():
            clauses = bot().respond(text).clauses
            if intents is None:
                self.assertEqual(len(clauses), 1, text)
            else:
                self.assertEqual([c.intent for c in clauses], intents, text)
        r = bot().respond("what's 15% of 240 and time in Tokyo")
        self.assertIn("36", r.text)
        self.assertIn("Tokyo", r.text)

    def test_typos_and_keywords(self):
        for text, intent in {"tell me a jokee": "joke", "wether": "weather", "helo": "greeting", "strat quizz": "quiz"}.items():
            r = ChatBot().respond(text)
            self.assertEqual(r.intent, intent, text)
            self.assertTrue(r.clauses[0].corrected)
        self.assertEqual(ChatBot().respond("i love trivia").source, "keyword")

    def test_crisis_beats_games(self):
        b = bot()
        b.respond("start quiz")
        self.assertEqual(b.respond("i want to die").intent, "crisis")
        self.assertIsNone(b.context["flow"])

    def test_analysis_shape(self):
        a = bot().respond("I love converting 10 km to miles").analysis
        for key in ("cleaned", "tokens", "entities", "sentiment", "candidates", "clauses", "timings", "total_ms"):
            self.assertIn(key, a)
        self.assertEqual(list(a["timings"]), ["clean", "tokenise", "entities", "sentiment", "match", "respond"])


class SkillTest(unittest.TestCase):
    def setUp(self):
        self.bot = bot()

    def say(self, text):
        return self.bot.respond(text)

    def test_calculator(self):
        for text, want in {
            "2+2": "4", "what is 25 * (4 + 2)?": "150", "15% of 240": "36", "square root of 81": "9",
            "10 divided by 4": "2.5", "2^10": "1024", "0.1 + 0.2": "0.3", "5 x 6": "30", "7 squared": "49",
            "-5 + 2": "-3", "17 mod 5": "2", "twenty five plus three": "28", "sin(30)": "0.5", "factorial of 5": "120",
            "1,000 + 1": "1001",
        }.items():
            with self.subTest(text):
                self.assertTrue(self.say(text).text.endswith(f"**{want}**"), self.say(text).text)
        self.assertEqual(self.say("add 10 to that").text, "1001 + 10 = **1011**")

    def test_calculator_is_safe(self):
        self.assertIn("zero", self.say("5/0").text)
        self.assertIn("too large", self.say("9**9**9").text)
        self.assertIn("couldn't", self.say("(2+").text)
        self.assertEqual(self.say("__import__('os').system('dir')").intent, "fallback")
        self.assertEqual(self.say("abs.__class__(1+1)").intent, "fallback")

    def test_conversion(self):
        self.assertEqual(self.say("convert 10 km to miles").text, "10 km = **6.21371 miles**")
        self.assertEqual(self.say("and in feet?").text, "10 km = **32808.4 feet**")
        self.assertEqual(self.say("30 C to F").text, "30 °C = **86 °F**")
        self.assertEqual(self.say("1 gb to mb").text, "1 GB = **1024 MB**")
        self.assertIn("5280", self.say("how many feet in a mile").text)
        self.assertIn("can't convert", self.say("5 kg to miles").text)
        self.assertIn("absolute zero", self.say("-300 c to f").text)

    def test_dates(self):
        self.assertIn("09:30 AM", self.say("time").text)
        self.assertIn("Friday, 4 December", self.say("what day is tomorrow").text)
        self.assertIn("22 days", self.say("how many days until christmas").text)
        self.assertIn("22 days", self.say("days until 25th Dec").text)
        self.assertIn("29 days", self.say("days until new year").text)
        self.assertIn("ago", self.say("days until 2026-11-30").text)
        self.assertIn("couldn't", self.say("days until someday").text)
        self.assertIn("23 years old", self.say("I was born on 14 May 2003").text)

    def test_world_time(self):
        r = self.say("what's the time in tokyo")
        self.assertEqual(r.cards[0]["tz"], "Asia/Tokyo")

    def test_tools(self):
        self.assertIn("22.9", self.say("bmi 70 kg 175 cm").text)
        pw = self.say("generate a 20 character password").cards[0]["value"]
        self.assertEqual(len(pw), 20)
        self.assertIn(self.say("choose tea or coffee").cards[0]["options"][0], ("tea",))
        self.assertIn("4 words", self.say("count words in the quick brown fox").text)
        self.assertIn("Yes", self.say("is racecar a palindrome").text)
        self.assertEqual(len(self.say("roll 3 dice").cards[0]["values"]), 3)

    def test_name_and_notes_persist_in_store(self):
        store = MemoryStore()
        b = bot(store=store)
        b.respond("hello")
        self.assertIn("Asha", b.respond("asha").text)
        b.respond("note buy milk")
        b.respond("add call mum to my list")
        b.respond("done 1")
        other = bot(store=store)                      # a new chat shares the profile
        self.assertIn("Asha", other.respond("what's my name").text)
        notes = other.respond("show notes").cards[0]["items"]
        self.assertEqual([(n["text"], n["done"]) for n in notes], [("buy milk", True), ("call mum", False)])
        other.respond("clear completed")
        self.assertEqual(len(store.profile["notes"]), 1)

    def test_name_question_can_be_ignored(self):
        for text, intent in {"tell me a joke": "joke", "help": "help", "skip": "name_skip", "2+2": "calculate"}.items():
            b = ChatBot()
            b.respond("hi")
            self.assertEqual(b.respond(text).intent, intent)

    def test_teaching(self):
        r = self.say("when I say good night reply Sleep well!")
        self.assertEqual(r.intent, "teach")
        r = self.say("ok good night pico")
        self.assertEqual((r.source, r.text), ("learned", "Sleep well!"))
        self.assertIn("good night", self.say("show my rules").text)
        self.say("forget rule good night")
        self.assertNotEqual(self.say("good night").source, "learned")

    def test_timers(self):
        r = self.say("remind me in 10 minutes to stretch")
        self.assertEqual(r.actions, [{"type": "timer", "seconds": 600, "label": "stretch"}])
        self.assertEqual(self.say("set a timer for 90 seconds").actions[0]["seconds"], 90)
        self.assertEqual(self.say("remind me at 10 am to call home").actions[0]["seconds"], 1800)
        self.assertIn("24 hours", self.say("set a timer for 30 hours").text)

    def test_personas(self):
        self.say("talk like a pirate")
        self.assertEqual(self.bot.persona, "captain")
        self.assertIn("ye", self.say("how are you").text)
        self.say("be formal")
        self.assertNotIn("!", self.say("thanks").text)
        self.say("be friendly")
        self.assertEqual(self.bot.persona, "pico")

    def test_again(self):
        first = self.say("joke").text
        second = self.say("another")
        self.assertEqual(second.intent, "joke")
        self.assertNotEqual(first, second.text)


class GameTest(unittest.TestCase):
    def setUp(self):
        self.bot = bot()

    def test_quiz_full_round(self):
        self.bot.respond("python quiz")
        self.assertEqual(self.bot.context["flow"]["category"], "python")
        self.assertIn("a, b, c or d", self.bot.respond("tell me a joke").text)
        for _ in range(5):
            flow = self.bot.context["flow"]
            last = self.bot.respond("abcd"[flow["items"][flow["i"]]["answer"]])
        self.assertIn("5 out of 5", last.text)
        self.assertEqual(last.cards[0]["type"], "quiz_done")

    def test_guess(self):
        self.bot.respond("guess the number")
        self.assertIn("between", self.bot.respond("999").text)
        answer = self.bot.context["flow"]["answer"]
        self.assertIn("Correct", self.bot.respond(str(answer)).text)

    def test_hangman_win(self):
        self.bot.respond("play hangman")
        word = self.bot.context["flow"]["word"]
        for letter in dict.fromkeys(word):
            r = self.bot.respond(letter)
        self.assertIn("got it", r.text)

    def test_rps_and_stop(self):
        self.bot.respond("rock paper scissors")
        r = self.bot.respond("paper")
        self.assertEqual(r.cards[0]["you_move"], "paper")
        self.assertEqual(self.bot.respond("stop").intent, "stop_game")

    def test_riddle(self):
        self.bot.respond("riddle")
        answer = self.bot.context["flow"]["riddle"]["answers"][0]
        self.assertIn("Hint", self.bot.respond("hint").text)
        self.assertIn("Yes", self.bot.respond(f"is it {answer}").text)


class StorageAndApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        os.environ["PICO_DB"] = str(Path(cls.tmp.name) / "test.db")
        import app                                         # imported after PICO_DB is set
        cls.app = app
        cls.server = app.ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.app.store.db.close()
        cls.tmp.cleanup()

    def call(self, method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method,
                                     headers={"Content-Type": "application/json"} if data else {})
        try:
            with urllib.request.urlopen(req) as res:
                return res.status, json.loads(res.read())
        except urllib.error.HTTPError as err:
            with err:
                return err.code, json.loads(err.read())

    def test_chat_history_rules_and_stats(self):
        sid = "ab" * 16
        status, reply = self.call("POST", "/api/chat", {"session": sid, "message": "tell me a joke"})
        self.assertEqual((status, reply["intent"]), (200, "joke"))
        self.call("POST", "/api/chat", {"session": sid, "message": "generate a password"})
        status, chat = self.call("GET", f"/api/sessions/{sid}")
        self.assertEqual(len(chat["messages"]), 4)
        self.assertNotIn("value", json.dumps(chat["messages"][3]["data"]["cards"]))   # passwords are never stored
        status, rule = self.call("POST", "/api/rules", {"trigger": "Ping", "response": "pong"})
        self.assertEqual(rule["trigger"], "ping")
        self.assertEqual(self.call("POST", "/api/chat", {"session": sid, "message": "ping"})[1]["text"], "pong")
        self.assertEqual(self.call("DELETE", f"/api/rules/{rule['id']}")[0], 200)
        stats = self.call("GET", "/api/stats")[1]
        self.assertEqual(stats["messages"], 3)
        self.assertEqual(self.call("DELETE", f"/api/sessions/{sid}")[0], 200)
        self.assertEqual(self.call("GET", f"/api/sessions/{sid}")[0], 404)

    def test_bad_requests(self):
        self.assertEqual(self.call("POST", "/api/chat", {"session": "../x", "message": "hi"})[0], 400)
        self.assertEqual(self.call("POST", "/api/chat", ["not", "an object"])[0], 400)
        self.assertEqual(self.call("GET", "/../app.py")[0], 404)
        self.assertEqual(self.call("GET", "/api/nothing")[0], 404)
        self.assertEqual(self.call("POST", "/api/rules", {"trigger": "x", "response": ""})[0], 400)

    def test_analyse_does_not_run_rules(self):
        status, a = self.call("POST", "/api/analyse", {"message": "note buy milk"})
        self.assertEqual(a["first_pattern"]["intent"], "note_add")
        self.assertFalse(self.app.store.profile.get("notes"))
        # The calculator's catch-all pattern must not claim ordinary sentences.
        self.assertEqual(self.call("POST", "/api/analyse", {"message": "can you make me laugh"})[1]["first_pattern"]["intent"], "joke")

    def test_static_files(self):
        with urllib.request.urlopen(self.base + "/") as res:
            self.assertIn(b"Pico", res.read())
        with urllib.request.urlopen(self.base + "/app.js") as res:
            self.assertEqual(res.headers["Content-Type"], "text/javascript; charset=utf-8")


if __name__ == "__main__":
    unittest.main(verbosity=1)
