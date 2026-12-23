from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from uuid import NAMESPACE_URL, uuid5

from app.llm.json_guard import restore_formulas

CURRENT_SCHEMA_VERSION = 18


@dataclass(frozen=True)
class Migration:
    source_version: int
    target_version: int
    apply: Callable[[sqlite3.Connection], None]


def _execute(conn: sqlite3.Connection, statements: tuple[str, ...]) -> None:
    for statement in statements:
        conn.execute(statement)


def migrate_v1_to_v2(conn: sqlite3.Connection) -> None:
    _execute(conn, (
        """CREATE TABLE pairing_challenges (
            id TEXT PRIMARY KEY, code_hash TEXT NOT NULL,
            attempts_remaining INTEGER NOT NULL CHECK(attempts_remaining >= 0),
            expires_at TEXT NOT NULL, created_at TEXT NOT NULL
        )""",
        "CREATE INDEX idx_pairing_challenges_expires_at ON pairing_challenges(expires_at)",
        """CREATE TABLE trusted_devices (
            id TEXT PRIMARY KEY, name TEXT NOT NULL,
            refresh_token_hash TEXT NOT NULL UNIQUE,
            refresh_expires_at TEXT NOT NULL, created_at TEXT NOT NULL,
            last_seen_at TEXT NOT NULL
        )""",
        "CREATE INDEX idx_trusted_devices_refresh_expires_at ON trusted_devices(refresh_expires_at)",
        "ALTER TABLE owner_sessions ADD COLUMN device_id TEXT",
        "CREATE INDEX idx_owner_sessions_device_id ON owner_sessions(device_id)",
    ))
    conn.execute("PRAGMA user_version = 2")


def migrate_v2_to_v3(conn: sqlite3.Connection) -> None:
    _execute(conn, (
        "ALTER TABLE trusted_devices ADD COLUMN previous_refresh_token_hash TEXT",
        "ALTER TABLE trusted_devices ADD COLUMN previous_refresh_expires_at TEXT",
        """ALTER TABLE trusted_devices ADD COLUMN
            previous_refresh_uses_remaining INTEGER NOT NULL DEFAULT 0
            CHECK(previous_refresh_uses_remaining >= 0)""",
        """CREATE UNIQUE INDEX idx_trusted_devices_previous_refresh_token_hash
            ON trusted_devices(previous_refresh_token_hash)
            WHERE previous_refresh_token_hash IS NOT NULL""",
    ))
    conn.execute("PRAGMA user_version = 3")


def migrate_v3_to_v4(conn: sqlite3.Connection) -> None:
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(sessions)")}
    additions = {
        "tts_connection_id": "ALTER TABLE sessions ADD COLUMN tts_connection_id TEXT",
        "tts_model_name": "ALTER TABLE sessions ADD COLUMN tts_model_name TEXT",
        "tts_playback_policy": "ALTER TABLE sessions ADD COLUMN tts_playback_policy TEXT",
    }
    for name, statement in additions.items():
        if name not in columns:
            conn.execute(statement)
    conn.execute("PRAGMA user_version = 4")


def migrate_v4_to_v5(conn: sqlite3.Connection) -> None:
    _execute(conn, (
        """CREATE TABLE IF NOT EXISTS classroom_states (
            session_id TEXT PRIMARY KEY,
            space_id TEXT NOT NULL,
            snapshot_json TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY(session_id) REFERENCES sessions(id) ON DELETE CASCADE,
            FOREIGN KEY(space_id) REFERENCES study_spaces(id) ON DELETE CASCADE
        )""",
        """CREATE TABLE IF NOT EXISTS classroom_flashcards (
            id TEXT PRIMARY KEY,
            space_id TEXT NOT NULL,
            source_session_id TEXT NOT NULL,
            prompt TEXT NOT NULL,
            answer TEXT NOT NULL,
            status TEXT NOT NULL,
            due_at TEXT,
            fsrs_card_json TEXT,
            citations_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY(space_id) REFERENCES study_spaces(id) ON DELETE CASCADE,
            FOREIGN KEY(source_session_id) REFERENCES sessions(id) ON DELETE CASCADE
        )""",
        """CREATE INDEX IF NOT EXISTS idx_classroom_flashcards_space_due
            ON classroom_flashcards(space_id, status, due_at)""",
    ))
    conn.execute("PRAGMA user_version = 5")


def migrate_v5_to_v6(conn: sqlite3.Connection) -> None:
    _execute(conn, (
        """DELETE FROM realtime_tickets WHERE owner_session_id IN (
                SELECT id FROM owner_sessions WHERE device_id IS NOT NULL)""",
        "DELETE FROM owner_sessions WHERE device_id IS NOT NULL",
        """DELETE FROM model_assignments
           WHERE is_bootstrap_default = 1 OR provider_connection_id IN (
               SELECT id FROM provider_connections WHERE provider = 'mock'
           )""",
        "DELETE FROM provider_connections WHERE provider = 'mock'",
        "DROP TABLE IF EXISTS pairing_challenges",
        "DROP TABLE IF EXISTS trusted_devices",
        "DROP TABLE IF EXISTS local_metric_events",
        "DROP TABLE IF EXISTS classroom_states",
        "DROP TABLE IF EXISTS classroom_flashcards",
        "DROP INDEX IF EXISTS idx_owner_sessions_device_id",
        "ALTER TABLE owner_sessions DROP COLUMN device_id",
        "ALTER TABLE owner_preferences DROP COLUMN adult_relationships_enabled",
        "ALTER TABLE owner_preferences DROP COLUMN adult_age_confirmed_at",
        "ALTER TABLE model_assignments DROP COLUMN is_bootstrap_default",
        """CREATE TABLE jobs (
            id TEXT PRIMARY KEY,
            space_id TEXT REFERENCES study_spaces(id) ON DELETE CASCADE,
            material_id TEXT REFERENCES materials(id) ON DELETE CASCADE,
            kind TEXT NOT NULL,
            stage TEXT,
            status TEXT NOT NULL,
            progress REAL NOT NULL DEFAULT 0,
            detail TEXT,
            payload_json TEXT,
            tokens_in INTEGER NOT NULL DEFAULT 0,
            tokens_out INTEGER NOT NULL DEFAULT 0,
            error TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )""",
        "CREATE INDEX idx_jobs_space_id ON jobs(space_id)",
        "CREATE INDEX idx_jobs_material_id ON jobs(material_id)",
        "CREATE INDEX idx_jobs_status ON jobs(status, created_at)",
        """CREATE TABLE llm_cache (
            key TEXT PRIMARY KEY, model TEXT NOT NULL, response TEXT NOT NULL,
            tokens_in INTEGER, tokens_out INTEGER, created_at TEXT NOT NULL
        )""",
        """CREATE TABLE llm_usage (
            day TEXT NOT NULL, role TEXT NOT NULL, model TEXT NOT NULL,
            calls INTEGER NOT NULL, tokens_in INTEGER NOT NULL, tokens_out INTEGER NOT NULL,
            PRIMARY KEY(day, role, model)
        )""",
        """CREATE TABLE app_settings (
            key TEXT PRIMARY KEY, value_json TEXT NOT NULL, updated_at TEXT NOT NULL
        )""",
    ))
    conn.execute("PRAGMA user_version = 6")


