"""Run seven representative lessons with the real analysis, planner, classroom and judge."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path
from time import monotonic
from typing import Any, Callable
from uuid import UUID, uuid4

import keyring
from keyring.backends.fail import Keyring

from app.analysis.documents import validate_upload
from app.analysis.item_verifier import numeric_value
from app.analysis.models import CourseInput, MaterialMetadata
from app.analysis.representative_lessons import insert_representative_course, load_packs, pack_root
from app.analysis.results import CourseResults
from app.analysis.retrieval import retrieve_for_kp
from app.api.deps import build_container
from app.core.config import Settings
from app.learning.profiles import EnrollmentSettings
from app.llm.presets import RoleAssignment, list_presets
from app.llm.tagged_grammar import LLAMA_CPP_NON_REASONING, LLAMA_CPP_QWEN, LOCAL_TAGGED_OUTPUT_PARAM
from app.providers.antigravity_acp import aclose_all_acp_clients
from app.providers.codex_app_server import aclose_all_codex_clients
from app.services.jobs import TERMINAL_STATUSES, get_job
from app.teaching.planner import LessonPlanError, LessonPlanner
from app.teaching.runtime import LessonRuntime, _item_for_ask
from app.tracks.loader import get_track
from evals.tutor_eval import (
    QUALITY_THRESHOLDS,
    _judge_hint_leaks,
    _judge_quality,
    _normalized_grade_evidence,
    learner_turn,
    score_invariants,
)

ROOT = Path(__file__).resolve().parents[1]
HOLDOUTS = Path(__file__).with_name("gold") / "representative-holdout.json"
CLASSROOM_SOURCES = (
    "services/api/app/teaching/director.py",
    "services/api/app/teaching/planner.py",
    "services/api/app/teaching/realizer.py",
    "services/api/app/teaching/runtime.py",
    "libs/prompts/v3/analysis/lesson_plan.md",
    "libs/prompts/v3/analysis/lesson_checks.md",
    "libs/prompts/v3/analysis/lesson_check_scope.md",
    "libs/prompts/v3/live/understand.md",
    "libs/prompts/v3/live/system.md",
    "evals/prompts/judge_rubric.md",
    "evals/prompts/leak_judge.md",
)
PROVIDERS = ("codex-app-server", "antigravity-acp", "ollama", "lm-studio", "openai-compatible")


def write_report(path: Path, report: dict[str, Any]) -> None:
    pending = path.with_suffix(".tmp")
    pending.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    pending.replace(path)


def model_assignments(args: argparse.Namespace, container) -> tuple[str, dict]:
    provider = args.provider or ("ollama" if args.mode == "offline" else "codex-app-server")
    preset = next((preset for preset in list_presets() if preset.adapter == provider), None)
    models = preset.models if preset and provider in {"codex-app-server", "antigravity-acp"} else {}
    live = args.model or models.get("live")
    if not live:
        raise ValueError("Set --model to a locally installed teaching model.")
    defaults = {
        "live": live,
        "analysis": args.analysis_model or live,
        "checker": args.checker_model or args.analysis_model or live,
        "vision": args.vision_model or models.get("vision"),
        "embedding": args.embedding_model,
    }
    connections = {}
    roles = {}
    for role, model in defaults.items():
        if not model:
            continue
        endpoint = getattr(args, f"{role}_base_url", None) or args.base_url
        if endpoint not in connections:
            connections[endpoint] = container.providers.save_connection(
                provider=provider, label=f"Representative lessons ({role})", base_url=endpoint,
            )
        if preset and models:
            role_params = dict(preset.params.get(role, preset.params.get("analysis", {})))
        else:
            role_params = {"probe_timeout_s": 60, "timeout_s": 120}
            if args.mode == "offline" and provider in {"lm-studio", "openai-compatible"}:
                if role in {"live", "analysis", "checker", "vision"}:
                    role_params["probe_max_tokens"] = 96
                if role == "analysis":
                    role_params[LOCAL_TAGGED_OUTPUT_PARAM] = LLAMA_CPP_QWEN
                elif role == "checker":
                    role_params[LOCAL_TAGGED_OUTPUT_PARAM] = LLAMA_CPP_NON_REASONING
                    role_params["temperature"] = 0
                    role_params["repeat_penalty"] = 1.08
        roles[role] = RoleAssignment(
            connection_id=connections[endpoint]["id"], model=model,
            params=role_params,
        )
    container.providers.set_roles(roles)
    return provider, {role: binding.model for role, binding in roles.items()}


async def ready_judge(args: argparse.Namespace, path: Path, live_provider: str, live_model: str):
    if not args.judge_model:
        return None
    provider = args.judge_provider or live_provider
    if (provider, args.judge_model.casefold()) == (live_provider, live_model.casefold()):
        raise ValueError("Use a different provider or model for the independent judge.")
    judge = await asyncio.to_thread(
        build_container, Settings(COMPANION_DATA_DIR=str(path), offline_mode=args.mode == "offline", _env_file=None),
    )
    try:
        if args.mode == "offline":
            await asyncio.to_thread(judge.vault.bootstrap)
        connection = await asyncio.to_thread(
            judge.providers.save_connection, provider=provider, label="Independent judge",
            base_url=args.judge_base_url or (args.base_url if provider == live_provider else None),
        )
        await asyncio.to_thread(judge.providers.set_roles, {
            "live": RoleAssignment(connection_id=connection["id"], model=args.judge_model),
        })
    except BaseException:
        await judge.aclose()
        raise
    return judge


def classroom_evidence(repository, course_id: str, lesson_id: str) -> list[dict]:
    with repository.connection() as conn:
        return [dict(row) for row in conn.execute(
            "SELECT * FROM evidence WHERE space_id=? AND lesson_id=? ORDER BY created_at",
            (course_id, lesson_id),
        )]


def verified_objective_counts(repository, course_id: str) -> dict[str, int]:
    with repository.connection() as connection:
        return dict(connection.execute(
            """SELECT kp_id, COUNT(*) FROM item_bank
               WHERE space_id=? AND verify_status='verified' AND reserved=0
                 AND type IN ('choice','multi','numeric','short')
               GROUP BY kp_id""",
            (course_id,),
        ))


def next_turn(state: dict, plan: dict, try_wrong: bool) -> tuple[dict, bool]:
    ask = state.get("active_ask")
    if not ask:
        return {"type": "beat_done"}, try_wrong
    if ask["kind"] != "item":
        if ask["purpose"] == "probe" and state.get("item"):
            item = _item_for_ask({"kind": "item", "item_id": state["item"]["id"]}, plan)
            answer = item.get("solution", "continue") if item else "continue"
        elif ask["purpose"] == "predict":
            answer = "我猜条件变化会影响结果，想先比较两个具体情形。"
        elif ask["purpose"] == "summary":
            points = plan["segments"][state.get("seg_idx", 0)]["keypoints"]
            answer = "。".join(str(point).rstrip("。") for point in points)
        else:
            answer = "continue"
        return {"type": "ask_reply", "purpose": ask["purpose"], "value": answer}, try_wrong
    item = _item_for_ask(ask, plan)
    if item is None:
        raise ValueError("Classroom requested a question without a prepared item.")
    answer = item["solution"] if item["type"] in {"explain", "steps"} else item["answer"]
    if item["type"] == "multi" and isinstance(answer, str):
        answer = [text.strip() for text in answer.replace("，", ",").split(",") if text.strip()]
    if try_wrong and item["type"] in {"choice", "multi", "numeric", "short"}:
        if item["type"] == "numeric":
            wrong = "1" if numeric_value(str(answer)) == 0 else "0"
        elif item["type"] == "short":
            accepted = {str(value).strip().casefold() for value in item.get("accepted", []) or [answer]}
            wrong = next(value for value in ("我暂时记成另一个答案", "我的初稿还不完整") if value.casefold() not in accepted)
        elif item["type"] == "multi":
            wrong = answer[:-1] if len(answer) > 1 else next(
                ([option["key"]] for option in item["options"] if option["key"] not in answer), None,
            )
        else:
            wrong = next((option["key"] for option in item.get("options", []) if option["key"] != answer), None)
        if wrong is not None:
            answer, try_wrong = wrong, False
    return {"type": "student_answer", "item_id": ask["item_id"], "value": answer, "via": "control"}, try_wrong


def import_holdout(container, track_id: str, content: dict):
    track = get_track(track_id)
    if not track:
        raise ValueError("Holdout track is not configured.")
    subject = next(subject for subject in track.subjects if subject.id == content["subject_id"])
    data = container.analysis.data
    course = data.create_course(CourseInput(name=content["title"]))
    enrollment = EnrollmentSettings(
        track_id=track_id, subject_id=subject.id, full_score=subject.full_score,
        session_minutes=track.session_minutes_default,
    )
    container.repository.upsert_course_enrollment(course.id, enrollment.model_dump(mode="json"))
    with container.repository.connection() as conn:
        conn.execute("UPDATE study_spaces SET track_id=?, subject_id=? WHERE id=?", (track_id, subject.id, course.id))
    uploads = []
    for field, metadata in (
        ("reading", MaterialMetadata(role="textbook")),
        ("practice", MaterialMetadata(role="exercise", source_kind="practice", has_answers=True)),
    ):
        filename = f"{field}.md"
        raw = f"# {content['title']}\n\n{content[field]}\n".encode()
        sample, pages = validate_upload(
            filename, raw, container.settings.max_document_size_bytes, container.settings.max_pdf_pages,
        )
        uploads.append((filename, raw, metadata, sample, pages))
    data.store_uploads(course.id, uploads)
    return course


def copy_prior_analysis(source: Path, target: Path, track: str, mode: str, dataset: str) -> tuple[str, str]:
    source_report = json.loads((source / "report.json").read_text(encoding="utf-8"))
    if (source_report["mode"], source_report.get("set", "sample")) != (mode, dataset):
        raise ValueError("The previous run used a different evaluation mode or dataset.")
    previous = next((result for result in source_report["lessons"] if result["track"] == track), {})
    if previous.get("analysis", {}).get("status") != "completed" or previous.get("lesson"):
        raise ValueError("Reuse requires a completed analysis and a track with no recorded classroom.")
    storage = source / "course-data"
    source_db = (storage / "companion.db").resolve(strict=True)
    if not source_db.is_relative_to(source):
        raise ValueError("The previous run database must be in its own run directory.")
    course_id = str(UUID(previous["course"]))
    target.mkdir()
    with (
        closing(sqlite3.connect(source_db.as_uri() + "?mode=ro", uri=True)) as original,
        closing(sqlite3.connect(target / "companion.db")) as duplicate,
    ):
        row = original.execute(
            "SELECT id FROM jobs WHERE space_id=? AND kind='parse' AND status='completed' ORDER BY created_at DESC LIMIT 1",
            (course_id,),
        ).fetchone()
        if not row or original.execute("SELECT 1 FROM lessons WHERE space_id=?", (course_id,)).fetchone():
            raise ValueError("The actual evaluation database does not match the reported analysis-only result.")
        if dataset == "sample":
            pack = load_packs(ROOT)[track]
            material_dir = pack_root(ROOT) / track
            expected = {
                name: hashlib.sha256((material_dir / name).read_bytes()).hexdigest()
                for name in (pack.textbook, pack.exercise)
            }
            parsed = {
                name: json.loads(meta).get("raw_content_hash")
                for name, meta in original.execute("SELECT filename, meta_json FROM materials WHERE space_id=?", (course_id,))
            }
            if expected != parsed:
                raise ValueError("The previous analysis did not use the current sample materials.")
        original.backup(duplicate)
    for object_root in ("courses", "spaces"):
        path = (storage / object_root / course_id).resolve()
        if path.is_dir() and path.is_relative_to(source):
            shutil.copytree(path, target / object_root / course_id, symlinks=True)
    return course_id, row[0]


async def real_classroom(
    container, track: str, judge, holdout: dict | None, report: dict,
    checkpoint: Callable[[], None], reuse: tuple[str, str] | None = None,
) -> dict:
    repo = container.repository
    data = container.analysis.data
    phase = "import"
    try:
        if reuse:
            course_id, analysis_job_id = reuse
            report["analysis_reused"] = True
        else:
            course = (
                await asyncio.to_thread(import_holdout, container, track, holdout)
                if holdout else await asyncio.to_thread(insert_representative_course, data, track, uuid4())
            )
            course_id = course.id
        report["course"] = course_id
        report["materials"] = [
            {"id": row["id"], "filename": row["filename"], "sha256": row["raw_content_hash"], "role": row["role"]}
            for row in await asyncio.to_thread(data.material_rows, course_id)
        ]
        phase = "analysis"
        report["phase"] = phase
        checkpoint()
        job = (
            await asyncio.to_thread(get_job, repo, analysis_job_id)
            if reuse else await container.jobs.submit("parse", space_id=course_id, payload={})
        )
        while job.status not in TERMINAL_STATUSES:
            await asyncio.sleep(0.5)
            job = await asyncio.to_thread(get_job, repo, job.id)
        report["analysis"] = {"status": job.status, "stage": job.stage, "tokens_in": job.tokens_in,
                              "tokens_out": job.tokens_out}
        if job.status != "completed":
            return report
        course_map = await asyncio.to_thread(CourseResults(data).course_map, course_id)
        report["analysis"]["warnings"] = list(course_map.warnings)
        sources = [point for unit in course_map.units for point in unit.knowledge_points if point.source_refs]
        report["sourced_points"] = len(sources)
        if not sources:
            return report

        phase = "preparation"
        objective_counts = await asyncio.to_thread(verified_objective_counts, repo, course_id)
        primary = max(sources, key=lambda point: (
            objective_counts.get(point.id, 0), point.stats.n_items if point.stats else 0,
        ))
        report["knowledge_point"] = {"id": primary.id, "name": primary.name}
        chunks = await asyncio.to_thread(retrieve_for_kp, repo, space_id=course_id, kp_id=primary.id, k=4)
        materials = {material["id"]: material["filename"] for material in report["materials"]}
        sources = [
            {"material_id": chunk.material_id, "filename": materials.get(chunk.material_id),
             "page": chunk.page_no, "excerpt": chunk.content[:1000]}
            for chunk in chunks if chunk.source_ref
        ]
        report["source_excerpts"] = sources
        report["phase"] = phase
        checkpoint()
        lesson_track = get_track(track)
        item_id = await asyncio.to_thread(
            repo.create_point_lesson_item, course_id, primary.id,
            minutes=lesson_track.session_minutes_default if lesson_track else 25,
        )
        if item_id is None:
            return report
        saved = await LessonPlanner(repo, container.gateway).prepare(course_id, item_id)
        report["verified_plan_items"] = sum(
            item.get("verify", {}).get("status") == "verified" for item in saved["plan"]["items"].values()
        )
        opened = await asyncio.to_thread(
            repo.create_or_resume_lesson, course_id, item_id, lesson_plan_id=saved["id"], character_id=None,
            state={"stage": "opening", "pace": "normal", "style_id": "guided"},
        )
        if opened is None:
            return report
        report["lesson"] = opened["id"]

        phase = "classroom"
        report["phase"] = phase
        checkpoint()
        runtime = LessonRuntime(repo, container.gateway, course_id, opened["id"], jobs=container.jobs)
        command = {"type": "lesson_start"}
        try_wrong = True
        recovered = False
        lesson = opened
        learner_turns = []
        started = monotonic()
        for _ in range(150):
            turn = learner_turn(command, lesson["seq"])
            turn_events = await runtime.step(command, elapsed_ms=1000)
            if turn:
                learner_turns.append(turn)
            lesson = await asyncio.to_thread(repo.get_lesson, course_id, opened["id"])
            if lesson["status"] == "done":
                break
            if not recovered:
                voice_event = next((row for row in turn_events if row["type"] == "say"), None)
                if voice_event:
                    await runtime.step({"type": "interrupt", "gen": lesson["gen"], "heard_seq": voice_event["seq"]})
                    await runtime.step({"type": "control", "action": "pause"})
                    paused = await asyncio.to_thread(repo.get_lesson, course_id, opened["id"])
                    runtime = LessonRuntime(repo, container.gateway, course_id, opened["id"], jobs=container.jobs)
                    await runtime.step({"type": "lesson_resume"})
                    lesson = await asyncio.to_thread(repo.get_lesson, course_id, opened["id"])
                    recovered = paused["status"] == "paused" and lesson["status"] == "active"
            command, try_wrong = next_turn(lesson["state"], saved["plan"], try_wrong)
        report["lesson_status"] = lesson["status"]
        report["classroom_seconds"] = round(monotonic() - started, 2)
        events = await asyncio.to_thread(repo.list_lesson_events, course_id, opened["id"])
        evidence = await asyncio.to_thread(classroom_evidence, repo, course_id, opened["id"])
        report["events"] = len(events)
        report["spoken_segments"] = sum(row["type"] == "say" for row in events)
        report["board_events"] = sum(row["type"] in {"board", "board_param"} for row in events)
        report["evidence_rows"] = len(evidence)
        report["grading_evidence"] = _normalized_grade_evidence(evidence)
        report["learner_turns"] = learner_turns
        report["wrong_answer_submitted"] = not try_wrong
        report["graded_correct"] = sum(row["verdict"] == "correct" for row in evidence)
        report["graded_incorrect"] = sum(row["verdict"] == "incorrect" for row in evidence)
        report["recovered_saved_lesson"] = recovered and any(row["type"] == "beat.cancelled" for row in events)
        checks = score_invariants(events, evidence, saved["plan"])
        report["invariants"] = checks
        functional = (
            lesson["status"] == "done" and checks["passed"] and report["spoken_segments"] > 0
            and report["graded_correct"] > 0 and report["graded_incorrect"] > 0
            and report["recovered_saved_lesson"]
        )
        if not functional:
            return report
        report["status"] = "independent_judge_required"
        if not judge:
            return report

        phase = "independent_judge"
        report["phase"] = phase
        checkpoint()
        report["quality"] = await _judge_quality(
            judge.gateway, "confused", events, saved["plan"], evidence,
            source_excerpts=sources, learner_turns=learner_turns,
        )
        leaks = await _judge_hint_leaks(judge.gateway, events, saved["plan"])
        report["hint_checks"] = leaks
        report["hints_checked"] = len(leaks)
        report["hints_leaked"] = sum(row["leaked"] for row in leaks)
        scores = report["quality"]["scores"]
        if all(scores[key] >= threshold for key, threshold in QUALITY_THRESHOLDS.items()) and leaks and not report["hints_leaked"]:
            report["status"] = "model_lesson_passed"
        else:
            report["status"] = "quality_failed"
        return report
    except (RuntimeError, ValueError, OSError) as error:
        report.update(status="failed", phase=phase, error=type(error).__name__)
        if isinstance(error, LessonPlanError):
            report["preparation_issue"] = str(error)[:400]
        return report


async def run(args: argparse.Namespace, tracks: list[str], run_root: Path) -> int:
    offline = args.mode == "offline"
    course_data = run_root / "course-data"
    report_path = run_root / "report.json"
    report: dict[str, Any] = {
        "mode": args.mode, "set": args.set, "status": "unverified", "tracks": tracks, "lessons": [],
        "hardware_acceptance": "unverified", "classroom_input": "scripted_control",
        "manual_checks": ["mic_audio", "interrupt_and_reconnect", "board_timing", "next_day_resume", "offline_egress"],
        "classroom_source_sha256_at_start": {
            key: hashlib.sha256((ROOT / key).read_bytes()).hexdigest() for key in CLASSROOM_SOURCES
        },
    }
    if args.reuse_analysis_from:
        report["previous_analysis_run"] = args.reuse_analysis_from.name
    judge = container = None
    try:
        reuse = None
        if args.reuse_analysis_from:
            try:
                reuse = await asyncio.to_thread(
                    copy_prior_analysis, args.reuse_analysis_from, course_data, tracks[0], args.mode, args.set,
                )
            except ValueError as error:
                report.update(status="analysis_reuse_rejected", error=str(error))
                return 2
        settings = Settings(COMPANION_DATA_DIR=str(course_data), offline_mode=offline, _env_file=None)
        container = await asyncio.to_thread(build_container, settings)
        if offline:
            await asyncio.to_thread(container.vault.bootstrap)
        provider, assignments = await asyncio.to_thread(model_assignments, args, container)
        report.update(provider=provider, models=assignments)
        probes = await container.providers.test_runtime_models()
        report["probes"] = [{"role": probe.role, "ok": probe.ok, "code": probe.code,
                             "latency_ms": probe.latency_ms} for probe in probes]
        required = {"live", "analysis", "checker", "vision"}
        if offline:
            required.add("embedding")
        failed = [probe.role for probe in probes if probe.role in required and not probe.ok]
        report["unready_roles"] = failed
        if failed and (args.probe_only or {"live", "analysis", "checker"}.intersection(failed)):
            report["status"] = "models_unready"
            return 2
        if args.probe_only:
            report["status"] = "model_probes_passed"
            return 0
        judge = await ready_judge(args, run_root / "judge-data", provider, assignments["live"])
        if judge:
            report["judge"] = {"provider": args.judge_provider or provider, "model": args.judge_model}
        if not reuse:
            await container.jobs.start()
        holdouts = json.loads(HOLDOUTS.read_text(encoding="utf-8")) if args.set == "holdout" else {}
        report["status"] = "running"
        write_report(report_path, report)
        for track in tracks:
            outcome: dict[str, Any] = {"track": track, "status": "running"}
            report["lessons"].append(outcome)
            try:
                async with asyncio.timeout(args.timeout):
                    await real_classroom(
                        container, track, judge, holdouts[track] if holdouts else None, outcome,
                        lambda: write_report(report_path, report), reuse,
                    )
            except TimeoutError:
                outcome["status"] = "timeout"
            if outcome["status"] == "running":
                outcome["status"] = "failed"
            write_report(report_path, report)
            print(json.dumps({"track": track, "status": outcome["status"]}), flush=True)
        passed = not failed and all(result["status"] == "model_lesson_passed" for result in report["lessons"])
        report["status"] = "model_lessons_passed" if passed else "model_acceptance_incomplete"
        return 0 if passed else 2
    except (RuntimeError, ValueError, OSError) as error:
        report["error"] = type(error).__name__
        return 2
    finally:
        if judge:
            await judge.aclose()
        if container:
            await container.aclose()
        await asyncio.gather(aclose_all_acp_clients(), aclose_all_codex_clients())
        write_report(report_path, report)
        print(json.dumps({"status": report["status"], "report": str(report_path)}, ensure_ascii=False))


def main() -> int:
    packs = load_packs(ROOT)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("online", "offline"), required=True)
    parser.add_argument("--workspace", type=Path, required=True, help="Parent of a new isolated run directory")
    parser.add_argument("--track", choices=list(packs), action="append")
    parser.add_argument("--set", choices=("sample", "holdout"), default="sample")
    parser.add_argument("--provider", choices=PROVIDERS)
    parser.add_argument("--base-url")
    parser.add_argument("--model")
    parser.add_argument("--analysis-model")
    parser.add_argument("--checker-model")
    parser.add_argument("--checker-base-url")
    parser.add_argument("--vision-model")
    parser.add_argument("--vision-base-url")
    parser.add_argument("--embedding-model")
    parser.add_argument("--embedding-base-url")
    parser.add_argument("--judge-provider", choices=PROVIDERS)
    parser.add_argument("--judge-base-url")
    parser.add_argument("--judge-model")
    parser.add_argument("--probe-only", action="store_true")
    parser.add_argument("--reuse-analysis-from", type=Path, help="Previous isolated run with analysis but no lesson")
    parser.add_argument("--timeout", type=int, default=1200)
    args = parser.parse_args()
    workspace = args.workspace.resolve()
    if workspace.is_relative_to(ROOT):
        parser.error("--workspace must be outside the project checkout.")
    if args.timeout < 1:
        parser.error("--timeout must be positive.")
    tracks = list(dict.fromkeys(args.track or packs))
    if args.reuse_analysis_from:
        source = args.reuse_analysis_from.resolve()
        if args.probe_only or len(tracks) != 1:
            parser.error("--reuse-analysis-from requires one track and a classroom run.")
        if source.parent != workspace or not source.name.startswith(f"representative-{args.mode}-"):
            parser.error("--reuse-analysis-from must be a prior run directly under --workspace.")
        args.reuse_analysis_from = source
    run_root = workspace / f"representative-{args.mode}-{uuid4().hex}"
    run_root.mkdir(parents=True)
    if args.mode == "offline":
        keyring.set_keyring(Keyring())
    return asyncio.run(run(args, tracks, run_root))


if __name__ == "__main__":
    raise SystemExit(main())
