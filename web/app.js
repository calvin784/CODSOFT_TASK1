"use strict";
/* Pico web client. No libraries: plain DOM, fetch and SVG.
   All user and server text is inserted with textContent, never as HTML. */

// ------------------------------------------------------------------ helpers
const $ = (sel, el = document) => el.querySelector(sel);
const $$ = (sel, el = document) => [...el.querySelectorAll(sel)];
const SVGNS = "http://www.w3.org/2000/svg";

function h(tag, attrs = {}, ...kids) {
  const el = document.createElement(tag);
  setAttrs(el, attrs);
  el.append(...kids.flat().filter(k => k !== null && k !== undefined && k !== false));
  return el;
}
function s(tag, attrs = {}, ...kids) {
  const el = document.createElementNS(SVGNS, tag);
  setAttrs(el, attrs);
  el.append(...kids.flat().filter(Boolean));
  return el;
}
function setAttrs(el, attrs) {
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "text") el.textContent = v;
    else if (k === "class") el.setAttribute("class", v);
    else if (k === "style" && typeof v === "object") {
      for (const [prop, val] of Object.entries(v)) {
        if (prop.startsWith("--")) el.style.setProperty(prop, val);   // custom properties need setProperty
        else el.style[prop] = val;
      }
    }
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v === true ? "" : v);
  }
}
// Icons are fixed strings written here, so innerHTML is safe for them.
const ICONS = {
  clean: '<path d="M4 20l7-7M14 4l6 6-8 8H6v-6z"/>',
  tokens: '<rect x="3" y="7" width="7" height="10" rx="2"/><rect x="14" y="7" width="7" height="10" rx="2"/>',
  entities: '<path d="M4 4h7l9 9-7 7-9-9z"/><circle cx="8" cy="8" r="1.5"/>',
  sentiment: '<circle cx="12" cy="12" r="9"/><path d="M8 14s1.5 2 4 2 4-2 4-2M9 9h.01M15 9h.01"/>',
  match: '<path d="M4 6h16M4 12h10M4 18h6M16 15l2 2 4-4"/>',
  reply: '<path d="M4 5h16v11H9l-5 4z"/>',
  chat: '<path d="M4 5h16v11H9l-5 4z"/>', calc: '<rect x="5" y="3" width="14" height="18" rx="2"/><path d="M8 7h8M8 12h2M14 12h2M8 16h2M14 16h2"/>',
  swap: '<path d="M4 8h14l-4-4M20 16H6l4 4"/>', globe: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>',
  game: '<rect x="2" y="7" width="20" height="11" rx="5"/><path d="M7 11v3M5.5 12.5h3M15 12h.01M18 13h.01"/>',
  teach: '<path d="M12 3l10 5-10 5L2 8zM6 10v5c3 2 9 2 12 0v-5"/>', layers: '<path d="M12 3l9 5-9 5-9-5zM3 13l9 5 9-5"/>',
  note: '<path d="M6 3h9l4 4v14H6zM14 3v5h5M9 13h6M9 17h4"/>', copy: '<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V5a1 1 0 0 0-1-1H5a1 1 0 0 0-1 1v10a1 1 0 0 0 1 1h3"/>',
  trash: '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/>', x: '<path d="M6 6l12 12M18 6L6 18"/>', play: '<path d="M7 5l12 7-12 7z"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>',
  moon: '<path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z"/>',
};
function icon(name) {
  const el = document.createElementNS(SVGNS, "svg");
  el.setAttribute("viewBox", "0 0 24 24");
  el.setAttribute("aria-hidden", "true");
  el.innerHTML = ICONS[name] || "";
  return el;
}
const orb = (size = "xs") => h("div", { class: `orb orb-${size}`, "aria-hidden": "true" }, h("i"));
const sleep = ms => new Promise(r => setTimeout(r, ms));
const pct = v => `${Math.round(v * 100)}%`;
const title = s => s.replace(/_/g, " ");
const store = {
  get(k, fallback = null) { try { const v = localStorage.getItem("pico:" + k); return v === null ? fallback : JSON.parse(v); } catch { return fallback; } },
  set(k, v) { try { localStorage.setItem("pico:" + k, JSON.stringify(v)); } catch { /* storage blocked */ } },
};
function newId() {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), b => b.toString(16).padStart(2, "0")).join("");
}
/** Minimal, safe formatting: **bold**, `code`, newlines kept by CSS. */
function rich(text, animate = false) {
  const frag = document.createDocumentFragment();
  let wordIndex = 0;
  const addText = (parent, str) => {
    if (!animate) { parent.append(str); return; }
    for (const part of str.split(/(\s+)/)) {
      if (!part) continue;
      if (/^\s+$/.test(part)) { parent.append(part); continue; }
      const span = h("span", { class: "word", text: part });
      span.style.animationDelay = `${Math.min(wordIndex++, 80) * 18}ms`;
      parent.append(span);
    }
  };
  for (const piece of String(text).split(/(\*\*[^*]+\*\*|`[^`]+`)/)) {
    if (!piece) continue;
    if (piece.startsWith("**") && piece.endsWith("**") && piece.length > 4) {
      const b = h("strong"); addText(b, piece.slice(2, -2)); frag.append(b);
    } else if (piece.startsWith("`") && piece.endsWith("`") && piece.length > 2) {
      frag.append(h("code", { text: piece.slice(1, -1) }));
    } else addText(frag, piece);
  }
  return frag;
}
const plain = text => String(text).replace(/\*\*|`/g, "");

// ------------------------------------------------------------------ state
const state = {
  session: newId(), persona: "pico", personas: {}, catalog: [], sessions: [], rules: [], profile: {},
  transcript: [], busy: false, speak: store.get("speak", false), motion: store.get("motion", true),
  history: [], timers: [], latest: null, typedHistory: [], lastQuiz: null, lastHangman: null,
};
const app = $("#app");

async function api(path, options = {}) {
  const res = await fetch(path, {
    method: options.method || "GET",
    headers: options.body ? { "Content-Type": "application/json" } : undefined,
    body: options.body ? JSON.stringify(options.body) : undefined,
    signal: options.signal,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `The server answered ${res.status}.`);
  return data;
}

// ------------------------------------------------------------------ toasts and sound
function toast(text, kind = "", action) {
  const el = h("div", { class: `toast ${kind}`, role: "status" }, h("span", { text }));
  if (action) el.append(h("button", { type: "button", text: action.label, onclick: () => { action.run(); el.remove(); } }));
  $("#toasts").append(el);
  setTimeout(() => el.remove(), kind === "alarm" ? 12000 : 3800);
}
function chime() {
  try {
    const ctx = new (window.AudioContext || window.webkitAudioContext)();
    [880, 1175, 1568].forEach((f, i) => {
      const o = ctx.createOscillator(), g = ctx.createGain();
      o.frequency.value = f; o.type = "sine";
      g.gain.setValueAtTime(0.0001, ctx.currentTime + i * 0.18);
      g.gain.exponentialRampToValueAtTime(0.25, ctx.currentTime + i * 0.18 + 0.02);
      g.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + i * 0.18 + 0.5);
      o.connect(g).connect(ctx.destination); o.start(ctx.currentTime + i * 0.18); o.stop(ctx.currentTime + i * 0.18 + 0.55);
    });
  } catch { /* audio unavailable */ }
}
function say(text) {
  if (!state.speak || !("speechSynthesis" in window)) return;
  speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(plain(text).replace(/[•→]/g, "").slice(0, 600));
  u.rate = state.persona === "professor" ? 0.95 : 1.05;
  u.pitch = state.persona === "captain" ? 0.8 : 1.05;
  speechSynthesis.speak(u);
}

// ------------------------------------------------------------------ chat log
const log = $("#log");
function scrollDown() { log.scrollTop = log.scrollHeight; }

function welcome() {
  const name = state.profile.name;
  const starters = [
    ["chat", "Just chat", "Mood-aware small talk", "Hi! How are you?"],
    ["layers", "Ask two things", "Splits one message into intents", "What's the date and tell me a joke"],
    ["calc", "Do maths", "Brackets, %, roots, sin", "15% of 2,400 + sqrt(81)"],
    ["swap", "Convert", "Length, weight, temperature", "98.6 F to C"],
    ["game", "Play a game", "Quiz, hangman, riddles", "Play hangman"],
    ["teach", "Teach me", "Add a rule by chatting", "when I say good night reply Sleep well!"],
  ];
  return h("div", { class: "welcome", id: "welcome" },
    orb("lg"),
    h("h2", {}, `Hi${name ? " " + name : ""}, I'm `, h("em", { text: personaName() }), "."),
    h("p", { text: "A rule-based chatbot. Every reply comes from a rule you can inspect on the right, and you can teach me new ones." }),
    h("div", { class: "starters" }, starters.map(([ic, t, d, prompt]) =>
      h("button", { class: "starter", type: "button", onclick: () => send(prompt) }, icon(ic), h("b", { text: t }), h("span", { text: d })))));
}

function addUser(text, at) {
  $("#welcome")?.remove();
  const dot = h("span", { class: "mood-dot mood-neutral", title: "Sentiment" });
  const el = h("div", { class: "msg you" },
    h("div", { class: "msg-body" }, h("div", { class: "bubble", text }),
      h("div", { class: "meta" }, dot, h("span", { text: at || clock() }))));
  log.append(el);
  scrollDown();
  state.transcript.push({ role: "you", text, time: at || clock() });
  return el;
}

const SOURCE = {
  safety: "Safety rule", game: "Game move", context: "Context", learned: "Taught rule", skill: "Skill",
  rule: "Intent rule", keyword: "Keyword score", clarify: "Clarifying", fallback: "Fallback",
};

function addBot(reply, { animate = true, at } = {}) {
  $("#welcome")?.remove();
  const bubble = h("div", { class: "bubble", tabindex: "0", role: "button", "aria-label": "Inspect this reply" });
  // The quiz card already shows the question and options, so the bubble keeps only the feedback line.
  const quizCard = (reply.cards || []).some(c => c.type === "quiz");
  const shown = quizCard && reply.text.includes("\n\n") ? reply.text.split("\n\n")[0] : reply.text;
  bubble.append(rich(shown, animate && state.motion));
  const body = h("div", { class: "msg-body" }, bubble);
  for (const card of reply.cards || []) {
    const el = renderCard(card, reply, animate);
    if (el) body.append(el);
  }
  const conf = reply.confidence ?? 0;
  const ms = reply.analysis?.total_ms;
  if (reply.intent) {
    body.append(h("div", { class: "meta" },
      h("span", { class: `tag src-${reply.source}`, text: SOURCE[reply.source] || reply.source }),
      h("span", { class: "tag", text: title(reply.intent) }),
      h("span", { class: "conf", title: `Confidence ${pct(conf)}` }, h("i", { style: { width: pct(conf) } })),
      h("span", { text: pct(conf) }),
      ms !== undefined ? h("span", { text: `· ${ms < 1 ? ms.toFixed(2) : ms.toFixed(1)} ms` }) : null,
      h("span", { text: `· ${at || clock()}` })));
  }
  const el = h("div", { class: "msg bot" }, orb("xs"), body);
  el._reply = reply;
  const open = () => { inspect(reply); markInspected(el); if (matchMedia("(max-width: 1240px)").matches) openBrain(true); };
  bubble.addEventListener("click", open);
  bubble.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); } });
  log.append(el);
  scrollDown();
  state.transcript.push({ role: "pico", text: reply.text, time: at || clock(), intent: reply.intent, analysis: reply.analysis });
  return el;
}
function addLocal(text) {
  const el = addBot({ text, cards: [], intent: null }, {});
  el.classList.add("local");
  return el;
}
function markInspected(el) {
  $$(".msg.bot.inspected").forEach(m => m.classList.remove("inspected"));
  el.classList.add("inspected");
}
function showTyping() {
  const el = h("div", { class: "msg bot typing", id: "typing" }, orb("xs"),
    h("div", { class: "msg-body" }, h("div", { class: "bubble", "aria-label": "Pico is typing" }, h("i"), h("i"), h("i"))));
  log.append(el);
  scrollDown();
}
const clock = () => new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });

function chips(list) {
  $("#chips").replaceChildren(...(list || []).map(text =>
    h("button", { class: "chip", type: "button", text, onclick: () => send(text) })));
  scrollDown();                                  // the chips shrink the log, so keep the newest reply in view
}

// ------------------------------------------------------------------ sending
async function send(raw) {
  const text = String(raw ?? $("#box").value).trim();
  if (state.busy) return;
  if (!text) { $("#box").focus(); return; }
  closePalette();
  setView("chat");
  state.busy = true;
  state.typedHistory.push(text);
  $("#sendBtn").disabled = true;
  $("#box").value = "";
  liveIntent("");
  chips([]);
  const userEl = addUser(text);
  showTyping();
  setThinking(true);
  runPipeline(null);
  const session = state.session, started = performance.now();
  try {
    const reply = await api("/api/chat", { method: "POST", body: { session, message: text, persona: state.persona } });
    if (state.motion) await sleep(Math.max(0, 420 + Math.min(text.length * 5, 380) - (performance.now() - started)));
    if (session !== state.session) return;
    $("#typing")?.remove();
    const mood = reply.analysis.sentiment.label;
    userEl.querySelector(".mood-dot").className = `mood-dot mood-${mood}`;
    $$(".orb").forEach(o => (o.dataset.mood = mood));
    resolveGames(reply);
    const el = addBot(reply);
    markInspected(el);
    chips(reply.suggestions);
    inspect(reply);
    for (const action of reply.actions || []) handleAction(action);
    if (reply.persona !== state.persona) applyPersona(reply.persona);
    state.profile = reply.profile || state.profile;
    say(reply.text);
    refreshSessions();
    if (reply.intent === "teach" || reply.intent === "rules_forget") refreshRules();
  } catch (err) {
    $("#typing")?.remove();
    addLocal(`I can't reach my server (${err.message}). Check that app.py is running, then try again.`);
    $("#dbStatus").classList.add("off");
  } finally {
    setThinking(false);
    state.busy = false;
    $("#sendBtn").disabled = false;
    if (!matchMedia("(pointer: coarse)").matches) $("#box").focus();
  }
}
function setThinking(on) {
  $$(".orb").forEach(o => o.classList.toggle("thinking", on));
  $("#statusText").textContent = on ? "Matching rules…" : statusLine();
}
function statusLine() {
  const count = state.catalog.length + state.rules.length;
  return `Online · ${count} rules · ${state.personas[state.persona]?.role || ""}`;
}
function handleAction(action) {
  if (action.type === "timer") addTimer(action.seconds, action.label);
  if (action.type === "persona") applyPersona(action.persona);
}
/* Mark the previous quiz/hangman card as answered so it can't be clicked again. */
function resolveGames(reply) {
  const card = (reply.cards || [])[0];
  if (state.lastQuiz && card?.result) {
    const { chosen, answer } = card.result;
    $$(".option", state.lastQuiz).forEach((b, i) => {
      b.disabled = true;
      if (i === answer) b.classList.add("right");
      else if (i === chosen) b.classList.add("wrong");
    });
  }
  if (state.lastQuiz && reply.intent !== "quiz_move") $$(".option", state.lastQuiz).forEach(b => (b.disabled = true));
  if (state.lastHangman) $$(".letters-kb button", state.lastHangman).forEach(b => (b.disabled = true));
}

// ------------------------------------------------------------------ rich cards
function card(cls, heading, ...kids) {
  return h("div", { class: `card ${cls}` }, heading ? h("h4", { text: heading }) : null, ...kids);
}
const ENTITY_COLOURS = { person: "var(--coral)", place: "var(--mint)", date: "var(--accent)", time: "var(--amber)",
  duration: "var(--amber)", quantity: "var(--accent)", percent: "var(--rose)", number: "var(--faint)", email: "var(--muted)", url: "var(--muted)" };
const liveClocks = new Set();