def migrate_v6_to_v7(conn: sqlite3.Connection) -> None:
    _execute(conn, (
        "ALTER TABLE study_spaces ADD COLUMN brief_json TEXT",
        "ALTER TABLE materials ADD COLUMN role TEXT NOT NULL DEFAULT 'textbook'",
        "UPDATE materials SET role = 'notes' WHERE kind = 'note'",
        "ALTER TABLE materials ADD COLUMN meta_json TEXT",
        "ALTER TABLE materials ADD COLUMN parse_status TEXT NOT NULL DEFAULT 'pending'",
        "ALTER TABLE chunks ADD COLUMN section_id TEXT",
        "ALTER TABLE chunks ADD COLUMN page_no INTEGER",
        "ALTER TABLE chunks ADD COLUMN embedding BLOB",
        "ALTER TABLE chunks ADD COLUMN embedding_model TEXT",
        """CREATE TABLE material_pages (
            material_id TEXT NOT NULL REFERENCES materials(id) ON DELETE CASCADE,
            page_no INTEGER NOT NULL, space_id TEXT NOT NULL REFERENCES study_spaces(id) ON DELETE CASCADE,
            markdown TEXT NOT NULL, source TEXT NOT NULL, quality REAL NOT NULL DEFAULT 1,
            image_path TEXT, PRIMARY KEY (material_id, page_no)
        )""",
        """CREATE TABLE material_sections (
            id TEXT PRIMARY KEY, material_id TEXT NOT NULL REFERENCES materials(id) ON DELETE CASCADE,
            space_id TEXT NOT NULL REFERENCES study_spaces(id) ON DELETE CASCADE,
            parent_id TEXT REFERENCES material_sections(id) ON DELETE CASCADE,
            level INTEGER NOT NULL, title TEXT NOT NULL, page_start INTEGER NOT NULL,
            page_end INTEGER NOT NULL, ord INTEGER NOT NULL
        )""",
        """CREATE TABLE units (
            id TEXT PRIMARY KEY, space_id TEXT NOT NULL REFERENCES study_spaces(id) ON DELETE CASCADE,
            title TEXT NOT NULL, ord INTEGER NOT NULL
        )""",
        """CREATE TABLE knowledge_points (
            id TEXT PRIMARY KEY, space_id TEXT NOT NULL REFERENCES study_spaces(id) ON DELETE CASCADE,
            unit_id TEXT REFERENCES units(id) ON DELETE SET NULL, name TEXT NOT NULL, norm_name TEXT NOT NULL,
            kind TEXT NOT NULL, summary TEXT NOT NULL, must_know_json TEXT, formula TEXT,
            pitfalls_json TEXT, question_types_json TEXT, importance TEXT NOT NULL, difficulty INTEGER NOT NULL,
            assumed INTEGER NOT NULL DEFAULT 0, ord INTEGER NOT NULL, source_refs_json TEXT,
            locked_fields_json TEXT, status TEXT NOT NULL DEFAULT 'active', merged_into TEXT,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        )""",
        """CREATE TABLE kp_edges (
            space_id TEXT NOT NULL REFERENCES study_spaces(id) ON DELETE CASCADE,
            from_kp TEXT NOT NULL REFERENCES knowledge_points(id) ON DELETE CASCADE,
            to_kp TEXT NOT NULL REFERENCES knowledge_points(id) ON DELETE CASCADE,
            source TEXT NOT NULL, PRIMARY KEY (from_kp, to_kp)
        )""",
        """CREATE TABLE exam_papers (
            id TEXT PRIMARY KEY, space_id TEXT NOT NULL REFERENCES study_spaces(id) ON DELETE CASCADE,
            material_id TEXT NOT NULL UNIQUE REFERENCES materials(id) ON DELETE CASCADE,
            name TEXT, year INTEGER, term TEXT, full_score REAL, reserved_for_mock INTEGER NOT NULL DEFAULT 0
        )""",
        """CREATE TABLE exam_items (
            id TEXT PRIMARY KEY, space_id TEXT NOT NULL REFERENCES study_spaces(id) ON DELETE CASCADE,
            paper_id TEXT REFERENCES exam_papers(id) ON DELETE CASCADE,
            material_id TEXT NOT NULL REFERENCES materials(id) ON DELETE CASCADE,
            parent_item_id TEXT REFERENCES exam_items(id) ON DELETE CASCADE, no TEXT,
            type TEXT NOT NULL, stem TEXT NOT NULL, options_json TEXT, answer TEXT, solution TEXT,
            score REAL, difficulty INTEGER, answer_status TEXT NOT NULL, page_refs_json TEXT,
            created_at TEXT NOT NULL
        )""",
        """CREATE TABLE item_kp (
            item_id TEXT NOT NULL REFERENCES exam_items(id) ON DELETE CASCADE,
            kp_id TEXT NOT NULL REFERENCES knowledge_points(id) ON DELETE CASCADE,
            confidence TEXT NOT NULL, PRIMARY KEY (item_id, kp_id)
        )""",
        """CREATE TABLE kp_exam_stats (
            kp_id TEXT PRIMARY KEY REFERENCES knowledge_points(id) ON DELETE CASCADE,
            space_id TEXT NOT NULL REFERENCES study_spaces(id) ON DELETE CASCADE,
            n_items INTEGER NOT NULL, score_share REAL NOT NULL, recency_weight REAL NOT NULL,
            trend TEXT NOT NULL, types_json TEXT, novel_json TEXT, weight REAL NOT NULL, updated_at TEXT NOT NULL
        )""",
        """CREATE TABLE item_bank (
            id TEXT PRIMARY KEY, space_id TEXT NOT NULL REFERENCES study_spaces(id) ON DELETE CASCADE,
            kp_id TEXT NOT NULL REFERENCES knowledge_points(id) ON DELETE CASCADE,
            origin TEXT NOT NULL, exam_item_id TEXT REFERENCES exam_items(id) ON DELETE CASCADE,
            purpose TEXT NOT NULL, type TEXT NOT NULL, difficulty INTEGER, variant_of TEXT,
            item_json TEXT NOT NULL, verify_status TEXT NOT NULL, reserved INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        )""",
        "CREATE INDEX idx_kps_space ON knowledge_points(space_id, status, ord)",
        "CREATE INDEX idx_units_space ON units(space_id, ord)",
        "CREATE INDEX idx_exam_items_space ON exam_items(space_id, paper_id)",
        "CREATE INDEX idx_item_kp_kp ON item_kp(kp_id)",
        "CREATE INDEX idx_item_bank_space ON item_bank(space_id, kp_id, purpose, reserved)",
        "CREATE INDEX idx_sections_material ON material_sections(material_id, ord)",
        "CREATE INDEX idx_chunk_page ON chunks(space_id, material_id, page_no)",
        """INSERT INTO jobs(id, space_id, material_id, kind, status, created_at, updated_at)
           SELECT id, space_id, material_id, 'parse', 'queued', created_at, updated_at
           FROM ingestion_jobs WHERE status IN ('queued', 'processing')""",
        "DROP TABLE ingestion_jobs",
        "DROP TRIGGER IF EXISTS chunks_fts_after_insert",
        "DROP TRIGGER IF EXISTS chunks_fts_after_update",
        "DROP TRIGGER IF EXISTS chunks_fts_after_delete",
        "DROP TABLE IF EXISTS chunks_fts",
        """CREATE VIRTUAL TABLE chunks_fts USING fts5(
            chunk_id UNINDEXED, space_id UNINDEXED, material_id UNINDEXED,
            title, locator, search_terms, content, tokenize='trigram'
        )""",
        """CREATE TRIGGER chunks_fts_after_insert AFTER INSERT ON chunks BEGIN
            INSERT INTO chunks_fts VALUES (new.id, new.space_id, new.material_id, new.title,
                new.locator, new.sparse_terms, new.content);
        END""",
        """CREATE TRIGGER chunks_fts_after_update AFTER UPDATE ON chunks BEGIN
            DELETE FROM chunks_fts WHERE chunk_id = old.id;
            INSERT INTO chunks_fts VALUES (new.id, new.space_id, new.material_id, new.title,
                new.locator, new.sparse_terms, new.content);
        END""",
        """CREATE TRIGGER chunks_fts_after_delete AFTER DELETE ON chunks BEGIN
            DELETE FROM chunks_fts WHERE chunk_id = old.id;
        END""",
        """INSERT INTO chunks_fts SELECT id, space_id, material_id, title, locator,
            sparse_terms, content FROM chunks""",
    ))
    conn.execute("PRAGMA user_version = 7")


