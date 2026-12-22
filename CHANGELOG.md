# Changelog

All notable changes to Companion Space are documented here.

## [2.0.0] - 2026-12-22

### A download that runs

- The Windows download needs neither Python nor Node.js nor Git. Unpack it, double-click `启动 Start.bat`, study. All 19 tutors are inside; study data stays in the `data` folder next to the program.
- One launcher behind the download, `start.ps1` and `start.sh`: a busy port 8000 moves to the next free one, a second start opens the copy that is already running, an explicitly requested busy port is refused before any data is touched.
- Which tutor media go into a download is decided from the licence table (`assets/avatars/LICENSES.md`). Clips whose terms do not allow it stay out; the four tutors with a layered rig use it instead of clips, the others show their expression stills. An optional motion pack next to the app is unpacked into the data folder at the next start.
- Python packages are installed from lock files with hashes.

### Your data

- Moving, renaming or copying the app folder no longer locks you out of your courses. The key that protects saved API keys has a name of its own now, not one made from the path of the folder. Keys saved by 1.0.0 are found and carried over. If a key is gone for good, the app opens with all courses and says which API key to enter again.

### The board

- Graphs are large enough to read on a laptop and on a phone, and their axes show the whole curve. While a slider moves the axes stay still, so the curve is what changes.
- Formulas over several lines, words with formulas in them and nested lists are drawn as written. They used to end in "这张图没画出来".
- On a phone a page of the board stays where the reader left it, and its lines are free of buttons until you tap one.
- Copy buttons say "copied" only when the text is on the clipboard. Pictures from addresses in a model's text are never loaded.

### Classroom and sample lesson updates

- The built-in sample lessons now pause for practice. The session recap shows your own results and lets you reopen a skipped or missed exercise. Switching tracks, restarting or refreshing clears those results.
- Sample worlds replay your actions locally to calculate the result. The probability lesson keeps its own recorded narration, and phone users can switch between the tutor and the board.
- The tutor varies explanations across topics and asks learners to summarize every second segment that meets the progress criteria. Summaries receive feedback without changing mastery. Explanations use linked source excerpts and exclude passages matching pending questions.
- Exercises launched from a slide use that slide's topic. Concurrent board updates preserve the tutor's notes and student activities. Retried submissions no longer duplicate grading evidence, review cards or rewards.
- Ending a class immediately after seeing a verdict now plays the farewell and waits for the current answer to be saved. Tutor previews keep the selected clip while the video loads.
- Course history now links completed lessons to their full recap alongside replay. Long previews end at a sentence boundary when possible.
- Codex app-server clients now use separate processes for different working directories so independent evaluation can run alongside lesson preparation.

### Added

- **Flagship 19-Tutor Roster Consolidation & 11×720p Flow HD + 4×2.5D Rig Upgrade**:
  - Expanded the built-in tutor roster to **19 original companions** (**1,058** registered media assets in `assets/avatars/LICENSES.md`, `531.96 MB` total, max single file `< 5 MB`): added 3 new Nano Banana 3 Flagship V2 tutors (**陆知行** / **虞晚瓷** / **纪明歌**) with full 27/27 `720×1280` Google Flow Omni 1.2 Flash H.264 MP4s, `720p` lip-sync `mouth_atlas.webp`, 7/7 Banana 3 expression stills, and lightweight 13-layer `< 1 MB` `rig25d/` rigs (bringing `rig25d/` coverage to 4 flagship tutors alongside **雪川**).
  - Upgraded 4 additional anime tutors (**青衡** / **澜音** / **凌曜** / **夏星野**) to full 27/27 `720×1280` Flow HD packs (now **11 × 720p Flow HD = 297 silent MP4s**), added 63 Nano Banana 3 expression stills across tutors `07–12` and `17–19`, consolidated 4 × `576p` VP9 dynamic packs (**顾清晏** / **唐零** / **鹿眠** / **苏绯羽** — 108 WebMs + Banana 3 stills), 4 Apache-2.0 layered puppets (**团团** / **绒绒** / **星盾侠** / **滴答**), and 15 × `24 kHz` studio dry voice references (`assets/avatars/voices/`).
  - Hardened `services/api/app/services/tutor_catalog.py` with safe `puppet.json` and `rig25d/puppet.json` allowlisting so built-in puppet/2.5D rig manifests load without traversal risk.
