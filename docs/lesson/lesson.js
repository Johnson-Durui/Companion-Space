// Plays the recorded lessons of the public page. Everything shown comes from docs/lessons/<name>/replay.json.
import { drawSketch, parseSketch, SKETCH_LETTER, sketchNotes } from "./sketch-draw.js";

const LESSONS = {
  refraction: { tutor: "luzhixing", tutorName: "陆知行" },
  "conditional-probability": { tutor: "shenyan", tutorName: "沈砚" },
  "carving-the-boat": { tutor: "qingheng", tutorName: "青衡" },
};
const ORDER = Object.keys(LESSONS);
const MOVES = {
  OPEN: "先猜一猜", TAKE_UP: "接住这句话", EXPLAIN: "画图讲", REEXPLAIN: "换个讲法", EXAMPLE: "举个例子",
  ANSWER_QUESTION: "回答追问", CHECK: "换一题试试", PROBE: "追问理由", FEEDBACK_CORRECT: "说清为什么",
  FEEDBACK_WRONG: "哪里错了", STUDENT_SUMMARY: "学生来讲", WRAP: "收尾",
};
const MOODS = new Set(["caring", "cheerful", "curious", "playful"]);
const SPEEDS = [1, 1.5, 2];
const $ = (id) => document.getElementById(id);
const calm = globalThis.matchMedia?.("(prefers-reduced-motion: reduce)") ?? { matches: false };

/** Builds an element; text is always set as text. */
function el(tag, props = {}, ...children) {
  const node = tag.startsWith("svg:") ? document.createElementNS("http://www.w3.org/2000/svg", tag.slice(4)) : document.createElement(tag);
  for (const [name, value] of Object.entries(props)) {
    if (value === undefined || value === null || (value === false && !name.startsWith("aria-"))) continue;
    if (name === "text") node.textContent = value;
    else if (name.startsWith("on")) node.addEventListener(name.slice(2), value);
    else if (name.startsWith("aria-")) node.setAttribute(name, String(value));
    else node.setAttribute(name, value === true ? "" : value);
  }
  node.append(...children.filter((child) => child !== null && child !== undefined));
  return node;
}

/** Text with $formulas$, which were turned into MathML when the page was published. */
function rich(text, math) {
  const parts = document.createDocumentFragment();
  for (const [index, part] of String(text).split(/\$([^$\n]+)\$/).entries()) {
    if (index % 2 === 0) { if (part) parts.append(part); continue; }
    const holder = document.createElement("template");
    holder.innerHTML = math[part] ?? "";
    const formula = holder.content.querySelector("math");
    parts.append(formula ?? part);
  }
  return parts;
}

/** The picture that fits a cue. The stern one is only for looking at the board. */
function moodOf(cue) {
  if (cue.pose === "thinking") return "thinking";
  if (cue.oneshot === "praise" || cue.action === "praise_thumbs_up") return "praise";
  if (cue.emotion === "focused") return cue.pose === "board_guiding" ? "focused" : "curious";
  return cue.emotion === "warm" ? "cheerful" : MOODS.has(cue.emotion) ? cue.emotion : "curious";
}

const current = (node, on) => { if (on) node.setAttribute("aria-current", "step"); else node.removeAttribute("aria-current"); };

