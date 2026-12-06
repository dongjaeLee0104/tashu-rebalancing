

import pytest as _pytest


@_pytest.fixture(autouse=True)
def _no_road_routing(monkeypatch):
    """테스트는 바깥 길찾기 서버에 접속하지 않는다 (직선). 도로 경로는 tests/test_routing.py 에서 가짜로 확인."""
    from app import routing
    monkeypatch.setattr(routing, "OSRM_URL", "")
