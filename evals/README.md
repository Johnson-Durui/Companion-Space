# Measuring with a real model

These scripts talk to a model that you connect. They cost calls, they write to `evals/out/` only, and they never touch your own study data.

## One page, one lesson

The three lessons on the web page come from here. Each file in `students/` describes a learner: the page, the question, and one misunderstanding that the tutor is not told about.

```sh
python evals/page_lesson.py record refraction --base-url http://127.0.0.1:1234/v1 --model NAME
python evals/page_lesson.py read refraction --base-url http://127.0.0.1:1234/v1 --model NAME
python evals/page_lesson.py table
```

- `record` holds the lesson as the app does, with the same code. The student is a second conversation with the model: it sees the page and what the tutor says, never the plan or the answers. The lesson ends up in `evals/out/`.
- `read` has every sentence of the tutor checked by a third conversation, for errors and for answers that were given away.
- `table` prints the table. For the lessons in this repository: `python evals/page_lesson.py table --out docs/lessons`.

The address is any OpenAI-compatible one, for example that of LM Studio. The three published lessons took 29 to 36 calls each.

## The course map of a whole book

`python evals/analysis_eval.py` reads two courses of our own and compares the result with lists written by hand in `gold/`. It needs a `.env.eval` file with the connection. `--parse-only` checks the reading of the files without a model.

Last result, 17 November 2026: 12.5% and 20% of the expected topics found (goal 85%), 94% and 86% surplus topics (goal at most 30%), 12.5% and 4% of the exam questions linked to the right topic (goal 80%), all answers read correctly. Names are compared letter by letter, so a part of the gap is wording. The prompts were changed afterwards and not measured again.

## Sample courses of the seven kinds

See [README-representative-lessons.md](README-representative-lessons.md) (Chinese).