- **Flagship Dual Sample Lessons (Built-In `/sample-lesson` + Dual-Mode GitHub Pages `docs/demo/`)**:
  - Added the built-in Flagship Sample Lesson (`content/sample-course/flagship-showcase/`, *《热力学平衡与负反馈调节》*) featuring 5 supersampled 16:9 WebP slides served via `GET /api/v2/sample-lesson/slides/{slide_no}`, a 6-act 65-event `replay.json` with `<SlideDeckStage>` lecturing, parameterized damping plot, 100/100 verified 100%-Chinese `system_balancer` playable world, and `concept_match` blitz — with zero-network deterministic client-side grading (`sample-grader.ts`, preserving `I11`), `≤ 150 ms` `triggerInstantAction` + `<MicroBurst>` + WebAudio feedback, live 6-tutor 720p hot-switching, chapter jump bar, and `?track=flagship|probability` switching (retaining `probability-basics`).
  - Upgraded the zero-backend GitHub Pages Live Demo (`docs/index.html` + `docs/demo/`, 182 files, `11.35 MB`) into a dual-mode showcase defaulting to a **6-Station Flagship Showcase** (PPT live slide lecturing + interactive Game-Anything Canvas world + Classroom Mini-Game blitz + 7 live lip-synced Flow HD tutors including `陆知行`, `虞晚瓷`, `纪明歌`) alongside the complete **40-Minute Grade-1 Robotics Classroom** tab.
- **Game-Anything 100% Chinese Localization, Classroom & Gallery Visual Overhaul, and Showcase Refresh**:
  - Localized all Game-Anything Canvas 2D HUD labels, archetype titles, verify drawer metrics, and offline/LLM world builders (`game_world_builder.py` & `packages/board/game-world/renderers-source.ts`) into 100% Chinese with CJK font fallbacks and bit-for-bit identical deterministic kernel hashes; tightened `PlayableWorldView` into a compact 2-row chrome with connected beat stepper, 5-style switcher, and `event.source` iframe guard.
  - Upgraded the 1-on-1 Classroom & App UI: unified connected `[课件 | 互动世界 | 随堂闯关]` topbar cluster, 16:9 visual slide filmstrip thumbnails with teacher-position indicator in `<SlideDeckStage>`, safe same-origin `image_url` support on `<SlideBlock>`, header-docked `BoardBlock` tools (zero plot overlap), deduplicated dock-aware classroom toasts, mobile `top-right` PiP default, and a clean tier-filtered 19-tutor gallery (`全部 (19) | 720p 高清 (11) | 2.5D 立体 (4) | 576p 动态 (4) | 分层木偶 (4)`) with clutter-free Welcome, Today, and Connect Wizard layouts.
  - Replaced outdated showcase media with a refreshed **19-file `docs/images/` visual suite** (including `all-19-tutors-roster.jpg`, `ppt-classroom-showcase.png`, `game-world-showcase.png`, `game-world-5-styles.png`, `minigames-showcase.png`, `mobile-connect-showcase.png`, and refreshed app screenshots & animated `hero-demo.webp`, retiring the legacy 6-tutor banner and legacy avatar-settings screenshot), updated `README.md`, `README.en.md`, and `scripts/build-portable.ps1`.

- **Game-Anything Playable World Classroom Mode (`playable_world`, 6th Mini-Game Mechanic)**:
  - Added a sandboxed HTML5 Canvas 2D interactive game world runtime (`<iframe sandbox="allow-scripts" srcDoc>`) powered by a shared bit-for-bit deterministic `window.__GA__` simulation kernel (Mulberry32 PRNG + FNV-1a canonical state hash in both Python `game_world_kernel.py` and JS `packages/board/game-world/`), zero external CDNs, speculative consequence previews (`withoutNotifications` / `data-ga-delta`), beat-0 anchored onboarding, and accessible keyboard/touch controls.
  - Added 5 domain-grounded simulation archetypes (**System Balancer**, **Flow Router**, **Conveyor Triage**, **Spatial Forge**, **Trajectory Lab**) and 5 live-switchable declarative style packs (`flat-vector`, `ink-and-paper`, `neon-instrument`, `cozy-pixel`, `paper-cut-theatre`), backed by a 6-suite automated `GameAnythingVerifier` (`opens_and_plays`, `newcomer_ready`, `visual_world`, `fun_and_fair`, `rules_decide_outcome` with `informed` vs `random`/`idle`/`mono`/`mis:<Ki>` ablation gap checks, `reproducible`), bounded 2-turn LLM self-repair (`game_world_generate` / `game_world_remix`), and a verified offline synthesizer fallback.
  - Added live misconception telemetry (`student.minigame_telemetry` WebSocket + `POST /api/v2/minigames/{game_id}/telemetry` returning Socratic `coaching_nudge` and injecting live `active_minigame` state into `LessonRuntime`), in-class Remix (`POST /api/v2/minigames/{game_id}/remix`), authoritative server replay grading into BKT/FSRS/XP, `minigame.result` WS event handling, an upgraded `<MinigameLauncher>` Game-Anything Studio with board sync, one-click classroom topbar/dock launchers, and per-slide PPT playable-world launching from `<SlideDeckStage>`.