const CARDS = {
  calc: c => card("", "Calculator", h("div", { class: "big", text: c.result }),
    h("div", { class: "formula", text: c.parsed !== c.expression ? `Read as: ${c.parsed}` : c.expression })),
  convert: c => card("", `${c.kind} conversion`,
    h("div", { class: "convert-flow" },
      h("div", {}, h("div", { class: "big", text: c.from }), h("small", { text: c.from_unit })),
      h("div", { class: "arrow" }, icon("swap")),
      h("div", {}, h("div", { class: "big", text: c.to }), h("small", { text: c.to_unit }))),
    h("div", { class: "formula", text: `Rule: ${c.formula}` })),
  clock: c => {
    const face = analogFace();
    const digital = h("div", { class: "big" });
    const date = h("div", { class: "muted" });
    const el = card("", c.city === "Your time" ? "Your local time" : `Time in ${c.city}`,
      h("div", { class: "clock-card" }, face, h("div", {}, digital, date, c.relation ? h("div", { class: "muted", text: c.relation }) : null)));
    const tick = () => {
      const now = new Date();
      const opts = c.tz ? { timeZone: c.tz } : {};
      digital.textContent = now.toLocaleTimeString([], { ...opts, hour: "2-digit", minute: "2-digit", second: "2-digit" });
      date.textContent = now.toLocaleDateString([], { ...opts, weekday: "long", day: "numeric", month: "long" });
      const parts = Object.fromEntries(new Intl.DateTimeFormat("en-GB", { ...opts, hour: "numeric", minute: "numeric", second: "numeric", hourCycle: "h23" })
        .formatToParts(now).map(p => [p.type, +p.value]));
      setHands(face, parts.hour, parts.minute, parts.second);
    };
    tick();
    liveClocks.add({ el, tick });
    return el;
  },
  date: c => card("", "Calendar", h("div", { class: "big", text: c.weekday }),
    h("div", { class: "muted", text: `${c.day} ${c.month} ${c.year}` }),
    h("div", { class: "stat-grid", style: { marginTop: "10px" } },
      stat("Week", c.week), stat("Day of year", c.year_day), stat("Days left", c.year_left))),
  countdown: c => card("", c.days >= 0 ? `Countdown to ${c.label}` : c.label,
    h("div", { class: "row" }, h("span", { class: "countdown-num", text: Math.abs(c.days).toLocaleString() }),
      h("div", {}, h("b", { text: Math.abs(c.days) === 1 ? "day" : "days" }), h("div", { class: "muted", text: `${c.weekday}, ${c.date}` })))),
  age: c => card("", "Your age", h("div", { class: "stat-grid" },
    stat("Years", c.years), stat("Days lived", c.days.toLocaleString()), stat("Born on a", c.weekday), stat("Next birthday", `${c.next} d`))),
  bmi: c => {
    const left = Math.max(0, Math.min(100, ((c.value - 12) / 28) * 100));
    const marker = h("i", { style: { left: "0%" } });
    requestAnimationFrame(() => requestAnimationFrame(() => (marker.style.left = `${left}%`)));
    return card("", "Body mass index", h("div", { class: "row" }, h("span", { class: "big", text: c.value }), h("span", { class: "muted", text: c.category })),
      h("div", { class: "bmi-scale" }, marker),
      h("div", { class: "bmi-labels" }, ...["Under", "Healthy", "Over", "Obese"].map(t => h("span", { text: t }))));
  },
  password: c => {
    const btn = h("button", { class: "icon-btn", type: "button", title: "Copy", "aria-label": "Copy password" }, icon("copy"));
    const value = h("span", { text: c.value });
    btn.onclick = async () => {
      try { await navigator.clipboard.writeText(c.value); toast("Password copied."); }
      catch { getSelection().selectAllChildren(value); toast("Press Ctrl+C to copy."); }
    };
    return card("", `${c.length}-character password`, h("div", { class: "pw" }, value, btn),
      h("div", { class: "meter" }, h("i", { style: { width: pct(Math.min(c.bits / 128, 1)) } })),
      h("div", { class: "formula", text: `≈ ${c.bits} bits of entropy · made with Python's secrets module` }));
  },
  choose: (c, _r, animate) => {
    const rows = c.options.map(o => h("div", { text: o }));
    const el = card("", "Decision", h("div", { class: "choose-list" }, rows));
    if (animate && state.motion) {
      // Spin the highlight round the list twice, slowing down, and stop on the pick.
      const stops = rows.length * 2 + c.pick;
      let i = 0;
      const step = () => {
        rows.forEach(r => r.classList.remove("lit"));
        if (i === stops) { rows[c.pick].classList.add("won"); return; }
        rows[i % rows.length].classList.add("lit");
        i++; setTimeout(step, 55 + i * 12);
      };
      step();
    } else rows[c.pick].classList.add("won");
    return el;
  },
  dice: c => card("", c.sides ? `${c.values.length} × d${c.sides}` : "Random number",
    h("div", { class: "dice-row" }, c.values.map((v, i) => { const d = h("div", { class: "die", text: v }); d.style.animationDelay = `${i * 90}ms`; return d; }))),
  coin: c => card("", "Coin flip", h("div", { class: "row" }, h("div", { class: "coin", text: c.side }), h("b", { text: c.side === "heads" ? "Heads!" : "Tails!" }))),
  timer: c => {
    const ring = timerRing(64, 28);
    const left = h("b", { text: fmtSecs(c.seconds) });
    const el = card("", "Timer", h("div", { class: "timer-card" }, ring.svg, h("div", {}, left, h("div", { class: "muted", text: c.label }))));
    el._timerView = { ring, left, label: c.label, seconds: c.seconds };
    pendingTimerCards.push(el);
    return el;
  },
  notes: c => {
    if (!c.items.length) return card("", "Your list", h("p", { class: "none", text: "Empty." }));
    return card("", `Your list · ${c.items.filter(n => !n.done).length} open`, h("ul", { class: "notes-list" },
      c.items.map((n, i) => h("li", { class: n.done ? "done" : "" },
        h("input", { type: "checkbox", id: `n-${newId().slice(0, 6)}`, checked: n.done, "aria-label": `Mark ${n.text}`,
          onchange: e => send(`${e.target.checked ? "done" : "undo"} ${i + 1}`) }),
        h("span", { text: n.text }), h("small", { text: n.added || "" })))));
  },
  quiz: c => {
    const el = card("quiz-card", `${c.category} quiz · ${c.index + 1} of ${c.total} · score ${c.score}${c.streak >= 2 ? ` · streak ${c.streak}` : ""}`,
      h("div", { class: "progress" }, h("i", { style: { width: pct(c.index / c.total) } })),
      h("div", { class: "q", text: c.question }),
      h("div", { class: "options" }, c.options.map((o, i) =>
        h("button", { class: "option", type: "button", onclick: () => send("abcd"[i]) }, h("b", { text: "ABCD"[i] }), h("span", { text: o })))));
    state.lastQuiz = el;
    return el;
  },
  quiz_done: c => {
    const r = 38, len = 2 * Math.PI * r;
    const bar = s("circle", { class: "bar", cx: 46, cy: 46, r, "stroke-dasharray": len, "stroke-dashoffset": len });
    requestAnimationFrame(() => requestAnimationFrame(() => bar.setAttribute("stroke-dashoffset", len * (1 - c.score / c.total))));
    state.lastQuiz = null;
    return card("", `${c.category} quiz complete`,
      h("div", { class: "row" },
        s("svg", { class: "score-ring", viewBox: "0 0 92 92" }, s("circle", { class: "track", cx: 46, cy: 46, r }), bar,
          s("text", { x: 46, y: 54, "text-anchor": "middle" }, `${c.score}/${c.total}`)),
        h("div", {}, h("b", { text: c.grade }), h("div", { class: "muted", text: `${pct(c.score / c.total)} correct` }))),
      h("ul", { class: "review" }, c.review.map(q => h("li", {}, h("span", { class: q.correct ? "ok" : "no", text: q.correct ? "✓" : "✗" }),
        h("span", { text: q.correct ? q.q : `${q.q} → ${q.answer}` })))));
  },
  guess: c => {
    const zone = h("div", { class: "zone", style: { left: pct((c.low - 1) / 100), width: pct((c.high - c.low + 1) / 100) } });
    const pins = c.history.map(g => h("div", { class: `pin${c.done && g === c.answer ? " hit" : ""}`, style: { left: pct((g - 0.5) / 100) }, title: String(g) }));
    if (c.done && !c.history.includes(c.answer)) pins.push(h("div", { class: "pin hit", style: { left: pct((c.answer - 0.5) / 100) } }));
    return card("", c.done ? `Answer: ${c.answer}` : `Number is between ${c.low} and ${c.high}`,
      h("div", { class: "range" }, zone, pins),
      h("div", { class: "range-labels" }, h("span", { text: "1" }), h("span", { text: `${c.tries} of ${c.max} tries used` }), h("span", { text: "100" })));
  },
  rps: c => {
    const HAND = { rock: "✊", paper: "✋", scissors: "✌️" };
    if (!c.you_move) return card("", "Rock, paper, scissors", h("div", { class: "options" },
      ["rock", "paper", "scissors"].map(m => h("button", { class: "option", type: "button", onclick: () => send(m) }, h("b", { text: HAND[m] }), h("span", { text: m })))));
    return card("", `Score · you ${c.you} · Pico ${c.pico} · draws ${c.draws}`,
      h("div", { class: "rps-board" },
        h("div", {}, h("div", { class: "hand", text: HAND[c.you_move] }), h("small", { text: "You" })),
        h("b", { text: "vs" }),
        h("div", {}, h("div", { class: "hand", text: HAND[c.pico_move] }), h("small", { text: "Pico" }))),
      h("div", { class: `rps-result ${c.result}`, text: { win: "You win", lose: "Pico wins", draw: "Draw" }[c.result] }),
      h("div", { class: "formula", text: `Strategy rule: ${c.strategy}` }));
  },
  riddle: c => card("", c.answer ? (c.solved ? "Solved" : "Answer") : "Riddle",
    h("div", { class: "q", style: { fontWeight: 600 }, text: c.question }),
    c.answer ? h("div", { class: "big", style: { marginTop: "6px" }, text: c.answer }) : null),
  hangman: c => {
    const lost = c.max - c.lives;
    const parts = [
      s("circle", { class: "part", cx: 66, cy: 30, r: 9 }), s("path", { class: "part", d: "M66 39v28" }),
      s("path", { class: "part", d: "M66 46l-12 10" }), s("path", { class: "part", d: "M66 46l12 10" }),
      s("path", { class: "part", d: "M66 67l-10 16" }), s("path", { class: "part", d: "M66 67l10 16" }),
    ];
    parts.forEach((p, i) => p.classList.toggle("on", i < lost));
    const kb = h("div", { class: "letters letters-kb" });
    if (!c.done) {
      const tried = new Set([...c.wrong, ...c.masked.replace(/[ _]/g, "")]);
      for (const L of "abcdefghijklmnopqrstuvwxyz") {
        kb.append(h("button", { type: "button", class: "chip", style: { padding: "1px 7px", fontFamily: "var(--mono)" }, disabled: tried.has(L), text: L, onclick: () => send(L) }));
      }
    }
    const el = card("", c.done ? (c.lives > 0 ? "You won" : "Game over") : `Hangman · ${c.length} letters`,
      h("div", { class: "hangman" },
        s("svg", { class: "gallows", viewBox: "0 0 92 104" },
          s("path", { class: "post", d: "M8 98h50M20 98V8h46v13" }), parts),
        h("div", {},
          h("div", { class: "masked", text: c.done ? c.word.split("").join(" ") : c.masked }),
          c.wrong.length ? h("div", { class: "letters" }, c.wrong.map(w => h("span", { text: w }))) : null,
          h("div", { class: "lives", title: `${c.lives} lives` }, Array.from({ length: c.max }, (_, i) => h("i", { class: i < c.lives ? "" : "lost" }))))),
      kb);
    state.lastHangman = el;
    return el;
  },
  help: c => card("help", "Things to try", h("div", { class: "help-grid" },
    c.groups.map(g => h("section", {}, h("h5", { text: g.name }), g.examples.map(ex => h("button", { type: "button", text: ex, onclick: () => send(ex) })))))),
  rule: c => card("", "New rule learned", h("div", { class: "rule-card" },
    h("div", { class: "arrow-row" }, h("span", { class: "muted", text: "When you say" }), h("q", { text: c.trigger })),
    h("div", { class: "arrow-row" }, h("span", { class: "muted", text: "Pico replies" }), h("q", { text: c.response })))),
  rules: c => card("", `${c.items.length} taught rule${c.items.length === 1 ? "" : "s"}`, h("div", { class: "rule-card" },
    c.items.map(r => h("div", { class: "arrow-row" }, h("q", { text: r.trigger }), h("span", { text: "→" }), h("span", { text: r.response }), h("small", { class: "muted", text: `${r.hits} uses` }))))),
  stats: c => card("", "Text stats", h("div", { class: "stat-grid" }, c.items.map(([k, v]) => stat(k, v)))),
  hidden: c => card("", "Hidden", h("p", { class: "none", text: c.note })),
};
const stat = (label, value) => h("div", {}, h("b", { text: value }), h("span", { text: label }));
function renderCard(c, reply, animate) {
  const fn = CARDS[c.type];
  try { return fn ? fn(c, reply, animate) : null; } catch (e) { console.error("card", c.type, e); return null; }
}
function analogFace() {
  const ticks = Array.from({ length: 12 }, (_, i) => {
    const a = (i / 12) * Math.PI * 2;
    return s("line", { class: "tick", x1: 43 + Math.sin(a) * 33, y1: 43 - Math.cos(a) * 33, x2: 43 + Math.sin(a) * 37, y2: 43 - Math.cos(a) * 37 });
  });
  return s("svg", { class: "face", viewBox: "0 0 86 86", "aria-hidden": "true" },
    s("circle", { class: "rim", cx: 43, cy: 43, r: 41 }), ticks,
    s("line", { class: "h", x1: 43, y1: 43, x2: 43, y2: 22 }), s("line", { class: "m", x1: 43, y1: 43, x2: 43, y2: 13 }),
    s("line", { class: "s", x1: 43, y1: 49, x2: 43, y2: 10 }), s("circle", { class: "hub", cx: 43, cy: 43, r: 3 }));
}
function setHands(face, hr, min, sec) {
  const rot = (sel, deg) => face.querySelector(sel).setAttribute("transform", `rotate(${deg} 43 43)`);
  rot(".h", (hr % 12) * 30 + min / 2); rot(".m", min * 6 + sec / 10); rot(".s", sec * 6);
}
setInterval(() => {
  for (const c of liveClocks) { if (!c.el.isConnected) liveClocks.delete(c); else c.tick(); }
}, 1000);

