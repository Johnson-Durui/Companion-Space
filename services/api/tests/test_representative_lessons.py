from io import BytesIO
from uuid import uuid4
import wave

from fastapi.testclient import TestClient

from app.tracks.loader import list_tracks


def test_representative_course_imports_real_materials_and_specialties(client: TestClient, owner_token: str):
    headers = {"Authorization": f"Bearer {owner_token}"}
    catalog = client.get("/api/v2/representative-lessons", headers=headers)
    assert catalog.status_code == 200
    tracks = {track.id: track for track in list_tracks()}
    assert {pack["track_id"] for pack in catalog.json()} == set(tracks)

    ids = {}
    for pack in catalog.json():
        track = pack["track_id"]
        data = {"draft_id": str(uuid4())}
        url = f"/api/v2/representative-lessons/{track}/course"
        created = client.post(url, headers=headers, json=data)
        assert created.status_code == 201, created.text
        course = created.json()
        ids[track] = course["id"]
        prefix = f"/api/v2/courses/{course['id']}"
        assert client.post(url, headers=headers, json=data).json()["id"] == course["id"]
        enrollment = client.get(f"{prefix}/enrollment", headers=headers).json()
        assert enrollment["track_id"] == track
        assert enrollment["subject_id"] in {subject.id for subject in tracks[track].subjects}
        materials = client.get(f"{prefix}/materials", headers=headers).json()
        assert len(materials) == 2
        practice = next(row for row in materials if row["role"] == "exercise")
        assert practice["source_kind"] == "practice" and practice["has_answers"]
        assert client.post(f"{prefix}/analysis/start", headers=headers, json={"estimate_only": True}).status_code == 200

    assert len(set(ids.values())) == len(tracks)
    specialties = client.get(f"/api/v2/courses/{ids['cet4']}/specialties/listening", headers=headers)
    assert specialties.status_code == 200, specialties.text
    drill, = specialties.json()["drills"]
    audio_url = drill["progress"]["source_audio_url"]
    audio = client.get(audio_url, headers=headers)
    assert audio.status_code == 200
    assert client.get(audio_url, headers={**headers, "Range": "bytes=0-43"}).status_code == 206
    assert client.get(audio_url).status_code == 401
    with wave.open(BytesIO(audio.content), "rb") as sound:
        duration_ms = sound.getnframes() * 1000 / sound.getframerate()
        for sentence in drill["sentences"]:
            assert 0 <= sentence["start_ms"] < sentence["end_ms"] <= duration_ms
            sound.setpos(round(sentence["start_ms"] * sound.getframerate() / 1000))
            sample_count = round((sentence["end_ms"] - sentence["start_ms"]) * sound.getframerate() / 1000)
            assert any(sound.readframes(sample_count))

    bank_url = f"/api/v2/courses/{ids['ielts']}/oral-bank"
    bank = client.get(bank_url, headers=headers)
    assert bank.status_code == 200
    assert {prompt["part"] for prompt in bank.json()["items"]} == {"p1", "p2", "p3"}
    assert client.get("/api/v2/representative-lessons/nonexistent/listening.wav", headers=headers).status_code == 404
