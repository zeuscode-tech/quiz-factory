import json
from pathlib import Path

import pytest
from urllib.error import URLError

from app import refresh_snapshot


class Response:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return None


def test_refreshes_metrics_and_preserves_curated_materials(tmp_path, monkeypatch):
    source = Path(refresh_snapshot.__file__).parent / "data" / "demo_snapshot.json"
    path = tmp_path / "snapshot.json"
    path.write_bytes(source.read_bytes())
    before = json.loads(path.read_text())
    articles = [
        {"article": topic["title"].replace(" ", "_"), "rank": index + 1, "views": 1000 + index}
        for index, topic in enumerate(before["topics"])
    ]
    def fake_open(request, **_kwargs):
        if "pageviews" in request.full_url:
            return Response({"items": [{"year": "2026", "month": "11", "articles": articles}]})
        return Response({"extract": "Проверенная сводка", "content_urls": {"desktop": {"page": "https://en.wikipedia.org/wiki/Test"}}})

    monkeypatch.setattr(refresh_snapshot, "urlopen", fake_open)
    monkeypatch.setattr(refresh_snapshot.json, "load", lambda response: response.payload)
    updated = refresh_snapshot.refresh_snapshot(path, 2026, 11)
    assert updated["source"]["snapshot_date"] == "2026-11-30"
    assert [topic["views"] for topic in updated["topics"]] == [1000, 1001, 1002]
    assert updated["topics"][0]["facts"] == before["topics"][0]["facts"]
    assert updated["topics"][0]["image"] == before["topics"][0]["image"]
    assert updated["topics"][0]["summary"] == "Проверенная сводка"


def test_incomplete_response_keeps_previous_snapshot(tmp_path, monkeypatch):
    path = tmp_path / "snapshot.json"
    original = '{"source": {}, "topics": [{"title": "Missing"}]}\n'
    path.write_text(original)
    monkeypatch.setattr(refresh_snapshot, "urlopen", lambda *_args, **_kwargs: Response({
        "items": [{"year": "2026", "month": "11", "articles": []}]
    }))
    monkeypatch.setattr(refresh_snapshot.json, "load", lambda response: response.payload)
    with pytest.raises(ValueError, match="Нет проверяемой метрики"):
        refresh_snapshot.refresh_snapshot(path, 2026, 11)
    assert path.read_text() == original


def test_network_failure_keeps_previous_snapshot(tmp_path, monkeypatch):
    path = tmp_path / "snapshot.json"
    original = '{"source": {}, "topics": []}\n'
    path.write_text(original)

    def unavailable(*_args, **_kwargs):
        raise URLError("offline")

    monkeypatch.setattr(refresh_snapshot, "urlopen", unavailable)
    with pytest.raises(URLError):
        refresh_snapshot.refresh_snapshot(path, 2026, 11)
    assert path.read_text() == original