def migrate_v7_to_v8(conn: sqlite3.Connection) -> None:
    _execute(conn, (
        """CREATE TABLE learner_profile (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            profile_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )""",
        """CREATE TABLE course_enrollment (
            space_id TEXT PRIMARY KEY,
            enrollment_json TEXT NOT NULL,
            interview_status TEXT NOT NULL DEFAULT 'todo',
            placement_status TEXT NOT NULL DEFAULT 'todo',
            updated_at TEXT NOT NULL,
            FOREIGN KEY(space_id) REFERENCES study_spaces(id) ON DELETE CASCADE
        )""",
        """CREATE TABLE kp_mastery (
            space_id TEXT NOT NULL, kp_id TEXT NOT NULL, p REAL NOT NULL,
            status TEXT NOT NULL, evidence_count INTEGER NOT NULL DEFAULT 0,
            clean_correct_count INTEGER NOT NULL DEFAULT 0, clean_days INTEGER NOT NULL DEFAULT 0,
            last_clean_day TEXT, objective_clean INTEGER NOT NULL DEFAULT 0,
            inferred INTEGER NOT NULL DEFAULT 0, taught_at TEXT, last_evidence_at TEXT,
            PRIMARY KEY (space_id, kp_id),
            FOREIGN KEY(space_id) REFERENCES study_spaces(id) ON DELETE CASCADE
        )""",
        """CREATE TABLE evidence (
            id TEXT PRIMARY KEY, space_id TEXT NOT NULL, kp_id TEXT NOT NULL,
            lesson_id TEXT, item_ref TEXT, source TEXT NOT NULL, verdict TEXT NOT NULL,
            hint_level INTEGER NOT NULL DEFAULT 0, item_type TEXT, n_options INTEGER,
            judged_by TEXT, via TEXT, retry INTEGER NOT NULL DEFAULT 0,
            p_before REAL NOT NULL, p_after REAL NOT NULL, detail_json TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY(space_id) REFERENCES study_spaces(id) ON DELETE CASCADE
        )""",
        """CREATE TABLE misconceptions (
            id TEXT PRIMARY KEY, space_id TEXT NOT NULL, kp_id TEXT NOT NULL,
            text TEXT NOT NULL, count INTEGER NOT NULL DEFAULT 1,
            first_seen_at TEXT NOT NULL, last_seen_at TEXT NOT NULL, resolved_at TEXT,
            FOREIGN KEY(space_id) REFERENCES study_spaces(id) ON DELETE CASCADE
        )""",
        """CREATE TABLE approach_stats (
            kind TEXT PRIMARY KEY, n INTEGER NOT NULL DEFAULT 0,
            success INTEGER NOT NULL DEFAULT 0
        )""",
        """CREATE TABLE study_plans (
            id TEXT PRIMARY KEY, space_id TEXT NOT NULL, version INTEGER NOT NULL,
            status TEXT NOT NULL, reason TEXT, params_json TEXT, deferred_json TEXT,
            created_at TEXT NOT NULL,
            UNIQUE (space_id, id),
            FOREIGN KEY(space_id) REFERENCES study_spaces(id) ON DELETE CASCADE
        )""",
        """CREATE TABLE plan_items (
            id TEXT PRIMARY KEY, plan_id TEXT NOT NULL, space_id TEXT NOT NULL,
            ord INTEGER NOT NULL, kind TEXT NOT NULL, title TEXT NOT NULL,
            kp_ids_json TEXT NOT NULL, est_minutes INTEGER NOT NULL,
            scheduled_date TEXT, why_text TEXT, pinned INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'todo', lesson_id TEXT,
            FOREIGN KEY(space_id, plan_id) REFERENCES study_plans(space_id, id) ON DELETE CASCADE
        )""",
    ))
    conn.execute("PRAGMA user_version = 8")


def migrate_v8_to_v9(conn: sqlite3.Connection) -> None:
    _execute(conn, (
        "CREATE UNIQUE INDEX plan_items_space_id ON plan_items(space_id, id)",
        """CREATE TABLE lesson_plans (
            id TEXT PRIMARY KEY, space_id TEXT NOT NULL, plan_item_id TEXT NOT NULL,
            status TEXT NOT NULL, plan_json TEXT, model TEXT, verify_stats_json TEXT,
            error TEXT, created_at TEXT NOT NULL,
            UNIQUE (space_id, plan_item_id, id),
            FOREIGN KEY(space_id, plan_item_id) REFERENCES plan_items(space_id, id) ON DELETE CASCADE
        )""",
        """CREATE TABLE lessons (
            id TEXT PRIMARY KEY, space_id TEXT NOT NULL, plan_item_id TEXT,
            lesson_plan_id TEXT, character_id TEXT, status TEXT NOT NULL
                CHECK (status IN ('active', 'paused', 'done', 'abandoned')),
            state_json TEXT NOT NULL, board_json TEXT, recap_json TEXT, carry_over_json TEXT,
            started_at TEXT NOT NULL, ended_at TEXT,
            UNIQUE (space_id, id), UNIQUE (space_id, plan_item_id),
            FOREIGN KEY(space_id) REFERENCES study_spaces(id) ON DELETE CASCADE,
            FOREIGN KEY(space_id, plan_item_id, lesson_plan_id)
                REFERENCES lesson_plans(space_id, plan_item_id, id) ON DELETE CASCADE
        )""",
        """CREATE TABLE lesson_events (
            lesson_id TEXT NOT NULL, seq INTEGER NOT NULL CHECK (seq > 0),
            gen INTEGER NOT NULL CHECK (gen >= 0), type TEXT NOT NULL,
            data_json TEXT NOT NULL, t_ms INTEGER NOT NULL CHECK (t_ms >= 0),
            PRIMARY KEY (lesson_id, seq),
            FOREIGN KEY(lesson_id) REFERENCES lessons(id) ON DELETE CASCADE
        )""",
        """CREATE TABLE review_cards (
            id TEXT PRIMARY KEY, space_id TEXT NOT NULL, kp_id TEXT, kind TEXT NOT NULL,
            front TEXT, back TEXT, item_ref TEXT, fsrs_json TEXT, due_at TEXT,
            state TEXT NOT NULL, source_lesson_id TEXT, legacy_source_session_id TEXT,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
            FOREIGN KEY(space_id) REFERENCES study_spaces(id) ON DELETE CASCADE,
            FOREIGN KEY(space_id, source_lesson_id) REFERENCES lessons(space_id, id) ON DELETE CASCADE
        )""",
        """INSERT INTO review_cards(
               id, space_id, kind, front, back, due_at, state, legacy_source_session_id, created_at, updated_at
           )
           SELECT id, space_id, 'flashcard', prompt, answer, due_at, status, source_session_id, created_at, updated_at
           FROM review_items""",
        "DROP TABLE review_items",
    ))
    conn.execute("PRAGMA user_version = 9")


