"""Multi-turn games. While a game runs, every message goes to its play function.

Each start_* function stores a flow dict in bot.context["flow"]; each play_*
function reads the next message, updates the flow and returns a reply.
"""
import re
from collections import Counter

LETTERS = "abcd"


def out(text, card=None, suggest=None):
    return {"text": text, "card": card, "suggest": suggest}


# ---------------------------------------------------------------- quiz
def _quiz_card(flow, result=None):
    item = flow["items"][flow["i"]]
    return {"type": "quiz", "category": flow["category"], "question": item["q"],
            "options": item["options"], "index": flow["i"], "total": len(flow["items"]),
            "score": flow["score"], "streak": flow["streak"], "result": result}


def _quiz_text(flow):
    item = flow["items"][flow["i"]]
    options = "\n".join(f"{k}) {o}" for k, o in zip(LETTERS, item["options"]))
    return f"Question {flow['i'] + 1} of {len(flow['items'])}: {item['q']}\n{options}"


def start_quiz(bot, m):
    bank = bot.knowledge["quiz"]
    asked = (m.groupdict().get("cat") or "").lower() if m else ""
    category = next((c for c in bank if asked.startswith(c[:4])), None)
    pool = bank[category] if category else [q for qs in bank.values() for q in qs]
    flow = {"type": "quiz", "category": category or "mixed", "items": bot.rng.sample(pool, 5),
            "i": 0, "score": 0, "streak": 0, "review": []}
    bot.context["flow"] = flow
    return out(f"{(category or 'mixed').title()} quiz, 5 questions. Answer a, b, c or d.\n\n" + _quiz_text(flow),
               _quiz_card(flow))


def play_quiz(bot, text, flow):
    item = flow["items"][flow["i"]]
    m = re.fullmatch(r"(?:option |answer )?([abcd])\)?", text.lower())
    choice = LETTERS.index(m[1]) if m else next(
        (i for i, o in enumerate(item["options"]) if o.lower() == text.lower()), None)
    if choice is None:
        return out("Please answer a, b, c or d, or say 'stop' to leave the quiz.", _quiz_card(flow))
    right = item["answer"]
    correct = choice == right
    flow["score"] += correct
    flow["streak"] = flow["streak"] + 1 if correct else 0
    flow["review"].append({"q": item["q"], "correct": correct, "answer": item["options"][right]})
    result = {"correct": correct, "chosen": choice, "answer": right,
              "question": item["q"], "options": item["options"]}
    if correct:
        feedback = "Correct!" + (f" That's {flow['streak']} in a row." if flow["streak"] >= 3 else "")
    else:
        feedback = f"Not quite. The answer is {LETTERS[right]}) {item['options'][right]}."
    flow["i"] += 1
    if flow["i"] < len(flow["items"]):
        return out(f"{feedback}\n\n{_quiz_text(flow)}", _quiz_card(flow, result))
    bot.context["flow"] = None
    score, total = flow["score"], len(flow["items"])
    grade = ["Keep practising.", "Keep practising.", "Not bad.", "Good work.", "Great work!", "Perfect score!"][score]
    return out(f"{feedback}\n\nQuiz finished: {score} out of {total}. {grade}",
               {"type": "quiz_done", "score": score, "total": total, "grade": grade,
                "category": flow["category"], "review": flow["review"], "result": result},
               ["Start quiz", "Python quiz", "Science quiz"])


# ---------------------------------------------------------------- number guessing
def start_guess(bot, m):
    flow = {"type": "guess", "answer": bot.rng.randint(1, 100), "tries": 0, "max": 7,
            "low": 1, "high": 100, "history": []}
    bot.context["flow"] = flow
    return out("I've picked a number from 1 to 100. You have 7 tries. What's your first guess?",
               _guess_card(flow))


def _guess_card(flow, done=False):
    return {"type": "guess", "low": flow["low"], "high": flow["high"], "tries": flow["tries"],
            "max": flow["max"], "history": flow["history"], "done": done,
            "answer": flow["answer"] if done else None}