/** One lesson as a list of moments. A moment is one spoken line, with everything that is visible while it is said. */
export function momentsOf(replay) {
  const moments = [];
  let blocks = [];
  let state = { gen: 0, move: "", shown: "", pointed: "", mood: "cheerful", belief: "holds", slip: 0, fresh: "" };
  const item = {};
  for (const { type, data } of replay.events) if (type === "ask" && data.widget) item[data.item_id] = data.widget;
  let waiting = null;
  for (const { type, data, gen } of replay.events) {
    if (type === "beat.start") {
      state = { ...state, gen, move: data.move, slip: 0 };
      waiting = data.move === "CHECK" ? { id: data.item_id, ...item[data.item_id] } : null;
    } else if (type === "cue") {
      state = { ...state, mood: moodOf(data) };
    } else if (type === "board" && data.op === "append") {
      blocks = blocks.map((block) => (block.id === data.target ? { ...block, content: `${block.content}\n${data.content}` } : block));
      state = { ...state, shown: data.target, pointed: `${data.target}.last` };
    } else if (type === "board") {
      blocks = [...blocks.filter((block) => block.id !== data.id), data];
      state = { ...state, shown: data.id, pointed: "", fresh: data.id };
    } else if (type === "point" || type === "mark") {
      state = { ...state, shown: data.target.split(".")[0], pointed: data.target.includes(".") ? data.target : state.pointed };
    } else if (type === "slide_step") {
      state = { ...state, slip: data.bullet };
    } else if (type === "judge") {
      blocks = blocks.map((block) => (block.id === `ask-${data.item_id}` ? { ...block, verdict: data.verdict } : block));
    } else if (type === "say") {
      if (waiting?.stem && plain(waiting.stem).includes(data.text.slice(0, 4))) {
        blocks = [...blocks, { id: `ask-${waiting.id}`, type: "question", title: "换一题试试", widget: waiting }];
        state = { ...state, shown: `ask-${waiting.id}`, pointed: "", fresh: `ask-${waiting.id}` };
        waiting = null;
      }
      moments.push({ ...state, who: "tutor", text: data.text, blocks });
      state = { ...state, fresh: "", slip: 0 };
    } else if (type === "student") {
      state = { ...state, belief: data.belief };
      if (data.chose) {
        blocks = blocks.map((block) => (block.type === "question" && !block.chose ? { ...block, chose: data.chose } : block));
      }
      moments.push({ ...state, who: "student", text: data.text, thinks: data.thinks, chose: data.chose, blocks, mood: "curious" });
    }
  }
  return moments;
}

const plain = (text) => text.replaceAll("$", "");

function pageSheet(lesson, marks, focus) {
  const { page } = lesson.replay;
  const slide = lesson.slide;
  const sheet = el("div", { class: "sheet" });
  const paper = el("div", { class: "paper" });
  const picture = el("img", { src: `lessons/${lesson.id}/page.jpg`, alt: `课本那一页：${page.title}` });
  paper.append(picture);
  for (const number of marks) {
    const box = slide.bullets[number - 1]?.bbox;
    if (!box) continue;
    const [left, top, right, bottom] = box;
    paper.append(el("mark", {
      style: `left:${left * 100 - 0.6}%;top:${top * 100 - 0.25}%;width:${(right - left) * 100 + 1.2}%;height:${(bottom - top) * 100 + 0.5}%`,
    }));
  }
  sheet.append(paper);
  const place = () => {
    const box = slide.bullets[focus - 1]?.bbox;
    if (!box || !paper.clientHeight) return;
    // The passage stands at the lower edge, because the figure it talks about is usually above it.
    const [top, bottom] = [box[1] * paper.clientHeight - 14, box[3] * paper.clientHeight + 14 - sheet.clientHeight];
    paper.style.transform = `translateY(${-Math.max(0, Math.min(paper.clientHeight - sheet.clientHeight, top, bottom))}px)`;
  };
  picture.addEventListener("load", place);
  new ResizeObserver(place).observe(sheet);
  return sheet;
}

function sketch(block, pointed, animate) {
  const spec = parseSketch(block.content);
  const drawing = drawSketch(spec);
  const notes = sketchNotes(spec);
  const svg = el("svg:svg", { viewBox: drawing.view.join(" "), role: "img", "aria-label": spec.alt });
  const firstOf = {};
  for (const { step, order } of [...drawing.fills, ...drawing.paths, ...drawing.dots, ...drawing.labels]) {
    firstOf[step] = Math.min(order, firstOf[step] ?? order);
  }
  const when = ({ step, order }, late = 0) => (animate
    ? `animation-delay:${(step - 1) * 900 + (order - firstOf[step]) * 170 + late}ms` : undefined);
  const lit = (step) => (pointed ? (pointed === step ? "yes" : "no") : undefined);
  for (const fill of drawing.fills) {
    svg.append(el("svg:path", { d: fill.d, class: "fill", "data-color": fill.color, "data-lit": lit(fill.step), style: when(fill) }));
  }
  for (const path of drawing.paths) {
    svg.append(el("svg:path", {
      d: path.d, class: "stroke", "data-color": path.color, "data-lit": lit(path.step), "data-dashed": path.dashed,
      pathLength: path.dashed ? undefined : 1, style: when(path),
    }));
  }
  for (const dot of drawing.dots) {
    svg.append(el("svg:circle", { cx: dot.at[0], cy: dot.at[1], r: 1.05, class: "dot", "data-color": dot.color, "data-lit": lit(dot.step), style: when(dot) }));
  }
  for (const label of drawing.labels) {
    svg.append(el("svg:text", {
      x: label.at[0], y: label.at[1], "text-anchor": label.anchor, "font-size": SKETCH_LETTER, class: "label",
      "data-color": label.color, "data-lit": lit(label.step), style: when(label, 220), text: label.text,
    }));
  }
  const list = el("ol", {}, ...notes.map((note, index) => el("li", {
    "data-lit": lit(index + 1), style: animate ? `animation-delay:${index * 900}ms` : undefined, text: note,
  })));
  return el("div", { class: "sketch", "data-animate": animate }, svg, list);
}

