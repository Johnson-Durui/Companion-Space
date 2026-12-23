# Privacy and Data Handling

Companion Space is built around a strict **local-first** principle: your textbooks, past exams, study progress, and API credentials stay on your own computer.

## Default Privacy Posture

- **Loopback-only server**: Runs on `127.0.0.1:8000` with no telemetry, analytics beacons, or mandatory cloud accounts.
- **Server-side encrypted credentials**: API keys are stored only in the backend encrypted vault (`vault.json`), never in browser `localStorage` or frontend state.
- **Explicit external requests**: Network calls occur only when you actively analyze materials, chat/study in a live lesson, test a connection, or synthesize/transcribe speech through a provider you configured.
- **The tutor's voice is your choice**: Until you choose, the tutor speaks only with a voice on this PC. The choices are in Settings → 老师与声音 (*Tutor and voice*):
  - *Microsoft's online voice*: every sentence the tutor says is sent to `speech.platform.bing.com`, a service of Microsoft, which returns the audio. No account is needed.
  - *A voice on this PC*: nothing is sent. The app uses an installed offline voice, otherwise a voice of your system. It never uses the browser's online voices.
  - *Captions only*: no voice.
  - A speech service that you assign yourself (such as ElevenLabs or Gemini) gets every sentence in the same way.

  If a chosen voice fails, a voice on this PC stands in for it, never another online service. The badge at the top of the page says whether anything goes to an online service, and names it.

## Data Categories

### Stored Locally on Disk (`COMPANION_DATA_DIR`, default `./storage`)

- **Course materials & parsed index**: Uploaded PDF, PPTX, DOCX, Markdown, plain-text, and image files alongside extracted chunks, page references, and course maps.
- **Verified item bank & study plans**: Extracted/generated check items, verification status, learner interview preferences, placement results, and versioned study plans.
- **Learning evidence & FSRS cards**: Your answers with their marks, per-knowledge-point mastery probabilities, review flashcards, mistake cards, and class summaries.
- **Class records**: What the tutor says, the board, and the questions of every class (`lesson_events` in `companion.db`). They let a class go on after a break or a restart, and they are what a replay plays. What you say or type in between is sent to your model provider to be understood, and is not part of the record. Answers to questions are kept as learning evidence.
- **Your own words for the next class**: A few of them are kept in `companion.db`, so that a class can take them up again: the question you start a page lesson with, what you expected, your summary, and what your answers showed that you had misunderstood (`lesson_plans`, `lessons`, `misconceptions`). Deleting a class record leaves them; deleting the course, or the page lesson, removes them.
- **Cached model replies**: What your model answered outside live teaching, for example about a textbook page (`llm_cache` in `companion.db`), so that an interrupted analysis does not pay twice. Each reply is kept with the course it is about.
- **Settings & custom tutors**: Partitioned user preferences, imported portraits / `.tutorpack` archives, and the encrypted `vault.json` credential store.

### Kept Strictly Ephemeral in Memory (Never Persisted to Disk)

- **Raw microphone audio**: Live `16 kHz` PCM16 voice buffers and Silero VAD frames exist only in memory during active speech capture and are discarded immediately after transcription.
- **The transcript drawer (`Shift+T`)**: The list of what you and the tutor said is held in the browser and emptied when you leave the class. The tutor's sentences are stored separately as part of the class record (see above). Nothing said in class is written to server logs.
- **Streaming deltas & audio chunks**: Partial LLM token streams, TTS audio buffers, and short-lived owner session tokens.

## Cross-Course Isolation

All course data is partitioned by `space_id` in SQLite. Context retrieved during analysis, lesson preparation, or live teaching for one course never reads materials, notes, or evidence belonging to another course.

## Backup & Deletion

Use `python -m scripts.course_backup backup DATA_DIR NEW_ZIP` from the application directory to save a course snapshot. It includes the SQLite progress database, original course files and local tutor/scene assets. It excludes the credential vault, key file, pairing sessions and model caches. Keep the ZIP private. Close the application for large backups so that file copying does not delay course writes.

Use `python -m scripts.course_backup restore ZIP NEW_DATA_DIR` to verify and restore into a fresh directory. Start with `COMPANION_DATA_DIR` pointing at that directory and reconnect model providers if needed. The previous data directory remains available.

- **Course history → Delete class record** removes what the tutor said and showed in one class. The summary, your answers, your review cards, and your progress stay. The class can't be replayed afterwards.
- Deleting a course from **Course Hub → More → Delete Course** removes its materials, chunks, plans, lessons, class records, review records, and cached model replies from your local data directory. Cached replies whose course is unknown (kept by version 1) are removed with the first course you delete.
- Removing one file from **Course Hub → Materials** deletes the file, its pages and text excerpts, and the questions you have not answered. Questions you have already met stay in this course together with your answers, review cards, and mistake book. Delete the course to remove them as well.
- If you back up `storage/` (or `companion_data` in Docker), treat the backup archive as confidential personal data and prefer encrypted storage if copying it off your machine.