def play_guess(bot, text, flow):
    m = re.search(r"-?\d{1,6}", text)
    if not m:
        return out("Please type a number from 1 to 100, or 'stop' to leave the game.", _guess_card(flow))
    guess = int(m[0])
    if not 1 <= guess <= 100:
        return out("The number is between 1 and 100. Try again.", _guess_card(flow))
    flow["tries"] += 1
    answer = flow["answer"]
    flow["history"].append(guess)
    if guess == answer:
        bot.context["flow"] = None
        tries = flow["tries"]
        return out(f"Correct! It was {answer}. You took {tries} {'try' if tries == 1 else 'tries'}.",
                   _guess_card(flow, True), ["Guess the number", "Play hangman"])
    if guess < answer:
        flow["low"] = max(flow["low"], guess + 1)
    else:
        flow["high"] = min(flow["high"], guess - 1)
    if flow["tries"] >= flow["max"]:
        bot.context["flow"] = None
        return out(f"Out of tries! The number was {answer}.", _guess_card(flow, True), ["Guess the number"])
    direction = "higher" if guess < answer else "lower"
    heat = " You're very close!" if abs(guess - answer) <= 3 else " Getting warm." if abs(guess - answer) <= 10 else ""
    left = flow["max"] - flow["tries"]
    return out(f"Go {direction}.{heat} {left} {'try' if left == 1 else 'tries'} left.", _guess_card(flow))


# ---------------------------------------------------------------- rock, paper, scissors
MOVES = ["rock", "paper", "scissors"]
BEATS = {"rock": "scissors", "paper": "rock", "scissors": "paper"}
COUNTER = {loser: winner for winner, loser in BEATS.items()}


def start_rps(bot, m):
    flow = {"type": "rps", "you": 0, "pico": 0, "draws": 0, "moves": []}
    bot.context["flow"] = flow
    return out("Rock, paper or scissors? I learn from your habits, so mix it up. Say 'stop' when you're done.",
               {"type": "rps", "you": 0, "pico": 0, "draws": 0}, ["rock", "paper", "scissors", "stop"])


def play_rps(bot, text, flow):
    m = re.fullmatch(r"(rock|paper|scissors?|r|p|s)", text.lower())
    if not m:
        return out("Choose rock, paper or scissors, or say 'stop'.", suggest=["rock", "paper", "scissors", "stop"])
    you = {"r": "rock", "p": "paper", "s": "scissors", "scissor": "scissors"}.get(m[1], m[1])
    history = flow["moves"]
    # Rule: if the player has favoured one move, play its counter 70% of the time.
    if len(history) >= 3 and bot.rng.random() < 0.7:
        favourite = Counter(history).most_common(1)[0][0]
        pico, strategy = COUNTER[favourite], f"You've played {favourite} most, so I countered it."
    else:
        pico, strategy = bot.rng.choice(MOVES), "I chose at random."
    history.append(you)
    if you == pico:
        flow["draws"] += 1
        result, verdict = "draw", "It's a draw."
    elif BEATS[you] == pico:
        flow["you"] += 1
        result, verdict = "win", f"{you.title()} beats {pico}. You win!"
    else:
        flow["pico"] += 1
        result, verdict = "lose", f"{pico.title()} beats {you}. I win!"
    score = f"Score: you {flow['you']}, me {flow['pico']}, draws {flow['draws']}."
    card = {"type": "rps", "you_move": you, "pico_move": pico, "result": result, "strategy": strategy,
            "you": flow["you"], "pico": flow["pico"], "draws": flow["draws"]}
    return out(f"I played {pico}. {verdict}\n{score}", card, ["rock", "paper", "scissors", "stop"])


# ---------------------------------------------------------------- riddles
def start_riddle(bot, m):
    riddle = bot.rng.choice(bot.knowledge["riddles"])
    bot.context["flow"] = {"type": "riddle", "riddle": riddle, "tries": 0}
    return out(f"Riddle: {riddle['q']}\nSay 'hint' if you're stuck, or 'give up'.",
               {"type": "riddle", "question": riddle["q"]}, ["hint", "give up"])