function question(block, math) {
  const chosen = new Set(block.chose ?? []);
  return el("div", { class: "question" },
    el("p", {}, rich(block.widget.stem, math)),
    el("ul", {}, ...block.widget.options.map(({ key, text }) => el("li", {
      "data-chosen": chosen.has(key), "data-verdict": chosen.has(key) ? block.verdict : undefined,
    }, el("i", { text: key }), el("span", {}, rich(text, math))))));
}

function blockView(lesson, moment, block, animate) {
  const step = moment.pointed.startsWith(`${block.id}.`) ? moment.pointed.slice(block.id.length + 1) : "";
  if (block.type === "slide") {
    return pageSheet(lesson, lesson.replay.page.marked, Number(step) || lesson.replay.page.marked[0]);
  }
  if (block.type === "sketch") return sketch(block, Number(step), animate);
  if (block.type === "question") return question(block, lesson.math);
  const lines = block.content.split("\n").filter(Boolean);
  if (block.type === "steps" || lines.length > 1) {
    const pointed = step === "last" ? lines.length : Number(step);
    return el("ol", { class: "lines", "data-animate": animate }, ...lines.map((line, index) => el("li", {
      "data-lit": pointed ? (pointed === index + 1 ? "yes" : "no") : undefined, style: animate ? `animation-delay:${index * 420}ms` : undefined,
    }, el("span", {}, rich(line, lesson.math)))));
  }
  return el("blockquote", {}, rich(block.content, lesson.math));
}

function closing(lesson) {
  const { replay } = lesson;
  const [card] = replay.tomorrow;
  const next = ORDER[(ORDER.indexOf(lesson.id) + 1) % ORDER.length];
  return el("div", { class: "closing" },
    el("dl", {},
      el("dt", { text: `${replay.student.name}原来以为` }), el("dd", { text: replay.recap.believed.replace(/^以为/, "").replace(/。$/, "") }),
      el("dt", { text: `最后，${replay.student.name}自己说` }), el("dd", { class: "own", text: replay.recap.own_words })),
    card ? el("details", {}, el("summary", {}, el("span", { text: "留给明天的一道题" }), rich(card.front, lesson.math)), el("p", {}, rich(card.back, lesson.math))) : null,
    el("p", { class: "closing-links" },
      el("button", { type: "button", onclick: () => choose(next, { play: true }), text: "看下一堂" }),
      el("a", { href: "#try", text: "讲我自己的那一页" })));
}

function knowledge(lesson, gen) {
  const knew = lesson.replay.knew[gen] ?? {};
  const { name } = lesson.replay.student;
  const list = el("dl");
  const add = (title, value) => {
    const all = (Array.isArray(value) ? value : [value]).filter(Boolean);
    if (all.length) list.append(el("dt", { text: title }), ...all.map((entry) => el("dd", {}, rich(entry, lesson.math))));
  };
  add(`${name}问的`, knew.asked);
  add(`${name}标出的那段`, knew.marked);
  add("这里多半缺的一步", knew.probably_missing);
  add("这一页常见的误会", knew.often_believed);
  add(`${name}刚说过的话`, knew.said);
  add(`${name}答过的题`, Object.entries(knew.answers ?? {}).map(([stem, verdict]) => `${verdict === "correct" ? "答对" : "没答对"}：${stem}`));
  add("以前没懂的地方", knew.held_wrongly_before);
  add("老师自己拿不准的", knew.doubts);
  return el("div", {}, el("h3", { text: "老师此刻知道什么" }), list,
    el("p", { text: `没有别的了。${name}带来的那个误会，老师这里没有写。` }));
}

const state = { id: "", at: -1, playing: false, speed: 1, timer: 0, lesson: null, knows: false };
const loaded = new Map();

function load(id) {
  if (!loaded.has(id)) {
    const read = (file) => fetch(`lessons/${id}/${file}.json`).then((answer) => {
      if (!answer.ok) throw new Error(`${file}: ${answer.status}`);
      return answer.json();
    });
    loaded.set(id, Promise.all([read("replay"), read("math"), read("reading")]).then(([replay, math, reading]) => ({
      id, replay, math, reading, ...LESSONS[id], moments: momentsOf(replay),
      slide: JSON.parse(replay.events.find((event) => event.data.type === "slide").data.content),
    })));
  }
  return loaded.get(id);
}