// ------------------------------------------------------------------ timers
const pendingTimerCards = [];
function timerRing(size, r) {
  const len = 2 * Math.PI * r, c = size / 2;
  const bar = s("circle", { class: "bar", cx: c, cy: c, r, fill: "none", "stroke-dasharray": len, "stroke-dashoffset": 0 });
  const svg = s("svg", { class: "ring", viewBox: `0 0 ${size} ${size}`, "aria-hidden": "true" },
    s("circle", { class: "track", cx: c, cy: c, r, fill: "none" }), bar);
  return { svg, set: frac => bar.setAttribute("stroke-dashoffset", len * (1 - frac)) };
}
const fmtSecs = n => {
  n = Math.max(0, Math.round(n));
  const hh = Math.floor(n / 3600), mm = Math.floor((n % 3600) / 60), ss = n % 60;
  return hh ? `${hh}:${String(mm).padStart(2, "0")}:${String(ss).padStart(2, "0")}` : `${mm}:${String(ss).padStart(2, "0")}`;
};
function addTimer(seconds, label, end = Date.now() + seconds * 1000, id = newId()) {
  const t = { id, seconds, label, end, cards: pendingTimerCards.splice(0) };
  state.timers.push(t);
  saveTimers();
  renderTimers();
  if ("Notification" in window && Notification.permission === "default") Notification.requestPermission().catch(() => {});
}
function saveTimers() { store.set("timers", state.timers.map(({ id, seconds, label, end }) => ({ id, seconds, label, end }))); }
function renderTimers() {
  $("#timersBox").hidden = !state.timers.length;
  $("#timers").replaceChildren(...state.timers.map(t => {
    t.ring = timerRing(30, 12);
    t.left = h("b");
    return h("li", { class: "timer-item" }, t.ring.svg, h("div", {}, t.left, h("span", { text: t.label })),
      h("button", { type: "button", "aria-label": `Cancel timer ${t.label}`, onclick: () => cancelTimer(t.id) }, icon("x")));
  }));
  tickTimers();
}
function cancelTimer(id) {
  state.timers = state.timers.filter(t => t.id !== id);
  saveTimers(); renderTimers();
}
function tickTimers() {
  const now = Date.now();
  for (const t of [...state.timers]) {
    const left = (t.end - now) / 1000, frac = Math.max(0, left / t.seconds);
    if (t.left) { t.left.textContent = fmtSecs(left); t.ring.set(frac); }
    for (const c of t.cards || []) { c._timerView.left.textContent = fmtSecs(left); c._timerView.ring.set(frac); }
    if (left <= 0) {
      state.timers = state.timers.filter(x => x !== t);
      saveTimers(); renderTimers();
      chime();
      toast(`Time's up: ${t.label}`, "alarm", { label: "Dismiss", run: () => {} });
      addLocal(`⏰ Time's up: **${t.label}**`);
      if ("Notification" in window && Notification.permission === "granted") {
        try { new Notification("Pico timer", { body: t.label }); } catch { /* ignore */ }
      }
    }
  }
}
setInterval(tickTimers, 1000);

// ------------------------------------------------------------------ inspector
const STEPS = [["clean", "Clean"], ["tokenise", "Tokens"], ["entities", "Entities"], ["sentiment", "Mood"], ["match", "Match"], ["respond", "Reply"]];
const STEP_ICONS = ["clean", "tokens", "entities", "sentiment", "match", "reply"];
function buildPipeline() {
  $("#pipeline").replaceChildren(h("div", { class: "fill" }), ...STEPS.map(([key, label], i) =>
    h("li", { "data-step": key }, h("div", { class: "node" }, icon(STEP_ICONS[i])), h("span", { text: label }), h("small"))));
}
let pipelineRun = 0;
async function runPipeline(timings) {
  const run = ++pipelineRun;
  const items = $$("#pipeline li"), fill = $("#pipeline .fill");
  items.forEach(li => { li.classList.remove("on"); li.querySelector("small").textContent = ""; });
  fill.style.width = "0";
  if (!timings) return;
  for (let i = 0; i < items.length; i++) {
    if (run !== pipelineRun) return;
    items[i].classList.add("on");
    const ms = timings[STEPS[i][0]];
    items[i].querySelector("small").textContent = ms !== undefined ? `${ms < 1 ? ms.toFixed(2) : ms.toFixed(1)}ms` : "";
    fill.style.width = `calc((100% - 36px) * ${i / (items.length - 1)} * ${(items.length - 1) / items.length})`;
    if (state.motion) await sleep(110);
  }
}

