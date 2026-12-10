"""Refresh popularity for the curated, source-checked demo topics."""

from __future__ import annotations

import argparse
import calendar
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, unquote
from urllib.request import Request, urlopen

from .main import SNAPSHOT_PATH


def refresh_snapshot(path: Path, year: int, month: int) -> dict:
    if not 1 <= month <= 12 or year < 2015:
        raise ValueError("Укажите существующий месяц начиная с 2015 года")
    snapshot = json.loads(path.read_text(encoding="utf-8"))
    url = (
        "https://wikimedia.org/api/rest_v1/metrics/pageviews/top/"
        f"en.wikipedia.org/all-access/{year}/{month:02d}/all-days"
    )
    request = Request(url, headers={"User-Agent": "QuizFactoryDemo/0.2 (public GitHub project; Wikimedia Pageviews)"})
    with urlopen(request, timeout=20) as response:
        payload = json.load(response)
    item = payload["items"][0]
    if str(item["year"]) != str(year) or str(item["month"]).zfill(2) != f"{month:02d}":
        raise ValueError("Wikimedia вернула данные за другой период")
    articles = {unquote(article["article"]).replace("_", " "): article for article in item["articles"]}
    for topic in snapshot["topics"]:
        article = articles.get(topic["title"])
        if not article or not isinstance(article.get("views"), int) or article["views"] <= 0:
            raise ValueError(f"Нет проверяемой метрики для {topic['title']}; снимок сохранён")
        topic["rank"] = article["rank"]
        topic["views"] = article["views"]
        summary_url = f"https://en.wikipedia.org/api/rest_v1/page/summary/{quote(topic['title'].replace(' ', '_'))}"
        with urlopen(Request(summary_url, headers={"User-Agent": "QuizFactoryDemo/0.2 (public GitHub project; Wikipedia summary)"}), timeout=20) as response:
            summary = json.load(response)
        if not summary.get("extract") or not summary.get("content_urls", {}).get("desktop", {}).get("page"):
            raise ValueError(f"Нет материала статьи для {topic['title']}; снимок сохранён")
        topic["summary"] = summary["extract"]
        topic["article_url"] = summary["content_urls"]["desktop"]["page"]
    source = snapshot["source"]
    source.update(
        snapshot_date=f"{year}-{month:02d}-{calendar.monthrange(year, month)[1]:02d}",
        period_label=f"{calendar.month_name[month]} {year}",
        snapshot_url=url,
        captured_at=datetime.now(timezone.utc).isoformat(),
    )
    # A complete, validated snapshot replaces the old one in one filesystem operation.
    fd, temporary = tempfile.mkstemp(prefix=".demo_snapshot-", suffix=".json", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as output:
            json.dump(snapshot, output, ensure_ascii=False, indent=2)
            output.write("\n")
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return snapshot


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--year", type=int, required=True)
    parser.add_argument("--month", type=int, required=True)
    parser.add_argument("--snapshot", type=Path, default=SNAPSHOT_PATH)
    args = parser.parse_args()
    try:
        snapshot = refresh_snapshot(args.snapshot, args.year, args.month)
    except (OSError, ValueError, KeyError, IndexError, TypeError, json.JSONDecodeError) as error:
        parser.exit(1, f"Обновление не выполнено: {error}. Сохранён предыдущий снимок.\n")
    print(f"Сохранено {len(snapshot['topics'])} тем за {snapshot['source']['period_label']}: {args.snapshot}")


if __name__ == "__main__":
    main()
