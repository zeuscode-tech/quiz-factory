from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from .logic import build_quizzes, score_answers


BASE_DIR = Path(__file__).resolve().parent
SNAPSHOT_PATH = BASE_DIR / "data" / "demo_snapshot.json"
DB_PATH = Path(os.getenv("QUIZ_FACTORY_DB", BASE_DIR.parent / "data" / "quiz_factory.db"))

app = FastAPI(title="Quiz Factory API", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class Submission(BaseModel):
    answers: dict[int, str]


class QuestionEdit(BaseModel):
    prompt: str
    options: list[str]
    correct_answer: str


class StatusEdit(BaseModel):
    status: str


@contextmanager
def db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    try:
        yield connection
        connection.commit()
    finally:
        connection.close()


def load_snapshot() -> dict[str, Any]:
    with SNAPSHOT_PATH.open(encoding="utf-8") as snapshot_file:
        snapshot = json.load(snapshot_file)
    source = snapshot["source"]
    return {
        **snapshot,
        "topics": [
            {
                **topic,
                "snapshot_url": source["snapshot_url"],
                "period_label": source["period_label"],
                "snapshot_date": source["snapshot_date"],
                "metric_label": source["metric_label"],
            }
            for topic in snapshot["topics"]
        ],
    }


def init_db() -> None:
    with db() as connection:
        connection.executescript("""
            CREATE TABLE IF NOT EXISTS topics (
                slug TEXT PRIMARY KEY,
                payload TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS quizzes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                topic_slug TEXT NOT NULL,
                position INTEGER NOT NULL,
                title TEXT NOT NULL,
                subtitle TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'draft',
                UNIQUE(topic_slug, position)
            );
            CREATE TABLE IF NOT EXISTS questions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                quiz_id INTEGER NOT NULL,
                position INTEGER NOT NULL,
                payload TEXT NOT NULL,
                FOREIGN KEY(quiz_id) REFERENCES quizzes(id)
            );
            CREATE TABLE IF NOT EXISTS attempts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                quiz_id INTEGER NOT NULL,
                correct INTEGER NOT NULL,
                total INTEGER NOT NULL,
                percent INTEGER NOT NULL,
                answers_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS adaptation (
                topic_slug TEXT PRIMARY KEY,
                weight INTEGER NOT NULL DEFAULT 1,
                previous_weight INTEGER NOT NULL DEFAULT 1,
                event TEXT NOT NULL DEFAULT 'Исходное значение',
                changed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
        """)
        # Upgrade SQLite databases created by stage 1 without losing questions or attempts.
        quiz_columns = {row["name"] for row in connection.execute("PRAGMA table_info(quizzes)")}
        if "status" not in quiz_columns:
            connection.execute("ALTER TABLE quizzes ADD COLUMN status TEXT NOT NULL DEFAULT 'draft'")
        attempt_columns = {row["name"] for row in connection.execute("PRAGMA table_info(attempts)")}
        if "answers_json" not in attempt_columns:
            connection.execute("ALTER TABLE attempts ADD COLUMN answers_json TEXT NOT NULL DEFAULT '{}'")
        for topic in load_snapshot()["topics"]:
            connection.execute(
                "INSERT OR REPLACE INTO topics(slug, payload) VALUES (?, ?)",
                (topic["slug"], json.dumps(topic, ensure_ascii=False)),
            )
            connection.execute("INSERT OR IGNORE INTO adaptation(topic_slug) VALUES (?)", (topic["slug"],))


def public_topic(topic: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in topic.items() if key != "facts"}


def get_topic(slug: str) -> dict[str, Any]:
    with db() as connection:
        row = connection.execute("SELECT payload FROM topics WHERE slug = ?", (slug,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Тема не найдена")
    return json.loads(row["payload"])


def adaptation_payload(connection: sqlite3.Connection, topic_slug: str) -> dict[str, Any]:
    row = connection.execute("SELECT * FROM adaptation WHERE topic_slug = ?", (topic_slug,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Тема не найдена")
    return {
        "weight": row["weight"],
        "previous_weight": row["previous_weight"],
        "event": row["event"],
        "effect": {
            0: "В следующей игре вопросы идут в исходном порядке (1 → 2 → 3).",
            1: "В следующей игре сохраняется исходный порядок (1 → 2 → 3).",
            2: "В следующей игре порядок вопросов меняется на обратный (3 → 2 → 1). Уровни сложности вопросам не назначены.",
        }[row["weight"]],
    }


def quiz_payload(connection: sqlite3.Connection, quiz_row: sqlite3.Row, editor: bool = False) -> dict[str, Any]:
    questions = connection.execute(
        "SELECT id, position, payload FROM questions WHERE quiz_id = ? ORDER BY position",
        (quiz_row["id"],),
    ).fetchall()
    adaptation = adaptation_payload(connection, quiz_row["topic_slug"])
    if not editor and adaptation["weight"] == 2:
        questions = list(reversed(questions))
    return {
        "id": quiz_row["id"],
        "topic_slug": quiz_row["topic_slug"],
        "position": quiz_row["position"],
        "title": quiz_row["title"],
        "subtitle": quiz_row["subtitle"],
        "status": quiz_row["status"],
        "adaptation": adaptation,
        "questions": [
            {
                "id": question["id"],
                "position": question["position"],
                **{key: value for key, value in json.loads(question["payload"]).items() if editor or key != "correct_answer"},
            }
            for question in questions
        ],
    }


@app.on_event("startup")
def startup() -> None:
    init_db()


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "mode": "offline-demo"}


@app.get("/api/topics")
def topics() -> dict[str, Any]:
    snapshot = load_snapshot()
    return {
        "mode": snapshot["source"]["mode"],
        "source": snapshot["source"],
        "topics": [public_topic(topic) for topic in snapshot["topics"]],
    }


@app.post("/api/topics/{slug}/generate")
def generate(slug: str) -> dict[str, Any]:
    topic = get_topic(slug)
    generated = build_quizzes(topic)
    with db() as connection:
        existing = connection.execute(
            "SELECT id FROM quizzes WHERE topic_slug = ? LIMIT 1", (slug,)
        ).fetchone()
        if not existing:
            for quiz in generated:
                cursor = connection.execute(
                    "INSERT INTO quizzes(topic_slug, position, title, subtitle) VALUES (?, ?, ?, ?)",
                    (slug, quiz["position"], quiz["title"], quiz["subtitle"]),
                )
                for position, question in enumerate(quiz["questions"], start=1):
                    connection.execute(
                        "INSERT INTO questions(quiz_id, position, payload) VALUES (?, ?, ?)",
                        (cursor.lastrowid, position, json.dumps(question, ensure_ascii=False)),
                    )
        rows = connection.execute(
            "SELECT * FROM quizzes WHERE topic_slug = ? ORDER BY position", (slug,)
        ).fetchall()
        quizzes = [quiz_payload(connection, row) for row in rows]
    return {"topic": public_topic(topic), "quizzes": quizzes, "generation": "structured-templates"}


@app.get("/api/topics/{slug}/editor")
def editor(slug: str) -> dict[str, Any]:
    topic = get_topic(slug)
    with db() as connection:
        rows = connection.execute("SELECT * FROM quizzes WHERE topic_slug = ? ORDER BY position", (slug,)).fetchall()
        return {
            "topic": public_topic(topic),
            "quizzes": [quiz_payload(connection, row, editor=True) for row in rows],
            "adaptation": adaptation_payload(connection, slug),
        }


@app.get("/api/topics/{slug}/adaptation")
def adaptation(slug: str) -> dict[str, Any]:
    get_topic(slug)
    with db() as connection:
        return adaptation_payload(connection, slug)


@app.post("/api/topics/{slug}/adaptation/reset")
def reset_adaptation(slug: str) -> dict[str, Any]:
    get_topic(slug)
    with db() as connection:
        before = adaptation_payload(connection, slug)["weight"]
        connection.execute(
            "UPDATE adaptation SET previous_weight = ?, weight = 1, event = ?, changed_at = CURRENT_TIMESTAMP WHERE topic_slug = ?",
            (before, "Сброс редактором: вес возвращён к 1", slug),
        )
        return adaptation_payload(connection, slug)


@app.patch("/api/questions/{question_id}")
def update_question(question_id: int, edit: QuestionEdit) -> dict[str, Any]:
    prompt = edit.prompt.strip()
    options = [option.strip() for option in edit.options]
    answer = edit.correct_answer.strip()
    if not prompt or len(options) != 4 or any(not option for option in options):
        raise HTTPException(status_code=422, detail="Нужны текст вопроса и четыре непустых варианта")
    if len(set(options)) != 4 or options.count(answer) != 1:
        raise HTTPException(status_code=422, detail="Варианты должны различаться; правильный ответ должен быть одним из них")
    with db() as connection:
        row = connection.execute("SELECT quiz_id, payload FROM questions WHERE id = ?", (question_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Вопрос не найден")
        payload = json.loads(row["payload"])
        payload.update(prompt=prompt, options=options, correct_answer=answer)
        connection.execute("UPDATE questions SET payload = ? WHERE id = ?", (json.dumps(payload, ensure_ascii=False), question_id))
        connection.execute("UPDATE quizzes SET status = 'draft' WHERE id = ?", (row["quiz_id"],))
        quiz_row = connection.execute("SELECT * FROM quizzes WHERE id = ?", (row["quiz_id"],)).fetchone()
        return quiz_payload(connection, quiz_row, editor=True)


@app.patch("/api/quizzes/{quiz_id}/status")
def update_status(quiz_id: int, edit: StatusEdit) -> dict[str, Any]:
    if edit.status not in {"draft", "ready"}:
        raise HTTPException(status_code=422, detail="Допустимы только draft и ready")
    with db() as connection:
        row = connection.execute("SELECT * FROM quizzes WHERE id = ?", (quiz_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Викторина не найдена")
        questions = connection.execute("SELECT payload FROM questions WHERE quiz_id = ?", (quiz_id,)).fetchall()
        if edit.status == "ready" and (len(questions) != 3 or any(
            len(set(json.loads(q["payload"])["options"])) != 4 or
            json.loads(q["payload"])["correct_answer"] not in json.loads(q["payload"])["options"]
            for q in questions
        )):
            raise HTTPException(status_code=422, detail="Перед готовностью проверьте три вопроса и ответы")
        connection.execute("UPDATE quizzes SET status = ? WHERE id = ?", (edit.status, quiz_id))
        updated = connection.execute("SELECT * FROM quizzes WHERE id = ?", (quiz_id,)).fetchone()
        return quiz_payload(connection, updated, editor=True)


@app.get("/api/quizzes/{quiz_id}")
def quiz(quiz_id: int) -> dict[str, Any]:
    with db() as connection:
        row = connection.execute("SELECT * FROM quizzes WHERE id = ?", (quiz_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Викторина не найдена")
        return quiz_payload(connection, row)


@app.post("/api/quizzes/{quiz_id}/submit")
def submit(quiz_id: int, submission: Submission) -> dict[str, Any]:
    with db() as connection:
        quiz_row = connection.execute("SELECT * FROM quizzes WHERE id = ?", (quiz_id,)).fetchone()
        if not quiz_row:
            raise HTTPException(status_code=404, detail="Викторина не найдена")
        rows = connection.execute(
            "SELECT id, payload FROM questions WHERE quiz_id = ? ORDER BY position", (quiz_id,)
        ).fetchall()
        if not rows:
            raise HTTPException(status_code=404, detail="Викторина не найдена")
        correct_answers = {
            row["id"]: json.loads(row["payload"])["correct_answer"] for row in rows
        }
        if set(submission.answers) != set(correct_answers):
            raise HTTPException(status_code=422, detail="Ответьте на каждый из трёх вопросов")
        if any(submission.answers[qid] not in json.loads(row["payload"])["options"] for qid, row in zip(correct_answers, rows)):
            raise HTTPException(status_code=422, detail="Ответ должен быть вариантом текущего вопроса")
        result = score_answers(correct_answers, submission.answers)
        cursor = connection.execute(
            "INSERT INTO attempts(quiz_id, correct, total, percent, answers_json) VALUES (?, ?, ?, ?, ?)",
            (quiz_id, result.correct, result.total, result.percent, json.dumps({"answers": submission.answers, "correct_answers": correct_answers}, ensure_ascii=False)),
        )
        before = adaptation_payload(connection, quiz_row["topic_slug"])["weight"]
        after = min(2, before + 1) if result.correct >= 2 else max(0, before - 1)
        action = f"Попытка #{cursor.lastrowid}: {result.correct}/{result.total} верных ответов"
        connection.execute(
            "UPDATE adaptation SET previous_weight = ?, weight = ?, event = ?, changed_at = CURRENT_TIMESTAMP WHERE topic_slug = ?",
            (before, after, action, quiz_row["topic_slug"]),
        )
        adaptation = adaptation_payload(connection, quiz_row["topic_slug"])
    return {
        "attempt_id": cursor.lastrowid,
        "correct": result.correct,
        "total": result.total,
        "percent": result.percent,
        "adaptation": adaptation,
        "review": [
            {
                "question_id": question_id,
                "submitted": submission.answers.get(question_id),
                "correct_answer": answer,
                "is_correct": submission.answers.get(question_id) == answer,
            }
            for question_id, answer in correct_answers.items()
        ],
    }