function duration(moment, fresh) {
  const letters = moment.text.length;
  const time = moment.who === "student" ? 1500 + letters * 175 + (letters ? 0 : moment.thinks.length * 90) : 900 + letters * 185;
  return Math.max(time, fresh ? 3200 : 1700) / state.speed;
}

function schedule() {
  clearTimeout(state.timer);
  const { lesson, at, playing } = state;
  if (!playing || !lesson) return;
  const moment = lesson.moments[at];
  state.timer = setTimeout(() => {
    if (state.at + 1 >= lesson.moments.length) finish(); else show(state.at + 1);
  }, moment ? duration(moment, moment.fresh) : 300);
}

function setPlaying(playing) {
  state.playing = playing;
  paintButton();
  $("words").setAttribute("aria-live", playing ? "off" : "polite");
  schedule();
}

function paintButton() {
  const { at, playing, lesson } = state;
  $("play").dataset.playing = playing;
  $("play").lastElementChild.textContent = playing ? "暂停" : at < 0 ? "开始上课" : at >= (lesson?.moments.length ?? 0) ? "再看一遍" : "继续";
}

function paintWords(moment) {
  const { lesson } = state;
  const words = $("words");
  $("stage").dataset.who = moment.who;
  if (moment.who === "tutor") {
    words.replaceChildren(el("p", { class: "says", text: moment.text }));
    return;
  }
  const { name } = lesson.replay.student;
  words.replaceChildren(moment.text
    ? el("p", { class: "slip" }, el("b", { text: name }), rich(moment.text, lesson.math))
    : el("p", { class: "slip quiet" }, el("b", { text: name }), `没有说话。心里想：${moment.thinks}`));
}

function paintBoard(moment, before) {
  const { lesson } = state;
  const block = moment.blocks.find((entry) => entry.id === moment.shown);
  const same = before && before.shown === moment.shown && before.pointed === moment.pointed
    && before.blocks.find((entry) => entry.id === before.shown) === block && !moment.fresh;
  if (!same && block) {
    const animate = Boolean(moment.fresh) && !calm.matches;
    const view = blockView(lesson, moment, block, animate);
    if (!before || before.shown !== moment.shown) view.classList.add("arrives");
    $("board").replaceChildren(view);
    $("board-title").replaceChildren(rich(block.type === "slide" ? `课本：${lesson.replay.page.title}` : block.title ?? "", lesson.math));
  }
  const passage = moment.slip && block?.type !== "slide" ? lesson.replay.page.passages.find(({ number }) => number === moment.slip) : null;
  $("board").querySelector(".quote")?.remove();
  if (passage) $("board").append(el("p", { class: "quote" }, el("span", { text: "课本" }), passage.text));
  $("leaves").replaceChildren(...moment.blocks.map((entry, index) => el("button", {
    type: "button", "aria-pressed": entry.id === moment.shown, "aria-label": `第 ${index + 1} 页板书：${plain(entry.title ?? "课本")}`,
    title: plain(entry.title ?? "课本"), text: index + 1,
    onclick: () => { setPlaying(false); paintBoard({ ...moment, shown: entry.id, pointed: "", fresh: "", slip: 0 }, null); },
  })));
}

function paintAround(moment) {
  const { lesson } = state;
  const picture = $("tutor-picture");
  const wanted = `lesson/tutors/${lesson.tutor}-${moment?.mood ?? "cheerful"}.webp`;
  if (!picture.src.endsWith(wanted)) picture.src = wanted;
  const belief = moment?.belief ?? "holds";
  for (const entry of $("meter").children) current(entry, entry.dataset.is === belief);
  $("meter").dataset.belief = belief;
  for (const part of $("track").children) {
    const [first, last] = [Number(part.dataset.first), Number(part.dataset.last)];
    part.style.setProperty("--done", String(Math.max(0, Math.min(1, (state.at - first + 1) / (last - first + 1)))));
    current(part, state.at >= first && state.at <= last);
  }
  if (state.knows) $("knows").replaceChildren(knowledge(lesson, moment?.gen ?? 1));
  for (const line of $("transcript").querySelectorAll("[data-at]")) current(line, Number(line.dataset.at) === state.at);
  $("back").disabled = state.at <= 0;
  $("next").disabled = state.at >= lesson.moments.length;
}