def migrate_v9_to_v10(conn: sqlite3.Connection) -> None:
    _execute(conn, (
        """CREATE TABLE practice_runs (
            id TEXT PRIMARY KEY, space_id TEXT NOT NULL, plan_item_id TEXT,
            kind TEXT NOT NULL CHECK (kind IN ('practice', 'mock')),
            item_refs_json TEXT NOT NULL, duration_seconds INTEGER NOT NULL CHECK (duration_seconds > 0),
            status TEXT NOT NULL CHECK (status IN ('active', 'submitted')),
            started_at TEXT NOT NULL, deadline_at TEXT NOT NULL, submitted_at TEXT,
            score REAL, max_score REAL,
            FOREIGN KEY(space_id) REFERENCES study_spaces(id) ON DELETE CASCADE,
            FOREIGN KEY(plan_item_id) REFERENCES plan_items(id) ON DELETE SET NULL
        )""",
        """CREATE TABLE practice_answers (
            run_id TEXT NOT NULL REFERENCES practice_runs(id) ON DELETE CASCADE,
            item_ref TEXT NOT NULL REFERENCES item_bank(id) ON DELETE CASCADE,
            answer_json TEXT, verdict TEXT, score REAL, max_score REAL, submitted_at TEXT NOT NULL,
            PRIMARY KEY (run_id, item_ref)
        )""",
        "CREATE INDEX idx_practice_runs_space ON practice_runs(space_id, started_at)",
    ))
    conn.execute("PRAGMA user_version = 10")


def migrate_v10_to_v11(conn: sqlite3.Connection) -> None:
    _execute(conn, (
        """CREATE TABLE solve_sessions (
            id TEXT PRIMARY KEY,
            space_id TEXT NOT NULL REFERENCES study_spaces(id) ON DELETE CASCADE,
            source_kind TEXT NOT NULL CHECK (source_kind IN ('text', 'image', 'exam_item')),
            stem TEXT NOT NULL,
            image_path TEXT,
            mapped_kp_ids_json TEXT NOT NULL DEFAULT '[]',
            verify_status TEXT NOT NULL DEFAULT 'pending'
                CHECK (verify_status IN ('pending', 'verified', 'disputed', 'unverified')),
            blueprint_json TEXT,
            state_json TEXT NOT NULL,
            mimic_item_refs_json TEXT NOT NULL DEFAULT '[]',
            status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'done', 'failed')),
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )""",
        "CREATE INDEX idx_solve_sessions_space ON solve_sessions(space_id, updated_at)",
    ))
    conn.execute("PRAGMA user_version = 11")


def migrate_v11_to_v12(conn: sqlite3.Connection) -> None:
    _execute(conn, (
        """CREATE TABLE learning_traces (
            id TEXT PRIMARY KEY,
            space_id TEXT NOT NULL REFERENCES study_spaces(id) ON DELETE CASCADE,
            surface TEXT NOT NULL CHECK (surface IN ('lesson', 'solve', 'read', 'practice', 'review')),
            kp_id TEXT,
            event_type TEXT NOT NULL,
            summary TEXT NOT NULL,
            source_ref_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        )""",
        "CREATE INDEX idx_learning_traces_space_kp ON learning_traces(space_id, kp_id, created_at)",
        """CREATE TABLE memory_facts (
            id TEXT PRIMARY KEY,
            space_id TEXT NOT NULL REFERENCES study_spaces(id) ON DELETE CASCADE,
            kp_id TEXT,
            kind TEXT NOT NULL CHECK (kind IN ('mistake_habit', 'explanation_pref', 'bottleneck_kp', 'exam_focus')),
            statement TEXT NOT NULL,
            evidence_refs_json TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'pinned', 'dismissed')),
            user_edited INTEGER NOT NULL DEFAULT 0,
            embedding BLOB,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )""",
        "CREATE INDEX idx_memory_facts_space_status ON memory_facts(space_id, status, kp_id)",
    ))
    conn.execute("PRAGMA user_version = 12")


def migrate_v12_to_v13(conn: sqlite3.Connection) -> None:
    _execute(conn, (
        """CREATE TABLE course_notes (
            id TEXT PRIMARY KEY,
            space_id TEXT NOT NULL REFERENCES study_spaces(id) ON DELETE CASCADE,
            title TEXT NOT NULL,
            kp_id TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )""",
        "CREATE INDEX idx_course_notes_space ON course_notes(space_id, updated_at)",
        """CREATE TABLE note_blocks (
            id TEXT PRIMARY KEY,
            note_id TEXT NOT NULL REFERENCES course_notes(id) ON DELETE CASCADE,
            space_id TEXT NOT NULL REFERENCES study_spaces(id) ON DELETE CASCADE,
            ord INTEGER NOT NULL,
            block_type TEXT NOT NULL,
            title TEXT,
            content TEXT NOT NULL,
            source_ref_json TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )""",
        "CREATE INDEX idx_note_blocks_note_ord ON note_blocks(note_id, ord)",
    ))
    conn.execute("PRAGMA user_version = 13")


