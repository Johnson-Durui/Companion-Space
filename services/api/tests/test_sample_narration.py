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
