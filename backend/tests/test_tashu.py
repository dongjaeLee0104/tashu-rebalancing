"""타슈 Open API 응답 읽기. 네트워크 대신 가짜 응답으로 확인한다."""
import io
import json

import pytest

from app import tashu

BODY = {"count": 3, "next": None, "previous": None, "results": [
    {"id": "ST0003", "name": "대전역", "name_en": "Daejeon Station", "name_cn": "大田站 / 10",
     "x_pos": "36.33", "y_pos": "127.43", "address": "x", "parking_count": 4},
    {"id": "ST0004", "name": "시청", "name_en": "City Hall", "name_cn": "市厅 /15 ",
     "x_pos": 36.35, "y_pos": 127.38, "address": "y", "parking_count": 0},
    {"id": "ST0005", "name": "새 대여소", "name_en": "", "name_cn": "", "x_pos": 36.3, "y_pos": 127.4,
     "address": "z", "parking_count": None},
]}


class FakeResp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_fetch_parses(monkeypatch):
    monkeypatch.setattr(tashu, "TASHU_API_KEY", "test-key")
    seen = {}

    def fake_urlopen(req, timeout):
        seen["token"] = req.get_header("Api-token")
        return FakeResp(json.dumps(BODY).encode())
    monkeypatch.setattr(tashu.urllib.request, "urlopen", fake_urlopen)
    snap = tashu.fetch()
    assert seen["token"] == "test-key"
    assert snap.stock == {"ST0003": 4, "ST0004": 0, "ST0005": 0}
    assert snap.capacity["ST0003"] == 10 and snap.capacity["ST0004"] == 15 and snap.capacity.isna()["ST0005"]
    assert snap.df.loc["ST0003", "lat"] == pytest.approx(36.33)


def test_fetch_error_hides_key(monkeypatch):
    monkeypatch.setattr(tashu, "TASHU_API_KEY", "secret-key-123")

    def fail(req, timeout):
        raise OSError("connection refused secret-key-123")
    monkeypatch.setattr(tashu.urllib.request, "urlopen", fail)
    with pytest.raises(tashu.TashuError) as e:
        tashu.fetch()
    assert "secret" not in str(e.value)


def test_no_key(monkeypatch):
    monkeypatch.setattr(tashu, "TASHU_API_KEY", "")
    assert not tashu.available()
    with pytest.raises(tashu.TashuError):
        tashu.fetch()