def migrate_v13_to_v14(conn: sqlite3.Connection) -> None:
    _execute(conn, (
        "ALTER TABLE owner_sessions ADD COLUMN role TEXT NOT NULL DEFAULT 'owner'",
        "ALTER TABLE owner_sessions ADD COLUMN scope TEXT",
        "CREATE INDEX idx_owner_sessions_role ON owner_sessions(role, expires_at)",
        "ALTER TABLE study_spaces ADD COLUMN track_id TEXT",
        "ALTER TABLE study_spaces ADD COLUMN subject_id TEXT",
        "ALTER TABLE exam_papers ADD COLUMN source_kind TEXT NOT NULL DEFAULT 'past_paper'",
        "ALTER TABLE exam_papers ADD COLUMN region TEXT",
        "ALTER TABLE exam_papers ADD COLUMN paper_variant TEXT",
        "ALTER TABLE exam_papers ADD COLUMN sitting TEXT",
        "ALTER TABLE exam_papers ADD COLUMN set_no TEXT",
        "ALTER TABLE exam_items ADD COLUMN rule_refs_json TEXT NOT NULL DEFAULT '[]'",
        "ALTER TABLE exam_items ADD COLUMN rule_status TEXT NOT NULL DEFAULT 'current'",
        "ALTER TABLE review_cards ADD COLUMN card_subtype TEXT NOT NULL DEFAULT 'standard'",
        "ALTER TABLE review_cards ADD COLUMN source_ref_json TEXT NOT NULL DEFAULT '{}'",
        """CREATE TABLE paper_segment_cache (
            content_hash TEXT PRIMARY KEY,
            segments_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        )""",
        """CREATE TABLE practice_summaries (
            id TEXT PRIMARY KEY,
            space_id TEXT NOT NULL REFERENCES study_spaces(id) ON DELETE CASCADE,
            material_ids_json TEXT NOT NULL,
            stats_json TEXT NOT NULL,
            summary_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        )""",
        "CREATE INDEX idx_practice_summaries_space ON practice_summaries(space_id, created_at)",
        """CREATE TABLE paper_reviews (
            id TEXT PRIMARY KEY,
            space_id TEXT NOT NULL REFERENCES study_spaces(id) ON DELETE CASCADE,
            title TEXT NOT NULL,
            total_score REAL,
            earned_score REAL,
            status TEXT NOT NULL DEFAULT 'pending_confirm',
            image_paths_json TEXT NOT NULL DEFAULT '[]',
            provider_label TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )""",
        "CREATE INDEX idx_paper_reviews_space ON paper_reviews(space_id, created_at)",
        """CREATE TABLE paper_review_items (
            id TEXT PRIMARY KEY,
            review_id TEXT NOT NULL REFERENCES paper_reviews(id) ON DELETE CASCADE,
            space_id TEXT NOT NULL REFERENCES study_spaces(id) ON DELETE CASCADE,
            item_no TEXT NOT NULL,
            stem TEXT NOT NULL DEFAULT '',
            score REAL,
            earned_score REAL,
            is_correct INTEGER,
            student_confirmed INTEGER NOT NULL DEFAULT 0,
            verifier_status TEXT NOT NULL DEFAULT 'unverified',
            self_explanation TEXT,
            error_category TEXT,
            kp_id TEXT,
            item_bank_id TEXT,
            created_at TEXT NOT NULL
        )""",
        "CREATE INDEX idx_paper_review_items_review ON paper_review_items(review_id)",
        "CREATE INDEX idx_paper_review_items_space ON paper_review_items(space_id)",
        """CREATE TABLE oral_bank_items (
            id TEXT PRIMARY KEY,
            space_id TEXT NOT NULL REFERENCES study_spaces(id) ON DELETE CASCADE,
            season TEXT NOT NULL,
            part TEXT NOT NULL,
            prompt_text TEXT NOT NULL,
            follow_ups_json TEXT NOT NULL DEFAULT '[]',
            source_label TEXT,
            created_at TEXT NOT NULL
        )""",
        "CREATE INDEX idx_oral_bank_items_space ON oral_bank_items(space_id, season, part)",
        """CREATE TABLE lesson_focus (
            lesson_id TEXT PRIMARY KEY,
            space_id TEXT NOT NULL REFERENCES study_spaces(id) ON DELETE CASCADE,
            away_count INTEGER NOT NULL DEFAULT 0,
            away_seconds INTEGER NOT NULL DEFAULT 0,
            drift_count INTEGER NOT NULL DEFAULT 0,
            micro_checks_count INTEGER NOT NULL DEFAULT 0,
            l1_count INTEGER NOT NULL DEFAULT 0,
            l2_count INTEGER NOT NULL DEFAULT 0,
            l3_count INTEGER NOT NULL DEFAULT 0,
            l4_count INTEGER NOT NULL DEFAULT 0,
            intensity TEXT NOT NULL DEFAULT 'standard',
            updated_at TEXT NOT NULL
        )""",
        "CREATE INDEX idx_lesson_focus_space ON lesson_focus(space_id)",
        """CREATE TABLE study_room_sessions (
            id TEXT PRIMARY KEY,
            space_id TEXT REFERENCES study_spaces(id) ON DELETE SET NULL,
            tutor_id TEXT,
            mode TEXT NOT NULL DEFAULT 'pomodoro',
            planned_minutes INTEGER NOT NULL DEFAULT 25,
            completed_minutes INTEGER NOT NULL DEFAULT 0,
            tasks_json TEXT NOT NULL DEFAULT '[]',
            goal_text TEXT,
            report_text TEXT,
            status TEXT NOT NULL DEFAULT 'active',
            started_at TEXT NOT NULL,
            ended_at TEXT
        )""",
        "CREATE INDEX idx_study_room_sessions_space ON study_room_sessions(space_id, started_at)",
        """CREATE TABLE xp_events (
            id TEXT PRIMARY KEY,
            space_id TEXT REFERENCES study_spaces(id) ON DELETE CASCADE,
            source TEXT NOT NULL,
            kp_id TEXT,
            delta INTEGER NOT NULL,
            metadata_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL
        )""",
        "CREATE INDEX idx_xp_events_space ON xp_events(space_id, created_at)",
        """CREATE TABLE rewards_state (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            total_xp INTEGER NOT NULL DEFAULT 0,
            level INTEGER NOT NULL DEFAULT 1,
            daily_streak INTEGER NOT NULL DEFAULT 0,
            weekly_streak INTEGER NOT NULL DEFAULT 0,
            freeze_cards INTEGER NOT NULL DEFAULT 0,
            last_study_date TEXT,
            streak_broken_at TEXT,
            recovery_sessions INTEGER NOT NULL DEFAULT 0,
            weekly_goal_days INTEGER NOT NULL DEFAULT 4,
            gamification_enabled INTEGER,
            updated_at TEXT NOT NULL
        )""",
        """CREATE TABLE stickers_owned (
            sticker_id TEXT PRIMARY KEY,
            tutor_id TEXT NOT NULL,
            milestone_key TEXT NOT NULL,
            unlocked_at TEXT NOT NULL
        )""",
        """CREATE TABLE achievements_unlocked (
            achievement_id TEXT PRIMARY KEY,
            unlocked_at TEXT NOT NULL
        )""",
        """CREATE TABLE story_chapters_unlocked (
            id TEXT PRIMARY KEY,
            tutor_id TEXT NOT NULL,
            chapter_no INTEGER NOT NULL,
            unlocked_at TEXT NOT NULL,
            UNIQUE(tutor_id, chapter_no)
        )""",
        """CREATE TABLE homework_assignments (
            id TEXT PRIMARY KEY,
            space_id TEXT NOT NULL REFERENCES study_spaces(id) ON DELETE CASCADE,
            lesson_id TEXT,
            title TEXT NOT NULL,
            kind TEXT NOT NULL DEFAULT 'items',
            payload_json TEXT NOT NULL DEFAULT '{}',
            due_at TEXT,
            status TEXT NOT NULL DEFAULT 'assigned',
            checked_at TEXT,
            created_at TEXT NOT NULL
        )""",
        "CREATE INDEX idx_homework_assignments_space ON homework_assignments(space_id, status, due_at)",
        """CREATE TABLE lesson_feedback_cards (
            id TEXT PRIMARY KEY,
            lesson_id TEXT NOT NULL UNIQUE,
            space_id TEXT NOT NULL REFERENCES study_spaces(id) ON DELETE CASCADE,
            metrics_json TEXT NOT NULL,
            narrative_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        )""",
        "CREATE INDEX idx_lesson_feedback_cards_space ON lesson_feedback_cards(space_id, created_at)",
        """CREATE TABLE weekly_reports (
            id TEXT PRIMARY KEY,
            space_id TEXT NOT NULL REFERENCES study_spaces(id) ON DELETE CASCADE,
            period_kind TEXT NOT NULL DEFAULT 'weekly',
            period_start TEXT NOT NULL,
            period_end TEXT NOT NULL,
            metrics_json TEXT NOT NULL,
            comparison_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL
        )""",
        "CREATE INDEX idx_weekly_reports_space ON weekly_reports(space_id, period_end)",
        """CREATE TABLE parent_settings (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            supervision_intensity TEXT NOT NULL DEFAULT 'standard',
            reward_pledge TEXT NOT NULL DEFAULT '',
            rest_22_enabled INTEGER NOT NULL DEFAULT 1,
            eye_40_enabled INTEGER NOT NULL DEFAULT 1,
            pending_praise_json TEXT NOT NULL DEFAULT '[]',
            updated_at TEXT NOT NULL
        )""",
        """CREATE TABLE settings_change_log (
            id TEXT PRIMARY KEY,
            actor_role TEXT NOT NULL,
            setting_key TEXT NOT NULL,
            old_value_json TEXT,
            new_value_json TEXT,
            created_at TEXT NOT NULL
        )""",
        "CREATE INDEX idx_settings_change_log_created ON settings_change_log(created_at)",
        """CREATE TABLE time_capsules (
            id TEXT PRIMARY KEY,
            space_id TEXT REFERENCES study_spaces(id) ON DELETE CASCADE,
            message TEXT NOT NULL,
            unlock_date TEXT NOT NULL,
            opened_at TEXT,
            created_at TEXT NOT NULL
        )""",
        "CREATE INDEX idx_time_capsules_space ON time_capsules(space_id, unlock_date)",
        """CREATE TABLE ghost_runs (
            id TEXT PRIMARY KEY,
            space_id TEXT NOT NULL REFERENCES study_spaces(id) ON DELETE CASCADE,
            item_set_key TEXT NOT NULL,
            timeline_json TEXT NOT NULL,
            total_ms INTEGER NOT NULL,
            correct_count INTEGER NOT NULL,
            total_count INTEGER NOT NULL,
            is_personal_best INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        )""",
        "CREATE INDEX idx_ghost_runs_space ON ghost_runs(space_id, item_set_key, created_at)",
        """CREATE TABLE challenges (
            id TEXT PRIMARY KEY,
            space_id TEXT REFERENCES study_spaces(id) ON DELETE CASCADE,
            code TEXT NOT NULL UNIQUE,
            nickname TEXT NOT NULL,
            payload_json TEXT NOT NULL,
            direction TEXT NOT NULL DEFAULT 'exported',
            created_at TEXT NOT NULL
        )""",
        "CREATE INDEX idx_challenges_space ON challenges(space_id, created_at)",
        """CREATE TABLE coop_goals (
            id TEXT PRIMARY KEY,
            space_id TEXT REFERENCES study_spaces(id) ON DELETE CASCADE,
            title TEXT NOT NULL,
            target_count INTEGER NOT NULL,
            current_count INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )""",
        "CREATE INDEX idx_coop_goals_space ON coop_goals(space_id, status)",
        """CREATE TABLE dictation_sessions (
            id TEXT PRIMARY KEY,
            space_id TEXT NOT NULL REFERENCES study_spaces(id) ON DELETE CASCADE,
            words_json TEXT NOT NULL,
            results_json TEXT NOT NULL DEFAULT '[]',
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )""",
        "CREATE INDEX idx_dictation_sessions_space ON dictation_sessions(space_id, created_at)",
        """CREATE TABLE recitation_results (
            id TEXT PRIMARY KEY,
            space_id TEXT NOT NULL REFERENCES study_spaces(id) ON DELETE CASCADE,
            title TEXT NOT NULL,
            source_text TEXT NOT NULL,
            transcript_text TEXT NOT NULL DEFAULT '',
            alignment_json TEXT NOT NULL DEFAULT '[]',
            stars INTEGER NOT NULL DEFAULT 0,
            manual_confirmed INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        )""",
        "CREATE INDEX idx_recitation_results_space ON recitation_results(space_id, created_at)",
        """CREATE TABLE essay_reviews (
            id TEXT PRIMARY KEY,
            space_id TEXT NOT NULL REFERENCES study_spaces(id) ON DELETE CASCADE,
            track_id TEXT,
            subject_id TEXT,
            mode TEXT NOT NULL DEFAULT 'essay',
            prompt_text TEXT NOT NULL DEFAULT '',
            submission_text TEXT NOT NULL,
            revision_of_id TEXT,
            scores_json TEXT NOT NULL DEFAULT '{}',
            feedback_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL
        )""",
        "CREATE INDEX idx_essay_reviews_space ON essay_reviews(space_id, created_at)",
        """CREATE TABLE oral_exam_sessions (
            id TEXT PRIMARY KEY,
            space_id TEXT NOT NULL REFERENCES study_spaces(id) ON DELETE CASCADE,
            track_id TEXT,
            parts_json TEXT NOT NULL DEFAULT '[]',
            transcripts_json TEXT NOT NULL DEFAULT '[]',
            band_estimate_json TEXT NOT NULL DEFAULT '{}',
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )""",
        "CREATE INDEX idx_oral_exam_sessions_space ON oral_exam_sessions(space_id, created_at)",
        """CREATE TABLE listening_drills (
            id TEXT PRIMARY KEY,
            space_id TEXT NOT NULL REFERENCES study_spaces(id) ON DELETE CASCADE,
            title TEXT NOT NULL,
            audio_material_id TEXT,
            sentences_json TEXT NOT NULL DEFAULT '[]',
            progress_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )""",
        "CREATE INDEX idx_listening_drills_space ON listening_drills(space_id, created_at)",
        """CREATE TABLE syllabus_diffs (
            id TEXT PRIMARY KEY,
            space_id TEXT NOT NULL REFERENCES study_spaces(id) ON DELETE CASCADE,
            old_label TEXT NOT NULL,
            new_label TEXT NOT NULL,
            diff_json TEXT NOT NULL,
            synthesis_json TEXT NOT NULL DEFAULT '{}',
            applied_weights INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        )""",
        "CREATE INDEX idx_syllabus_diffs_space ON syllabus_diffs(space_id, created_at)",
        """CREATE TABLE camera_consent (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            enabled INTEGER NOT NULL DEFAULT 0,
            consented_at TEXT,
            consent_version TEXT,
            updated_at TEXT NOT NULL
        )""",
        """CREATE TABLE scene_usage (
            id TEXT PRIMARY KEY,
            space_id TEXT REFERENCES study_spaces(id) ON DELETE CASCADE,
            scene_id TEXT NOT NULL,
            placement TEXT NOT NULL,
            created_at TEXT NOT NULL
        )""",
        "CREATE INDEX idx_scene_usage_space ON scene_usage(space_id, created_at)",
    ))
    conn.execute("PRAGMA user_version = 14")


