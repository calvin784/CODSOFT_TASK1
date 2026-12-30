"""Where Pico keeps things.

MemoryStore keeps everything in RAM (tests, terminal chat).
SQLiteStore also saves chats, taught rules, your profile and analytics to a file.
"""
import json
import sqlite3
import threading
from collections import Counter
from datetime import datetime, timedelta


class MemoryStore:
    def __init__(self):
        self.profile = {"name": None, "notes": []}
        self._rules, self._next = [], 1

    def rules(self):
        return [dict(r) for r in self._rules]

    def add_rule(self, trigger, response):
        for rule in self._rules:
            if rule["trigger"] == trigger:
                rule["response"] = response
                return dict(rule)
        rule = {"id": self._next, "trigger": trigger, "response": response, "hits": 0,
                "created": datetime.now().isoformat(timespec="seconds")}
        self._next += 1
        self._rules.append(rule)
        return dict(rule)

    def delete_rule(self, rule_id):
        before = len(self._rules)
        self._rules = [r for r in self._rules if r["id"] != rule_id]
        return len(self._rules) < before

    def hit(self, rule_id):
        for rule in self._rules:
            if rule["id"] == rule_id:
                rule["hits"] += 1

    def save_profile(self):
        pass


SCHEMA = """
CREATE TABLE IF NOT EXISTS profile (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS rules (
    id INTEGER PRIMARY KEY AUTOINCREMENT, trigger TEXT UNIQUE NOT NULL, response TEXT NOT NULL,
    hits INTEGER NOT NULL DEFAULT 0, created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY, title TEXT NOT NULL, persona TEXT NOT NULL, context TEXT NOT NULL,
    created TEXT NOT NULL, updated TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT, session TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    role TEXT NOT NULL, text TEXT NOT NULL, intent TEXT, source TEXT, confidence REAL,
    sentiment REAL, ms REAL, data TEXT, created TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS messages_session ON messages(session, id);
"""


