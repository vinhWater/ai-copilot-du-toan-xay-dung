"""Pipeline end-to-end: nạp NĐ 206 → duyệt → graph / hiệu lực / impact."""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app.main as main
from conftest import MINH_HOA
from app.store import load

DOCX = Path(__file__).parent.parent / "data" / "raw" / "206_2026_ND-CP_457659.docx"
pytestmark = pytest.mark.skipif(not DOCX.exists(), reason="thiếu file văn bản gốc")


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(main, "CORPUS", load(MINH_HOA))
    monkeypatch.setattr(main, "DB_URL", None)
    monkeypatch.setattr(main, "gui_webhook", lambda p: None)
    return TestClient(main.app)


def test_end_to_end(client):
    r = client.post("/ingest", content=DOCX.read_bytes()).json()
    assert r["van_ban"]["so_hieu"] == "206/2026/NĐ-CP" and r["van_ban"]["minh_hoa"] is True
    assert r["so_dieu_khoan"] == 176 and len(r["de_xuat"]) == 10
    assert client.post("/ingest", content=DOCX.read_bytes()).status_code == 409

    # chưa duyệt → graph chưa có cạnh
    assert client.get("/graph/206/2026/NĐ-CP").json()["edges"] == []
    for q in r["de_xuat"]:
        assert client.post(f"/relations/{q['id']}/approve").status_code == 200

    g = client.get("/graph/206/2026/NĐ-CP", params={"as_of_date": "2026-07-01"}).json()
    assert len(g["edges"]) == 10
    nd10 = next(n for n in g["nodes"] if n["so_hieu"] == "10/2021/NĐ-CP")
    assert nd10["tinh_trang"] == "het_hieu_luc" and nd10["ngay_hieu_luc"] is None
    a = client.get("/articles/206/2026/NĐ-CP/38/1", params={"as_of_date": "2026-07-01"}).json()
    assert "01 tháng 7 năm 2026" in a["noi_dung"]
    assert client.get("/impact/206/2026/NĐ-CP").json()["van_ban"] == ["10/2021/NĐ-CP"]


def test_file_rac(client):
    assert client.post("/ingest", content=b"khong phai docx").json()["detail"]["code"] == "not_docx"