function section(heading, count, ...kids) {
  return h("section", { class: "insp" }, h("h3", {}, heading, count !== null && count !== undefined ? h("span", { class: "count", text: count }) : null), ...kids);
}
function highlighted(text, phrases) {
  const el = h("div", { class: "text-view" });
  const ranges = [];
  for (const p of phrases.filter(Boolean)) {
    const i = text.toLowerCase().indexOf(p.toLowerCase());
    if (i >= 0 && !ranges.some(([a, b]) => i < b && a < i + p.length)) ranges.push([i, i + p.length]);
  }
  ranges.sort((a, b) => a[0] - b[0]);
  let pos = 0;
  for (const [a, b] of ranges) { el.append(text.slice(pos, a), h("mark", { text: text.slice(a, b) })); pos = b; }
  el.append(text.slice(pos) || (ranges.length ? "" : text ? "" : "(empty)"));
  return el;
}
function tokensView(tokens) {
  if (!tokens.length) return h("p", { class: "none", text: "No words." });
  return [h("div", { class: "tokens" }, tokens.map((t, i) => {
    const el = h("div", { class: `tok${t.stop ? " stop" : ""}`, title: t.stop ? "Stop word, ignored when scoring" : `Stem: ${t.stem}` },
      h("span", { text: t.t }), h("small", { text: t.stop ? "stop" : t.stem }));
    el.style.animationDelay = `${i * 25}ms`;
    return el;
  })), h("div", { class: "legend" }, h("span", { text: "word / stem" }), h("span", { text: "faded = stop word" }))];
}
function entitiesView(entities) {
  if (!entities.length) return h("p", { class: "none", text: "No dates, numbers, places or names found." });
  return h("div", { class: "ents" }, entities.map(e =>
    h("span", { class: "ent", style: { "--c": ENTITY_COLOURS[e.type] || "var(--accent)" } }, h("b", { text: e.type }), h("span", { text: e.text }))));
}
function gauge(sent) {
  const pt = deg => [60 + 48 * Math.cos(deg * Math.PI / 180), 60 - 48 * Math.sin(deg * Math.PI / 180)];
  const arc = (a, b, colour) => { const [x1, y1] = pt(a), [x2, y2] = pt(b); return s("path", { class: "arc", d: `M${x1} ${y1} A48 48 0 0 1 ${x2} ${y2}`, stroke: colour, fill: "none" }); };
  const needle = s("line", { class: "needle", x1: 60, y1: 60, x2: 60, y2: 20 });
  needle.style.transform = "rotate(0deg)";
  requestAnimationFrame(() => requestAnimationFrame(() => (needle.style.transform = `rotate(${sent.score * 90}deg)`)));
  const wrap = h("div", {},
    h("div", { class: "gauge" },
      s("svg", { viewBox: "0 0 120 68", "aria-hidden": "true" }, arc(180, 122, "var(--rose)"), arc(118, 62, "var(--faint)"), arc(58, 0, "var(--mint)"),
        needle, s("circle", { class: "hub", cx: 60, cy: 60, r: 4 })),
      h("div", {}, h("b", { text: (sent.score > 0 ? "+" : "") + sent.score.toFixed(2) }), h("span", { text: sent.label }))));
  if (sent.words.length) wrap.append(h("div", { class: "words" }, sent.words.map(w => h("span", { class: w.score > 0 ? "p" : "n", text: `${w.word} ${w.score > 0 ? "+" : ""}${w.score}` }))));
  return wrap;
}
function candidatesView(cands, winner) {
  if (!cands.length) return h("p", { class: "none", text: "No keywords matched any intent." });
  const el = h("div", { class: "cands" }, cands.map(c => {
    const bar = h("i");
    requestAnimationFrame(() => requestAnimationFrame(() => (bar.style.width = pct(c.score))));
    return h("div", { class: `cand${c.intent === winner ? " win" : ""}` }, h("span", { text: title(c.intent) }), h("em", { text: pct(c.score) }), h("div", { class: "bar" }, bar));
  }));
  return el;
}

function inspect(reply) {
  state.latest = reply;
  const a = reply.analysis;
  if (!a) return;
  runPipeline(a.timings);
  $("#brainSub").textContent = `“${a.original.slice(0, 60)}${a.original.length > 60 ? "…" : ""}” · ${a.total_ms.toFixed(2)} ms`;
  const first = a.clauses[0];
  const corrected = a.clauses.find(c => c.corrected)?.corrected;
  const shown = corrected || a.cleaned;

  const decision = section("Decision", null,
    h("div", { class: "verdict" },
      h("span", { class: `tag src-${first.source}`, text: SOURCE[first.source] || first.source }),
      h("span", { class: "tag", text: title(first.intent) }),
      h("span", { class: "tag", text: `confidence ${pct(reply.confidence)}` }),
      first.rules_checked ? h("span", { class: "tag", text: `rule ${first.rules_checked} of ${a.rule_count}` }) : null),
    highlighted(shown, a.clauses.map(c => c.matched)),
    corrected ? h("p", { class: "none", text: `Typo fix: “${a.cleaned}” → “${corrected}”` }) : null,
    a.cleaned !== a.original.trim() && !corrected ? h("p", { class: "none", text: `Cleaned from: “${a.original.trim()}”` }) : null,
    first.pattern ? h("pre", { class: "pattern", text: first.pattern }) : null);

  const parts = [decision];
  if (a.clauses.length > 1) {
    parts.push(section("Split into intents", a.clauses.length, h("div", { class: "clause-list" },
      a.clauses.map((c, i) => h("div", { class: "clause" }, h("b", { text: `#${i + 1}` }), h("span", { text: `“${c.text}” → ${title(c.intent)} (${pct(c.confidence)})` }))))));
  }
  parts.push(
    section("Tokens and stems", a.tokens.length, tokensView(a.tokens)),
    section("Entities", a.entities.length, entitiesView(a.entities)),
    section("Sentiment", null, gauge(a.sentiment)),
    section("Intent scores", null, candidatesView(a.candidates, first.intent)),
    section("Memory", null, h("dl", { class: "kv" },
      ...kv("Your name", a.memory.name || "not set"), ...kv("Notes", a.memory.notes), ...kv("Taught rules", a.memory.taught),
      ...kv("Game running", a.memory.game || "none"), ...kv("Persona", state.personas[reply.persona]?.name || reply.persona))),
    section("Time per step", `${a.total_ms.toFixed(2)} ms`, timingBar(a.timings)));
  $("#brainBody").replaceChildren(...parts);
  $("#brainBody").scrollTop = 0;
}
const kv = (k, v) => [h("dt", { text: k }), h("dd", { text: String(v) })];
function timingBar(t) {
  const colours = ["var(--faint)", "var(--accent)", "var(--mint)", "var(--amber)", "var(--coral)", "var(--rose)"];
  const total = Object.values(t).reduce((x, y) => x + y, 0) || 1;
  return [h("div", { class: "timing" }, STEPS.map(([k], i) => h("i", { title: `${k}: ${t[k]} ms`, style: { width: pct((t[k] || 0) / total), background: colours[i] } }))),
    h("div", { class: "legend-list" }, STEPS.map(([k, label], i) => h("span", {}, h("i", { style: { background: colours[i] } }), `${label} ${(t[k] || 0).toFixed(2)}`)))];
}

// ------------------------------------------------------------------ live intent preview while typing
let previewTimer, previewAbort;
function liveIntent(text) {
  const el = $("#liveIntent");
  clearTimeout(previewTimer);
  previewAbort?.abort();
  if (!text || text.startsWith("/") || text.length < 3) { el.classList.remove("on"); return; }
  previewTimer = setTimeout(async () => {
    previewAbort = new AbortController();
    try {
      const a = await api("/api/analyse", { method: "POST", body: { message: text }, signal: previewAbort.signal });
      const guess = a.first_pattern?.intent || a.candidates[0]?.intent;
      el.textContent = guess ? `→ ${title(guess)}` : "→ no rule yet";
      el.classList.add("on");
    } catch { /* aborted or offline */ }
  }, 260);
}