def play_riddle(bot, text, flow):
    riddle, low = flow["riddle"], text.lower().strip()
    if low in ("hint", "clue", "give me a hint"):
        return out(f"Hint: {riddle['hint']}", suggest=["give up"])
    if low in ("give up", "i give up", "tell me", "answer", "show answer"):
        bot.context["flow"] = None
        return out(f"The answer is: {riddle['answers'][0]}.", {"type": "riddle", "question": riddle["q"],
                   "answer": riddle["answers"][0], "solved": False}, ["Another riddle", "Tell me a joke"])
    guess = re.sub(r"^(?:is it|it is|it's|maybe|a|an|the)\s+", "", low)
    if guess in riddle["answers"] or any(re.search(rf"\b{re.escape(a)}\b", low) for a in riddle["answers"]):
        bot.context["flow"] = None
        return out(f"Yes! It's {riddle['answers'][0]}.", {"type": "riddle", "question": riddle["q"],
                   "answer": riddle["answers"][0], "solved": True}, ["Another riddle", "Start quiz"])
    flow["tries"] += 1
    nudge = " Want a hint?" if flow["tries"] >= 2 else ""
    return out(f"Not quite.{nudge} Try again.", suggest=["hint", "give up"])


# ---------------------------------------------------------------- hangman
def _hangman_card(flow, done=False):
    word = flow["word"]
    return {"type": "hangman", "masked": " ".join(c if c in flow["guessed"] or done else "_" for c in word),
            "wrong": [c for c in flow["guessed"] if c not in word], "lives": flow["lives"],
            "max": 6, "done": done, "word": word if done else None, "length": len(word)}


def start_hangman(bot, m):
    word = bot.rng.choice(bot.knowledge["hangman"])
    flow = {"type": "hangman", "word": word, "guessed": [], "lives": 6}
    bot.context["flow"] = flow
    card = _hangman_card(flow)
    return out(f"Hangman! The word is a computing term with {len(word)} letters.\n{card['masked']}\nGuess a letter.",
               card)


def play_hangman(bot, text, flow):
    low, word = text.lower().strip(), flow["word"]
    if re.fullmatch(r"[a-z]{2,}", low) and len(low) == len(word):
        if low == word:
            flow["guessed"] = sorted(set(flow["guessed"]) | set(word))
            bot.context["flow"] = None
            return out(f"Brilliant! The word was {word}.", _hangman_card(flow, True), ["Play hangman", "Start quiz"])
        flow["lives"] -= 1
    elif re.fullmatch(r"[a-z]", low):
        if low in flow["guessed"]:
            return out(f"You already tried {low}. Pick another letter.", _hangman_card(flow))
        flow["guessed"].append(low)
        if low not in word:
            flow["lives"] -= 1
    else:
        return out("Type a single letter, or guess the whole word. Say 'stop' to quit.", _hangman_card(flow))
    if all(c in flow["guessed"] for c in word):
        bot.context["flow"] = None
        return out(f"You got it: {word}!", _hangman_card(flow, True), ["Play hangman", "Start quiz"])
    if flow["lives"] <= 0:
        bot.context["flow"] = None
        return out(f"Out of lives. The word was {word}.", _hangman_card(flow, True), ["Play hangman"])
    card = _hangman_card(flow)
    lives = f"{flow['lives']} {'life' if flow['lives'] == 1 else 'lives'} left"
    if len(low) > 1:
        verdict = f"{low} isn't the word."
    elif low in word:
        verdict = f"Yes, {low} is in the word."
    else:
        verdict = f"No {low}, sorry."
    return out(f"{verdict} {card['masked']} ({lives})", card)


FLOWS = {"quiz": play_quiz, "guess": play_guess, "rps": play_rps, "riddle": play_riddle,
         "hangman": play_hangman}
SUGGEST = {"quiz": ["a", "b", "c", "d", "stop"], "guess": ["50", "stop"],
           "rps": ["rock", "paper", "scissors", "stop"], "riddle": ["hint", "give up"],
           "hangman": ["stop"], "name": ["skip"]}
