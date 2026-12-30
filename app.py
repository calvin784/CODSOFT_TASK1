"""Pico's web server, built on Python's standard library.

Run:   python app.py [port]        then open http://localhost:8000

API (all JSON):
    GET    /api/bootstrap             personas, rule catalogue, chats, taught rules, profile
    POST   /api/chat                  {session, message, persona} -> reply with full analysis
    POST   /api/analyse               {message} -> analysis only, no rule runs (Rule Studio)
    GET    /api/sessions              saved chats
    GET    /api/sessions/<id>         one chat's messages
    PATCH  /api/sessions/<id>         {title} rename a chat
    DELETE /api/sessions/<id>         delete a chat
    GET    /api/rules                 rules you taught
    POST   /api/rules                 {trigger, response} teach a rule
    DELETE /api/rules/<id>            forget a rule
    GET    /api/stats                 analytics for the Insights tab
"""
import json
import os
import re
import sys
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import RLock

from chatbot import ChatBot, SQLiteStore
from chatbot.personas import PERSONAS

HERE = Path(__file__).parent
WEB = HERE / "web"
TYPES = {".html": "text/html", ".css": "text/css", ".js": "text/javascript", ".svg": "image/svg+xml"}
MAX_BOTS = 100
SESSION_ID = re.compile(r"^[a-f0-9]{8,64}$")


def database_path():
    """Keep the database out of OneDrive-synced folders, which can lock SQLite files."""
    if os.environ.get("PICO_DB"):
        return Path(os.environ["PICO_DB"])
    base = Path(os.environ["LOCALAPPDATA"]) / "pico-chatbot" if os.environ.get("LOCALAPPDATA") else HERE / "data"
    base.mkdir(parents=True, exist_ok=True)
    return base / "pico.db"


store = SQLiteStore(str(database_path()))
bots, lock = OrderedDict(), RLock()


def bot_for(session, persona=None):
    bot = bots.pop(session, None)
    if bot is None:
        saved_persona, context = store.session_context(session)
        bot = ChatBot(store=store, persona=saved_persona or "pico", context=context)
    if persona in PERSONAS:
        bot.persona = persona
    bots[session] = bot
    if len(bots) > MAX_BOTS:
        bots.popitem(last=False)
    return bot


def catalog():
    return ChatBot(store=store).catalog()


class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class Handler(BaseHTTPRequestHandler):
    server_version = "Pico/2"

    # ------------------------------------------------ plumbing
    def send(self, status, body, kind):
        self.send_response(status)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, status, data):
        self.send(status, json.dumps(data, ensure_ascii=False).encode(), "application/json")

    def body(self):
        size = int(self.headers.get("Content-Length") or 0)
        if not 0 < size <= 20_000:
            raise ApiError(400, "Send a JSON body under 20 KB.")
        try:
            data = json.loads(self.rfile.read(size))
        except (ValueError, UnicodeDecodeError):
            raise ApiError(400, "The body isn't valid JSON.")
        if not isinstance(data, dict):
            raise ApiError(400, "Send a JSON object.")
        return data

    @staticmethod
    def text(data, key, limit, required=True):
        value = data.get(key)
        if value is None and not required:
            return None
        if not isinstance(value, str) or (required and not value.strip()) or len(value) > limit:
            raise ApiError(400, f"'{key}' must be text of up to {limit} characters.")
        return value

    def session_id(self, value):
        if not isinstance(value, str) or not SESSION_ID.match(value):
            raise ApiError(400, "'session' must be a hex id of 8 to 64 characters.")
        return value

    def route(self, method):
        path = self.path.split("?")[0]
        try:
            with lock:
                handler = getattr(self, f"{method}_{path.strip('/').split('/')[1] if path.startswith('/api/') and path.count('/') >= 2 else 'static'}", None)
                if handler is None:
                    raise ApiError(404, "Not found.")
                result = handler(path)
            if result is not None:
                self.send_json(200, result)
        except ApiError as error:
            self.send_json(error.status, {"error": str(error)})

    def do_GET(self):
        self.route("get")

    def do_POST(self):
        self.route("post")

    def do_PATCH(self):
        self.route("patch")

    def do_DELETE(self):
        self.route("delete")

    def log_message(self, *args):
        pass                                             # keep conversations out of the console

    # ------------------------------------------------ static files
    def get_static(self, path):
        name = "index.html" if path == "/" else path.lstrip("/")
        file = (WEB / name).resolve()
        if WEB.resolve() not in file.parents or not file.is_file() or file.suffix not in TYPES:
            raise ApiError(404, "Not found.")
        self.send(200, file.read_bytes(), TYPES[file.suffix])

    # ------------------------------------------------ API
    def get_bootstrap(self, path):
        return {"personas": PERSONAS, "catalog": catalog(), "sessions": store.sessions(),
                "rules": store.rules(), "profile": store.profile}

    def post_chat(self, path):
        data = self.body()
        session = self.session_id(data.get("session"))
        message = self.text(data, "message", 2000, required=False) or ""
        persona = data.get("persona")
        bot = bot_for(session, persona)
        reply = bot.respond(message).to_dict()
        store.save_turn(session, bot.persona, bot.context, message, reply)
        reply["profile"] = store.profile
        return reply

    def post_analyse(self, path):
        message = self.text(self.body(), "message", 2000)
        return ChatBot(store=store).analyse(message)

    def get_sessions(self, path):
        parts = path.strip("/").split("/")
        if len(parts) == 2:
            return store.sessions()
        session = self.session_id(parts[2])
        persona, _ = store.session_context(session)
        if persona is None:
            raise ApiError(404, "That chat doesn't exist.")
        return {"id": session, "persona": persona, "messages": store.messages(session)}

    def patch_sessions(self, path):
        session = self.session_id(path.strip("/").split("/")[-1])
        title = self.text(self.body(), "title", 60)
        if not store.rename_session(session, title.strip()):
            raise ApiError(404, "That chat doesn't exist.")
        return {"ok": True}

    def delete_sessions(self, path):
        session = self.session_id(path.strip("/").split("/")[-1])
        bots.pop(session, None)
        if not store.delete_session(session):
            raise ApiError(404, "That chat doesn't exist.")
        return {"ok": True}

    def get_rules(self, path):
        return store.rules()

    def post_rules(self, path):
        data = self.body()
        trigger = re.sub(r"\s+", " ", self.text(data, "trigger", 80).strip().lower()).strip(" \"'.,")
        response = self.text(data, "response", 300).strip()
        if len(trigger) < 2:
            raise ApiError(400, "The phrase needs at least 2 characters.")
        return store.add_rule(trigger, response)

    def delete_rules(self, path):
        rule_id = path.strip("/").split("/")[-1]
        if not rule_id.isdigit() or not store.delete_rule(int(rule_id)):
            raise ApiError(404, "That rule doesn't exist.")
        return {"ok": True}

    def get_stats(self, path):
        return store.stats()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
    print(f"Pico is running at http://localhost:{port}  (Ctrl+C to stop)")
    print(f"Saving chats to {database_path()}", flush=True)
    try:
        ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
    except KeyboardInterrupt:
        print("Stopped.")