// ------------------------------------------------------------------ slash commands
const COMMANDS = [
  ["/help", "Show everything Pico can do", () => send("help")],
  ["/joke", "Tell a joke", () => send("tell me a joke")],
  ["/fact", "Share a fun fact", () => send("fun fact")],
  ["/quiz", "Start a quiz: /quiz python | nlp | science", a => send(a ? `${a} quiz` : "start quiz")],
  ["/hangman", "Play hangman", () => send("play hangman")],
  ["/riddle", "Ask me a riddle", () => send("tell me a riddle")],
  ["/rps", "Rock, paper, scissors", () => send("rock paper scissors")],
  ["/guess", "Number guessing game", () => send("guess the number")],
  ["/timer", "Set a timer: /timer 5", a => send(`set a timer for ${parseFloat(a) || 5} minutes`)],
  ["/note", "Add to your list: /note buy milk", a => a ? send(`note ${a}`) : send("show my notes")],
  ["/notes", "Show your list", () => send("show my notes")],
  ["/define", "Explain a term: /define stemming", a => send(`define ${a || "nlp"}`)],
  ["/time", "World clock: /time tokyo", a => send(a ? `time in ${a}` : "what time is it")],
  ["/persona", "Switch persona: pico | professor | captain", a => send(`switch to ${({ professor: "formal", captain: "pirate", pico: "friendly" })[a] || a || "pirate"}`)],
  ["/teach", "Open Rule Studio to teach a reply", () => { setView("studio"); $("#teachTrigger").focus(); }],
  ["/insights", "Open Insights", () => setView("insights")],
  ["/export", "Download this chat as Markdown", () => exportChat("md")],
  ["/theme", "Switch light / dark", () => toggleTheme()],
  ["/new", "Start a new chat", () => newChat()],
];
let paletteIndex = 0;
function openPalette(value) {
  const [cmd] = value.split(" ");
  const matches = COMMANDS.filter(([c]) => c.startsWith(cmd.toLowerCase()));
  const pal = $("#palette");
  if (!matches.length || value.includes(" ")) { closePalette(); return; }
  paletteIndex = Math.min(paletteIndex, matches.length - 1);
  pal.replaceChildren(...matches.map(([c, d], i) => h("button", { type: "button", role: "option", "aria-selected": i === paletteIndex ? "true" : "false",
    onmousedown: e => { e.preventDefault(); runCommand(c); } }, h("code", { text: c }), h("span", { text: d }))));
  pal.hidden = false;
  pal._matches = matches;
}
function closePalette() { $("#palette").hidden = true; paletteIndex = 0; }
function runCommand(text) {
  const [cmd, ...rest] = text.trim().split(/\s+/);
  const found = COMMANDS.find(([c]) => c === cmd.toLowerCase());
  $("#box").value = "";
  closePalette();
  if (found) found[2](rest.join(" ").trim());
  else toast(`Unknown command ${cmd}. Type / to see the list.`);
}

