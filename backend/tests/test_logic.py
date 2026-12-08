import json
from pathlib import Path

from app.logic import build_quizzes, score_answers


SNAPSHOT = json.loads(
    (Path(__file__).parents[1] / "app" / "data" / "demo_snapshot.json").read_text(encoding="utf-8")
)


def topic_with_source():
    topic = SNAPSHOT["topics"][0].copy()
    topic.update({
        "snapshot_url": SNAPSHOT["source"]["snapshot_url"],
        "period_label": SNAPSHOT["source"]["period_label"],
    })
    return topic


def test_generation_creates_five_quizzes_with_three_questions_each():
    quizzes = build_quizzes(topic_with_source())
    assert len(quizzes) == 5
    assert all(len(quiz["questions"]) == 3 for quiz in quizzes)
    assert len({quiz["title"] for quiz in quizzes}) == 5


def test_generation_contains_text_and_image_mechanics_with_attribution():
    questions = [question for quiz in build_quizzes(topic_with_source()) for question in quiz["questions"]]
    assert {question["mechanism"] for question in questions} == {"text", "image"}
    image_question = next(question for question in questions if question["mechanism"] == "image")
    assert image_question["media"]["author"]
    assert image_question["media"]["license"]
    assert all(question["fact_source_url"].startswith("https://") for question in questions)


def test_score_counts_correct_answers():
    result = score_answers({1: "A", 2: "B", 3: "C"}, {1: "A", 2: "wrong", 3: "C"})
    assert result.correct == 2
    assert result.total == 3
    assert result.percent == 67
