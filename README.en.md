<div align="center">

# Companion Space

**Just One API Key — or Your Local Subscription (Antigravity / Codex / Claude Code / Gemini CLI / Copilot CLI / Ollama) — Ready Out of the Box**

A local-first, video-call style anime AI 1-on-1 tutor. Drop in your textbooks, PPTX slides, notes, and past exams to get a **source-linked course map, AI slide preparation & no-PPT teaching deck generation, 5 verified interactive classroom mini-games, 16 built-in tutors (4 upgraded 720p Flow HD lip-synced anime tutors + 8 576p animated tutors + 4 Apache-2.0 layered puppets), an interactive parameterized blackboard, a dual-loop Solve Studio, an immersive Material Reader, block-based Notes, 7-track specialty drills, dual Online/Offline mode, and FSRS spaced review** right on your own computer.

[简体中文](README.md) · [English](README.en.md) · [🚀 Live 40-Min Robotics Lesson Demo](https://johnson-durui.github.io/Companion-Space/) · [One Key or Local Sub](#one-api-key--or-local-subscription--ready-out-of-the-box) · [16 Built-In Tutors](#sixteen-built-in-tutors-4-flow-hd-720p--8-576p--4-layered-puppets) · [Study Studio (Phases 1–4)](#advanced-study-studio-deeptutor-inspired--phases-14) · [Mobile Edition](#mobile-edition-same-wi-fi-qr-connect--pwa-install) · [Quick Start](#quick-start) · [Changelog](CHANGELOG.md) · [Privacy & Data](docs/privacy-and-data.md) · [Asset Licenses](assets/avatars/LICENSES.md) · [Contributing](CONTRIBUTING.md)

[![Live Demo](https://img.shields.io/badge/Live_Demo-40--Min_Robotics_Intro_Lesson-c4497a.svg)](https://johnson-durui.github.io/Companion-Space/)
[![CI](https://github.com/Johnson-Durui/Companion-Space/actions/workflows/ci.yml/badge.svg)](https://github.com/Johnson-Durui/Companion-Space/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/Johnson-Durui/Companion-Space?label=release)](https://github.com/Johnson-Durui/Companion-Space/releases)
[![One-Key / Local Sub](https://img.shields.io/badge/Setup-1_API_Key_or_Local_Subscription-0d9488.svg)](#one-api-key--or-local-subscription--ready-out-of-the-box)
[![16 Tutors](https://img.shields.io/badge/Avatars-16_Tutors_·_4_Flow_HD_720p_+_8_576p_+_4_Puppets-3f66d8.svg)](#sixteen-built-in-tutors-4-flow-hd-720p--8-576p--4-layered-puppets)
[![Mobile PWA](https://img.shields.io/badge/Mobile-Same_Wi--Fi_QR_·_PWA-2563eb.svg)](#mobile-edition-same-wi-fi-qr-connect--pwa-install)
[![License](https://img.shields.io/badge/License-Apache--2.0-1f7a6e.svg)](LICENSE)
[![Local-First](https://img.shields.io/badge/Local--First-127.0.0.1-17625a.svg)](#privacy-security--guardrails)

</div>

<p align="center">
  <img src="docs/images/hero-demo.webp" alt="Companion Space live walkthrough: One API Key / Local Subscription wizard -> 16 animated tutors -> Zero-scroll classroom with interactive parameterized math plots -> Solve Studio, Material Reader, Block Notes & Auditable Memory" width="960" />
</p>
<p align="center">
  🚀 <strong>Try the Zero-Backend Interactive Classroom Live (GitHub Pages)</strong>:
  <a href="https://johnson-durui.github.io/Companion-Space/"><strong>Grade-1 Robotics Intro Lesson · 40-Min Interactive Experience (3-Min Express Mode + 4 Flow HD Tutors)</strong></a>
  &nbsp;·&nbsp;
  🎬 <strong>v1.0.0 Walkthrough Video</strong>:
  <a href="https://github.com/Johnson-Durui/Companion-Space/releases/download/v1.0.0/Companion-Space-v1.0.0-demo.mp4"><strong>Companion-Space-v1.0.0-demo.mp4</strong></a>
</p>
<p align="center">
  <sub>Try the full 40-minute robotics lesson right in your browser with zero setup — or launch Companion Space locally to study from your own textbooks and exams in Online or Complete Offline mode.</sub>
</p>

---

## 🚀 Live Interactive Experience: 40-Minute Grade-1 Robotics Intro Lesson

Experience a full 40-minute AI-tutored introductory robotics classroom directly in your browser with **zero backend and zero API keys**:

- **Live URL**: [**https://johnson-durui.github.io/Companion-Space/**](https://johnson-durui.github.io/Companion-Space/) (self-contained static bundle under [`docs/demo/`](docs/demo/index.html); also runs offline via any local static HTTP server over `docs/`).
- **Dual Mode & 15-Chapter Timeline**: Switch seamlessly between **40-Minute Full Classroom** (4 modules, 15 interactive chapters, timeline scrubber) and **3-Minute Express Highlights** (6 curated stops).
- **4 Switchable Flow HD Tutors with Live Lip-Sync**: Switch live between **Chutang (初棠), Xuechuan (雪川), Lanyue (岚玥), and Shenyan (沈砚)** with dynamic theme accents, real-time `<canvas>` viseme compositing, and **98 neural narration audio clips** (with mute, `0.85x–1.5x` speed control, and Web Speech API fallback).
- **Hands-On Interactive Labs**: Includes True/False robot myth cards, a 7-subject weight bar chart, a playable **10×10 Pixel Coloring Lab**, a playable **6×4 Grid Programming Maze (3 levels with obstacle debugging)**, a Future Robot Builder, a 4-question Quick Quiz, a growing Knowledge Tree, an editable Graduation Certificate, and a collapsible Verbatim Teacher Script & Cue Card drawer.
- **Bundled In-App Course Pack**: [`content/courses/robotics-intro-40min/`](content/courses/robotics-intro-40min/README.md) provides the structured `textbook.md`, 16-question `quiz-bank.md`, `cue-card.md`, and `course.json` ready to import into local Companion Space for live 1-on-1 AI tutoring.

---

## One API Key — or Local Subscription — Ready Out of the Box

No juggling separate keys for chat, analysis, verification, vision, speech, and avatars. One connection powers the entire study loop:

| Setup Path | All You Need | What Works Immediately |
| :--- | :--- | :--- |
| **Path A · Local Subscription & Auto-Scanner (0 API Keys)** | An existing local login for **Antigravity** (`agy`), **ChatGPT / Codex** (`codex`), **Claude Code** (`claude`), **Gemini CLI** (`gemini`), **GitHub Copilot CLI** (`copilot`), or local **Ollama / LM Studio / OpenAI-compatible server** | **Zero extra API keys, zero manual base-URL setup** — click **Scan Local AI** in the wizard to auto-detect logins & model lists, bind an independent cross-family `checker` role, and run live tutoring, slide/textbook analysis, verification, and vision immediately. |
| **Path B · One API Key Does It All** | Just **1** LLM API key (built-in presets with a one-click free-tier filter & 3-step key guides for **BigModel GLM, SiliconFlow, DeepSeek, Alibaba DashScope, Volcano Ark, Kimi, OpenRouter, Google Gemini, OpenAI, and Anthropic Claude**) | One key automatically drives live teaching, course analysis, independent answer checking, and image recognition — plus **6 distinct built-in free Edge neural voices, so no second speech model or TTS key is needed**. |
| **Path C · 30-Second Zero-Config Trial** | Nothing at all — just launch the app | Click **Sample Lesson (No Setup Required)** right from the welcome screen to experience the animated tutor, synchronized math board, option-specific feedback, and recap immediately. |

> **Optional speech input without friction**: Listening to tutors and typing work with zero extra setup. When you want voice answers, either reuse SiliconFlow's free transcription endpoint (`SenseVoiceSmall`) or enable local offline **Sherpa-ONNX (SenseVoice)** — raw microphone audio stays strictly in memory.

---

## From Raw Materials to Mastery in Four Steps

Most AI study apps are just scrolling chat windows, while browser-based 3D VRM renderers burn laptop GPUs and still look stiff. **Companion Space** pairs a calm daytime **Study Desk** with an obsidian **1-on-1 Video-Call Classroom**:

| Stage | What You Do | What Companion Space Does |
| :--- | :--- | :--- |
| **1. Grounded Course Setup** | Drop in PDFs, PPTX, DOCX, images, or Markdown (textbooks + past exams) | A 5-step setup wizard extracts chapters & concepts with **exact page citations**, computes exam frequency & score weights, runs a quick 6-topic learner interview + placement check, and builds an **explainable study plan**. |
| **2. Warmup & Video Connect** | Click **Start Lesson** from Today (optionally flip through ≤ 5 due warmup flashcards) | Enters a zero-scroll classroom stage (`<StageShell>`) with a vertical **9:16 27/27 pure-video tutor** (`<TutorVideoBox>`) using 180 ms dual-`<video>` crossfades and zero WebGL GPU overhead. |
| **3. Live Synchronized Stage & Slides** | Follow AI-guided PPT slides or blackboard derivations, interrupt anytime via push-to-talk / VAD, browse slide thumbnails freely, drag plot sliders, or launch a classroom mini-game | Live **PPT slide stepping & bullet spotlighting (`<slide_step>`)**, KaTeX formulas, progressive steps, **declarative parameterized function plots**, Mermaid diagrams, and **5 deterministically graded mini-games** — complete with *"Explain this slide"*, *"lost from this line"*, one-click Save to Notes, and an in-memory transcript drawer (`Shift+T`). |
| **4. Spaced Retention & Memory** | Complete inline checks, daily reviews, timed practice, and Solve Studio questions | Triggers **150 ms micro-reactions** (praise / clap / comfort) on grading, summarizes pre→post mastery gains on recap, schedules **FSRS review cards** & mistake drills, and updates **auditable learning memories** alongside your **projected score** grid. |

---

## PPT Slide Lecturing & 5 Verified Classroom Mini-Games

Turn passive slides or raw textbook chapters into an interruptible, hands-on 1-on-1 classroom:

- **PPTX / Slide-PDF Upload, No-PPT AI Deck Synthesis & `.pptx` Export**:
  - **Structured Slide Ingestion**: Upload `.pptx` or slide PDFs in Course Materials, the Lesson Lobby, or live inside the classroom. Extracts nested group shapes, bullet hierarchies, tables, embedded figures, and speaker notes while rendering deterministic 16:9 `1280px` page previews locally with Pillow (zero LibreOffice / COM dependencies).
  - **AI Slide Preparation & No-PPT Deck Generation**: Analyzes uploaded decks into per-slide teaching scripts, takeaways, misconception callouts, and `ItemVerifier`-checked questions — or, **when you have no PPT at all, synthesizes a grounded 5–12 slide teaching deck directly from your course materials and exports standard 16:9 `.pptx` files in one click**.
  - **Live Synchronized `<SlideDeckStage>`**: The tutor advances slides and spotlights individual bullets or regions in real time via `<slide_step>` tags while speaking. Learners can freely browse thumbnails, click **Explain This Slide** or **Ask on This Slide**, toggle card vs. original-page image views, and switch seamlessly between **Slide Focus / Slide + Board / Derivation Board** modes.
- **5 Deterministically Graded Classroom Mini-Games (Zero `eval` · Zero Answer Leakage)**:
  - Ships five subject-agnostic mechanics — **Concept Match (`concept_match`)**, **Sequence Order (`sequence_order`)**, **Bucket Sort (`bucket_sort`)**, **Spot the Error (`spot_error`)**, and **Speed Blitz (`speed_blitz`)** — with full touch and keyboard controls (`1–9`, `A–F`, `Enter`, `Backspace`).
  - **Verified Sources Only**: Assembles games in `< 10 ms` with zero LLM calls from verified `item_bank` items (scoped to the active KP or `(deck_id, slide_no)` with non-identity shuffling), or runs 2-pass blind `MinigameVerifier` checks when generating new candidates; reference answers never enter `public_spec`.
  - **150 ms Embodied Feedback & Honest BKT/FSRS Loop**: Pure-Python `grade_minigame` scoring triggers instant tutor reactions, combo bursts, and WebAudio cues while recording clean first-attempt BKT mastery evidence, FSRS `review_cards`, and deterministic milestone XP.

---

## Advanced Study Studio (DeepTutor-Inspired · Phases 1–4)

Inspired by the strongest ideas in [HKUDS/DeepTutor](https://github.com/HKUDS/DeepTutor) (Apache-2.0) while preserving Companion Space's single-process FastAPI + SQLite architecture, strict `space_id` isolation, and zero external graph databases:

- **Structured Tree Retrieval & Interactive Parameterized Blackboard (Phase 1)**:
  - Retrieves full source pages (with section titles & original page images) across 1-hop prerequisite/dependent `kp_edges`, `material_sections` trees, and full-text indices, falling back to cached TOC routing strictly validated against the active course.
  - Declarative `plot` blocks support up to **4 bounded numeric parameter sliders and 8 preset keyframes**, safely evaluated via a `mathjs/number` AST whitelist (zero `eval`). Live lessons synchronize parameters in real time via `<board_param>` tags while letting learners explore sliders and keyframes freely.
- **Dual-Loop "Ask a Question" Solve Studio (Phase 2)**:
  - Paste text/LaTeX questions or upload problem screenshots (≤ 8 MB JPG/PNG/WebP with vision transcription), automatically linked to course knowledge points, mastery, and recurring mistakes.
  - **Verify First, Coach Second**: Runs independent two-pass `ItemVerifier` checking before step-by-step coaching; solutions stay sealed until revealed, and disputed/unverified problems are labeled honestly with auto-grading disabled.
  - **Step Drilldown & Isomorphic Exam Mimics**: Click *"lost at this step"* on any revealed derivation line to expand 2–4 finer sub-steps, then generate **independently verified** exam-style variant questions modeled on non-reserved past exams (applying honest BKT evidence discounting after solution peeks and routing misses straight into FSRS review).
- **"What Your Tutor Remembers" — Auditable 3-Layer Learning Memory (Phase 3)**:
  - Captures lightweight structured learning traces from lesson recaps, Solve Studio, and Material Reader (never persisting raw audio or chat dumps), distilling course habits, explanation preferences, and a cross-course profile.
  - **Every memory links back to verifiable evidence** (lesson replay, solve session, or answer record; ungrounded or cross-course references are discarded). Learners retain full sovereignty in Course Progress and **Settings → Me** — **pin, edit, or forget** any item permanently so dismissed facts never enter future teaching or planning prompts.
- **Immersive Material Reader & Block-Based Course Notes (Phase 4)**:
  - **Material Reader**: Toggle between original page images and extracted text with inline KP mastery & past-exam frequency badges, highlight-to-ask tutoring, read-aloud speech, one-click capture to notes, and non-spoiler verified quick quizzes.
  - **Course Block Notes**: Reuses all 11 blackboard block types (including interactive parameterized plots, math, derivations, diagrams, and callouts) with one-click **Save to Notes** from Classroom, Reader, and Solve Studio. Includes strictly **read-only Diff suggestions** (*"Ask tutor to fill pitfalls"* — never mutating notes until you click Accept), one-click **FSRS flashcard conversion**, and **Markdown (`.md`) / Anki TSV (`.tsv`)** export with page citations.

---

## Mobile Edition: Same-Wi-Fi QR Connect + PWA Install

Review FSRS flashcards from the couch, snap photos of paper homework with your rear camera, or join a video-call style 1-on-1 lesson from your phone — no cloud server and no native app store install required:

| Step | What You Do | Security & Experience Details |
| :--- | :--- | :--- |
| **1. Opt-In LAN Launch** | Windows: `powershell -NoProfile -ExecutionPolicy Bypass -File .\start.ps1 -Mobile` (or `start.bat --mobile`); macOS / Linux: `./start.sh --mobile` | **Default launches remain strictly loopback-only (`127.0.0.1:8000`)**. Opt-in LAN mode restricts traffic to RFC1918 private IPs / `.local` hosts and same-origin requests to block public exposure and DNS rebinding (allow TCP `8000` in your local firewall). |
| **2. One-Time QR or 6-Digit PIN Pairing** | Open **Settings → Mobile Connect** (`/settings/mobile`) on your computer to show the inline SVG QR code & 6-digit PIN, then scan or enter the PIN on your phone | Single-use 256-bit QR tokens (stripped from the URL immediately after pairing) and 6-digit PINs (10-minute TTL, rate-limited after 5 failed attempts, refused while the master password vault is locked). Rotate codes or **disconnect all mobile sessions in one click** from desktop without affecting desktop sessions. |
| **3. Add to Home Screen (PWA)** | iOS Safari: Share → **Add to Home Screen**; Android Chrome / Edge: Menu → **Install App / Add to Home Screen** | Launches in full-screen `standalone` mode with notch & bottom home-bar safe-area padding (`viewport-fit=cover`), dynamic `theme-color` matching your active tutor / dark stage, and a minimal static-shell Service Worker that **never caches `/api/*` or auth data**. |

- **WeChat-Style Draggable 9:16 Tutor PiP**: Switch cleanly between vertical Tutor Mode and full Board Mode (locked safely during lobby/paused overlays so controls never break). In Board Mode, drag the floating 9:16 tutor window with one finger to **magnetically snap to any corner** — keeping function-plot axes and sliders clear — or tap once to return to full-screen tutor view.
- **Direct Rear-Camera Problem Capture**: Inside **Solve Studio**, tap **Take Photo** (`<input accept="image/*" capture="environment">`) or pick from your photo library with instant thumbnail preview and retake; mobile detail views put the question stem and derivation right at the top of the first screen.
- **Tuned for `360×780` – `430×932` Viewports**: Dialogs (including the AI Connect Wizard) convert into scrollable bottom sheets on small screens, Material Reader provides a 3-segment switcher (*Text / Ask Tutor / Quick Quiz*) with selection toolbars, Notes & Course Map switch via bottom drawers, FSRS flashcards use large 2×2 touch buttons, and interactive targets meet `≥ 44px` touch guidelines with zero horizontal overflow.

> **Honest note on LAN HTTP microphones**: Modern mobile browsers restrict microphone capture (`getUserMedia`) to secure contexts (`https://` or `localhost`). Over plain LAN `http://<LAN-IP>:8000`, **listening to your tutor works normally**, while answering smoothly falls back to **typing or quick-choice taps** with a clear notice. To use your phone's microphone live, pass trusted local TLS files at launch (`start.ps1 -Mobile -TlsCert <cert.pem> -TlsKey <key.pem>` or `./start.sh --mobile --tls-cert <cert.pem> --tls-key <key.pem>`) or place an HTTPS reverse proxy in front.

---

## Why It's Not Another Chat Wrapper

- **Anti-Hallucination Teaching Engine**:
  - **Independent Pre-Class & Solve Verification**: Extracted exam answers, generated check items, and Solve Studio mimics must pass independent verification before entering the gradable item bank.
  - **No Unverified Improvised Questions**: Live lessons draw checks strictly from verified lesson plans. Objective items (single-choice, multi-choice, numeric) are graded deterministically in backend code; open responses follow explicit rubrics.
  - **Evidence-Only Mastery**: Mastery updates strictly from genuine answer evidence — peeking at answers or exhausting multi-level hints never inflates mastery and schedules a variant follow-up instead. Enforced in CI via `scripts/check_no_fakes.py`.
- **Zero-Scroll Desktop + Dual-Mode Mobile Video Call**:
  - Desktop live phases fit inside a zero-scroll viewport (`1280×585` up to wide 3-column layouts) with **Split / Board-First (draggable 9:16 PiP)** switching and full keyboard shortcuts (`?`).
  - Mobile (`< 768 px`) switches seamlessly between a WeChat-call style **Tutor Mode** and a full **Board Mode** with a floating 9:16 tutor window.
- **100% Local-First Ownership**:
  - Single-process loopback server (`127.0.0.1:8000`) backed by local SQLite, local file storage, and an encrypted server-side credential vault (`vault.json`). Raw microphone PCM16 audio and live classroom transcripts **stay strictly in memory and never touch disk or logs**.

---

## Sixteen Built-In Tutors (4 Flow HD 720p + 8 576p + 4 Layered Puppets)

Companion Space ships with **16 original built-in tutors** (12 anime tutors + 4 Apache-2.0 layered puppets), each with a WCAG-verified accent palette, distinct default voice, and full classroom choreography (653 registered media assets tracked in [`assets/avatars/LICENSES.md`](assets/avatars/LICENSES.md)):

- **4 Upgraded 720p Flow HD Anime Tutors (`雪川`, `沈砚`, `岚玥`, `初棠`)**: Full **27/27 silent `720×1280` H.264 `.mp4` closed-mouth loops (108/108 clips, max 1.99 MB each) + 720p face-tracked lip-sync viseme atlases (`mouth_atlas.webp` + `lipsync.json`) + 7 registered 1080×1920 expression stills**; **Xuechuan (雪川)** also includes an experimental `rig25d/` layered 2.5D rig.
- **8 576p Full-Phase Anime Tutors (`青衡`, `澜音`, `凌曜`, `夏星野`, `顾清晏`, `唐零`, `鹿眠`, `苏绯羽`)**: Complete **27/27 `576×1024` VP9 `.webm` motion packs + 7 expression stills + 24 kHz studio-dry voice reference WAVs** (12 total in [`assets/avatars/voices/`](assets/avatars/voices/voices_manifest.json)).
- **4 Apache-2.0 Layered Puppets (`团团`, `绒绒`, `星盾侠`, `滴答`)**: Ultra-lightweight 13-layer original puppets (`puppet.json` + 7 stills, < 0.65 MB each) designed for primary learners and low-power laptops.
- **Transparent AI provenance & split-pack licensing**:
  - All 12 anime anchor portraits, the first 6 tutors' 42 OpenAI expression stills, and all 4 layered puppets are distributed under **Apache-2.0** (AI-generated artwork disclosed).
  - The 4 Flow HD tutors' 108 720p `.mp4` clips and 720p viseme atlases are AI-generated with **Google Flow Omni 1.2 Flash** (Google AI Terms; `allow_redistribution: false`; D19-free).
  - The 8 576p tutors' VP9 `.webm` clips, derived stills for tutors 07–12, and all 12 24 kHz voice reference WAVs are AI-generated locally with **MiniMax H3-Base (FL2VA)** under the **MiniMax H3 Community License Agreement** (EU/UK/KR/US territory restrictions, no AI model training, `allow_redistribution: false`).
  - See [`assets/avatars/LICENSES.md`](assets/avatars/LICENSES.md) and [`assets/THIRD_PARTY_NOTICES.md`](assets/THIRD_PARTY_NOTICES.md). Portable builds with `-ExcludeVideoClips` cleanly remove restricted clips, voice WAVs, and derived stills while keeping Apache-2.0 portraits, stills, puppets, and `<data_dir>/avatar_packs/<tutor-id>/` auto-discovery.

<p align="center">
  <img src="docs/images/six-anime-tutors.jpg" alt="Core built-in anime tutors: Xuechuan, Shenyan, Lanyue, Chutang, Qingheng, Lanyin" width="920" />
</p>

| Tutor | Avatar Tier | Persona & Style | Default Voice |
| :--- | :--- | :--- | :--- |
| **雪川 (Xuechuan)** | **720p Flow HD** (27 `.mp4` + 720p lipsync + `rig25d/`) | Patient astronomy TA mapping concepts like star charts (Guided) | `YunxiNeural` + 24 kHz WAV |
| **沈砚 (Shenyan)** | **720p Flow HD** (27 `.mp4` + 720p lipsync) | Decisive logic & strategy mentor targeting constraints (Direct) | `YunjianNeural` + 24 kHz WAV |
| **岚玥 (Lanyue)** | **720p Flow HD** (27 `.mp4` + 720p lipsync) | Graceful imagery tutor turning dense terms into mental pictures (Analogy) | `XiaoyiNeural` + 24 kHz WAV |
| **初棠 (Chutang)** | **720p Flow HD** (27 `.mp4` + 720p lipsync) | Warm everyday companion untangling tricky pitfalls (Guided) | `XiaoxiaoNeural` + 24 kHz WAV |
| **青衡 (Qingheng)** | 576p Motion (27 `.webm` + 7 stills) | Erudite scholar emphasizing causal chains & proof (Rigorous) | `YunyangNeural` + 24 kHz WAV |
| **澜音 (Lanyin)** | 576p Motion (27 `.webm` + 7 stills) | Sharp exam-prep coach spotting high-frequency test signals (Exam Prep) | `HsiaoChenNeural` + 24 kHz WAV |
| **凌曜 / 夏星野 / 顾清晏 / 唐零 / 鹿眠 / 苏绯羽** | 576p Motion (27 `.webm` + 7 stills each) | Competition coach / Sunny peer / Structured mentor / Geek debugger / Gentle pacer / Crisp solver | 6 custom anime voices + 24 kHz WAVs |
| **团团 / 绒绒 / 星盾侠 / 滴答** | **Apache-2.0 Puppets** (13 layers + 7 stills) | Plush Panda / Listener Rabbit / Original Hero / LED Robot (K-12 friendly) | 4 gentle / upbeat free voices |

---

## Interface Tour (Desktop & Mobile)

<table>
  <tr>
    <td width="50%">
      <img src="docs/images/ai-connect-showcase.png" alt="One API Key or Local Subscription 3-step Connect Wizard featuring Antigravity & ChatGPT Codex keyless local subscriptions, free-tier single-key presets, and 5-capability readiness bar" />
      <p align="center"><sub><b>1. One API Key or Local Subscription Wizard</b> — Connect keyless Antigravity / ChatGPT Codex local subscriptions or any single API key (with free-tier filtering) in three guided steps</sub></p>
    </td>
    <td width="50%">
      <img src="docs/images/characters-showcase.png" alt="6 Built-In 27/27 Anime Tutors Gallery with per-tutor accent palettes, distinct voices, 27/27 motion badges, and drag-and-drop import" />
      <p align="center"><sub><b>2. 6 Built-In 27/27 Animated Tutors Gallery</b> — Full <code>27/27</code> motion readiness, distinct voices &amp; accent themes, single-image creation, and <code>.tutorpack</code> import</sub></p>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <img src="docs/images/audition-27-showcase.png" alt="27/27 Motion Clips and 7/7 Expression Stills Audition Page for previewing every classroom gesture and static still" />
      <p align="center"><sub><b>3. 27/27 Motion Clips &amp; 7/7 Stills Audition</b> — Preview every single 576×1024 VP9 classroom clip and registered expression still directly inside the tutor studio</sub></p>
    </td>
    <td width="50%">
      <img src="docs/images/today-showcase.png" alt="Today study desk with tutor greeting, scheduled lesson rationale, due FSRS reviews, projected score bar, and weekly study streak" />
      <p align="center"><sub><b>4. Today Study Desk</b> — First-person tutor greeting, next lesson with plain-language scheduling rationale, due FSRS cards, projected score, and weekly streak</sub></p>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <img src="docs/images/course-map-showcase.png" alt="Source-linked Course Map showing chapters, exam frequency, prerequisite chain, and textbook page citations" />
      <p align="center"><sub><b>5. Source-Linked Course Map</b> — Switch between chapter and exam-weight views with prerequisite chains, past-exam share, and exact textbook page citations</sub></p>
    </td>
    <td width="50%">
      <img src="docs/images/classroom-showcase.png" alt="Zero-scroll 1-on-1 Live Classroom with 9:16 animated anime tutor, progressive KaTeX derivation, and interactive parameterized function plot sliders" />
      <p align="center"><sub><b>6. Zero-Scroll Classroom &amp; Parameterized Board</b> — 9:16 pure-video tutor paired with progressive derivations, live slider/keyframe function plots (<code>&lt;board_param&gt;</code>), and verified checks</sub></p>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <img src="docs/images/solve-showcase.png" alt="Dual-loop Solve Studio with question text or screenshot upload, independent verification badge, step drilldown, and verified exam-style mimics" />
      <p align="center"><sub><b>7. Dual-Loop Solve Studio</b> — Text or photo question input, mandatory independent verification, step-by-step coaching, line drilldown, and verified past-exam mimic drills</sub></p>
    </td>
    <td width="50%">
      <img src="docs/images/notes-showcase.png" alt="Course Block Notes featuring interactive parameterized plot blocks, read-only tutor pitfall suggestions, FSRS flashcard conversion, and Markdown/Anki export" />
      <p align="center"><sub><b>8. Course Block Notes &amp; Anki Export</b> — Reusable interactive board blocks, read-only Diff pitfall suggestions, one-click FSRS flashcards, and Markdown / Anki TSV export</sub></p>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <img src="docs/images/reader-showcase.png" alt="Immersive Material Reader with original page image/text toggle, exam frequency badges, highlight-to-ask tutoring, and inline quick quizzes" />
      <p align="center"><sub><b>9. Immersive Material Reader &amp; Quick Quiz</b> — Page image/text toggle, KP mastery &amp; exam-frequency badges, highlight-to-ask explanations, read-aloud, and inline verified quizzes</sub></p>
    </td>
    <td width="50%">
      <img src="docs/images/progress-showcase.png" alt="Progress dashboard with accessible SVG mastery charts and What Your Tutor Remembers auditable memory cards" />
      <p align="center"><sub><b>10. Progress Loop &amp; Auditable Memory</b> — Accessible hand-crafted SVG mastery charts paired with source-linked, editable, forgettable <i>What Your Tutor Remembers</i> cards</sub></p>
    </td>
  </tr>
  <tr>
    <td colspan="2">
      <img src="docs/images/mobile-classroom-showcase.png" alt="Mobile dual-mode video-call classroom showing vertical 9:16 Tutor Mode and full-screen Board Mode with floating PiP" />
      <p align="center"><sub><b>11. Mobile Dual-Mode Video Call (&lt; 768 px)</b> — Toggle effortlessly between vertical 9:16 Tutor Call Mode and full-screen Board Mode with a floating tutor PiP</sub></p>
    </td>
  </tr>
</table>

---

## Quick Start

> **Online / Complete Offline Mode & Course Archives**: Double-click `start.bat` for standard Online mode, or run `start.bat --offline` (`start.ps1 -Mode Offline`) for strict loopback-only Complete Offline mode with isolated model/voice roles. Choose from 7 original representative track lessons (`content/sample-course/representative/`) or import the 40-minute robotics course pack (`content/courses/robotics-intro-40min/`). To archive or transfer courses (excluding encrypted credentials), run `课程备份与恢复.bat` / `COURSE-DATA.ps1` (or `python -m scripts.course_backup`).

### Option 1: Windows Portable ZIP (Recommended for Learners · Zero Dependencies)

No Python, Node.js, or terminal required:

1. Download `Companion-Space-1.0.0-windows-x64.zip` from [**GitHub Releases**](https://github.com/Johnson-Durui/Companion-Space/releases) (an accompanying `.sha256` checksum is provided; you can also build with `scripts/build-portable.ps1` or `-ExcludeVideoClips` for a purely Apache-2.0 static-portrait build).
2. Extract the folder anywhere and double-click **`start.bat`**. Your browser opens `http://127.0.0.1:8000/welcome`.
3. **Zero-Key 30-Second Trial**: Click **Sample Lesson (No Setup Required)** in the top-right corner to experience the animated tutor, synchronized math board, option-specific feedback, and recap right away.
4. **Connect in One Step**: Open the 3-step **Connect Wizard** in onboarding or **Settings → AI Services** — click **Scan Local AI** to reuse your existing **Antigravity / ChatGPT Codex / Claude Code / Gemini CLI / GitHub Copilot CLI local subscription** (0 API keys) or **Ollama / LM Studio**, or paste **1 API key** from any built-in preset (with one-click free-tier filtering), verify with **Test Chat**, and import your study files or PPT slides.

### Option 2: Run from Source (Developers / macOS / Linux)

Requires **Python 3.12+** and **Node.js 24+**. The launcher automatically sets up `.venv`, installs dependencies, and builds the web bundle on first run.

**Windows (PowerShell or double-click `start.bat`):**

```powershell
git clone https://github.com/Johnson-Durui/Companion-Space.git
cd Companion-Space

# Standard launch (loopback-only 127.0.0.1:8000)
powershell -NoProfile -ExecutionPolicy Bypass -File .\start.ps1

# Opt-in same-Wi-Fi mobile LAN mode (QR / PIN pairing)
powershell -NoProfile -ExecutionPolicy Bypass -File .\start.ps1 -Mobile

# Mainland China mirror (Tsinghua PyPI)
powershell -NoProfile -ExecutionPolicy Bypass -File .\start.ps1 -Mirror cn
```

**macOS / Linux:**

```bash
git clone https://github.com/Johnson-Durui/Companion-Space.git
cd Companion-Space
./start.sh

# Opt-in same-Wi-Fi mobile LAN mode (QR / PIN pairing)
./start.sh --mobile
```

### Option 3: Single-Container Docker Compose

```bash
docker compose up --build -d
curl http://127.0.0.1:8000/healthz
```

Serves both the FastAPI backend and built web UI in one container, persists state in the `companion_data` volume, and binds strictly to loopback (`127.0.0.1:8000`).

### Optional Local Add-Ons

- **Local GPU Zero-Shot Voice Cloning (Qwen3-TTS Sidecar)**: With an NVIDIA CUDA GPU, run `.\START-LOCAL-TTS.ps1` to launch the local `Qwen3-TTS-12Hz-0.6B-Base` sidecar (CUDA Graph acceleration, 24 MiB response reuse cache, synced viseme telemetry, and zero-shot cloning from the 12 bundled 24 kHz WAV references; customize paths via `COMPANION_CACHE_ROOT`, `COMPANION_TTS_VENV`, or `COMPANION_TTS_PYTHON`).
- **Local GPU Real-Time Talking-Head Sidecar (Ditto-TalkingHead)**: Run `.\START-LOCAL-AVATAR.ps1` to launch [`sidecars/local-gpu-avatar/`](sidecars/local-gpu-avatar/README.md) with the PyTorch CUDA FP16 adapter (configure checkpoint paths via `DITTO_REPO_DIR`, `DITTO_CKPT_DIR`, and `COMPANION_AVATAR_VENV`).
- **Offline Speech Recognition (Sherpa STT)**: Online neural voices work out of the box; to enable offline in-memory speech recognition in a source install:
  ```bash
  .venv/bin/python -m pip install -r services/api/requirements-local-stt.txt   # .venv\Scripts\python.exe on Windows
  ```
- **Local Anime Voice Cloning (GPT-SoVITS)**: Point a tutor's voice setting at a local GPT-SoVITS server paired with the 12 bundled 24 kHz dry reference WAVs under [`assets/avatars/voices/`](assets/avatars/voices/voices_manifest.json).
- **Build Custom 27-Slot `.tutorpack` Archives**: Use [`tools/tutorpack/`](tools/tutorpack/README.md) with automated 27-slot prompt generation, adaptive ingest, lip-sync extraction, 7-still registration, strict FFmpeg validation, and ComfyUI workflows:
  ```bash
  python tools/tutorpack/cli.py validate assets/avatars/packs/tutor-chutang --strict
  python tools/tutorpack/cli.py pack ./my-tutor-dir -o my-tutor.tutorpack
  ```

---

## Three-Tier Pure-Video Avatar Architecture

Scales smoothly from an everyday ultrabook to a local GPU desktop with **zero per-minute cloud avatar billing**:

| Tier | Mode | Experience & Best Use Case | Hardware & Cost |
| :--- | :--- | :--- | :--- |
| **Tier 0** | Single Portrait + 7 Expression Stills | Drop in any PNG / JPG / WebP to create a tutor immediately with breathing, voice-reactive halo & 200 ms expression still switching | Any browser · Free |
| **Tier 1 (Default)** | 27-Slot Motion Loop Pack (`.tutorpack`) | `576×1024 @ 24fps` single-keyframe VP9 + 2-stage idle prefetch + decoded first-frame 180 ms dual-`<video>` crossfade + 150 ms classroom micro-reactions | Any laptop · Zero per-minute cost |
| **Tier 2 (Optional)** | Local GPU Sidecar | Connect [`sidecars/local-gpu-avatar/`](sidecars/local-gpu-avatar/README.md) to local real-time lip-sync models (LivePortrait / Ditto / MuseTalk) | Your local GPU · Zero per-minute cost |

---

## Architecture & Project Layout

```mermaid
flowchart LR
  subgraph Local["Loopback Host (127.0.0.1:8000)"]
    UI["React 19 Study Desk & Stage\n(27/27 TutorVideoBox + Slide Deck/Mini-Games/Parameterized Board + Solve/Reader/Notes)"]
    API["Single-Process FastAPI\n(Tree Retrieval · Verification · Live WS · Auditable Memory · FSRS)"]
    DB[("SQLite v16 + storage/\n(space_id Isolation + Encrypted vault.json)")]
    UI <-->|"REST + Single-Use WS Ticket"| API
    API <--> DB
  end

  subgraph OptionalLocal["Optional Local Engines (127.0.0.1)"]
    Sidecar["Tier 2 Local GPU Sidecar\n(TSVA / TSVF Real-Time Bridge)"]
    VoiceLocal["Offline Sherpa STT /\nLocal GPT-SoVITS"]
  end

  Providers["1 API Key or Local Subscription\n(Antigravity / Codex / Claude Code / Gemini CLI / Copilot CLI / Ollama / LM Studio / BigModel / SiliconFlow / DeepSeek)"]

  API <-->|"Optional Loopback Bridge"| Sidecar
  API <-->|"Optional Offline Speech"| VoiceLocal
  API -->|"Explicit Active Requests Only"| Providers
```

```text
Companion-Space/
├── apps/web/                  # React 19 + TypeScript + Tailwind v4 web app (Desk/Focus/Stage shells, Solve, Reader, Notes, Specialties, Study Room, Parent Reports)
├── packages/
│   ├── avatar-engine/         # <TutorVideoBox> 27-slot choreographer, face-tracked lip-sync compositor, puppet & 2.5D rig engines
│   ├── board/                 # Synchronized blackboard (PPT slide cards, 5 mini-game mechanics, KaTeX, steps, parameterized plots, Mermaid, notes reuse)
│   └── api-client/            # OpenAPI-generated typed client
├── services/
│   ├── api/                   # FastAPI backend (SQLite v16, Local AI Scanner, PPT decks, Mini-Games, Online/Offline profiles, live WS, FSRS)
│   └── tts/                   # Local GPU zero-shot Qwen3-TTS CUDA sidecar with 24 MiB reuse cache
├── libs/
│   ├── prompts/v3/            # Prompts for teaching, analysis, verification, solve studio, memory distillation, reader & notes
│   └── schemas/               # Single-source tutor_media_catalog.json (27 active + 9 reserved clips, HD budgets & 7 stills)
├── assets/avatars/
│   ├── portraits/             # 12 original 9:16 anime anchor portraits (1080×1920 WebP)
│   ├── packs/                 # 16 complete tutor packs (4 Flow HD 720p .mp4 + 8 576p VP9 .webm + 4 Apache-2.0 layered puppets)
│   └── voices/                # 12 normalized 24 kHz studio-dry voice-clone reference WAVs + manifest
├── content/
│   ├── characters/            # 16 built-in tutor personas, accent themes & distinct voice configs
│   ├── courses/robotics-intro-40min/ # 40-min Grade-1 Robotics Intro Lesson textbook, 16-item quiz bank & teacher cue card
│   ├── sample-course/         # Zero-key sample lesson replay & 7-track representative lessons
│   └── tracks/                # 7 track packs, scoring rubrics & deterministic milestone rewards
├── docs/
│   ├── index.html & demo/     # GitHub Pages zero-backend 40-minute Robotics Intro Lesson interactive experience
│   └── ...                    # Privacy, security model, pedagogical safety policy & showcase media
├── tools/                     # .tutorpack CLI (ingest / lipsync / strict validate / pack) & layered puppet / 2.5D rig builders
├── sidecars/local-gpu-avatar/ # Local GPU real-time talking-head sidecar (Ditto-TalkingHead PyTorch CUDA adapter & tests)
├── start.ps1 / start.bat / start.sh # One-click launchers (Online, --offline, --mobile LAN pairing)
├── START-LOCAL-TTS.ps1 / START-LOCAL-AVATAR.ps1 # Local CUDA neural TTS & talking-head sidecar launchers
└── COURSE-DATA.ps1 / 课程备份与恢复.bat          # Course ZIP backup, restore & offline open utility
```

---

## Privacy, Security & Guardrails

- **Loopback by default**: Binds strictly to `127.0.0.1:8000` with owner session bearer tokens, Origin/CSRF checks, and single-use WebSocket tickets. Same-Wi-Fi mobile access is strictly opt-in (`-Mobile` / `--mobile` / `COMPANION_LAN_ACCESS=1`), guarded by RFC1918 / `.local` checks, one-time QR/PIN pairing, and loopback-only pairing management. Never expose it directly on untrusted public networks without an authenticating HTTPS reverse proxy. See [Security Model](docs/security-model.md).
- **You own your study files**: Databases, uploaded materials, auditable learning memories, and encrypted `vault.json` credentials stay locally under `storage/` (configurable via `COMPANION_DATA_DIR`), with an optional master password lock under **Settings → Privacy & Data**. Raw microphone audio and live classroom transcripts never touch disk. See [Privacy & Data Handling](docs/privacy-and-data.md) and [Safety & Pedagogical Policy](docs/safety-policy.md).

---

## License & Acknowledgments

- All repository source code is licensed under **Apache-2.0**. Built-in anime anchor portraits (12), the first 6 tutors' 42 OpenAI expression stills, and all 4 layered puppets are distributed under **Apache-2.0** (AI-generated art disclosed); the 4 Flow HD tutors' 108 720p H.264 `.mp4` clips and 720p viseme atlases are AI-generated with **Google Flow Omni 1.2 Flash** (Google AI Terms, `allow_redistribution: false`); the 8 576p tutors' VP9 `.webm` clips, derived stills for tutors 07–12, and all 12 24 kHz voice reference WAVs are AI-generated locally with **MiniMax H3-Base** and remain governed by the **MiniMax H3 Community License Agreement** (EU/UK/KR/US territory restrictions, no AI model training, `allow_redistribution: false`). See [LICENSE](LICENSE), [NOTICE](NOTICE), [`assets/avatars/LICENSES.md`](assets/avatars/LICENSES.md), and [`assets/THIRD_PARTY_NOTICES.md`](assets/THIRD_PARTY_NOTICES.md).
- Architectural inspiration for the Phases 1–4 Study Studio owes thanks to [HKUDS/DeepTutor](https://github.com/HKUDS/DeepTutor) (Apache-2.0).
- Issues and pull requests are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md) (never attach real API keys, `vault.json`, or private copyrighted textbooks to reports).
