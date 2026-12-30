# Pico: a rule-based chatbot

CodSoft internship, Task 1: *Chatbot with rule-based responses*.

![Pico answering two questions in one message, with the inspector open](docs/chat.jpg)

Pico answers using hand-written rules only: regular expressions, `if` statements and keyword
scores, with no AI model and no internet. What makes it different is that **you can watch every
decision**. A live inspector shows each pipeline step, which rule matched, and why.

Python standard library only. Nothing to install.

## Run it

Needs Python 3.10 or newer.

| What | Command |
|---|---|
| Web app | `python app.py`, then open http://localhost:8000 |
| Terminal chat | `python cli.py` (add `--trace` to see each decision) |
| Tests (34) | `python tests/test_chatbot.py` |

Chats, your name, notes and taught rules are saved in an SQLite file at
`%LOCALAPPDATA%\pico-chatbot\pico.db` (outside OneDrive, which can lock database files).
Set `PICO_DB` to use a different file.

## Features

![Playing hangman with Pico](docs/hangman.jpg)

### Language processing, written from scratch (`chatbot/nlp.py`)
- **Cleaning**: expands contractions ("what's" → "what is"), trims punctuation
- **Tokens and stems**: a suffix-stripping stemmer, so *joke*, *jokes* and *joking* match the same rule; stop words flagged
- **Entity extraction**: dates, times, durations, amounts with units, percentages, places, names, emails
- **Sentiment analysis**: word scores with negation ("not good"), intensifiers ("very"), emoji and "!"
- **Multi-intent splitting**: "15% of 240 and time in Tokyo" gets two answers; "random number between 1 and 10" stays one request
- **Typo correction**: `difflib` fixes "wether" → "weather" when no rule matches first time

### Rule engine (`chatbot/engine.py`)
For each request, the first step that answers wins:
1. Safety rule (helpline for crisis messages, even mid-game)
2. A game or question already in progress
3. "again" / "another" repeats the last request
4. Rules **you taught**
5. 41 skill rules (code), then 20 intent rules (JSON), in priority order
6. Retry without an opening greeting ("hi, what time is it")
7. Retry after fixing typos
8. Keyword scoring with synonyms; a clarifying "did you mean…?" question; fallback

Every reply carries a confidence score and a full trace.

### Skills
| Area | Try |
|---|---|
| Maths (safe, no `eval`) | `25 * (4 + 2)`, `15% of 240`, `sqrt(81)`, `twenty five plus three`, then `add 10 to that` |
| Converter | `10 km to miles`, then `and in feet`; `98.6 F to C`; `how many feet in a mile` |
| Clocks and dates | `time in Tokyo`, `what day is tomorrow`, `days until Christmas`, `I was born on 14 May 2003` |
| Timers | `remind me in 10 minutes to stretch`, `remind me at 6 pm to call home` (rings with sound and a notification) |
| Notes | `note buy milk`, `show my notes`, `done 1`, `clear completed` |
| Tools | `bmi 70 kg 175 cm`, `generate a password`, `choose pizza, pasta or biryani`, `count words in …` |
| Learn | `what is NLP`, `explain stemming`, `define recursion` (30-term glossary) |
| Games | Quiz (4 categories, scored), hangman, riddles, number guessing, rock-paper-scissors that learns your habits |
| Memory | `my name is Asha` is remembered across chats and restarts; `summarise this chat` |
| Personas | `talk like a pirate`, `be formal`: replies are restyled by word-substitution rules |
| Teach | `when I say good night reply Sleep well!` adds a new rule instantly |

### Web interface (`web/`)
- **Live inspector**: an animated six-step pipeline with timings, matched words highlighted, the regex shown, tokens and stems, entity chips, a sentiment gauge, intent scores and memory. Click any old reply to inspect it.
- **Rich cards**: live analogue clocks, conversion cards, quiz cards with progress, hangman drawing and on-screen keyboard, guess-range bar, spinning decision picker, dice, coin flip, BMI scale, timer rings, checklists
- **Rule Studio**: teach and delete rules, a sentence analyser, a regex playground, and a searchable library of every rule with try-it buttons
- **Insights**: KPIs, most-used intents, mood trend, last 7 days, how replies were chosen, activity by hour
- **Chat history**: saved chats with search, reopen and delete
- **Typing helpers**: `/` command palette, live intent preview while typing, ↑ to recall, Ctrl+K for a new chat
- **Voice**: speak messages (Chrome / Edge) and have replies read aloud
- **Export**: Markdown, text or JSON (with the full analysis)
- Light and dark themes, animation toggle, works on phones

## Technology

| Part | Choice |
|---|---|
| Language | Python 3, standard library only |
| Pattern matching | `re` regular expressions |
| Decision flow | `if` statements and a priority-ordered rule table |
| Fuzzy matching | `difflib` |
| Safe maths | `ast` (walks the syntax tree; never runs code) |
| Time zones | `zoneinfo` |
| Storage | `sqlite3` |
| Web server | `http.server` with a JSON API |
| Interface | HTML, CSS, JavaScript (no frameworks), SVG charts |
| Tests | `unittest` (engine, NLP, games, storage, API) |

## Files

```
app.py                  web server and JSON API
cli.py                  terminal chat with --trace
chatbot/nlp.py          cleaning, stems, entities, sentiment, typo fixing, clause splitting
chatbot/engine.py       the decision pipeline
chatbot/skills.py       rules that compute answers (the skill table is at the bottom)
chatbot/games.py        quiz, hangman, riddles, guessing, rock-paper-scissors
chatbot/personas.py     persona restyling rules
chatbot/storage.py      in-memory and SQLite storage, analytics queries
chatbot/intents.json    intent rules with fixed replies
chatbot/knowledge.json  glossary, quiz questions, riddles, hangman words
web/                    index.html, style.css, app.js
docs/                   screenshots
tests/test_chatbot.py   34 automated tests
```

## API

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/chat` | `{session, message, persona}` → reply, cards, actions, full analysis |
| POST | `/api/analyse` | Analyse a sentence without running any rule |
| GET | `/api/bootstrap` | Personas, rule catalogue, chats, taught rules, profile |
| GET, PATCH, DELETE | `/api/sessions[/id]` | List, open, rename and delete chats |
| GET, POST, DELETE | `/api/rules[/id]` | Taught rules |
| GET | `/api/stats` | Analytics for Insights |

## Add a rule in code

Add an entry to `intents` in `chatbot/intents.json` and restart:

```json
{"intent": "hobby", "category": "Small talk", "description": "Shares Pico's hobby",
 "patterns": ["\\byour hobby\\b"], "keywords": ["hobby"], "examples": ["What's your hobby?"],
 "responses": ["I collect regular expressions."], "followups": ["Tell me a joke"]}
```

Or teach one without code, in the chat or in Rule Studio.

## Limits

Pico understands only what its rules cover, and the server is meant for local use.
Voice input depends on the browser (Chrome and Edge support it). Timers ring only while the page is open.
