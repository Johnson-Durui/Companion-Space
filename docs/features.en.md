# Features

The [README](../README.en.md) tells about the thing you will do most: hand in a page and understand it. This is the rest. [中文](features.md)

## From one page to a course

- **A single page:** a photo, PDF, slides, Word, Markdown or some text. Mark the sentence you are stuck on, or draw a frame around a part of a figure. The pages stay on the start screen, and so do the questions that are due.
- **A whole book or a pile of material:** create a course. The app reads everything, lists the topics and their order, and plans lessons on the days you choose. Every topic leads back to its page. How well it reads is [measured in the README](../README.en.md#what-it-cannot-do-yet).
- **Your own slides:** the tutor goes through them page by page and lights up the line being explained. Without slides, the app can write some from your material and save them as .pptx.

![A lesson: a slide on the left, the tutor on the right, small pictures of all slides below](images/ppt-classroom-showcase.png)

## In class

- The tutor writes formulas, draws figures and plots functions whose values you can drag. Click the line you lost, and the explanation starts again there.
- Type, speak or tap at any time, and interrupt whenever you like.
- Between explanations there are short games (match, order, sort, find the mistake, quick answers) and small experiments (balance, connect, sort, fit, throw). They run in a sealed frame, and rules decide the result.
- The recap shows what you believed, what you said, the questions you answered and what comes tomorrow.

![A small experiment in class: turning dials until a system is in balance again](images/game-world-showcase.png)

## Practice and review

- **Solve a problem:** paste it or take a photo. The app solves and checks it first, then helps you step by step.

![Solving a problem: the problem on the left, hints on the right](images/solve-showcase.png)

- **Today:** what is due, the next lesson, your last pages. [FSRS](https://github.com/open-spaced-repetition/py-fsrs) decides when to ask again.
- **Papers:** import past papers and see which topics come up often; photograph a paper you wrote and have it marked.
- **Notes:** keep what was on the board and what you marked, and export a note to Markdown or a basic Anki text file.
- **Before an exam:** enter the date, and the last week gets a plan of its own.

## Seven kinds of courses

Primary school, junior and senior high school, CET-4, CET-6, IELTS and the Chinese law master's exam. Each comes with a [sample course of our own](../content/sample-course/representative/README.md) (CC0) and with its own exercises, such as dictation, speaking, recitation and marking by a rubric.

## On the phone

With PC and phone in the same Wi-Fi, start with `.\start.bat --mobile` or `sh ./start.sh --mobile` and scan the QR code under 设置 · 手机连接. The microphone of the phone needs a certificate (`--tls-cert`, `--tls-key`). Do this only in a network you trust.

## Without the internet

Install the app and a local model while you are online, then start with `.\start.bat --offline`. Online models, voices and speech recognition are switched off.

## Voices and faces

- The tutor's voice: Microsoft's online voice, a voice on this computer, or captions only. Every tutor can also get another speech service.
- With an NVIDIA graphics card you can clone a voice (`START-LOCAL-TTS.ps1`) and drive the picture (`sidecars/local-gpu-avatar`) on your own PC.
- Make your own tutor: import one portrait, or pack one with the [tutorpack tool](../tools/tutorpack/README.md).

## Backup, Docker and options

- Close the app and double-click `课程备份与恢复.bat`, or run `python -m scripts.course_backup`, to save courses as a zip. It holds no keys.
- Docker: `docker compose up --build -d`, then open <http://127.0.0.1:8000> on this computer. The port is open to this computer only. The container cannot use subscriptions you are logged in to and does not serve phones. If the page asks you to use the browser of this computer, find the refused address in `docker compose logs` and add it to `COMPANION_LOCAL_PEERS` in `docker-compose.yml`.
- Options: `--port 8001` takes another port, `--mirror cn` uses mirrors in China, `--no-browser` does not open the browser.
- Study data is in `storage/`, in the download in `data/`. `COMPANION_DATA_DIR` moves it.