function show(at) {
  const { lesson } = state;
  const before = state.lesson.moments[state.at];
  state.at = Math.max(0, Math.min(at, lesson.moments.length - 1));
  const moment = lesson.moments[state.at];
  $("stage").dataset.state = "playing";
  paintBoard(moment, before && Math.abs(at - lesson.moments.indexOf(before)) === 1 ? before : null);
  paintWords(moment);
  paintAround(moment);
  paintButton();
  schedule();
}

function finish() {
  const { lesson } = state;
  state.at = lesson.moments.length;
  $("stage").dataset.state = "done";
  $("board-title").textContent = "这堂课留下的";
  $("board").replaceChildren(closing(lesson));
  $("stage").dataset.who = "tutor";
  $("words").replaceChildren(el("p", { class: "says", text: `录于 ${lesson.replay.recorded_at}，模型 ${lesson.replay.model}，当时用了 ${lesson.replay.made.minutes} 分钟。` }));
  paintAround({ belief: "gone", mood: "praise", gen: lesson.moments.at(-1).gen });
  setPlaying(false);
}

function poster() {
  const { lesson } = state;
  const { replay } = lesson;
  state.at = -1;
  $("stage").dataset.state = "ready";
  $("board-title").textContent = `课本：${replay.page.title}`;
  $("leaves").replaceChildren();
  $("board").replaceChildren(pageSheet(lesson, replay.page.marked, replay.page.marked[0]));
  $("stage").dataset.who = "student";
  $("words").replaceChildren(el("p", { class: "slip" }, el("b", { text: replay.student.name }), replay.page.question));
  paintAround(null);
  setPlaying(false);
}

function transcript(lesson) {
  const { name } = lesson.replay.student;
  const parts = [];
  let part = null;
  for (const [index, moment] of lesson.moments.entries()) {
    if (moment.who === "student") {
      part = null;
      parts.push(el("div", { class: "by-student" }, el("b", { text: name }), el("p", {},
        el("button", { type: "button", "data-at": index, onclick: () => jump(index) }, moment.text ? rich(moment.text, lesson.math) : "（没有说话）"),
        el("small", { text: `心里想：${moment.thinks}` }))));
      continue;
    }
    if (!part || part.gen !== moment.gen) {
      const text = el("p");
      parts.push(el("div", { class: "by-tutor" }, el("b", { text: lesson.tutorName }), text));
      part = { gen: moment.gen, text };
    }
    part.text.append(el("button", { type: "button", "data-at": index, onclick: () => jump(index), text: moment.text }));
  }
  return parts;
}

function track(lesson) {
  const beats = [];
  for (const [index, { gen, move, who }] of lesson.moments.entries()) {
    const beat = beats.at(-1);
    if (beat?.gen === gen) { beat.last = index; continue; }
    beats.push({ gen, move, who, first: index, last: index });
  }
  return beats.map(({ move, first, last }) => el("button", {
    type: "button", "data-first": first, "data-last": last, style: `flex-grow:${last - first + 1}`, title: MOVES[move] ?? "",
    "aria-label": `跳到：${MOVES[move] ?? move}`, onclick: () => jump(first),
  }, el("span", { text: MOVES[move] ?? "" })));
}

function jump(at) {
  show(at);
  if (matchMedia("(max-width: 800px)").matches || $("whole").open) $("stage").scrollIntoView({ block: "start", behavior: calm.matches ? "auto" : "smooth" });
}

function reading(lessons) {
  const row = ({ id, reading, replay }) => {
    const { facts, teaching } = reading;
    const lines = [
      ["误会找到了吗", teaching.found.yes ? `找到了，在这一句：「${teaching.found.quote.replace(/[，。]$/, "")}」` : "没有找到"],
      ["讲错了什么", facts.errors.length ? facts.errors.map(({ quote }) => quote).join("；") : `核对了 ${facts.checked} 句，没有发现错误${facts.doubts.length ? `，有 ${facts.doubts.length} 处拿不准` : ""}`],
      ["答案有没有提前说漏", teaching.gave_away.length ? teaching.gave_away.map(({ why }) => why).join("") : "没有"],
      ["最不满意的一点", teaching.weakest],
    ];
    return el("article", {}, el("h3", {}, el("a", { href: `#${id}`, text: replay.title })),
      el("dl", {}, ...lines.flatMap(([title, text]) => [el("dt", { text: title }), el("dd", { text })])));
  };
  return lessons.map(row);
}