def migrate_v14_to_v15(conn: sqlite3.Connection) -> None:
    conn.execute("""
        CREATE TABLE specialty_followups (
            id TEXT PRIMARY KEY,
            space_id TEXT NOT NULL REFERENCES study_spaces(id) ON DELETE CASCADE,
            kind TEXT NOT NULL CHECK (kind IN ('rubric_grading', 'oral_exam', 'listening_drill')),
            source_id TEXT NOT NULL,
            focus_key TEXT NOT NULL,
            due_on TEXT NOT NULL,
            first_json TEXT NOT NULL,
            second_json TEXT,
            created_at TEXT NOT NULL,
            UNIQUE (space_id, kind, source_id, focus_key)
        )
    """)
    conn.execute("CREATE INDEX idx_specialty_followups_due ON specialty_followups(due_on, space_id)")
    conn.execute("PRAGMA user_version = 15")


def migrate_v15_to_v16(conn: sqlite3.Connection) -> None:
    _execute(conn, (
        """CREATE TABLE slide_decks (
            id TEXT PRIMARY KEY,
            space_id TEXT NOT NULL REFERENCES study_spaces(id) ON DELETE CASCADE,
            material_id TEXT REFERENCES materials(id) ON DELETE SET NULL,
            origin TEXT NOT NULL CHECK(origin IN ('uploaded', 'generated')),
            title TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK(status IN ('pending', 'analyzing', 'ready', 'failed')),
            slide_count INTEGER NOT NULL DEFAULT 0,
            kp_ids_json TEXT NOT NULL DEFAULT '[]',
            summary_json TEXT NOT NULL DEFAULT '{}',
            error TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )""",
        "CREATE INDEX idx_slide_decks_space ON slide_decks(space_id, updated_at)",
        "CREATE INDEX idx_slide_decks_material ON slide_decks(space_id, material_id)",
        """CREATE TABLE slide_deck_pages (
            deck_id TEXT NOT NULL REFERENCES slide_decks(id) ON DELETE CASCADE,
            space_id TEXT NOT NULL REFERENCES study_spaces(id) ON DELETE CASCADE,
            slide_no INTEGER NOT NULL CHECK(slide_no >= 1),
            title TEXT NOT NULL DEFAULT '',
            layout_kind TEXT NOT NULL DEFAULT 'bullets',
            slide_spec_json TEXT NOT NULL DEFAULT '{}',
            speaker_notes TEXT NOT NULL DEFAULT '',
            ai_script_json TEXT NOT NULL DEFAULT '{}',
            kp_ids_json TEXT NOT NULL DEFAULT '[]',
            check_item_ids_json TEXT NOT NULL DEFAULT '[]',
            source_ref_json TEXT NOT NULL DEFAULT '{}',
            PRIMARY KEY(deck_id, slide_no)
        )""",
        "CREATE INDEX idx_slide_deck_pages_space ON slide_deck_pages(space_id, deck_id, slide_no)",
        """CREATE TABLE minigame_sessions (
            id TEXT PRIMARY KEY,
            space_id TEXT NOT NULL REFERENCES study_spaces(id) ON DELETE CASCADE,
            lesson_id TEXT REFERENCES lessons(id) ON DELETE SET NULL,
            kp_id TEXT NOT NULL REFERENCES knowledge_points(id) ON DELETE CASCADE,
            deck_id TEXT,
            slide_no INTEGER,
            mechanic TEXT NOT NULL,
            verify_status TEXT NOT NULL CHECK(verify_status IN ('verified','unverified')),
            public_spec_json TEXT NOT NULL,
            private_ref_json TEXT NOT NULL,
            state_json TEXT NOT NULL DEFAULT '{}',
            status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','completed','abandoned')),
            score INTEGER NOT NULL DEFAULT 0,
            max_score INTEGER NOT NULL DEFAULT 100,
            combo_max INTEGER NOT NULL DEFAULT 0,
            verdict TEXT,
            created_at TEXT NOT NULL,
            completed_at TEXT
        )""",
        "CREATE INDEX idx_minigame_sessions_space_lesson ON minigame_sessions(space_id, lesson_id, created_at)",
    ))
    conn.execute("PRAGMA user_version = 16")