- **PPT Upload, AI Slide Analysis/Generation & PPT-Driven 1-on-1 Classroom Lecturing (SQLite v15 → v16)**:
  - Upgraded `.pptx` and slide-PDF ingestion (`services/api/app/analysis/documents.py`) with structured `ParsedSlide` extraction, recursive `MSO_SHAPE_TYPE.GROUP` shape traversal, separated `speaker_notes`, normalized bounding boxes, `< 50`-char cover/divider slide retention, and zero-external-binary Pillow `1280px` 16:9 slide preview JPEGs (`page-XXXX.jpg`), automatically synced into `slide_decks` / `slide_deck_pages`.
  - Added AI slide-deck preparation (`analysis/slide_deck_analyze`), **no-PPT AI teaching deck synthesis** (`analysis/slide_deck_generate`, building 5–12 grounded slides directly from course notes/textbooks when the learner has no slides), `ItemVerifier` blind verification for slide check items, downloadable 16:9 `.pptx` export (`GET /api/v2/courses/{id}/decks/{deck_id}/export.pptx`), and full deck management routes (`/api/v2/courses/{id}/decks*`, `POST /api/v2/lessons/{id}/deck`).
  - Added `<SlideBlock>` (`@companion-space/board`), `<slide_step>` live LSP streaming tags, `EXPLAIN_SLIDE` (`slide_explain:<n>`) on-demand slide teaching, `<CourseDeckManager>`, `<ClassroomDeckDrawer>`, and `<SlideDeckStage>` supporting **Slide Focus / Slide + Board / Derivation Board** modes, free thumbnail browsing while the tutor speaks, *"Explain this slide"* / *"Ask on this slide"* grounding, and card vs. original-page preview switching with `spotlight_bbox` overlays.
- **5-Mechanic Verified Interactive Classroom Mini-Games (`@companion-space/board` & `teaching/minigames.py`)**:
  - Added five subject-agnostic classroom mini-game mechanics — **Concept Match (`concept_match`)**, **Sequence Order (`sequence_order`)**, **Bucket Sort (`bucket_sort`)**, **Spot the Error (`spot_error`)**, and **Speed Blitz (`speed_blitz`)** — playable via tap/click or full keyboard shortcuts (`1–9`, `A–F`, `Enter`, `Backspace`) across desktop and `360×780+` mobile viewports (`≥ 44px` touch targets, `prefers-reduced-motion` compliant, zero `eval`).
  - Added `< 10 ms` zero-LLM bank assembly from verified `item_bank` items (filtered by `kp_id` or `(deck_id, slide_no)` with deterministic non-identity shuffling), 2-pass blind `MinigameVerifier` validation on LLM-generated candidates (stripping all reference answers from `public_spec`), and pure-Python `grade_minigame` scoring wired into honest first-attempt BKT mastery updates, FSRS `review_cards` scheduling, and deterministic milestone XP (`G-I8`).
  - Wired live `MINIGAME` director moves, WebSocket `student.minigame_submit` (`≤ 150 ms` `judge.preview` avatar reactions, `MicroBurst` combo celebration, `SidekickPet`, and synthesized WebAudio `combo`/`fanfare` cues), and `<MinigameLauncher>` entrypoints in the classroom topbar, `ControlDock`, and `SlideDeckStage`.
- **Expanded Zero-API-Key Local Subscription CLI Providers & Environment Auto-Scanner**:
  - Added native keyless adapters for **Claude Code (`claude-cli`)**, **Gemini CLI (`gemini-cli`)**, and **GitHub Copilot CLI (`copilot-cli` via `--acp --stdio`)** alongside **Antigravity (`agy`)**, **ChatGPT / Codex (`codex`)**, **Ollama**, **LM Studio**, and OpenAI-compatible local servers (`127.0.0.1:8080/v1` for vLLM / llama.cpp / LocalAI), hardened with ephemeral `--system-prompt-file` staging, `@filepath` escaping, per-turn isolated scratch directories, strict `COMPANION_OFFLINE=1` enforcement, and SSRF/loopback guards.
  - Added `GET /api/v2/providers/local-scan`, `GET|PUT /api/v2/providers/local-cli-paths`, `POST /api/v2/providers/probe-models`, `POST /api/v2/providers/local-quick-connect`, and `<LocalAiDetector>` in the Connect Wizard & AI Settings for one-click local environment detection, cross-family `checker` role recommendations, keyless Ollama/LM Studio live model picking, and copyable CLI login guidance.