class SQLiteStore(MemoryStore):
    def __init__(self, path):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(SCHEMA)
        self.lock = threading.RLock()
        row = self.db.execute("SELECT value FROM profile WHERE key = 'profile'").fetchone()
        self.profile = json.loads(row["value"]) if row else {"name": None, "notes": []}

    # ------------------------------------------------ profile and taught rules
    def save_profile(self):
        with self.lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO profile VALUES ('profile', ?)", (json.dumps(self.profile),))

    def rules(self):
        with self.lock:
            return [dict(r) for r in self.db.execute("SELECT * FROM rules ORDER BY id")]

    def add_rule(self, trigger, response):
        now = datetime.now().isoformat(timespec="seconds")
        with self.lock, self.db:
            self.db.execute("INSERT INTO rules (trigger, response, created) VALUES (?, ?, ?) "
                            "ON CONFLICT(trigger) DO UPDATE SET response = excluded.response",
                            (trigger, response, now))
            return dict(self.db.execute("SELECT * FROM rules WHERE trigger = ?", (trigger,)).fetchone())

    def delete_rule(self, rule_id):
        with self.lock, self.db:
            return self.db.execute("DELETE FROM rules WHERE id = ?", (rule_id,)).rowcount > 0

    def hit(self, rule_id):
        with self.lock, self.db:
            self.db.execute("UPDATE rules SET hits = hits + 1 WHERE id = ?", (rule_id,))

    # ------------------------------------------------ chats
    def sessions(self, limit=60):
        with self.lock:
            rows = self.db.execute(
                "SELECT s.id, s.title, s.persona, s.updated, COUNT(m.id) AS count FROM sessions s "
                "LEFT JOIN messages m ON m.session = s.id GROUP BY s.id ORDER BY s.updated DESC LIMIT ?", (limit,))
            return [dict(r) for r in rows]

    def session_context(self, session_id):
        with self.lock:
            row = self.db.execute("SELECT persona, context FROM sessions WHERE id = ?", (session_id,)).fetchone()
        return (row["persona"], json.loads(row["context"])) if row else (None, None)

    def messages(self, session_id):
        with self.lock:
            rows = self.db.execute("SELECT role, text, data, created FROM messages WHERE session = ? ORDER BY id",
                                   (session_id,))
            return [{"role": r["role"], "text": r["text"], "data": json.loads(r["data"]) if r["data"] else None,
                     "created": r["created"]} for r in rows]

    def save_turn(self, session_id, persona, context, user_text, reply):
        now = datetime.now().isoformat(timespec="seconds")
        title = user_text.strip()[:48] or "New chat"
        analysis = reply["analysis"]
        stored = {**reply, "text": reply["text"]}
        if any(card and card.get("sensitive") for card in reply["cards"]):
            stored["cards"] = [{"type": "hidden", "note": "Generated password hidden from history."}]
            stored["text"] = "[A generated password was shown here. It isn't stored.]"
        with self.lock, self.db:
            self.db.execute(
                "INSERT INTO sessions VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET "
                "persona = excluded.persona, context = excluded.context, updated = excluded.updated",
                (session_id, title, persona, json.dumps(context), now, now))
            self.db.execute(
                "INSERT INTO messages (session, role, text, sentiment, created) VALUES (?, 'user', ?, ?, ?)",
                (session_id, user_text, analysis["sentiment"]["score"], now))
            self.db.execute(
                "INSERT INTO messages (session, role, text, intent, source, confidence, ms, data, created) "
                "VALUES (?, 'bot', ?, ?, ?, ?, ?, ?, ?)",
                (session_id, stored["text"], reply["intent"], reply["source"], reply["confidence"],
                 analysis["total_ms"], json.dumps(stored), now))

    def rename_session(self, session_id, title):
        with self.lock, self.db:
            return self.db.execute("UPDATE sessions SET title = ? WHERE id = ?", (title[:60], session_id)).rowcount > 0

    def delete_session(self, session_id):
        with self.lock, self.db:
            return self.db.execute("DELETE FROM sessions WHERE id = ?", (session_id,)).rowcount > 0

    # ------------------------------------------------ analytics
    def stats(self):
        with self.lock:
            q = self.db.execute
            users = q("SELECT COUNT(*) FROM messages WHERE role = 'user'").fetchone()[0]
            bot = q("SELECT COUNT(*), AVG(confidence), AVG(ms), SUM(intent = 'fallback') FROM messages "
                    "WHERE role = 'bot'").fetchone()
            chats = q("SELECT COUNT(*) FROM sessions").fetchone()[0]
            intents = q("SELECT intent, COUNT(*) AS n FROM messages WHERE role = 'bot' AND intent "
                        "NOT IN ('fallback', 'empty') GROUP BY intent ORDER BY n DESC LIMIT 8").fetchall()
            sources = q("SELECT source, COUNT(*) AS n FROM messages WHERE role = 'bot' GROUP BY source").fetchall()
            mood = q("SELECT sentiment, created FROM (SELECT * FROM messages WHERE role = 'user' "
                     "ORDER BY id DESC LIMIT 40) ORDER BY id").fetchall()
            since = (datetime.now() - timedelta(days=6)).date().isoformat()
            daily = Counter(r[0][:10] for r in q("SELECT created FROM messages WHERE role = 'user' AND created >= ?",
                                                 (since,)))
            hours = Counter(int(r[0][11:13]) for r in q("SELECT created FROM messages WHERE role = 'user'"))
            rules = q("SELECT trigger, hits FROM rules ORDER BY hits DESC, id LIMIT 5").fetchall()
            rule_count = q("SELECT COUNT(*) FROM rules").fetchone()[0]
        days = [(datetime.now() - timedelta(days=6 - i)).date() for i in range(7)]
        total_bot, avg_conf, avg_ms, fallbacks = bot[0], bot[1], bot[2], bot[3] or 0
        return {
            "messages": users, "chats": chats, "taught": rule_count,
            "understood": round(1 - fallbacks / total_bot, 3) if total_bot else None,
            "confidence": round(avg_conf, 3) if avg_conf is not None else None,
            "ms": round(avg_ms, 2) if avg_ms is not None else None,
            "intents": [{"intent": r["intent"], "count": r["n"]} for r in intents],
            "sources": {r["source"]: r["n"] for r in sources},
            "mood": [{"score": r["sentiment"] or 0, "at": r["created"]} for r in mood],
            "daily": [{"day": d.strftime("%a"), "date": d.isoformat(), "count": daily.get(d.isoformat(), 0)} for d in days],
            "hours": [hours.get(h, 0) for h in range(24)],
            "top_rules": [dict(r) for r in rules],
        }
