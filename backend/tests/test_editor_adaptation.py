import json

import pytest
from fastapi.testclient import TestClient

from app import main


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DB_PATH", tmp_path / "test.db")
    with TestClient(main.app) as api:
        yield api


def prepared(client):
    response = client.post("/api/topics/ansel-adams/generate")
    assert response.status_code == 200
    return response.json()["quizzes"]


def correct_answers(client, quiz_id):
    editor = client.get("/api/topics/ansel-adams/editor").json()
    quiz = next(quiz for quiz in editor["quizzes"] if quiz["id"] == quiz_id)
    return {question["id"]: question["correct_answer"] for question in quiz["questions"]}


def test_edit_persists_and_returns_ready_quiz_to_draft(client):
    quizzes = prepared(client)
    first = quizzes[0]
    question_id = first["questions"][0]["id"]
    ready = client.patch(f"/api/quizzes/{first['id']}/status", json={"status": "ready"})
    assert ready.json()["status"] == "ready"
    edited = client.patch(f"/api/questions/{question_id}", json={
        "prompt": "Исправленный вопрос?",
        "options": ["Новый ответ", "B", "C", "D"],
        "correct_answer": "Новый ответ",
    })
    assert edited.status_code == 200
    assert edited.json()["status"] == "draft"
    assert edited.json()["questions"][0]["fact_source_url"] == first["questions"][0]["fact_source_url"]
    assert client.get("/api/topics/ansel-adams/editor").json()["quizzes"][0]["questions"][0]["prompt"] == "Исправленный вопрос?"
    invalid = client.patch(f"/api/questions/{question_id}", json={
        "prompt": "Неверно", "options": ["A", "A", "C", "D"], "correct_answer": "A",
    })
    assert invalid.status_code == 422


def test_new_attempt_uses_edit_without_recalculating_old_attempt(client):
    quiz = prepared(client)[0]
    quiz_id = quiz["id"]
    old_answers = correct_answers(client, quiz_id)
    old = client.post(f"/api/quizzes/{quiz_id}/submit", json={"answers": old_answers}).json()
    assert old["correct"] == 3
    question_id = quiz["questions"][0]["id"]
    client.patch(f"/api/questions/{question_id}", json={
        "prompt": "Изменённый факт?", "options": ["Новый", "B", "C", "D"], "correct_answer": "Новый",
    })
    new_answers = correct_answers(client, quiz_id)
    new = client.post(f"/api/quizzes/{quiz_id}/submit", json={"answers": new_answers}).json()
    assert new["correct"] == 3
    with main.db() as connection:
        old_row = connection.execute("SELECT correct, percent, answers_json FROM attempts WHERE id = ?", (old["attempt_id"],)).fetchone()
    assert (old_row["correct"], old_row["percent"]) == (3, 100)
    assert json.loads(old_row["answers_json"])["correct_answers"][str(question_id)] == old_answers[question_id]


def test_adaptation_persists_changes_order_and_reset_preserves_edits(client):
    quizzes = prepared(client)
    first, second = quizzes[:2]
    original_order = [question["id"] for question in second["questions"]]
    answers = correct_answers(client, first["id"])
    result = client.post(f"/api/quizzes/{first['id']}/submit", json={"answers": answers}).json()
    assert result["adaptation"]["previous_weight"] == 1
    assert result["adaptation"]["weight"] == 2
    assert [question["id"] for question in client.get(f"/api/quizzes/{second['id']}").json()["questions"]] == list(reversed(original_order))
    assert client.get("/api/topics/ansel-adams/adaptation").json()["weight"] == 2
    question_id = first["questions"][0]["id"]
    client.patch(f"/api/questions/{question_id}", json={
        "prompt": "Остаться после сброса?", "options": ["Да", "Нет", "Позже", "Никогда"], "correct_answer": "Да",
    })
    reset = client.post("/api/topics/ansel-adams/adaptation/reset").json()
    assert (reset["previous_weight"], reset["weight"]) == (2, 1)
    assert [question["id"] for question in client.get(f"/api/quizzes/{second['id']}").json()["questions"]] == original_order
    assert client.get("/api/topics/ansel-adams/editor").json()["quizzes"][0]["questions"][0]["prompt"] == "Остаться после сброса?"
