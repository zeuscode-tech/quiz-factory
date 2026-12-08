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
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
        """)
        for topic in load_snapshot()["topics"]:
            connection.execute(
                "INSERT OR REPLACE INTO topics(slug, payload) VALUES (?, ?)",
                (topic["slug"], json.dumps(topic, ensure_ascii=False)),
            )


def public_topic(topic: dict[str, Any]) -> dict[str, Any]:
    return {key: value for key, value in topic.items() if key != "facts"}


def get_topic(slug: str) -> dict[str, Any]:
    with db() as connection:
        row = connection.execute("SELECT payload FROM topics WHERE slug = ?", (slug,)).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Тема не найдена")
    return json.loads(row["payload"])


def quiz_payload(connection: sqlite3.Connection, quiz_row: sqlite3.Row) -> dict[str, Any]:
    questions = connection.execute(
        "SELECT id, position, payload FROM questions WHERE quiz_id = ? ORDER BY position",
        (quiz_row["id"],),
    ).fetchall()
    return {
        "id": quiz_row["id"],
        "position": quiz_row["position"],
        "title": quiz_row["title"],
        "subtitle": quiz_row["subtitle"],
        "questions": [
            {
                "id": question["id"],
                "position": question["position"],
                **{key: value for key, value in json.loads(question["payload"]).items() if key != "correct_answer"},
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
        rows = connection.execute(
            "SELECT id, payload FROM questions WHERE quiz_id = ? ORDER BY position", (quiz_id,)
        ).fetchall()
        if not rows:
            raise HTTPException(status_code=404, detail="Викторина не найдена")
        correct_answers = {
            row["id"]: json.loads(row["payload"])["correct_answer"] for row in rows
        }
        result = score_answers(correct_answers, submission.answers)
        cursor = connection.execute(
            "INSERT INTO attempts(quiz_id, correct, total, percent) VALUES (?, ?, ?, ?)",
            (quiz_id, result.correct, result.total, result.percent),
        )
    return {
        "attempt_id": cursor.lastrowid,
        "correct": result.correct,
        "total": result.total,
        "percent": result.percent,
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
