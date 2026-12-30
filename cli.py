"""Chat with Pico in the terminal.

    python cli.py            chat
    python cli.py --trace    also show how each reply was chosen
"""
import os
import sys

from chatbot import ChatBot
from chatbot.personas import PERSONAS

USE_COLOUR = sys.stdout.isatty() and os.environ.get("NO_COLOR") is None
if os.name == "nt":
    os.system("")                                    # enables ANSI colours in the Windows console


def colour(code, text):
    return f"\033[{code}m{text}\033[0m" if USE_COLOUR else text


def plain(text):
    return text.replace("**", "").replace("`", "")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    trace = "--trace" in sys.argv
    bot = ChatBot()
    print(colour("1;34", "Pico") + ": Hello! Type 'help' for ideas, '/trace' to toggle the inspector, 'bye' to leave.")
    while True:
        try:
            message = input(colour("1;33", "You") + ":  ")
        except (EOFError, KeyboardInterrupt):
            print("\n" + colour("1;34", "Pico") + ": Goodbye!")
            return
        if message.strip() == "/trace":
            trace = not trace
            print(colour("2", f"      inspector {'on' if trace else 'off'}"))
            continue
        reply = bot.respond(message)
        name = PERSONAS[reply.persona]["name"]
        print(colour("1;34", name) + ": " + plain(reply.text).replace("\n", "\n      "))
        if any(card.get("type") == "timer" for card in reply.cards):
            print(colour("2", "      (Timers ring in the web version. The terminal only notes them.)"))
        if trace:
            a = reply.analysis
            for c in a["clauses"]:
                print(colour("2", f"      ├ {c['source']} → {c['intent']}  confidence {c['confidence']:.0%}"
                                  f"{'  matched: ' + repr(c['matched']) if c['matched'] else ''}"))
            words = " ".join(t["t"] if t["stop"] else f"{t['t']}[{t['stem']}]" for t in a["tokens"])
            print(colour("2", f"      ├ tokens: {words}"))
            if a["entities"]:
                print(colour("2", "      ├ entities: " + ", ".join(f"{e['type']}={e['text']}" for e in a["entities"])))
            print(colour("2", f"      └ sentiment {a['sentiment']['score']:+.2f} ({a['sentiment']['label']})"
                              f" · {a['total_ms']:.2f} ms"))
        if reply.suggestions:
            print(colour("2", "      try: " + " | ".join(reply.suggestions)))
        if reply.intent == "goodbye":
            return


if __name__ == "__main__":
    main()