async function choose(id, { play = false, at = -1 } = {}) {
  clearTimeout(state.timer);
  state.playing = false;
  for (const tab of document.querySelectorAll("[data-lesson]")) {
    const selected = tab.dataset.lesson === id;
    tab.setAttribute("aria-selected", String(selected));
    tab.tabIndex = selected ? 0 : -1;
  }
  $("stage").setAttribute("aria-labelledby", `tab-${id}`);
  let lesson;
  try {
    lesson = await load(id);
  } catch {
    $("words").replaceChildren(el("p", { class: "says", text: "这堂课没有打开，请刷新页面再试一次。" }));
    return;
  }
  Object.assign(state, { id, lesson, at: -1 });
  const { student, recap } = lesson.replay;
  $("belief-who").textContent = `${student.name}带来的误会，老师事先不知道`;
  $("belief-text").textContent = recap.believed.replace(/^以为/, "").replace(/。$/, "");
  $("tutor-name").textContent = `${lesson.tutorName}老师`;
  $("tutor-picture").alt = `${lesson.tutorName}老师`;
  $("begin-time").textContent = `约 ${Math.round(lesson.moments.reduce((sum, moment) => sum + duration(moment, moment.fresh), 0) * state.speed / 60_000)} 分钟`;
  $("track").replaceChildren(...track(lesson));
  $("transcript").replaceChildren(...transcript(lesson));
  if (at >= 0) show(at); else poster();
  if (play) { show(0); setPlaying(true); }
}

function start() {
  const ids = (hash) => {
    const [id, step] = decodeURIComponent(hash.slice(1)).split("/");
    return ORDER.includes(id) ? { id, step: Number(step) || 0 } : null;
  };
  const open = async (wanted) => {
    await choose(wanted.id);
    const first = state.lesson?.moments.findIndex(({ gen }) => gen === wanted.step) ?? -1;
    if (first >= 0) show(first);
  };
  for (const tab of document.querySelectorAll("[data-lesson]")) {
    tab.addEventListener("click", () => { history.replaceState(null, "", `#${tab.dataset.lesson}`); void choose(tab.dataset.lesson); });
    tab.addEventListener("keydown", (event) => {
      const offset = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[event.key];
      if (!offset) return;
      event.preventDefault();
      const other = ORDER[(ORDER.indexOf(tab.dataset.lesson) + offset + ORDER.length) % ORDER.length];
      $(`tab-${other}`).focus();
      void choose(other);
    });
  }
  const play = () => {
    if (!state.lesson) return;
    if (state.playing) { setPlaying(false); return; }
    if (state.at < 0 || state.at >= state.lesson.moments.length) show(0);
    setPlaying(true);
  };
  $("play").addEventListener("click", play);
  $("begin").addEventListener("click", play);
  $("next").addEventListener("click", () => {
    if (!state.lesson) return;
    if (state.at + 1 >= state.lesson.moments.length) finish(); else show(state.at + 1);
  });
  $("back").addEventListener("click", () => state.lesson && show(state.at - 1));
  $("speed").addEventListener("click", () => {
    state.speed = SPEEDS[(SPEEDS.indexOf(state.speed) + 1) % SPEEDS.length];
    $("speed").textContent = `${state.speed}×`;
    schedule();
  });
  $("ask-knows").addEventListener("click", () => {
    state.knows = !state.knows;
    $("knows").hidden = !state.knows;
    $("stage").toggleAttribute("data-knows", state.knows);
    $("ask-knows").setAttribute("aria-expanded", String(state.knows));
    if (state.knows && state.lesson) $("knows").replaceChildren(knowledge(state.lesson, state.lesson.moments[state.at]?.gen ?? 1));
  });
  document.addEventListener("keydown", (event) => {
    if (event.target.closest?.("a, button, summary, input, [role=tab]") || event.ctrlKey || event.metaKey || event.altKey) return;
    if (event.key === " ") { event.preventDefault(); $("play").click(); }
    if (event.key === "ArrowRight") $("next").click();
    if (event.key === "ArrowLeft") $("back").click();
  });
  addEventListener("hashchange", () => { const wanted = ids(location.hash); if (wanted) void open(wanted); });
  void open(ids(location.hash) ?? { id: ORDER[0], step: 0 }).then(async () => {
    const lessons = await Promise.allSettled(ORDER.map(load));
    $("reading").replaceChildren(...reading(lessons.flatMap(({ value }) => value ?? [])));
  });
}

if (typeof document !== "undefined" && document.getElementById("stage")) start();
