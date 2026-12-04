from uuid import uuid4


def test_retried_creation_keeps_the_original_course(client, owner_token):
    client.headers.update({"Authorization": f"Bearer {owner_token}"})
    draft_id = str(uuid4())
    payload = {"name": "My lesson", "draft_id": draft_id}
    first = client.post("/api/v2/courses", json=payload)
    assert first.status_code == 201, first.text
    course_id = first.json()["id"]
    renamed = client.put(f"/api/v2/courses/{course_id}", json={"name": "Renamed"})
    assert renamed.is_success, renamed.text
    retry = client.post("/api/v2/courses", json=payload)
    assert retry.is_success and retry.json()["id"] == course_id
    assert retry.json()["name"] == "Renamed"
    assert len([row for row in client.get("/api/v2/courses").json() if row["id"] == course_id]) == 1
