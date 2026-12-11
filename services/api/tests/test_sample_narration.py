import base64
import hashlib
import json
import wave
from types import SimpleNamespace

import pytest

from app.api.routes.sample import sample_lesson
from app.core.errors import ResourceNotFoundError


def test_recorded_sample_audio_is_bound_to_the_current_script(tmp_path):
    folder = tmp_path / "content/sample-course/probability-basics"
    voice = folder / "narration"
    voice.mkdir(parents=True)
    text = "Listen to this sentence."
    script = {"events": [{"seq": 3, "type": "say", "data": {"text": text}}]}
    replay = folder / "replay.json"
    replay.write_text(json.dumps(script), encoding="utf-8")
    settings = SimpleNamespace(repo_root=tmp_path)
    assert "narration" not in json.loads(sample_lesson(settings).body)
    samples = bytes(range(240)) * 20
    with wave.open(str(voice / "3.wav"), "wb") as stream:
        stream.setparams((1, 2, 24000, 0, "NONE", ""))
        stream.writeframes(samples)
    manifest = {"character_id": "teacher-1", "sample_rate_hz": 24000, "lines": {
        "3": {"frames": len(samples) // 2, "text_sha256": hashlib.sha256(text.encode()).hexdigest()}
    }}
    (voice / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    assert json.loads(sample_lesson(settings).body)["narration"]["character_id"] == "teacher-1"
    assert base64.b64decode(json.loads(sample_lesson(settings, 3).body)["audio_b64"]) == samples
    with pytest.raises(ResourceNotFoundError):
        sample_lesson(settings, 4)
    script["events"][0]["data"]["text"] = "A revised sentence."
    replay.write_text(json.dumps(script), encoding="utf-8")
    assert "narration" not in json.loads(sample_lesson(settings).body)
    with pytest.raises(ResourceNotFoundError):
        sample_lesson(settings, 3)


def test_flagship_sample_track_contract_slides_and_probability_switch(client):
    # Default GET /api/v2/sample-lesson returns the flagship showcase track with PPT + games + choice branch
    res = client.get("/api/v2/sample-lesson")
    assert res.status_code == 200
    body = res.json()
    assert body["schema_version"] == 1
    assert body["track"] == "flagship"
    track_ids = [t["id"] for t in body["available_tracks"]]
    assert track_ids == ["flagship", "probability"]

    deck = body["slide_deck"]
    assert deck["deck_id"] == "flagship-thermo-deck"
    assert deck["slide_count"] == 5
    assert len(deck["slides"]) == 5
    for idx, slide in enumerate(deck["slides"], 1):
        assert slide["slide_no"] == idx
        assert slide["image_url"] == f"/api/v2/sample-lesson/slides/{idx}"
        assert slide["title"]
        assert slide["bullets"]
        assert slide["speaker_note"]
        assert slide["key_takeaway"]
        assert slide["spotlight_boxes"]

    # Minigame solutions cover both playable_world and concept_match
    solutions = body["minigame_solutions"]
    assert solutions["mg_world_thermo"]["kind"] == "playable_world"
    assert solutions["mg_world_thermo"]["playable_world"]["total_beats"] == 3
    assert solutions["mg_match_thermo"]["kind"] == "concept_match"
    assert len(solutions["mg_match_thermo"]["correct_pairs"]) == 4

    # Chapters & 6-act events (slide + slide_step + plot + board_param + playable_world + concept_match + choice ask)
    assert len(body["chapters"]) == 6
    events = body["events"]
    ev_types = {e["type"] for e in events}
    assert {"board", "slide_step", "board_param", "ask", "say", "cue", "point", "judge"} <= ev_types

    board_blocks = {e["data"]["id"]: e["data"] for e in events if e["type"] == "board" and e["data"].get("op") == "add"}
    assert board_blocks["slide_main"]["type"] == "slide"
    assert board_blocks["plot_damping"]["type"] == "plot"
    assert board_blocks["mg_world_thermo"]["type"] == "minigame"
    assert board_blocks["mg_match_thermo"]["type"] == "minigame"

    world_pub = json.loads(board_blocks["mg_world_thermo"]["content"])
    assert world_pub["mechanic"] == "playable_world"
    assert world_pub["archetype"] == "system_balancer"
    assert world_pub["verification"]["passed"] is True
    assert world_pub["verification"]["score"] == 100

    # Choice ask preserves option B + branch feedback for I11 m8.spec.ts
    asks = [e for e in events if e["type"] == "ask"]
    assert len(asks) == 1
    ask_seq = str(asks[0]["seq"])
    option_keys = {opt["key"] for opt in asks[0]["data"]["widget"]["options"]}
    assert {"A", "B", "C", "D"} <= option_keys
    assert set(body["branches"][ask_seq].keys()) == {"A", "B", "C", "D"}
    assert body["recap"]["summary"]

    # Slide WebP route serves 1..5 cleanly and rejects out-of-range / missing slides
    for slide_no in range(1, 6):
        img_res = client.get(f"/api/v2/sample-lesson/slides/{slide_no}")
        assert img_res.status_code == 200
        assert img_res.headers["content-type"] == "image/webp"
        assert img_res.content[:4] == b"RIFF"
    assert client.get("/api/v2/sample-lesson/slides/6").status_code == 404
    assert client.get("/api/v2/sample-lesson/slides/0").status_code == 422
    assert client.get("/api/v2/sample-lesson/slides/10").status_code == 422
    assert client.get("/api/v2/sample-lesson/slides/not-an-int").status_code == 422

    # Explicit ?track=probability switches cleanly to probability-basics
    prob_res = client.get("/api/v2/sample-lesson?track=probability")
    assert prob_res.status_code == 200
    prob_body = prob_res.json()
    assert prob_body["track"] == "probability"
    assert prob_body["course"] == "概率入门"
    assert "slide_deck" not in prob_body
    assert "minigame_solutions" not in prob_body