- **40-Minute Grade-1 Robotics Intro Lesson Online Experience & Course Pack**:
  - Added a zero-backend, self-contained interactive classroom deployable on GitHub Pages under `docs/index.html` and `docs/demo/` (138 files, 7.80 MB total, max single file 281 KB) covering all 4 modules and 15 interactive chapters with **40-Minute Full Classroom** and **3-Minute Express Highlights** modes.
  - Wired all 4 upgraded Flow HD tutors (`初棠`, `雪川`, `岚玥`, `沈砚`) into the live demo stage with compact 432×768 H.264 loops, real-time `<canvas>` mouth viseme compositing, 98 neural narration MP3 clips (plus Web Speech fallback & `0.85x–1.5x` playback speed), playable 10×10 Pixel Coloring Lab, 3-level 6×4 Grid Programming Maze, Future Robot Builder, 4-question Quick Quiz, Knowledge Tree, editable Graduation Certificate, and verbatim Teacher Script & Cue Card drawer.
  - Bundled the matching in-app course pack under `content/courses/robotics-intro-40min/` (`course.json`, `textbook.md`, 16-item `quiz-bank.md`, `cue-card.md`, `README.md`).
- **16 Built-In Tutors & 720p Google Flow Omni 1.2 Flash HD Pack Upgrades**:
  - Upgraded 4 flagship tutors (`tutor-xuechuan`, `tutor-shenyan`, `tutor-lanyue`, `tutor-chutang`) to **27/27 720×1280 H.264 `.mp4` closed-mouth loops** (108 clips total, max 1.99 MB) paired with 720p `mouth_atlas.webp` viseme atlases and face-tracked lip-sync (`mouth_mode: "closed_base"`), removing 108 legacy `.webm` clips and adding HD byte budgets (`builtin_hd_max_clip_bytes` / `builtin_hd_max_pack_clips_bytes`) to `libs/schemas/tutor_media_catalog.json`.
  - Expanded the built-in roster to **16 tutors**: 6 additional anime tutors (`凌曜`, `夏星野`, `顾清晏`, `唐零`, `鹿眠`, `苏绯羽`) with 27/27 576p packs, 7 expression stills each, and 24 kHz voice references; plus 4 original Apache-2.0 layered puppets (`团团`, `绒绒`, `星盾侠`, `滴答`) and an experimental 2.5D layered rig (`rig25d/` + `rig-25d-engine.ts` / `mesh-warp.ts`) for `tutor-xuechuan`.
  - Updated `assets/avatars/LICENSES.md` (653 registered active media assets) and `assets/THIRD_PARTY_NOTICES.md` with Google Flow Omni 1.2 Flash provenance and licensing boundaries.
- **G-Stage Learning Suite, Dual Online/Offline Mode & Course Backup/Restore (SQLite v14 → v15)**:
  - Added 7 track packs (`k12-primary`, `k12-junior`, `k12-senior`, `cet4`, `cet6`, `ielts`, `lawmaster`), 7 original representative sample lessons (`content/sample-course/representative/`), 11 specialty drills (listening, oral exam, recitation, rubric grading, case templates, follow-up redo), sprint checklists & exam weighting, Focus Supervision / Study Room / Parent Reports / deterministic milestone rewards, and cross-day review context.
  - Added isolated **Online / Complete Offline** mode (`start.bat --offline`, `start.ps1 -Mode Offline`) with strict loopback-only offline provider, TTS, and STT guardrails, plus explicit exam parsing and grounded local knowledge-point extraction.
  - Added course ZIP backup, verification, restore, and offline direct-open tooling (`scripts/course_backup.py`, `COURSE-DATA.ps1`, `课程备份与恢复.bat`).
- **Local GPU Neural Voice Cloning, Face-Tracked Lip-Sync & Real-Time Sidecars**:
  - Upgraded `services/tts/` and `START-LOCAL-TTS.ps1` for RTX CUDA **Qwen3-TTS-12Hz-0.6B-Base** zero-shot voice cloning with CUDA Graph acceleration, 24 MiB response reuse cache, voice barge-in, and synced viseme telemetry; synced `minimax-speech-26-hd` preset across backend and frontend catalogs.
  - Added `sidecars/local-gpu-avatar/adapters/ditto_pytorch.py` and `START-LOCAL-AVATAR.ps1` for local PyTorch CUDA Ditto-TalkingHead real-time driving, and hardened launcher portability across Windows machines without an `F:` drive.