def migrate_v16_to_v17(conn: sqlite3.Connection) -> None:
    conn.execute("ALTER TABLE item_bank ADD COLUMN retired_reason TEXT")
    _restore_lost_questions(conn)
    conn.execute("PRAGMA user_version = 17")


def _restore_lost_questions(conn: sqlite3.Connection) -> None:
    """Up to schema 16, reading a course again deleted questions that cards and practice reports still point to.

    A prepared lesson or the exam paper often holds them word for word, and the answers handed in are in the evidence.
    What neither holds is not invented: such a card goes on with the question and the solution saved on the card.
    """
    lost: dict[str, set[str]] = {}
    for row in conn.execute(
        """SELECT space_id, item_ref AS id FROM review_cards WHERE kind = 'item' AND item_ref IS NOT NULL
           UNION SELECT space_id, ref.value FROM practice_runs,
                 json_each(CASE WHEN json_valid(item_refs_json) THEN item_refs_json END) ref
           EXCEPT SELECT space_id, id FROM item_bank""",
    ).fetchall():
        lost.setdefault(row["space_id"], set()).add(row["id"])
    for space_id, ids in lost.items():
        points = {row["id"]: row for row in conn.execute(
            "SELECT id, status, merged_into FROM knowledge_points WHERE space_id = ?", (space_id,),
        )}
        exam_items = {row["id"]: row for row in conn.execute(
            """SELECT i.*, p.reserved_for_mock FROM exam_items i LEFT JOIN exam_papers p ON p.id = i.paper_id
               WHERE i.space_id = ?""",
            (space_id,),
        )}
        for found in (*_questions_in_lessons(conn, space_id, ids), *_questions_on_papers(conn, space_id, ids, exam_items)):
            point = points.get(found["kp_id"])
            for _ in points:
                if point is not None and point["status"] == "merged":
                    point = points.get(point["merged_into"])
            if point is None:
                continue
            exam_item = exam_items.get(found["exam_item_id"])
            reason = (
                "point_removed" if point["status"] != "active"
                else "file_deleted" if found["origin"] != "generated" and exam_item is None
                else None
            )
            conn.execute(
                """INSERT OR IGNORE INTO item_bank(id, space_id, kp_id, origin, exam_item_id, purpose, type, difficulty,
                                                   item_json, verify_status, reserved, created_at, retired_reason)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (found["id"], space_id, point["id"], found["origin"], exam_item["id"] if exam_item else None,
                 found["purpose"], found["type"], found["difficulty"], json.dumps(found["item"], ensure_ascii=False),
                 "retired" if reason else "verified", (exam_item["reserved_for_mock"] or 0) if exam_item else 0,
                 found["created_at"], reason),
            )
    conn.execute(
        """INSERT OR IGNORE INTO practice_answers(run_id, item_ref, answer_json, verdict, score, max_score, submitted_at)
           SELECT r.id, b.id, json_quote(json_extract(e.detail_json, '$.answer')), e.verdict,
                  CASE e.verdict WHEN 'correct' THEN COALESCE(i.score, 1) ELSE 0 END, COALESCE(i.score, 1), r.submitted_at
           FROM practice_runs r JOIN json_each(CASE WHEN json_valid(r.item_refs_json) THEN r.item_refs_json END) ref
           JOIN item_bank b ON b.id = ref.value AND b.space_id = r.space_id
           JOIN evidence e ON e.space_id = r.space_id AND e.item_ref = b.id AND e.source = 'practice'
                AND e.created_at = r.submitted_at AND json_valid(e.detail_json)
           LEFT JOIN exam_items i ON i.id = b.exam_item_id
           WHERE r.status = 'submitted'""",
    )


def _questions_in_lessons(conn: sqlite3.Connection, space_id: str, ids: set[str]) -> list[dict]:
    result = []
    for plan in conn.execute(
        "SELECT plan_json, created_at FROM lesson_plans WHERE space_id = ? AND json_valid(plan_json)", (space_id,),
    ):
        for item in (json.loads(plan["plan_json"]).get("items") or {}).values():
            if item.get("bank_id") not in ids or (item.get("verify") or {}).get("status") != "verified":
                continue
            origin = item.get("origin") or {}
            result.append({
                "id": item["bank_id"], "kp_id": item.get("kp_id"), "origin": origin.get("kind") or "generated",
                "exam_item_id": origin.get("exam_item_id"), "purpose": item.get("purpose") or "check",
                "type": item["type"], "difficulty": item.get("difficulty"), "created_at": plan["created_at"],
                "item": {key: value for key, value in item.items() if key not in {
                    "bank_id", "kp_id", "origin", "purpose", "forbidden", "variant_of",
                }},
            })
    return result


def _questions_on_papers(conn: sqlite3.Connection, space_id: str, ids: set[str], exam_items: dict) -> list[dict]:
    result = []
    for exam_item in exam_items.values():
        item_id = str(uuid5(NAMESPACE_URL, f"{space_id}:{exam_item['id']}"))
        if (
            item_id not in ids or not exam_item["answer"]
            or (exam_item["answer_status"], exam_item["rule_status"]) != ("official_verified", "current")
        ):
            continue
        answered = conn.execute(
            """SELECT kp_id FROM evidence WHERE space_id = ?1 AND item_ref = ?2
               UNION ALL SELECT kp_id FROM review_cards WHERE space_id = ?1 AND item_ref = ?2 LIMIT 1""",
            (space_id, item_id),
        ).fetchone()
        result.append({
            "id": item_id, "kp_id": answered["kp_id"] if answered else None,
            "origin": "exam" if exam_item["paper_id"] else "textbook", "exam_item_id": exam_item["id"],
            "purpose": "practice", "difficulty": exam_item["difficulty"], "created_at": exam_item["created_at"],
            "type": {"blank": "short", "proof": "steps", "essay": "explain"}.get(exam_item["type"], exam_item["type"]),
            "item": {
                "stem": exam_item["stem"], "options": json.loads(exam_item["options_json"] or "{}"),
                "answer": exam_item["answer"], "solution": exam_item["solution"], "rubric": None,
            },
        })
    return result


# Where text is kept that a model sent as JSON. Text from files and from the student is not touched.
_MODEL_TEXT = {
    "lesson_plans": ("plan_json",),
    "lessons": ("board_json", "recap_json"),
    "lesson_events": ("data_json",),
    "item_bank": ("item_json",),
    "review_cards": ("front", "back"),
    "solve_sessions": ("blueprint_json", "state_json"),
    "slide_decks": ("summary_json",),
    "slide_deck_pages": ("ai_script_json",),
    "minigame_sessions": ("public_spec_json", "private_ref_json"),
    "memory_facts": ("statement",),
    "homework_assignments": ("payload_json",),
    "essay_reviews": ("feedback_json",),
    "syllabus_diffs": ("synthesis_json",),
}
_BROKEN_FORMULA = re.compile(r"(?:[\b\f\r\t\n]|(?<!\\)(?:\\\\)*\\[bfrtn])[A-Za-z]")


def migrate_v17_to_v18(conn: sqlite3.Connection) -> None:
    """Older versions read `\\frac` and `\\theta` in a model's JSON as control characters. Put the formulas back."""
    places = [(table, column, "") for table, columns in _MODEL_TEXT.items() for column in columns]
    places += [
        ("slide_decks", "title", "WHERE origin = 'generated'"),
        *(("slide_deck_pages", column, "WHERE deck_id IN (SELECT id FROM slide_decks WHERE origin = 'generated')")
          for column in ("title", "slide_spec_json", "speaker_notes")),
        # A note may also be the student's own text. Nobody types these signs.
        ("note_blocks", "content", "WHERE " + " OR ".join(
            f"instr(content, {sign})" for sign in ("char(8)", "char(12)", "char(9) || 'heta'", "char(9) || 'imes'")
        )),
    ]
    for table, column, where in places:
        for row in conn.execute(f"SELECT rowid AS row_id, {column} AS text FROM {table} {where}").fetchall():
            if not isinstance(row["text"], str) or not _BROKEN_FORMULA.search(row["text"]):
                continue
            if column.endswith("_json"):
                try:
                    stored = json.loads(row["text"])
                except ValueError:
                    continue
                restored = restore_formulas(stored)
                text = row["text"] if restored == stored else json.dumps(restored, ensure_ascii=False)
            else:
                text = restore_formulas(row["text"])
            if text != row["text"]:
                conn.execute(f"UPDATE {table} SET {column} = ? WHERE rowid = ?", (text, row["row_id"]))
    conn.execute("PRAGMA user_version = 18")


MIGRATIONS = (
    Migration(1, 2, migrate_v1_to_v2),
    Migration(2, 3, migrate_v2_to_v3),
    Migration(3, 4, migrate_v3_to_v4),
    Migration(4, 5, migrate_v4_to_v5),
    Migration(5, 6, migrate_v5_to_v6),
    Migration(6, 7, migrate_v6_to_v7),
    Migration(7, 8, migrate_v7_to_v8),
    Migration(8, 9, migrate_v8_to_v9),
    Migration(9, 10, migrate_v9_to_v10),
    Migration(10, 11, migrate_v10_to_v11),
    Migration(11, 12, migrate_v11_to_v12),
    Migration(12, 13, migrate_v12_to_v13),
    Migration(13, 14, migrate_v13_to_v14),
    Migration(14, 15, migrate_v14_to_v15),
    Migration(15, 16, migrate_v15_to_v16),
    Migration(16, 17, migrate_v16_to_v17),
    Migration(17, 18, migrate_v17_to_v18),
)


def apply_pending_migrations(conn: sqlite3.Connection) -> None:
    by_source = {migration.source_version: migration for migration in MIGRATIONS}
    while True:
        version = int(conn.execute("PRAGMA user_version").fetchone()[0])
        migration = by_source.get(version)
        if migration is None:
            return
        migration.apply(conn)
        resulting_version = int(conn.execute("PRAGMA user_version").fetchone()[0])
        if resulting_version != migration.target_version:
            raise RuntimeError(
                f"Migration {migration.source_version}->{migration.target_version} "
                f"ended at schema version {resulting_version}"
            )
