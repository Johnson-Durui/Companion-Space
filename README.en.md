<p align="center">
  <a href="https://johnson-durui.github.io/Companion-Space/"><img src="docs/images/hero-2.0-en.webp" width="100%" alt="A pencil stands at an angle in a glass of water and looks broken at the surface. Beside it: Companion Space. Hand the page you don't understand to a teacher who draws, asks back, and stays until you can explain it."></a>
</p>

<p align="center">
  <a href="https://johnson-durui.github.io/Companion-Space/"><b>Watch a lesson in the browser</b></a> ·
  <a href="https://johnson-durui.github.io/Companion-Space/film/">86-second film</a> ·
  <a href="https://github.com/Johnson-Durui/Companion-Space/releases/latest">Download for Windows</a> ·
  <a href="README.md">简体中文</a>
</p>

# Companion Space

It is eleven at night and one page makes no sense. Take a photo, mark the sentence you are stuck on, and a teacher starts right there: asks what you think, draws while talking, and in the end asks you to explain it in your own words. The app writes down what you had wrong and asks again tomorrow.

Companion Space runs on your own computer. It is free and open source. The lessons need an AI model: a subscription you already have, a model on your PC, or an API key.

**The interface and the lessons are in Chinese.** This page describes them in English.

![The tutor Lu Zhixing teaches refraction. The student says that the line of sight bends when it enters the water. On the board the tutor draws light leaving the tip of the pencil, bending at the surface and reaching the eye. At the end the student explains it, and the mark beside the misunderstanding moves from "still believes it" to "let go of it".](docs/images/lesson-2.0.webp)