- **Opt-In Same-Wi-Fi Mobile LAN Mode & One-Time QR/PIN Pairing**:
  - Added explicit mobile LAN launch flags across `start.ps1` (`-Mobile` / `-Lan`, `-LanHost`, `-TlsCert`, `-TlsKey`), `start.bat` (mapping `--mobile`/`--lan`/`--tls-*` safely to `start.ps1`), `start.sh` (`--mobile` / `--lan`, `--lan-host`, `--tls-cert`, `--tls-key`, plus `COMPANION_LAN_ACCESS=1`), and portable builds (`scripts/build-portable.ps1` with PWA asset validation), while keeping standard launches strictly loopback-only (`127.0.0.1:8000`).
  - Added RFC1918 private-IP, `.local` mDNS, and same-origin HTTP/WebSocket host & Origin guardrails to block public exposure and DNS rebinding.
  - Added single-use QR token (`?pair=`) & 6-digit PIN pairing (`POST /api/v2/session/pair`, 10-minute TTL, rate-limited with `429 pairing_rate_limited` after 5 failures, `423 vault_locked` guard when master password is locked), `pairing_required` state in `/api/v2/session/bootstrap`, zero-migration `mobile:` session prefix with `SameSite=Lax` HttpOnly LAN cookies, and loopback-only management endpoints (`GET /api/v2/system/mobile-access`, `POST /rotate`, `POST /revoke-sessions`).
  - Added a zero-dependency pure-Python ISO 18004 QR matrix encoder (`services/api/app/services/qr_svg.py`) and a dedicated **Settings → Mobile Connect** (`/settings/mobile`) page displaying an inline `<svg>` QR code, 6-digit PIN, copyable launch commands, iOS/Android home-screen instructions, and one-click disconnect for all mobile sessions.
- **PWA Home Screen Install & Mobile-Native App Shell**:
  - Added `manifest.webmanifest` (`standalone` display), `viewport-fit=cover`, iOS/Android home-screen icons (`192`, `512`, `maskable-512`, `apple-touch-icon`), dynamic `<meta name="theme-color">` tracking active tutor palettes and dark classroom stages, and a minimal static-shell `sw.js` served with `Service-Worker-Allowed: /` and `Cache-Control: no-store` (strictly bypassing `/api/*`, `/ws`, `/static/*`, and auth routes).
  - Upgraded mobile navigation and overlays: bottom-sheet scrollable `<Dialog>` on `< 640px` viewports (including the AI Connect Wizard), safe-area-aware bottom 4-tab bar with elevated `Toaster` and `UnsavedBar`, clear mobile AI-readiness pill, compact `/` Today & `/welcome` 4-step stepper, and 2-column sticky-preview `/tutors/:id?tab=assets` 27/27 audition grid.
- **Mobile Classroom & Deep Study Workflow Polish (`360×780` – `430×932`)**:
  - Added `PointerEvent` touch-draggable, 4-corner magnetic-snap 9:16 floating tutor PiP in classroom Board Mode (tap `< 8px` to return to Tutor Mode, drag to clear plot axes/sliders), plus lobby/paused overlay protection preventing PiP overflow and `playsinline` / `webkit-playsinline` / `disablePictureInPicture` video hardening.
  - Added graceful non-secure-context (`http://` LAN) microphone fallback guidance for typing/choice input, long-press-safe push-to-talk with floating capture pill, `16px` anti-iOS-zoom inputs, compact mobile interrupt control, and `≥ 44px` parameterized plot sliders & controls.
  - Added direct rear-camera problem photo capture (`<input accept="image/*" capture="environment">`) and gallery picker in **Solve Studio** with thumbnail preview, retake, and question-first mobile detail layout.
  - Added mobile-first layouts across study hubs: stacked `CourseHub` headers with auto-centered active tabs, 3-segment **Material Reader** (*Text / Ask Tutor / Quick Quiz*) with TOC drawer and selection action bar, bottom-drawer notebook/KP selectors in **Notes** and **Course Map**, 2×2 `min-h-12` FSRS rating controls, compact 3-column Progress KPIs, and `≥ 44px` touch targets across `360×780`, `390×844`, and `430×932`.

### Known limitations

- On plain LAN HTTP (`http://<LAN-IP>:8000`), mobile browsers disallow microphone capture (`getUserMedia` requires a secure context); use typing/quick-choice input or launch with `-TlsCert` / `-TlsKey` (or an HTTPS reverse proxy) for live phone microphone input.

## [1.0.0] - 2026-11-25

### Added

- **One-Key & Keyless Local Subscription Providers**:
  - Added native local subscription adapters for **Antigravity (`antigravity-acp` via `agy acp`)** and **ChatGPT / Codex (`codex-app-server` via `codex app-server`)** requiring zero API keys and zero base URLs, covering live teaching, course analysis, independent verification, and photo vision out of the box alongside local **Ollama / LM Studio** and 10+ single-key cloud presets (BigModel, SiliconFlow, DeepSeek, DashScope, Volcano Ark, Kimi, OpenRouter, Gemini, OpenAI, Anthropic).
  - Upgraded the 3-step Connect Wizard with local subscription badges, keyless setup guidance, free-tier filtering, and per-capability live testing.
