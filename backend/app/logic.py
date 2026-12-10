from __future__ import annotations

from dataclasses import dataclass
import calendar
from datetime import date
from typing import Any


QUIZ_BLUEPRINTS = [
    ("Разминка", "Быстрые факты о герое темы", ["full_name", "nationality", "known_for"]),
    ("Точка старта", "Места, даты и начало пути", ["birthplace", "birth_year", "career_milestone"]),
    ("В фокусе", "Угадайте героя по изображению и контексту", ["image", "primary_role", "achievement"]),
    ("Глубже в тему", "Связи, идеи и детали", ["notable_group", "collaborator", "style"]),
    ("Почему это популярно", "Проверьте происхождение метрики", ["views", "snapshot_date", "source"]),
]


@dataclass(frozen=True)
class Score:
    correct: int
    total: int

    @property
    def percent(self) -> int:
        return round(self.correct / self.total * 100) if self.total else 0


def _question(topic: dict[str, Any], key: str, index: int) -> dict[str, Any]:
    source = topic["article_url"]
    mechanism = "text"
    media = None

    if key == "image":
        prompt = "Кто изображён на фотографии?"
        answer = topic["title"]
        distractors = [name for name in ["RJ Mitte", "Patrick Stewart", "Ansel Adams", "Fred Archer"] if name != answer][:3]
        mechanism = "image"
        media = topic["image"]
        source = topic["image"]["source_url"]
    elif key == "views":
        prompt = "Сколько просмотров зафиксировано у статьи за месяц снимка?"
        answer = f"{topic['views']:,}"
        distractors = [f"{round(topic['views'] * factor):,}" for factor in (0.52, 0.78, 1.36)]
        source = topic["snapshot_url"]
    elif key == "snapshot_date":
        prompt = "За какой период сохранена метрика популярности?"
        answer = topic["period_label"]
        if "snapshot_date" in topic:
            year, month, _ = map(int, topic["snapshot_date"].split("-"))
        else:
            month_name, year_text = answer.split()
            year, month = int(year_text), list(calendar.month_name).index(month_name)
        distractors = [
            date(year - 1, month, 1).strftime("%B %Y"),
            date(year, month - 1 if month > 1 else 12, 1).strftime("%B %Y") if month > 1 else date(year - 1, 12, 1).strftime("%B %Y"),
            date(year + 1, month, 1).strftime("%B %Y"),
        ]
        source = topic["snapshot_url"]
    elif key == "source":
        prompt = "Какой реальный источник использован для метрики популярности?"
        answer = "Wikimedia Pageviews API"
        distractors = ["Google Trends export", "Reddit votes", "YouTube Trending"]
        source = topic["snapshot_url"]
    else:
        prompt, answer, distractors = topic["facts"][key]

    options = [answer, *distractors]
    rotation = index % len(options)
    options = options[rotation:] + options[:rotation]
    return {
        "prompt": prompt,
        "mechanism": mechanism,
        "options": options,
        "correct_answer": answer,
        "fact_source_url": source,
        "media": media,
    }


def build_quizzes(topic: dict[str, Any]) -> list[dict[str, Any]]:
    quizzes: list[dict[str, Any]] = []
    question_index = 0
    for quiz_index, (title, subtitle, keys) in enumerate(QUIZ_BLUEPRINTS, start=1):
        questions = []
        for key in keys:
            questions.append(_question(topic, key, question_index))
            question_index += 1
        quizzes.append({
            "position": quiz_index,
            "title": title,
            "subtitle": subtitle,
            "questions": questions,
        })
    return quizzes


def score_answers(correct_answers: dict[int, str], submitted_answers: dict[int, str]) -> Score:
    correct = sum(submitted_answers.get(question_id) == answer for question_id, answer in correct_answers.items())
    return Score(correct=correct, total=len(correct_answers))