These are three moments of one real lesson. [The whole lesson](https://johnson-durui.github.io/Companion-Space/) plays on the web page.

## What happens in this lesson

Xiaoman is in the eleventh grade and brings the page on refraction. The question: the pencil is straight, so why does it look broken in water? Behind it is a misunderstanding that the tutor is not told about: we see things because our gaze travels from the eye to the object, and in water the gaze gets bent.

> **Tutor:** Imagine you look at the tip of the pencil from above, at an angle, and poke straight at it with your hand. Will you hit it, or miss?
>
> **Xiaoman:** I'd miss, I think. My line of sight bends as soon as it enters the water, and my hand won't bend with it.
>
> **Tutor:** "My line of sight bends as soon as it enters the water." You are right that you would miss. But that half of the sentence runs the wrong way round.

The tutor draws how light leaves the tip, bends at the surface and enters the eye, and answers one more doubt. Then come two questions Xiaoman has never seen: a tile at the bottom of a pool, and light passing from water into glass. At the end Xiaoman explains it to a classmate:

> **Xiaoman:** What you see is the place your eye traces back to, and that needn't be the real one. Light from under the water bends on its way out, so everything looks shallower and the pencil looks broken. Take it out, the light doesn't bend, and it is straight again.

The second lesson is about conditional probability. Azhe is sure that "it's 99% accurate, so if it says I'm ill, I'm 99% ill". The tutor picks up exactly that: "This one sentence is where it goes wrong. The two really don't mean the same." The third lesson is about one word in an old Chinese story. (The lessons are in Chinese; the quotes are translated here.)

## Start

**Windows:** on the [download page](https://github.com/Johnson-Durui/Companion-Space/releases/latest) take the file that ends in `windows-x64.zip`, unpack it into a folder of your own and double-click `启动 Start.bat`. You need neither Python nor Node.js. Windows may say "Windows protected your PC", because this download has no paid code signature: choose "More info", then "Run anyway". The download page lists the SHA-256, so you can check the file first.

**macOS, Linux, or from source:** install Git, Python 3.12 or newer and Node.js 24 or newer first.

```sh
git clone --depth 1 https://github.com/Johnson-Durui/Companion-Space.git
cd Companion-Space
sh ./start.sh
```

On Windows the last line is `.\start.bat`. The browser opens <http://127.0.0.1:8000/> by itself.

Drop a page into it, click the sentence you do not understand, and press 开讲 (*start the lesson*).

![A page of a textbook with one caption marked in yellow. On the right: "What don't you understand?", the student's question, the tutor Xuechuan and the start button.](docs/images/page-2.0.webp)

## Connect a model

| What you use | How to connect it | What leaves this computer |
| --- | --- | --- |
| A subscription you have | Be logged in to Codex, Claude Code, Gemini CLI, Copilot CLI or Antigravity on this computer. The app finds it. | The page, what you say and the parts of the course that belong to it go to that service. |
| A model on your PC | Open Ollama or LM Studio first. | Nothing. |
| An API key | Choose the service and paste the key. It is stored encrypted, on this computer only. | As in the first row, to the service you choose. |

Photos need a model that can read pictures. The tutor's voice is chosen separately, and the app asks once before the first lesson with sound: Microsoft's online voice (every sentence is sent to Microsoft), a voice on this computer, or captions only. Without a model you can still watch the sample lesson in the app.

## Things you can check yourself

- Three clicks lead from the first screen into the lesson; the very first time the app also asks about the voice. [This test](tests/e2e/one-page.spec.ts) counts them.
- A question is asked only after it has been solved a second time without the answer in sight, with the same result. See [check_items.py](services/api/app/teaching/check_items.py).
- The app listens on 127.0.0.1 only and has no statistics or telemetry. What it stores and what it sends is written down in [Privacy](docs/privacy-and-data.md) and [Security model](docs/security-model.md).
- The complete records of the three lessons are in [docs/lessons](docs/lessons), together with the faults that were found in them.

## How it works

```mermaid
flowchart LR
  page["Your page<br/>photo, PDF, slides, text"] --> read["Find every sentence<br/>and its place on the page"]
  read --> plan["Prepare: what you may have wrong,<br/>new questions, each solved twice"]
  plan --> lesson["Teach: ask, draw,<br/>let you explain it"]
  lesson --> memory[("Database on this computer<br/>what you believed, what you said,<br/>when to ask again")]
  memory -- tomorrow --> lesson
  model(["The model you connect"]) -.- plan
  model -.- lesson
```

## What has been measured

All three lessons were recorded on 23 December 2026 with `claude-opus-5-6`, in one take each, and not a word was changed. One trial had been recorded before. It showed five things to improve, and they were improved before the real recording.

The student is played by the same model. It is a second conversation that was given the misunderstanding and sees only the page and what the tutor says. The tutor does not know what the student has wrong. Afterwards a third conversation checked every sentence of the tutor.

| Lesson | Misunderstanding found | Answer given away before the first try | Factual errors | Understanding checked | Student at the end |
| --- | --- | --- | --- | --- | --- |
| “是吾剑之所从坠”，“是”错在哪儿？ | yes | no | 0 | yes | let go of it |
| 99% 准的检测，阳性怎么才 16.7%？ | yes | no | 0 | yes | let go of it |
| 水里的铅笔，怎么像断了？ | yes | 1 of 2 | 0 | yes | let go of it |

The one answer that was given away is at the end of the pencil lesson: before asking for the explanation, the tutor had already said both halves of it.

```sh
python evals/page_lesson.py table --out docs/lessons
```

No human student took part. The records show how the tutor teaches. They do not show how much better anybody does in an exam afterwards. [evals/README.md](evals/README.md) explains how to record a lesson of your own.

## Nineteen tutors

![Portraits and names of the nineteen tutors: Xuechuan, Shen Yan, Lanyue, Chutang, Qingheng, Lanyin, Lingyao, Xia Xingye, Gu Qingyan, Tang Ling, Lu Mian, Su Feiyu, Lu Zhixing, Yu Wanci, Ji Mingge, and the puppets Tuantuan, Rongrong, Star Shield and Dida.](docs/images/tutors-2.0.webp)

Each explains in a different way. Fifteen portraits breathe, blink, turn their heads and speak; four tutors are puppets. You can also [make your own](tools/tutorpack/README.md).

Beyond a single page the app turns a whole book or your own slides into a course, plans reviews and the weeks before an exam, solves a problem with you, runs on your phone, or works without any internet. See [Features](docs/features.en.md).

## What it cannot do yet

- The interface and the lessons are in Chinese only.
- There is no age check and there are no parental controls. For a child, an adult should set it up.
- AI makes mistakes. No factual error was found in the three lessons above, but no other lesson comes with that promise. Check what matters against your book.
- Teaching in 2.0 has been tried for real with `claude-opus-5-6` only. The other services are connected as their public documentation describes and tested against stand-ins. How well they teach is not known.
- The course map of a whole book is not reliable yet. When it was last measured, on 17 November 2026 with two courses of our own, it found only 12.5% and 20% of the expected topics; the goal is 85%. It was changed afterwards and has not been measured again (`python evals/analysis_eval.py`).
- Phone browsers allow the microphone only over https. In a plain Wi-Fi, type or tap your answers.
- The Docker container is checked by CI on Linux. Nobody has tried it with Docker Desktop.

## Development

[Contributing](CONTRIBUTING.md) · [Changelog](CHANGELOG.md) · [Report a security problem](SECURITY.md) · [Ask a question](https://github.com/Johnson-Durui/Companion-Space/issues)

[![CI](https://github.com/Johnson-Durui/Companion-Space/actions/workflows/ci.yml/badge.svg)](https://github.com/Johnson-Durui/Companion-Space/actions/workflows/ci.yml)

The code is licensed under [Apache-2.0](LICENSE). Pictures, clips, voices and fonts have their own terms, see [asset licensing](docs/asset-licensing.md). Parts of the learning flow were inspired by [DeepTutor](https://github.com/HKUDS/DeepTutor).
