<div align="center">

# Companion Space · 伴学空间

**Bring your own textbooks and slides to a one-on-one AI lesson. Start with the page that stumped you.**

[**Try a lesson**](https://johnson-durui.github.io/Companion-Space/demo/) · [Watch the 86-second film in English](https://johnson-durui.github.io/Companion-Space/film/?lang=en&play=1) · [Editable slides](docs/demo/assets/lesson.pptx) · [Run locally](#run-locally) · [简体中文](README.md)

[![Play The Other End of Light. Two figures look toward a mountain observatory and a starry sky above the clouds.](docs/film/light-en.webp)](https://johnson-durui.github.io/Companion-Space/film/?lang=en&play=1)

</div>

## The Other End of Light

Why does a pencil look broken in water? Follow that question from a desk to a microscope, the stars, and fiber-optic cables beneath the ocean. The 86-second film is available in Chinese and English and ends with all 19 tutors together. **Whatever you want to learn, we’re all here with you.**

[Try the refraction and spectrum activities](https://johnson-durui.github.io/Companion-Space/film/?lang=en#experiment) · [Film credits](https://johnson-durui.github.io/Companion-Space/film/?lang=en#credits)

## A Physics Lesson in a Cup of Tea

[Rewatch the original 38-second film with English captions](https://johnson-durui.github.io/Companion-Space/film/one-cup.html?lang=en)

**If the temperature stays the same, is heat still flowing?** The heater is on and steam is rising from the cup. Suppose the water takes in 60 joules of heat every second and loses just as much. The thermometer holds steady. What would happen if you opened the cooling vent a little wider?

Listen to the tutor, then take over the temperature controls. The six-slide PowerPoint includes editable questions, equations and speaker notes in Chinese.

## Try the temperature experiment

[Open the browser lesson](https://johnson-durui.github.io/Companion-Space/demo/). It runs in Chinese with prewritten explanations and interactive exercises. You don’t need an account, an API key, or a local installation.

1. **Follow the heat.** On the first slide, click **请老师讲这一页** (Explain this slide). Follow the heat from the heater to the air. Switch to **卡片精讲** to revisit each point.
2. **Change one variable.** Open the [whiteboard](https://johnson-durui.github.io/Companion-Space/demo/#board) and drag the damping ratio slider **阻尼比** from 0.30 to 1.00. Does the pendulum still swing past the midpoint?
3. **Take control.** The [temperature experiment](https://johnson-durui.github.io/Companion-Space/demo/#game-world) starts at 76°C. Keep it between 42°C and 62°C for three consecutive turns.

<details>
<summary>How can you get from 76°C to 56°C?</summary>

In the first round, press **微调散热风阀** (Adjust vent) twice, then **开启恒温补偿** (Enable compensation) twice. The readings are **76 → 68 → 60 → 58 → 56°C**. The last three are all in the green band.

Why does the first click lower the temperature by only 8°C when the button says −12°C? The heat source adds 4°C every turn. It gets stronger in the next round. Will the same sequence still work?

</details>

The browser lesson lets you switch between seven tutors and browse [all 19 original characters](docs/images/all-19-tutors-roster.jpg). For a different subject, open the [40-minute robotics class](https://johnson-durui.github.io/Companion-Space/demo/#robotics) with [15 activities](content/courses/robotics-intro-40min/README.md).

## Study with your own materials

Companion Space is a single-user application with 19 original AI tutors. It runs on your computer. Once you connect a model, go to **课程** (Courses) → **新建课程** (New course) → **创建并导入资料** (Create and import). Start with one document and pick a topic from the course map.

| Local app · Slide walkthrough | Local app · Interactive lab |
| :---: | :---: |
| [![A tutor beside the highlighted slide and slide thumbnails](docs/images/ppt-classroom-showcase.png)](docs/images/ppt-classroom-showcase.png) | [![Three linked gauges and controls for the temperature experiment](docs/images/game-world-showcase.png)](docs/images/game-world-showcase.png) |

| Goal | What to try |
| --- | --- |
| Plan a course | Import PDFs, PPTX slides, DOCX files, Markdown, plain text, or images. Use the [course map](docs/images/course-map-showcase.png) to trace a topic back to the source page. Add past papers to see which topics come up often. |
| Work through a difficult step | Pick a tutor and follow a slide or a derivation on the [whiteboard](docs/images/classroom-showcase.png). Point to the line where you lost the thread and ask the tutor to break it down. |
| Practice a problem | Paste a question or screenshot into [问一题](docs/images/solve-showcase.png) for step-by-step guidance. In the [reader](docs/images/reader-showcase.png), highlight a passage to ask about it in context. |
| Pick up tomorrow | Turn board work into [notes](docs/images/notes-showcase.png) and tricky points into flashcards. FSRS schedules reviews from your answers. [Today](docs/images/today-showcase.png) shows the cards due and your next lesson. |

Need a starting point? Import one of the [seven original practice sets](content/sample-course/representative/README.md). The [simulations](docs/images/game-world-5-styles.png), [short exercises](docs/images/minigames-showcase.png), and speech features available in a lesson depend on its content, your models, and the installed media.

## Run locally

**Use the source from this revision for the classroom shown here.** The [Windows x64 portable release, v1.0.0](https://github.com/Johnson-Durui/Companion-Space/releases/tag/v1.0.0), is an earlier build with six tutors. To try that version, extract the ZIP and double-click `start.bat`.

### Start from source

Install Git, Python 3.12 or later, and Node.js 24. The first launch needs internet access to install dependencies and build the web app. The repository includes classroom media, so allow time for the download.

```sh
git clone --depth 1 https://github.com/Johnson-Durui/Companion-Space.git
cd Companion-Space
```

| System | Run from the repository root |
| --- | --- |
| Windows PowerShell | `.\start.bat` |
| macOS or Linux | `sh ./start.sh` |

Open [127.0.0.1:8000](http://127.0.0.1:8000/) and select **进入示范课** on the [welcome screen](docs/images/welcome-showcase.png) to try a sample lesson before connecting a model. Keep the terminal open. Press `Ctrl+C` to stop the server.

### Connect a model

Open [连接 AI 服务](docs/images/ai-connect-showcase.png) (Connect AI services) on the welcome screen or in Settings.

- **Existing CLI login.** Scan your computer for a signed-in Codex, Claude Code, Gemini CLI, Copilot CLI, or Antigravity installation. Access and usage limits depend on your provider.
- **Local inference.** Start Ollama or LM Studio, load a model, then select the service and model in Settings.
- **Cloud API.** Select a provider, enter your key, and choose **保存并测试** (Save and test). Connection tests make real requests and may incur charges.

You can assign different models to tutoring, document analysis, answer checking, and image recognition. If text works but screenshots fail, check that the image recognition model supports vision. Speech synthesis and transcription have separate settings.

<details>
<summary>Phone access, offline mode and startup options</summary>

- **Phone access.** On a trusted network, run `.\start.bat --mobile` or `sh ./start.sh --mobile`. Follow the [pairing screen](docs/images/mobile-connect-showcase.png) to open the [mobile classroom](docs/images/mobile-classroom-showcase.png). Mobile browsers generally require trusted HTTPS for microphone access. You can also type your answers.
- **Windows offline mode.** Prepare the dependencies, web build, and local models first. Then run `.\start.bat --offline`. Cloud APIs and subscriptions that require a network connection will be unavailable.
- **Port in use.** Add `--port 8001` to the launch command and open `http://127.0.0.1:8001/`.
- **Slow Python downloads.** Add `--mirror cn` to use the Tsinghua PyPI mirror.

</details>

<details>
<summary>Run with Docker Compose</summary>

From the repository root, start the service. Once it has finished starting, check the health endpoint.

```sh
docker compose up --build -d
curl http://127.0.0.1:8000/healthz
```

The default configuration binds to port `8000` on the loopback interface. The `companion_data` volume is mounted at `/data`. The container does not automatically inherit CLI logins from your host. Use `docker compose down` to stop the service and keep the data volume.

</details>

## Data and privacy

By default, course files, progress, and encrypted credentials live in `storage/` on your computer. Set `COMPANION_DATA_DIR` to choose another location. On Windows, close the app before running `课程备份与恢复.bat` to back up a course. Keep those archives private.

**Your choice of provider determines where requests go.** A cloud service or networked CLI may receive relevant excerpts, questions, images, or audio. Check each service before importing sensitive materials. AI tutors can make mistakes, so verify important claims against the original source.

[Privacy and data](docs/privacy-and-data.md) · [Security model](docs/security-model.md) · [Teaching and content safety](docs/safety-policy.md) · [Report a vulnerability privately](SECURITY.md)

## Development and contributions

[React](apps/web/) and [FastAPI](services/api/) share a local server, with SQLite for learning records. The [whiteboard](packages/board/), [avatar engine](packages/avatar-engine/), and [API client](packages/api-client/) are separate packages. To build your own tutor, see the [`.tutorpack` tools](tools/tutorpack/README.md) and the [optional local GPU avatar service](sidecars/local-gpu-avatar/README.md).

[Contributing](CONTRIBUTING.md) · [Issues](https://github.com/Johnson-Durui/Companion-Space/issues) · [Tests and builds](https://github.com/Johnson-Durui/Companion-Space/actions/workflows/ci.yml) · [Changelog](CHANGELOG.md)

Source code is licensed under [Apache-2.0](LICENSE). [DeepTutor](https://github.com/HKUDS/DeepTutor) inspired parts of the learning workflow. Tutor artwork includes AI-generated content. Video, voice, and other media have separate terms, including redistribution and regional restrictions. See [NOTICE](NOTICE), [tutor licenses](assets/avatars/LICENSES.md), [third-party notices](assets/THIRD_PARTY_NOTICES.md), and [film credits](https://johnson-durui.github.io/Companion-Space/film/?lang=en#credits).