// ------------------------------------------------------------------ personas, theme, views
function personaName() { return state.personas[state.persona]?.name || "Pico"; }
function applyPersona(key) {
  if (!state.personas[key]) return;
  state.persona = key;
  app.dataset.persona = key;
  $("#botName").textContent = personaName();
  $("#brandName").textContent = personaName();
  $$(".persona").forEach(b => b.setAttribute("aria-checked", String(b.dataset.key === key)));
  $("#statusText").textContent = statusLine();
}
function renderPersonas() {
  const swatches = { pico: ["#3446d9", "#ff7a59"], professor: ["#27306b", "#d8a920"], captain: ["#0d7f80", "#f2a541"] };
  const say = { pico: "be friendly", professor: "be formal", captain: "talk like a pirate" };
  $("#personas").replaceChildren(...Object.entries(state.personas).map(([key, p]) =>
    h("button", { class: "persona", type: "button", role: "radio", "aria-checked": String(key === state.persona), "data-key": key, "aria-label": `${p.name}: ${p.role}`,
      onclick: () => { if (key !== state.persona) send(say[key]); closeRail(); } },
      h("span", { class: "swatch", style: { "--a": swatches[key][0], "--b": swatches[key][1] } }),
      h("div", {}, h("b", { text: p.name }), h("span", { text: p.role })))));
}
function applyTheme(theme) {
  if (theme) document.documentElement.dataset.theme = theme;
  else delete document.documentElement.dataset.theme;
  const dark = theme ? theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
  const btn = $("#themeBtn");
  btn.replaceChildren(icon(dark ? "sun" : "moon"));
  btn.setAttribute("aria-label", dark ? "Switch to light theme" : "Switch to dark theme");
  btn.title = btn.getAttribute("aria-label");
}
function toggleTheme() {
  const dark = document.documentElement.dataset.theme
    ? document.documentElement.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
  const next = dark ? "light" : "dark";
  store.set("theme", next);
  applyTheme(next);
}
function setView(view) {
  app.dataset.view = view;
  for (const v of ["chat", "studio", "insights"]) $(`#view-${v}`).hidden = v !== view;
  $$(".tabs button").forEach(b => { if (b.dataset.view === view) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current"); });
  if (view === "insights") loadInsights();
  if (view === "studio") renderLibrary();
  closeRail();
}
function openRail() { app.classList.add("rail-open"); $("#scrim").hidden = false; }
function closeRail() { app.classList.remove("rail-open"); if (!app.classList.contains("brain-open") || !matchMedia("(max-width: 1240px)").matches) $("#scrim").hidden = true; }
function openBrain(open) {
  const narrow = matchMedia("(max-width: 1240px)").matches;
  if (narrow) {
    app.classList.toggle("brain-open", open);
    $("#scrim").hidden = !open;
  } else app.classList.toggle("brain-closed", !open);
  $("#inspectBtn").setAttribute("aria-expanded", String(open));
}

// ------------------------------------------------------------------ chats (history)
async function refreshSessions() {
  try { state.sessions = await api("/api/sessions"); renderHistory(); $("#dbStatus").classList.remove("off"); }
  catch { $("#dbStatus").classList.add("off"); }
}
function renderHistory() {
  const q = $("#historySearch").value.trim().toLowerCase();
  const list = state.sessions.filter(x => x.title.toLowerCase().includes(q));
  if (!list.length) { $("#history").replaceChildren(h("li", { class: "history-empty", text: q ? "No chats match." : "Your chats will appear here." })); return; }
  const today = new Date().toDateString(), yesterday = new Date(Date.now() - 864e5).toDateString();
  const groups = {};
  for (const x of list) {
    const d = new Date(x.updated);
    const key = d.toDateString() === today ? "Today" : d.toDateString() === yesterday ? "Yesterday" : "Earlier";
    (groups[key] ||= []).push(x);
  }
  $("#history").replaceChildren(...Object.entries(groups).flatMap(([g, items]) => [
    h("li", { class: "group", text: g }),
    ...items.map(x => {
      const del = h("button", { class: "del", type: "button", "aria-label": `Delete chat ${x.title}`, title: "Delete" }, icon("trash"));
      del.onclick = async () => {
        if (del.dataset.armed !== "1") {
          del.dataset.armed = "1"; del.title = "Click again to delete"; del.style.color = "var(--rose)"; del.style.opacity = 1;
          setTimeout(() => { del.dataset.armed = ""; del.style.color = ""; del.style.opacity = ""; }, 2500);
          return;
        }
        await api(`/api/sessions/${x.id}`, { method: "DELETE" }).catch(e => toast(e.message));
        if (x.id === state.session) newChat();
        refreshSessions();
        toast("Chat deleted.");
      };
      return h("li", { class: `history-item${x.id === state.session ? " active" : ""}` },
        h("button", { type: "button", onclick: () => openSession(x.id) },
          h("span", { text: x.title }), h("small", { text: `${x.count} messages · ${new Date(x.updated).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}` })),
        del);
    })]));
}
async function openSession(id) {
  if (state.busy) return;
  try {
    const data = await api(`/api/sessions/${id}`);
    state.session = id;
    state.transcript = [];
    state.lastQuiz = state.lastHangman = null;
    log.replaceChildren();
    applyPersona(data.persona);
    let lastBot = null;
    for (const m of data.messages) {
      const at = new Date(m.created).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
      if (m.role === "user") addUser(m.text, at);
      else lastBot = addBot(m.data || { text: m.text, cards: [] }, { animate: false, at });
    }
    $$(".option, .letters-kb button").forEach(b => (b.disabled = true));
    pendingTimerCards.length = 0;              // old timer cards are a record, not live timers
    if (lastBot?._reply?.analysis) { inspect(lastBot._reply); markInspected(lastBot); chips(lastBot._reply.suggestions); }
    renderHistory();
    setView("chat");
  } catch (e) { toast(e.message); }
}
function newChat() {
  state.session = newId();
  state.transcript = [];
  state.lastQuiz = state.lastHangman = null;
  log.replaceChildren(welcome());
  chips(["What can you do?", "Tell me a joke", "Start quiz", "Time in Tokyo"]);
  $("#brainBody").replaceChildren(h("div", { class: "brain-empty" }, h("p", { text: "New chat. Send a message to watch the pipeline run." })));
  $("#brainSub").textContent = "Send a message to watch the pipeline run.";
  runPipeline(null);
  renderHistory();
  setView("chat");
  $("#box").focus();
}

// ------------------------------------------------------------------ export
function exportChat(kind) {
  if (!state.transcript.length) { toast("Nothing to export yet."); return; }
  const stamp = new Date().toISOString().slice(0, 16).replace(/[:T]/g, "-");
  let body, type;
  if (kind === "json") { body = JSON.stringify({ exported: new Date().toISOString(), persona: state.persona, messages: state.transcript }, null, 2); type = "application/json"; }
  else if (kind === "md") {
    body = `# Chat with ${personaName()}\n\n_Exported ${new Date().toLocaleString()}_\n\n` + state.transcript.map(m =>
      m.role === "you" ? `**You** (${m.time}): ${m.text}\n` : `**${personaName()}** (${m.time})${m.intent ? ` · _${title(m.intent)}_` : ""}:\n\n${m.text}\n`).join("\n");
    type = "text/markdown";
  } else { body = state.transcript.map(m => `[${m.time}] ${m.role === "you" ? "You" : personaName()}: ${plain(m.text)}`).join("\n"); type = "text/plain"; }
  const a = h("a", { href: URL.createObjectURL(new Blob([body], { type })), download: `pico-chat-${stamp}.${kind}` });
  document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
  toast(`Downloaded ${kind.toUpperCase()}.`);
}

// ------------------------------------------------------------------ Rule Studio
async function refreshRules() {
  try { state.rules = await api("/api/rules"); } catch { return; }
  $("#ruleCount").textContent = state.rules.length;
  $("#taughtList").replaceChildren(...(state.rules.length ? state.rules.map(r => h("li", {},
    h("b", { text: `“${r.trigger}”` }), h("span", { text: `→ ${r.response}` }),
    h("div", { class: "actions" }, h("small", { text: `${r.hits} uses` }),
      h("button", { class: "icon-btn", type: "button", title: "Try it", "aria-label": `Try ${r.trigger}`, onclick: () => send(r.trigger) }, icon("play")),
      h("button", { class: "icon-btn", type: "button", title: "Delete", "aria-label": `Delete rule ${r.trigger}`, onclick: async () => {
        await api(`/api/rules/${r.id}`, { method: "DELETE" }).catch(e => toast(e.message)); refreshRules(); toast("Rule deleted."); } }, icon("trash"))))) :
    [h("li", { class: "none", style: { background: "none" }, text: "Nothing taught yet. Add a phrase above, or type “when I say … reply …” in the chat." })]));
  $("#statusText").textContent = statusLine();
}
$("#teachForm").addEventListener("submit", async e => {
  e.preventDefault();
  const trigger = $("#teachTrigger").value.trim(), response = $("#teachResponse").value.trim();
  if (!trigger || !response) return;
  try {
    await api("/api/rules", { method: "POST", body: { trigger, response } });
    $("#teachNote").textContent = `Saved. Try saying “${trigger.toLowerCase()}”.`;
    $("#teachTrigger").value = ""; $("#teachResponse").value = "";
    refreshRules();
  } catch (err) { $("#teachNote").textContent = err.message; }
});
$("#analyseForm").addEventListener("submit", async e => {
  e.preventDefault();
  const text = $("#analyseBox").value.trim();
  if (!text) return;
  try {
    const a = await api("/api/analyse", { method: "POST", body: { message: text } });
    const fp = a.first_pattern;
    $("#analyseOut").replaceChildren(
      section("First rule that would match", null, fp
        ? [h("div", { class: "verdict" }, h("span", { class: "tag", text: fp.kind }), h("span", { class: "tag", text: title(fp.intent) })),
           highlighted(a.cleaned, [fp.matched]), h("pre", { class: "pattern", text: fp.pattern })]
        : h("p", { class: "none", text: a.corrected ? `No pattern matches. After typo fixing it reads: “${a.corrected}”.` : "No pattern matches. Keyword scoring decides." })),
      a.clauses.length > 1 ? section("Clauses", a.clauses.length, h("div", { class: "clause-list" }, a.clauses.map((c, i) => h("div", { class: "clause" }, h("b", { text: `#${i + 1}` }), h("span", { text: c }))))) : "",
      section("Tokens and stems", a.tokens.length, tokensView(a.tokens)),
      section("Entities", a.entities.length, entitiesView(a.entities)),
      section("Sentiment", null, gauge(a.sentiment)),
      section("Keyword scores", null, candidatesView(a.candidates, a.candidates[0]?.intent)));
  } catch (err) { toast(err.message); }
});
function regexPlayground() {
  const out = $("#rxResult");
  const src = $("#rxPattern").value.replace(/\(\?P</g, "(?<").replace(/\(\?P=(\w+)\)/g, "\\k<$1>");
  const text = $("#rxText").value;
  let rx;
  try { rx = new RegExp(src, "gi"); } catch (e) { out.replaceChildren(h("span", { class: "err", text: `Invalid pattern: ${e.message}` })); return; }
  const matches = [...text.matchAll(rx)].filter(m => m[0].length);
  if (!matches.length) { out.replaceChildren(h("span", { class: "none", text: "No match." })); return; }
  const frag = h("div"); let pos = 0;
  for (const m of matches) { frag.append(text.slice(pos, m.index), h("mark", { text: m[0] })); pos = m.index + m[0].length; }
  frag.append(text.slice(pos));
  const groups = matches[0].slice(1).map((g, i) => h("span", { text: `group ${i + 1}: ${g ?? "—"}` }));
  out.replaceChildren(frag, h("div", { class: "groups" }, h("span", { text: `${matches.length} match${matches.length > 1 ? "es" : ""}` }), groups));
}
["rxPattern", "rxText"].forEach(id => $(`#${id}`).addEventListener("input", regexPlayground));
let libFilter = "All";
function renderLibrary() {
  const cats = ["All", ...new Set(state.catalog.map(c => c.category))];
  $("#libFilters").replaceChildren(...cats.map(c => h("button", { type: "button", "aria-pressed": String(c === libFilter), text: c,
    onclick: () => { libFilter = c; renderLibrary(); } })));
  const q = $("#libSearch").value.trim().toLowerCase();
  const items = state.catalog.filter(c => (libFilter === "All" || c.category === libFilter) &&
    (!q || [c.intent, c.description, ...c.examples].join(" ").toLowerCase().includes(q)));
  $("#libCount").textContent = `${items.length} of ${state.catalog.length}`;
  $("#libList").replaceChildren(...items.map(c => h("article", { class: "lib-item" },
    h("header", {}, h("code", { text: c.intent }), h("span", { class: "tag", text: c.kind === "skill" ? "skill · code" : "intent · JSON" })),
    h("p", { text: `${c.category}: ${c.description}.` }),
    c.examples.length ? h("div", { class: "try" }, c.examples.slice(0, 3).map(ex => h("button", { type: "button", text: ex, onclick: () => send(ex) }))) : null,
    h("details", {}, h("summary", { text: `${c.patterns.length} pattern${c.patterns.length > 1 ? "s" : ""}` }),
      ...c.patterns.map(p => h("pre", { class: "pattern", text: p }))))));
}
$("#libSearch").addEventListener("input", renderLibrary);

// ------------------------------------------------------------------ Insights
const SOURCE_COLOURS = { skill: "var(--accent)", rule: "var(--orb-c)", learned: "var(--coral)", game: "var(--mint)", keyword: "var(--amber)",
  clarify: "var(--amber)", context: "var(--faint)", fallback: "var(--rose)", safety: "var(--rose)" };
async function loadInsights() {
  const box = $("#insights");
  let d;
  try { d = await api("/api/stats"); } catch (e) { box.replaceChildren(h("p", { class: "empty-state", text: e.message })); return; }
  if (!d.messages) {
    box.replaceChildren(h("div", { class: "empty-state" }, orb("lg"), h("h2", { text: "No data yet" }),
      h("p", { text: "Chat with Pico for a while and this page fills with charts." })));
    $(".empty-state .orb", box).style.margin = "0 auto 14px";
    return;
  }
  const kpi = (label, value, note) => h("div", { class: "kpi" }, h("span", { text: label }), h("b", { text: value }), h("small", { text: note }));
  const maxIntent = Math.max(...d.intents.map(i => i.count), 1);
  const maxDay = Math.max(...d.daily.map(x => x.count), 1);
  const totalSources = Object.values(d.sources).reduce((a, b) => a + b, 0) || 1;
  const maxHour = Math.max(...d.hours, 1);
  const grow = (el, prop, value) => requestAnimationFrame(() => requestAnimationFrame(() => (el.style[prop] = value)));
  box.replaceChildren(
    kpi("Messages", d.messages.toLocaleString(), `${d.chats} chats`),
    kpi("Understood", d.understood === null ? "–" : pct(d.understood), "answered without fallback"),
    kpi("Avg confidence", d.confidence === null ? "–" : pct(d.confidence), "of the chosen rule"),
    kpi("Avg reply time", d.ms === null ? "–" : `${d.ms.toFixed(2)} ms`, "server-side pipeline"),
    kpi("Rules taught", d.taught, d.top_rules[0] ? `top: “${d.top_rules[0].trigger}”` : "teach one in Rule Studio"),
    kpi("Rules built in", state.catalog.length, "skills + JSON intents"),
    h("section", { class: "chart" }, h("h3", { text: "Most used intents" }), h("p", { text: "Which rules answered most often" }),
      h("div", { class: "hbars" }, d.intents.map(i => {
        const bar = h("i"); grow(bar, "width", pct(i.count / maxIntent));
        return h("div", { class: "hbar" }, h("span", { text: title(i.intent), title: i.intent }), h("div", { class: "track" }, bar), h("em", { text: i.count }));
      }))),
    h("section", { class: "chart spark" }, h("h3", { text: "Mood trend" }), h("p", { text: "Sentiment of your last 40 messages, −1 to +1" }), sparkline(d.mood.map(m => m.score))),
    h("section", { class: "chart" }, h("h3", { text: "Last 7 days" }), h("p", { text: "Messages you sent per day" }),
      h("div", { class: "vbars" }, d.daily.map((x, i) => {
        const bar = h("i", { style: { height: "0%" } }); grow(bar, "height", `${(x.count / maxDay) * 100}%`);
        return h("div", { class: `vbar${i === 6 ? " today" : ""}`, title: `${x.date}: ${x.count}` }, h("b", { text: x.count || "" }), bar, h("span", { text: x.day }));
      }))),
    h("section", { class: "chart" }, h("h3", { text: "How replies were chosen" }), h("p", { text: "The pipeline step that produced each reply" }),
      h("div", { class: "stack-bar" }, Object.entries(d.sources).map(([k, v]) => h("i", { title: `${k}: ${v}`, style: { width: pct(v / totalSources), background: SOURCE_COLOURS[k] || "var(--faint)" } }))),
      h("div", { class: "legend-list" }, Object.entries(d.sources).sort((a, b) => b[1] - a[1]).map(([k, v]) =>
        h("span", {}, h("i", { style: { background: SOURCE_COLOURS[k] || "var(--faint)" } }), `${SOURCE[k] || k} · ${pct(v / totalSources)}`)))),
    h("section", { class: "chart wide" }, h("h3", { text: "Activity by hour" }), h("p", { text: "When you chat, across all days" }),
      h("div", { class: "heat" }, d.hours.map((n, hr) => h("i", { title: `${hr}:00 · ${n} messages`, style: { opacity: n ? 0.15 + 0.85 * (n / maxHour) : 0.06 } }))),
      h("div", { class: "heat-labels" }, ["00", "06", "12", "18", "23"].map(t => h("span", { text: t })))));
}
function sparkline(values) {
  if (values.length < 2) return h("p", { class: "none", text: "Send a few more messages to draw a trend." });
  const W = 600, H = 150, L = 30, R = 10, T = 12, B = 12;
  const x = i => L + (i / (values.length - 1)) * (W - L - R);
  const y = v => T + (1 - (v + 1) / 2) * (H - T - B);
  const pts = values.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
  const last = values.length - 1;
  return s("svg", { viewBox: `0 0 ${W} ${H}`, preserveAspectRatio: "none", role: "img", "aria-label": `Mood trend, latest ${values[last].toFixed(2)}` },
    [1, -1].map(v => s("line", { class: "grid", x1: L, x2: W - R, y1: y(v), y2: y(v) })),
    s("line", { class: "zero", x1: L, x2: W - R, y1: y(0), y2: y(0) }),
    s("text", { x: 2, y: y(1) + 4 }, "+1"), s("text", { x: 8, y: y(0) + 4 }, "0"), s("text", { x: 4, y: y(-1) + 4 }, "−1"),
    s("polygon", { class: "area", points: `${x(0)},${y(0)} ${pts} ${x(last)},${y(0)}` }),
    s("polyline", { class: "line", points: pts }),
    s("circle", { class: "end", cx: x(last), cy: y(values[last]), r: 5 }));
}
$("#refreshStats").addEventListener("click", loadInsights);

// ------------------------------------------------------------------ voice input
function setupMic() {
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SR) return;
  const mic = $("#micBtn");
  mic.hidden = false;
  let rec = null;
  mic.onclick = () => {
    if (rec) { rec.stop(); return; }
    rec = new SR();
    rec.lang = "en-IN"; rec.interimResults = true;
    mic.classList.add("listening");
    rec.onresult = e => {
      const text = [...e.results].map(r => r[0].transcript).join("");
      $("#box").value = text;
      if (e.results[e.results.length - 1].isFinal) send(text);
    };
    rec.onerror = e => toast(e.error === "not-allowed" ? "Microphone access was blocked." : `Voice input stopped: ${e.error}.`);
    rec.onend = () => { mic.classList.remove("listening"); rec = null; };
    rec.start();
  };
}

// ------------------------------------------------------------------ wiring
const box = $("#box");
$("#composer").addEventListener("submit", e => {
  e.preventDefault();
  const v = box.value.trim();
  if (!$("#palette").hidden && $("#palette")._matches?.length) { runCommand($("#palette")._matches[paletteIndex][0] + (v.includes(" ") ? v.slice(v.indexOf(" ")) : "")); return; }
  if (v.startsWith("/")) { runCommand(v); return; }
  send(v);
});
box.addEventListener("input", () => {
  const v = box.value;
  if (v.startsWith("/")) { paletteIndex = 0; openPalette(v); } else closePalette();
  liveIntent(v.trim());
});
box.addEventListener("keydown", e => {
  const pal = $("#palette");
  if (!pal.hidden && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
    e.preventDefault();
    const n = pal._matches.length;
    paletteIndex = (paletteIndex + (e.key === "ArrowDown" ? 1 : n - 1)) % n;
    openPalette(box.value);
  } else if (e.key === "Escape") closePalette();
  else if (e.key === "Tab" && !pal.hidden) { e.preventDefault(); box.value = pal._matches[paletteIndex][0] + " "; closePalette(); }
  else if (e.key === "ArrowUp" && !box.value && state.typedHistory.length) { e.preventDefault(); box.value = state.typedHistory.at(-1); }
});
document.addEventListener("keydown", e => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); newChat(); }
  else if (e.key === "/" && document.activeElement === document.body) { e.preventDefault(); box.focus(); box.value = "/"; openPalette("/"); }
  else if (e.key === "Escape") { closeRail(); if (matchMedia("(max-width: 1240px)").matches) openBrain(false); $("#exportMenu").hidden = true; }
});
$$(".tabs button").forEach(b => b.addEventListener("click", () => setView(b.dataset.view)));
$("#newChat").addEventListener("click", newChat);
$("#historySearch").addEventListener("input", renderHistory);
$("#themeBtn").addEventListener("click", toggleTheme);
$("#voiceBtn").addEventListener("click", () => {
  state.speak = !state.speak; store.set("speak", state.speak);
  $("#voiceBtn").setAttribute("aria-pressed", String(state.speak));
  if (!state.speak && "speechSynthesis" in window) speechSynthesis.cancel();
  toast(state.speak ? "Pico will read replies aloud." : "Reading aloud is off.");
});
$("#motionBtn").addEventListener("click", () => {
  state.motion = !state.motion; store.set("motion", state.motion);
  app.classList.toggle("calm", !state.motion);
  $("#motionBtn").setAttribute("aria-pressed", String(state.motion));
});
$("#exportBtn").addEventListener("click", e => {
  e.stopPropagation();
  const menu = $("#exportMenu"); menu.hidden = !menu.hidden;
  $("#exportBtn").setAttribute("aria-expanded", String(!menu.hidden));
});
$$("#exportMenu button").forEach(b => b.addEventListener("click", () => { exportChat(b.dataset.export); $("#exportMenu").hidden = true; }));
document.addEventListener("click", () => { $("#exportMenu").hidden = true; });
$("#inspectBtn").addEventListener("click", () => {
  const narrow = matchMedia("(max-width: 1240px)").matches;
  openBrain(narrow ? !app.classList.contains("brain-open") : app.classList.contains("brain-closed"));
});
$("#closeBrain").addEventListener("click", () => openBrain(false));
$("#openRail").addEventListener("click", openRail);
$$("[data-open-rail]").forEach(b => b.addEventListener("click", openRail));
$("#closeRail").addEventListener("click", closeRail);
$("#scrim").addEventListener("click", () => { closeRail(); openBrain(false); $("#scrim").hidden = true; });

async function boot() {
  applyTheme(store.get("theme"));
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => applyTheme(store.get("theme")));
  app.classList.toggle("calm", !state.motion);
  $("#motionBtn").setAttribute("aria-pressed", String(state.motion));
  $("#voiceBtn").setAttribute("aria-pressed", String(state.speak));
  buildPipeline();
  setupMic();
  if (matchMedia("(max-width: 1240px)").matches) $("#inspectBtn").setAttribute("aria-expanded", "false");
  try {
    const boot = await api("/api/bootstrap");
    Object.assign(state, { personas: boot.personas, catalog: boot.catalog, sessions: boot.sessions, rules: boot.rules, profile: boot.profile });
  } catch (e) {
    $("#dbStatus").classList.add("off");
    toast("Can't reach the Pico server. Start it with: python app.py");
  }
  renderPersonas();
  applyPersona("pico");
  refreshRules();
  regexPlayground();
  for (const t of store.get("timers", [])) if (t.end > Date.now()) addTimer(t.seconds, t.label, t.end, t.id);
  newChat();
}
boot();