- **Expanded 27/27 Tutor Motion Library & Single-Source Media Catalog (UM-1 / UM-2)**:
  - Established `libs/schemas/tutor_media_catalog.json` as the single source of truth for 27 active clip slots, 9 reserved 3-stage slots, 7 registered expression stills (`cheerful`, `caring`, `curious`, `focused`, `playful`, `thinking`, `praise`), and out-of-classroom still location mappings.
  - Upgraded all six built-in anime tutors (`雪川`, `沈砚`, `岚玥`, `初棠`, `青衡`, `澜音`) to **27/27 freshly curated MiniMax H3-Base clips (162/162 total, zero legacy fallbacks, `576×1024 @ 24fps` single-keyframe VP9 Profile 0, 73.72 MB total, every pack ≤ 14 MB, every clip ≤ 0.93 MB)** plus **42 registered 1080×1920 expression stills (7/7 per tutor)** and 6 Opus mono `intro_voice` clips (disabled by default per DM-3).
  - Enhanced `@companion-space/avatar-engine` with `Situation` / `OneShotKind` choreography, 4-clip lecture rotation, idle inserts, `settle_ms` reaction-to-speech handoff, two-tier prefetch, and 200 ms reduced-motion / static expression still switching, plus a full 27/27 + 7/7 audition view on `/tutors/:id?tab=assets`.
  - Extended `tools/tutorpack/cli.py` with `legacy-fix`, frequency-tiered 14 MB pack-budget adaptive CRF `ingest`, audio-visual `intro_voice` trimming, Sobel phase-correlated `stills` registration, FFmpeg-backed `validate --strict`, `sheet`, and `sync-licenses` (224 tracked assets in `assets/avatars/LICENSES.md`).
  - Added external pack discovery under `<storage_root>/avatar_packs/<tutor-id>/` and a `-ExcludeVideoClips` switch in `scripts/build-portable.ps1` for static-portrait + expression-still split packaging.
- **DeepTutor-Inspired Study Studio (Phases 1–4, SQLite Schema v10 → v13)**:
  - **Phase 1 — Structured Tree Retrieval & Interactive Parameterized Blackboard**: Zero-extra-dependency structured page retrieval (`retrieve_structured_pages` / `retrieve_with_structure`) across 1-hop `kp_edges`, `material_sections`, `chunks_fts`, and cached `toc_route` fallback; declarative parameterized `plot` blocks (≤ 4 bounded sliders, ≤ 8 keyframes, `mathjs/number` AST whitelist, zero `eval`) synchronized live via `<board_param>` classroom tags.
  - **Phase 2 — Dual-Loop "Ask a Question" Solve Studio (`/courses/:id/solve`, SQLite v11)**: Text/LaTeX or ≤ 8 MB screenshot upload with vision transcription, mandatory `ItemVerifier` dual-pass verification before coaching, honest disputed/unverified fallback, row-level step drilldown (`locate_step`), and independently verified past-exam isomorphic mimic drills with honest BKT discounting.
  - **Phase 3 — "What Your Tutor Remembers" Auditable 3-Layer Memory (SQLite v12)**: Lightweight structured traces (`learning_traces`, zero raw audio or chat dumps), evidence-verified course memories (`memory_facts`) and cross-course synthesis with clickable provenance links, plus full learner sovereignty to pin, edit, or permanently forget any item in `/courses/:id/progress` and `/settings/me`.
  - **Phase 4 — Immersive Material Reader & Course Block Notes (SQLite v13)**: Page-by-page Material Reader (`/courses/:id/materials/:mid/read`) with original page image/text toggle, KP mastery & past-exam frequency badges, highlight-to-ask explanations, read-aloud, save-to-note, and non-spoiler verified quick quizzes; Course Block Notes (`/courses/:id/notes`) reusing all 11 board block types, one-click capture from classroom/reader/solve, strictly read-only Diff suggestions (*"Ask tutor to fill pitfalls"*), one-click FSRS flashcard conversion, and Markdown / Anki TSV export.
