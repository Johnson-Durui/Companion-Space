<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/readme/hero-en-dark.svg" />
  <source media="(prefers-color-scheme: light)" srcset="docs/images/readme/hero-en-light.svg" />
  <img alt="Companion Space — Bring your own textbooks and slides to a one-on-one AI lesson." src="docs/images/readme/hero-en-light.svg" width="100%" />
</picture>

<br />

**[▶ Watch *The Other End of Light* (86s)](https://johnson-durui.github.io/Companion-Space/film/?lang=en&play=1)** · **[Try Live (No Key)](https://johnson-durui.github.io/Companion-Space/demo/)** · **[Editable Slides](docs/demo/assets/lesson.pptx)** · **[Run Locally](#local-first-quick-start)** · **[简体中文](README.md)**

<br />

[![Play The Other End of Light — 86-second bilingual animated short featuring two figures looking toward a mountain observatory and starry sky.](docs/film/light-en.webp)](https://johnson-durui.github.io/Companion-Space/film/?lang=en&play=1)

*Click the poster to watch the 86-second bilingual short **The Other End of Light** (1080p / 720p, English & Chinese cuts with captions and original piano & strings score), ending with all 19 original AI tutors together.*

</div>

---

**Companion Space** is a **local-first, single-user, open-source (Apache-2.0) one-on-one AI tutoring app** that runs on your own computer. Import your own PDFs, PPTX slide decks, DOCX files, Markdown, plain text, or problem screenshots to build a source-linked course map—then study slide by slide with **19 original AI tutors**, experiment on interactive whiteboards and **5 playable sandboxed worlds**, and lock in weak points with **FSRS spaced repetition**.

---

## Watch the Film and Try Live

### ✦ *The Other End of Light* (86-Second Bilingual Short)

> **"Why does my pencil look broken in water?"**
> Follow one question from a study desk to a drop of water, a mountain observatory beneath the stars, and fiber-optic cables crossing the ocean. Six tutors appear in close-up—Lu Zhixing, Chutang, Qingheng, Yu Wanci, Xuechuan, and Ji Mingge—before the camera pulls back to reveal **all 19 original AI tutors together**: **Whatever you want to learn, we’re all here with you.**

| Premiere & Companion Activities | What’s Inside | Direct Links |
| :--- | :--- | :--- |
| ***The Other End of Light* (Full Film)** | 86-second English & Chinese cuts (`1080p` / `720p`), 6 jumpable chapters: `Pencil → A drop → Stars → Ocean → Home → Tutors` | [Watch in English](https://johnson-durui.github.io/Companion-Space/film/?lang=en&play=1) · [中文版](https://johnson-durui.github.io/Companion-Space/film/?play=1) |
| **Two Interactive Optics Labs** | Explore water refraction with Ji Mingge (`1.333 sin θ₁ = sin θ₂`), then match H / He / Hg NIST laboratory spectra to starlight absorption lines with Xuechuan | [Try Refraction & Spectra](https://johnson-durui.github.io/Companion-Space/film/?lang=en#experiment) · [Film Credits](https://johnson-durui.github.io/Companion-Space/film/?lang=en#credits) |
| **Original Short: *A Physics Lesson in a Cup of Tea*** | The earlier 38-second thermal physics short introducing dynamic equilibrium and negative feedback | [Rewatch 38s Short (EN Captions)](https://johnson-durui.github.io/Companion-Space/film/one-cup.html?lang=en) |

### ✦ Try a Live Lesson in Your Browser (Zero Installation, No API Key)

Open the [**interactive browser lesson**](https://johnson-durui.github.io/Companion-Space/demo/) with no account, installation, or API key. It runs in Chinese with pre-authored explanations and live interactive controls:

1. **Walk Through the Slides**: Start with *A Physics Lesson in a Cup of Tea* and click **请老师讲这一页** (*Explain this slide*) to trace heat flow from the heater to the air, or switch to **卡片精讲** (*Card view*). Download the [editable 6-slide PowerPoint](docs/demo/assets/lesson.pptx) to customize questions, equations, and speaker notes (in Chinese).
2. **Tune a Parameter**: Open the [**function whiteboard**](https://johnson-durui.github.io/Companion-Space/demo/#board) and drag the damping ratio slider **阻尼比** from `0.30` to `1.00` to see when the pendulum stops overshooting equilibrium.
3. **Take Over the Controls**: The [**temperature lab**](https://johnson-durui.github.io/Companion-Space/demo/#game-world) starts at `76°C`. Keep the water inside `42–62°C` for three consecutive steps, then finish the [**in-class concept blitz**](https://johnson-durui.github.io/Companion-Space/demo/#minigames).
4. **Switch Tutors & Subjects**: Switch live among [**7 playable tutors and browse all 19 characters**](https://johnson-durui.github.io/Companion-Space/demo/#roster), or switch tabs to the [**40-minute Grade-1 robotics class**](https://johnson-durui.github.io/Companion-Space/demo/#robotics) with [15 interactive activities](content/courses/robotics-intro-40min/README.md) (plus a 3-minute express mode).

<details>
<summary>Walkthrough hint: How do you bring the water from 76°C down to 56°C?</summary>

In the guided round of the thermal balance console, press **微调散热风阀** (*Adjust vent*) twice, then **开启恒温补偿** (*Enable compensation*) twice. The temperature sequence reads **`76 → 68 → 60 → 58 → 56°C`**, holding inside the green band for the final three steps.

Why does the first click drop only `8°C` when the vent is labeled `−12°C`? Because the heat source still adds `+4°C` each turn. The next round increases thermal drift, forcing you to rethink the sequence.

</details>

---

## Core Learning Experience

### 1. 19 Original Animated AI Tutors

Companion Space ships with **19 original tutor characters** spanning experimental science, humanities synthesis, Feynman-style recall, math derivations, debugging, exam sprints, and early-learning storytelling:

- **11 × 720p Flow HD Tutors**: Each packs 27 seamless silent classroom motion clips, a real-time lip-sync mouth atlas, and 7 expression stills—with **4 flagship tutors (Lu Zhixing, Yu Wanci, Ji Mingge, and Xuechuan)** also featuring lightweight 13-layer 2.5D rigs.
- **4 × 576p VP9 Dynamic Tutors** (Gu Qingyan, Tang Ling, Lu Mian, Su Feiyu): Full 27-slot motion loops plus 7 expression stills.
- **4 × Apache-2.0 Layered Puppets** (Tuantuan, Rongrong, Starshield, Tick-Tock): Lightweight 13-layer vector rigs that run effortlessly on any laptop.
- **Graceful 4-Tier Visual Fallback & Custom Tutors**: Automatically adapts across static stills, 27-slot loop packs, local GPU real-time streams, and cloud real-time streams based on your hardware and `prefers-reduced-motion`. Create or import your own tutors from a single portrait or via the [`.tutorpack` toolchain](tools/tutorpack/README.md).

[![Full roster of all 19 original animated AI tutors in Companion Space](docs/images/all-19-tutors-roster.jpg)](docs/images/all-19-tutors-roster.jpg)

### 2. Turn Your Own Study Materials Into a 1-on-1 Classroom

Once you connect a model, open **课程** (*Courses*) → **新建课程** (*New course*) → **创建并导入资料** (*Create and import*):

| Study Stage | What You Can Do |
| :--- | :--- |
| **Structure a Course** | Import `PDF`, `PPTX`, `DOCX`, `Markdown`, plain text, or images. Trace any concept back to its original page on the [**course map**](docs/images/course-map-showcase.png), and add past papers to inspect exam frequency and weight. No files handy? Try the [**7 built-in CC0 original practice packs**](content/sample-course/representative/README.md) (primary/middle/high school, CET-4, CET-6, IELTS, and law exam practice). |
| **Untangle the Hard Step** | Follow [**slide-by-slide explanations**](docs/images/ppt-classroom-showcase.png) or progressive derivations on the [**interactive whiteboard**](docs/images/classroom-showcase.png). Whenever a line loses you, click *"lost from this line"* to unpack that exact step. |
| **Practice & Active Reading** | Paste a problem or screenshot into [**问一题** (*Ask a problem*)](docs/images/solve-showcase.png) for independently verified, step-by-step hints—or highlight passages inside the [**reader**](docs/images/reader-showcase.png) to ask questions in context. |
| **Remember What You Learned** | Save whiteboard derivations and excerpts into [**course notes**](docs/images/notes-showcase.png) (exportable to **Markdown** and **Anki**), convert mistakes into flashcards, and review on schedule via **FSRS** from the [**Today**](docs/images/today-showcase.png) workspace. |

### 3. Five Playable Whiteboard Worlds × Five Visual Styles

Instead of passive text walls, the classroom turns tricky rules into interactive Canvas experiments inside sandboxed iframes—structured around a **Teach → Practice → Twist → Test** progression with deterministic rule verification:

- **5 Playable Archetypes**: `system_balancer` (Dynamic Balance) · `flow_router` (Feedback Routing) · `conveyor_triage` (Sample Triage) · `spatial_forge` (Spatial Synthesis) · `trajectory_lab` (Trajectory Lab)
- **5 Switchable Visual Styles**: `Flat Vector` · `Ink & Paper` · `Brass Instrument` · `Cozy Pixel` · `Paper-Cut Theatre`

[![Overview of all five playable whiteboard world archetypes and five visual styles](docs/images/game-world-5-styles.png)](docs/images/game-world-5-styles.png)

---

## Real Visual Walkthrough

| Slide-by-Slide Classroom | Interactive Function Whiteboard |
| :---: | :---: |
| [![Tutor beside highlighted slide and filmstrip thumbnails](docs/images/ppt-classroom-showcase.png)](docs/images/ppt-classroom-showcase.png) | [![Ji Mingge guiding a damped oscillation curve with live sliders](docs/images/classroom-showcase.png)](docs/images/classroom-showcase.png) |
| **Sandboxed Thermal Control World** | **In-Class Concept Matching Blitz** |
| [![Three linked gauges and deterministic 100/100 verified controls](docs/images/game-world-showcase.png)](docs/images/game-world-showcase.png) | [![Interactive classroom concept matching activity](docs/images/minigames-showcase.png)](docs/images/minigames-showcase.png) |

<details>
<summary>More screenshots: Course Map · Step-by-Step Solver · Today &amp; FSRS · LAN Mobile Classroom</summary>

| Course Map &amp; Exam Weighting | Ask a Problem (Independent Verification) |
| :---: | :---: |
| [![Course map with prerequisites and past-exam weights](docs/images/course-map-showcase.png)](docs/images/course-map-showcase.png) | [![Step-by-step guided calculus proof with independent verification](docs/images/solve-showcase.png)](docs/images/solve-showcase.png) |
| **Today Workspace &amp; FSRS Review Queue** | **LAN Mobile Classroom (`--mobile`)** |
| [![Daily briefing from Xuechuan with due FSRS cards](docs/images/today-showcase.png)](docs/images/today-showcase.png) | [![Three mobile classroom screens: slides, curves, and temperature controls](docs/images/mobile-classroom-showcase.png)](docs/images/mobile-classroom-showcase.png) |

Additional previews: [Welcome Screen](docs/images/welcome-showcase.png) · [AI Auto-Detection](docs/images/ai-connect-showcase.png) · [Document Reader](docs/images/reader-showcase.png) · [Course Notes & Export](docs/images/notes-showcase.png) · [Phone Pairing](docs/images/mobile-connect-showcase.png)

</details>

---

## Local-First Quick Start

> **Release note**: To experience the 19-tutor classroom and interactive worlds shown on this page, launch from the current `main` branch source. The earlier [Windows x64 Portable v1.0.0](https://github.com/Johnson-Durui/Companion-Space/releases/tag/v1.0.0) build ships 6 tutors (extract and double-click `start.bat`) and predates these updates.

### 1. Launch from Source (Windows / macOS / Linux)

Prerequisites: **Git**, **Python 3.12+**, and **Node.js 24+**. First launch requires internet access to install dependencies and build the frontend. Because the repository includes classroom media, a shallow clone is fastest:

```sh
git clone --depth 1 https://github.com/Johnson-Durui/Companion-Space.git
cd Companion-Space
```

| Operating System | Run from Repo Root | Useful Flags |
| :--- | :--- | :--- |
| **Windows (PowerShell / CMD)** | `.\start.bat` | `--port 8001` · `--mirror cn` · `--mobile` · `--offline` |
| **macOS / Linux** | `sh ./start.sh` | `--port 8001` · `--mirror cn` · `--mobile` · `--no-browser` |

Open [`http://127.0.0.1:8000/`](http://127.0.0.1:8000/) and click **进入示范课** on the [welcome screen](docs/images/welcome-showcase.png) to explore the local sample classroom even before connecting a model. Keep the terminal open and press `Ctrl+C` to stop.

### 2. Connect AI Models (Mix & Match Per Role)

Open [**连接 AI 服务** (*Connect AI services*)](docs/images/ai-connect-showcase.png) from the welcome screen or Settings. **Tutoring, document analysis, answer verification, vision, speech synthesis, and transcription can each use a separate model**:

- **Existing Local CLI Logins (No API Key)**: Auto-detects signed-in **Codex, Claude Code, Gemini CLI, Copilot CLI, or Antigravity** installations on your machine, supporting cross-model independent answer verification (access and limits follow your provider).
- **Local Inference**: Start **Ollama** or **LM Studio**, load a model, and select it in Settings—works offline alongside Windows `--offline`.
- **Cloud APIs**: Choose a provider, enter your key, and click **保存并测试** (*Save and test*). Tests send a real request and may incur charges; keys stay encrypted in local `vault.json`.

> If text chat works but screenshots fail, verify that the image-recognition role is bound to a vision-capable model.

### 3. Docker, Phone Access & Optional Local GPU Sidecars

<details>
<summary>Run with Docker Compose</summary>

Run this from the repository root, then open <http://127.0.0.1:8000> in a browser on this PC:

```sh
docker compose up --build -d
```

The port is published on `127.0.0.1` only, so no other device can open it. The root filesystem is read-only, and your data is in the `companion_data` volume. A container cannot use the CLI logins of this PC, and phones cannot join a class in it.

CI builds this container on Linux and goes through the sample lesson in a browser. Docker Desktop (Windows, macOS) is not checked automatically. If the page says 「请用本机浏览器打开伴学空间」 (*open Companion Space in a browser on this PC*), find the refused address in `docker compose logs` and add it to `COMPANION_LOCAL_PEERS` in `docker-compose.yml`.

Stop while keeping your data:

```sh
docker compose down
```

</details>

<details>
<summary>Phone LAN classroom, Windows offline mode, and startup flags</summary>

- **Phone on the same Wi-Fi**: On a trusted network, launch with `.\start.bat --mobile` or `sh ./start.sh --mobile` and follow the [pairing screen](docs/images/mobile-connect-showcase.png) to open the [mobile classroom](docs/images/mobile-classroom-showcase.png). Mobile browsers typically require trusted HTTPS (`--tls-cert` / `--tls-key`) for microphone input; typing always works.
- **Windows offline mode**: Prepare dependencies, frontend build, and local models online first, then run `.\start.bat --offline`.
- **Custom port & PyPI mirror**: Pass `--port 8001` if port `8000` is busy, or `--mirror cn` to use the Tsinghua PyPI mirror.

</details>

<details>
<summary>Optional Local GPU Sidecars: Neural Voice Cloning (Qwen3-TTS) &amp; Talking-Head Avatar (Ditto-TalkingHead)</summary>

On machines with a CUDA-capable NVIDIA GPU, you can run optional local sidecars (loopback `127.0.0.1` by default):

- **Local Neural TTS (`127.0.0.1:8001`)**:
  - Native Windows CUDA: `.\START-LOCAL-TTS.ps1` (`Qwen/Qwen3-TTS-12Hz-0.6B-Base` zero-shot voice cloning; supports `-CachedOnly` offline mode).
- **Local Real-Time Talking-Head Avatar (`127.0.0.1:8090`)**:
  - Native Windows CUDA: `.\START-LOCAL-AVATAR.ps1` (`Ditto-TalkingHead` PyTorch CUDA FP16), or connect any custom driver implementing the Apache-2.0 protocol in [`sidecars/local-gpu-avatar/README.md`](sidecars/local-gpu-avatar/README.md). If VRAM runs low or the sidecar disconnects, the frontend falls back to built-in loop packs or stills in under 1 second with zero interruption to audio or board state.

</details>

---

## Architecture and Privacy

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/readme/arch-en-dark.svg" />
  <source media="(prefers-color-scheme: light)" srcset="docs/images/readme/arch-en-light.svg" />
  <img alt="Companion Space local-first architecture and privacy boundary diagram" src="docs/images/readme/arch-en-light.svg" width="100%" />
</picture>

### Codebase Layout

- **Frontend & Modular Packages**: [`apps/web/`](apps/web/) (React + Vite SPA) backed by [`packages/board/`](packages/board/) (whiteboard & 5 sandboxed playable worlds), [`packages/avatar-engine/`](packages/avatar-engine/) (lip-sync & gesture choreography), and [`packages/api-client/`](packages/api-client/).
- **Single-Process Backend**: [`services/api/`](services/api/) (FastAPI + SQLite serving API, built web app, and local assets), plus [`tools/tutorpack/`](tools/tutorpack/README.md) and [`sidecars/local-gpu-avatar/`](sidecars/local-gpu-avatar/README.md).

### Privacy Posture & Honest Boundaries

- **Local Storage & Isolation**: Course files, FSRS progress, and encrypted credentials (`vault.json`) live locally in `storage/` (configurable via `COMPANION_DATA_DIR`), strictly partitioned per course by `space_id`. On Windows, close the app and run [`课程备份与恢复.bat`](课程备份与恢复.bat) (or cross-platform `python -m scripts.course_backup`) to archive courses without copying the credential vault.
- **Zero Telemetry & Ephemeral Voice**: Loopback-only (`127.0.0.1:8000`) with zero telemetry. Raw `16 kHz` microphone audio stays in memory and is never written to disk.
- **Class records are stored on your computer, and you can delete them**: What the tutor says, the board, and the questions are written to the local database, so that a class can go on after a break and be replayed later. Your answers and their marks are kept as learning records. You can delete the record of a class under **Course history** at any time; the summary, your answers, and your progress stay. Deleting a course also deletes the model replies cached for it.
- **You Choose the Tutor's Voice**: Until you do, nothing the tutor says leaves this PC. Microsoft's online voice sounds most natural and receives every sentence to turn it into speech. A voice on this PC or captions alone send nothing. With an AI model on this PC, the local voice is the default.
- **Your Provider Determines Data Routing**: Cloud APIs and networked CLI logins receive relevant excerpts, questions, images, or audio when you study. Review each role’s provider before importing sensitive materials, and verify critical AI explanations against your original textbook.

Further reading: [Privacy & Data](docs/privacy-and-data.md) · [Security Model](docs/security-model.md) · [Teaching & Content Safety](docs/safety-policy.md) · [Report a Vulnerability Privately](SECURITY.md)

---

## Roadmap and Contributing

### Release Evolution & Open Areas

- **`v1.0.0` Baseline**: Single-process local 1-on-1 classroom, 6 original tutors, course maps, FSRS review, and Windows portable build.
- **Current `main` Flagship Upgrade**: Expanded to **19 original tutors** (11× 720p Flow HD incl. 4 with 2.5D rigs + 4× 576p dynamic + 4× Apache-2.0 puppets), 5 sandboxed playable world archetypes × 5 visual styles, dual zero-API-key browser demos (thermal physics + 40-min robotics), and the 86-second bilingual short *The Other End of Light* with interactive optics labs.
- **Where Contributions Help Most**: Community `.tutorpack` tutors, additional local GPU voice & talking-head sidecar adapters, original CC0 cross-subject sample courses, and broader multilingual UI/lesson localization.

[Contributing Guide](CONTRIBUTING.md) · [Changelog](CHANGELOG.md) · [Issues](https://github.com/Johnson-Durui/Companion-Space/issues) · [CI & Tests](https://github.com/Johnson-Durui/Companion-Space/actions/workflows/ci.yml)

### License & Media Provenance

- **Source Code**: Licensed under [**Apache-2.0**](LICENSE). Parts of the learning workflow were inspired by [DeepTutor](https://github.com/HKUDS/DeepTutor).
- **Media Assets**: Tutor artwork includes AI-generated content; video clips, voice references, and film audio carry separate provenance and license terms (including redistribution and regional restrictions). See [**NOTICE**](NOTICE), [**Tutor Asset Licenses**](assets/avatars/LICENSES.md), [**Third-Party Notices**](assets/THIRD_PARTY_NOTICES.md), and [**Film Credits**](https://johnson-durui.github.io/Companion-Space/film/?lang=en#credits).
