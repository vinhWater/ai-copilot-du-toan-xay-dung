from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_document_slash():
    assert client.get("/documents/02/2026/TT-MINHHOA").json()["minh_hoa"] is True


def test_document_404():
    r = client.get("/documents/99/2026/X")
    assert r.status_code == 404 and r.json()["detail"]["code"] == "document_not_found"


def test_article_as_of():
    r = client.get("/articles/02/2026/TT-MINHHOA/2/1", params={"as_of_date": "2026-08-01"})
    assert r.status_code == 200 and "đã sửa đổi" in r.json()["noi_dung"]


def test_article_not_in_force():
    r = client.get("/articles/02/2026/TT-MINHHOA/2/1", params={"as_of_date": "2026-01-01"})
    assert r.status_code == 404 and r.json()["detail"]["code"] == "not_in_force"


def test_article_missing():
    assert client.get("/articles/02/2026/TT-MINHHOA/9/9").json()["detail"]["code"] == "article_not_found"


def test_search_api_top_k():
    assert len(client.post("/search", json={"query": "minh họa", "top_k": 1}).json()) == 1


def test_search_api_empty_query_422():
    assert client.post("/search", json={"query": ""}).status_code == 422


def test_verify_amended():
    r = client.post("/citations/verify", json={
        "so_hieu": "02/2026/TT-MINHHOA", "dieu": "2", "khoan": "1",
        "quote": "đã sửa đổi  Điều 2", "as_of_date": "2026-08-01",
    }).json()
    assert r["status"] == "amended" and r["quote_match"] == 1.0
    assert r["amended_by"][0]["so_hieu"] == "03/2026/TT-MINHHOA"


def test_graph_api_depth_qua_lon():
    assert client.get("/graph/02/2026/TT-MINHHOA", params={"depth": 9}).status_code == 422


def test_graph_api_404():
    assert client.get("/graph/99/2026/X").status_code == 404


def test_norms_api_all():
    assert len(client.get("/norms").json()) == 2


def test_openapi_khai_bao_404():
    paths = client.get("/openapi.json").json()["paths"]
    for p in ["/articles/{so_hieu}/{dieu}/{khoan}", "/documents/{so_hieu}", "/graph/{so_hieu}"]:
        assert "404" in paths[p]["get"]["responses"]


def test_today_vn_lech_utc():
    from datetime import date, datetime, timezone
    from app.main import today_vn
    assert today_vn(datetime(2026, 6, 30, 18, 0, tzinfo=timezone.utc)) == date(2026, 7, 1)


def _them_khoan_co_diem():
    import app.main as main
    from datetime import date
    from app.models import DieuKhoan, PhienBan
    main.CORPUS.dieu_khoan.append(DieuKhoan(
        van_ban="02/2026/TT-MINHHOA", dieu="7", khoan="1", tieu_de="Điểm minh họa",
        phien_ban=[PhienBan(noi_dung="1. Gồm:\na) Chi phí A;\ndòng tiếp của a\nb) Chi phí B.",
                            hieu_luc_tu=date(2026, 1, 1))]))


def test_article_diem():
    _them_khoan_co_diem()
    r = client.get("/articles/02/2026/TT-MINHHOA/7/1", params={"diem": "a", "as_of_date": "2026-08-01"}).json()
    assert r["diem"] == "a" and r["noi_dung"] == "a) Chi phí A;\ndòng tiếp của a"


def test_article_diem_khong_co():
    _them_khoan_co_diem()
    r = client.get("/articles/02/2026/TT-MINHHOA/7/1", params={"diem": "z", "as_of_date": "2026-08-01"})
    assert r.status_code == 404 and r.json()["detail"]["code"] == "article_not_found"