- **Design System & Bundled Typography (U1)**: Tailwind CSS v4 semantic token architecture (Desk light surface, Classroom obsidian stage, warm paper board, 6 per-tutor accent themes), bundled `@fontsource-variable/geist` and `@fontsource-variable/noto-sans-sc` with idle prefetching, Lucide icon set, and 25+ accessible Base UI primitives (`Button`, `Dialog`, `ConfirmDialog`, `Drawer`, `Select`, `SegmentedControl`, `Slider`, `Switch`, `Tabs`, `Toaster`, `UnsavedBar`, `LevelMeter`, `ChoiceCardGroup`, `Stepper`, `FileDropzone`, `SecretInput`, etc.).
- **Single-Screen Video-Call Classroom & Lobby Resilience (U2a / U2b)**: Zero-scroll desktop classroom across `1440×900`, `1280×720`, `1366×633`, and `1280×585`, explicit 16-phase lesson state machine (`lobby` → `teaching` → `awaiting` → `judging` → `feedback` → `paused` → `reconnecting` → `recap`), `≥ 44×44px` bottom ControlDock, instant asynchronous Lesson Lobby (`/plan-items/:id/lesson`) with background preparation & embedded warmup, WebSocket auto-reconnect & tab-takeover, and unified `<TutorVideoBox>` in Sample Lesson & Lesson History replay.
- **Guided Student Journey (U3)**: `Today` home page (`/`), 4-step Welcome onboarding (`/welcome`), 5-step Course Setup wizard (`/courses/:id/setup`) with 4-stage reading progress and structured-control fallback interview, Course Hub tabs, Course Settings dialog (with rename/delete), rich Lesson Recap, and unified out-of-classroom tutor speech endpoint (`POST /api/v2/voice/speak`).
- **Tutor Gallery & Six Distinct Voices (U4)**: Interactive `/tutors` gallery with showcase orchestration, 7-column roster, 3-tab `/tutors/:id` editor (Persona, Voice/Theme, Assets) with partial updates and built-in reset, 3-step tutor import wizard, six distinct default Edge neural voices (`Yunxi`, `Yunjian`, `Xiaoyi`, `Xiaoxiao`, `Yunyang`, `HsiaoChen`) across built-in tutors, and global single-video playback coordinator (`I16`).
- **Learning Loop Visualization (U5)**: Custom accessible SVG charts (`MasteryGrid`, `ScoreBar`, `ScoreRing`, `WeightBar`, `MasteryBar`, `StudyCalendar`, `WeeklyMinutes`, `SegmentProgress`, `PrereqChain`), plan-diff tracking (`moved_earlier` / `moved_later` / `added` / `deferred`), two-view Course Map, clickable KP answer timeline, dedicated Review Session (`/courses/:id/review/session`) with post-answer feedback pause (`I14`), FocusShell Practice with reload recovery & debrief, and timeline Course History.
- **Classroom Depth & Mobile Video-Call Layout (U6)**: Line-by-line progressive `steps` reveal, all 3 mark styles with historical dimming, line-level pointer & *"lost from this line"* re-explanation, board clear pagination (`上一页 / 第 k / N 页 / 下一页`), block copy & lightbox zoom, themed Plot (legend + SVG hollow points & labels) & Mermaid diagrams, in-memory Transcript Drawer (`Shift+T` / 3rd column on `≥ 1600px`), `?` Shortcuts dialog, split / board-first draggable PiP switcher, mobile `< 768px` Teacher/Board dual-mode call layout (`I15`), WebAudio synthesized sound cues, and pre-warmed `MicrophoneCapture` with 3-cause permission guidance.
- **Partitioned Settings & Student Vocabulary Audit (U7)**: Six dedicated settings sections (`/settings/me`, `/settings/tutor`, `/settings/ai`, `/settings/voice`, `/settings/privacy`, `/settings/advanced`) with legacy route/hash redirects, embedded Test Chat, non-collapsing advanced role rows, structured `{code, message}` error coverage across all API routes (`test_u7_error_codes.py`), automated §6.2 student vocabulary audit in UI tour, and refreshed v1.0.0 demo video and showcase screenshots.

### Changed

- **Transparent AI Asset Provenance & Licensing (DM-1)**: Updated `assets/avatars/LICENSES.md`, `assets/THIRD_PARTY_NOTICES.md`, pack manifests, and documentation to record exact AI provenance — OpenAI Images 2.6 portraits and 42 expression stills under Apache-2.0, and local MiniMax H3-Base 162 motion clips and 6 voice references under the MiniMax H3 Community License Agreement (regional and no-training restrictions, `allow_redistribution: false`).
- **Portable Packaging**: Upgraded `scripts/build-portable.ps1` to `1.0.0` with the full v1.0.0 showcase screenshot set and optional `-ExcludeVideoClips` static split-pack mode.

### Fixed

- **Lossless Retired Built-In Tutor Filtering**: `TutorCatalog._normalize_recipe` now omits retired built-in character records whose static portrait assets no longer exist without deleting historical SQLite rows, keeping `/tutors` clean with zero broken images across upgrades.
- Wrong answers, *"I don't know"*, *"confused"*, and *"hint"* actions map deterministically to comfort/thinking/hint clips (`hint_finger` / `react_comfort` / `think_chin`) instead of praise (`I9`).
- Placement diagnostics are no longer silently marked skipped when course materials have not finished analyzing (`I13`).
- Unplanned courses no longer display *"today completed"* (`I12`).

### Removed

- Retired all 6 legacy global stylesheets (`tokens.css`, `classroom.css`, `setup.css`, `practice.css`, `progress.css`, `review.css`), removed `@layer legacy`, and eliminated all hardcoded hex color allowlists outside `theme.css` (`I4`).
- Removed the frontend license/generator card from `/tutors/:id?tab=assets` while preserving complete machine-readable license manifests, `assets/avatars/LICENSES.md`, `assets/THIRD_PARTY_NOTICES.md`, and backend license tests.

### Known limitations

- Windows portable archives are unsigned.
- Sherpa-ONNX offline STT and SenseVoice model weights remain optional and are not bundled in release archives.
- Bundled MiniMax H3-Base video clips and voice reference WAVs carry MiniMax H3 Community License regional and no-training restrictions (`allow_redistribution: false`); use `scripts/build-portable.ps1 -ExcludeVideoClips` when distributing purely Apache-2.0 static-portrait builds.

## [1.0.0-rc.2] - 2026-11-21

### Added

- WeChat-video-call style pure-video tutor component (`<TutorVideoBox>`) in `@companion-space/avatar-engine` with 9:16 vertical framing, dual-`<video>` 180 ms crossfade, missing-clip fallback chain, 15 s idle companion mode, instant interrupt recovery, and `prefers-reduced-motion` support.
- Six original anime tutors (`雪川`, `沈砚`, `岚玥`, `初棠`, `青衡`, `澜音`) shipping with initial 8/8 Tier 1 silent VP9 `.webm` video loop packs (`assets/avatars/packs/`) and normalized 24 kHz dry voice-clone reference WAVs (`assets/avatars/voices/`).
- 150 ms instant teaching reactions: objective grading `judge.preview` WebSocket frame, local quick-action triggers, and `recent_avatar_action` prompt context propagation.
- Single-image (PNG/JPG/WebP) instant tutor import and hardened `.tutorpack`/`.zip` archive validation (Zip-Slip, symlink, Windows reserved name, executable, and EBML/MP4 magic-byte checks) with HTTP 206 Range streaming.
- Standalone Python `.tutorpack` CLI toolchain (`tools/tutorpack/cli.py`), per-character prompt sheets (`tools/tutorpack/prompts/characters/`), and ComfyUI start/end-frame workflow template.
- Local GPU Sidecar real-time avatar protocol proxy (`/api/v2/avatar-drivers/*`, loopback-first + explicit LAN allowlist, TSVA/TSVF WebSocket bridge), independent Apache-2.0 reference template (`sidecars/local-gpu-avatar/`), and `/settings#avatar` management panel with Tier 3 cloud-live budget guardrails.

### Changed

- Upgraded tutor catalog recipes to `schema_version = 3` with transparent `v2 -> v3` migration and deterministic fallback for retired VRM/legacy character IDs.
- All six active built-in anime tutors are included cleanly in both portable Windows and Docker builds.

### Removed

- Retired 3D VRM runtime (`three`, `@pixiv/three-vrm`, `@react-three/*`, `wlipsync`, 37 frontend packages removed) and stripped non-redistributable / retired VRM and legacy portrait binaries from the public repository tree.

### Known limitations

- Release artifacts are unsigned.
- Sherpa STT and its model weights are optional and are not bundled.
- Optional local GPU neural avatar model hookup (LivePortrait / Ditto / MuseTalk) and real-microphone physical latency testing remain owner-environment validation items.

## [1.0.0-rc.1] - 2026-11-17

### Added

- Local-first course import, model-driven analysis, editable course maps, learner interview, placement, and study plans.
- Live text and voice classroom with parser-stable speech/board streaming, ordered audio, interruption, reconnect recovery, and playback-time next-beat preparation.
- Tutor library with reactive portraits and licensed VRM examples, voice selection, classroom animation, and audio-driven speaking level.
- Review cards, mistake review, and FSRS scheduling.
- Prerecorded sample lesson with option-specific feedback and a recap, playable without an API key.
- Read-only Markdown export of old conversations from Course History.
- Reproducible Windows x64 directory-package builder with pinned CPython 3.14.10, SHA-256 verification, and an isolated health/UI smoke test.
- Single-service Docker Compose deployment serving both API and web UI.

### Changed

- Replaced the legacy multi-service Caddy/web/API deployment with a loopback-only single service.
- Reframed the product around a real-model AI tutor; missing providers now fail visibly instead of using product mock responses.

### Removed

- Legacy mobile shell, adult mode, character builder, third-party Live2D/Spine bridge, and old multi-container deployment.

### Known limitations

- This release candidate is unsigned and is not published automatically.
- Four historical 2D portraits were excluded from portable and container artifacts until redistribution rights were verified (resolved in `1.0.0-rc.2` by replacing all built-in tutors with six original anime tutors).
- Sherpa STT and its model weights are optional and are not bundled.
- Course analysis and live teaching quality, clean-Windows onboarding, and physical audio latency still require release validation.
