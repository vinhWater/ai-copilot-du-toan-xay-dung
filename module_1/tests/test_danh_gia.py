"""Script đánh giá (SV2). Dữ liệu MINH HỌA (fixture + bảng tự dựng)."""
import importlib.util
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.models import QuanHe

_p = Path(__file__).parents[1] / "scripts" / "danh_gia.py"
_spec = importlib.util.spec_from_file_location("danh_gia", _p)
dg = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dg)

RAW = Path(__file__).parents[1] / "data" / "raw"
ND206 = RAW / "206_2026_ND-CP_457659.docx"


def _q(nguon, dich, loai="can_cu", dieu=None):
    return QuanHe(nguon=nguon, dich=dich, loai=loai, trang_thai_duyet="de_xuat", dich_dieu=dieu)


def test_pr():
    a, b, c, d, e = _q("A", "X"), _q("A", "Y"), _q("A", "Z"), _q("B", "X", "thay_the"), _q("B", "W")
    sot = _q("B", "V", "bai_bo", "3")
    nhan = {a.id: ("dung", "A", "can_cu"), b.id: ("sai", "A", "can_cu"), c.id: ("trung", "A", "can_cu"),
            d.id: ("dung", "B", "thay_the"), "khong-con": ("dung", "B", "can_cu")}
    g = dg.pr([a, b, c, d, e], nhan, [sot], lambda n, l: n)
    assert g["A"] | {} == {**g["A"], "de_xuat": 3, "dung": 1, "sai": 1, "trung": 1, "chua_nhan": 0, "sot": 0}
    assert (g["A"]["P"], g["A"]["R"]) == (0.5, 1.0)
    # B: d đúng; e chưa nhãn; "khong-con" đã Đúng nhưng code hiện tại không còn trích → sót; sot cũng sót
    assert (g["B"]["dung"], g["B"]["chua_nhan"], g["B"]["chuan"], g["B"]["sot"]) == (1, 1, 3, 2)
    assert g["Tổng"]["P"] == 2 / 3 and g["Tổng"]["R"] == 2 / 4


def test_pr_bat_duoc_quan_he_bi_sot():
    sot = _q("A", "V", "bai_bo", "3")
    g = dg.pr([sot.model_copy()], {}, [sot], lambda n, l: n)
    assert (g["Tổng"]["dung"], g["Tổng"]["R"]) == (1, 1.0)


def test_dich():
    assert dg._dich("Đ.1 K.6") == ("1", "6") and dg._dich("Điều 3") == ("3", None) and dg._dich(None) == (None, None)


@pytest.fixture
def bang(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Văn bản"
    ws.append(["Số hiệu", "File gốc (data/raw)", "Ngày hiệu lực\n(chính thống)"])
    ws.append(["206/2026/NĐ-CP", ND206.name, datetime(2026, 7, 1)])
    ws.append(["1/2099/TT-MINHHOA", "khong-co.docx", None])
    ws = wb.create_sheet("Quan hệ")
    ws.append(["ID", "Văn bản nguồn", "Loại", "Văn bản đích", "Điều/khoản\nđích", "Ngày HL\nquan hệ", "Kết quả"])
    ws.append(["q1", "9/2099/TT-MINHHOA", "thay_the", "206/2026/NĐ-CP", None, datetime(2027, 1, 1), "Đúng"])
    ws.append(["q2", "9/2099/TT-MINHHOA", "can_cu", "206/2026/NĐ-CP", None, None, "Sai"])
    ws.append(["q3", "9/2099/TT-MINHHOA", "sua_doi", "206/2026/NĐ-CP", "Đ.5 K.1", datetime(2027, 2, 1), "Đúng"])
    ws.append(["q4", "9/2099/TT-MINHHOA", "bai_bo", "206/2026/NĐ-CP", "Đ.6", datetime(2027, 3, 1), None])
    ws = wb.create_sheet("Quan hệ bị sót")
    ws.append(["STT", "Văn bản nguồn", "Điều\n(nguồn)", "Loại", "Văn bản đích", "Điều/khoản đích"])
    ws.append([1, "9/2099/TT-MINHHOA", None, "bai_bo", "8/2099/TT-MINHHOA", "Điều 2"])
    f = tmp_path / "bang.xlsx"
    wb.save(f)
    return f


def test_nhan_quan_he(bang):
    nhan, sot = dg.nhan_quan_he(bang)
    assert nhan == {"q1": ("dung", "9/2099/TT-MINHHOA", "thay_the"), "q2": ("sai", "9/2099/TT-MINHHOA", "can_cu"),
                    "q3": ("dung", "9/2099/TT-MINHHOA", "sua_doi")}
    assert [(q.dich, q.loai, q.dich_dieu) for q in sot] == [("8/2099/TT-MINHHOA", "bai_bo", "2")]


@pytest.mark.skipif(not ND206.exists(), reason="thiếu file văn bản gốc")
def test_tao_ca(bang):
    ca = {(c["kieu"], c["dieu"], c["khoan"], c["as_of_date"]): c["ky_vong"] for c in dg.tao_ca(bang, RAW)}
    assert ca[("van_ban", "", "", "2026-06-30")] == "chua_co_hieu_luc"
    assert ca[("van_ban", "", "", "2026-07-01")] == "con_hieu_luc"
    assert ca[("dieu_khoan", "1", "1", "2026-06-30")] == "not_in_force"
    assert ca[("van_ban", "", "", "2027-01-01")] == "het_hieu_luc"
    assert ca[("van_ban", "", "", "2026-12-31")] == "!het_hieu_luc"
    assert ca[("dieu_khoan", "5", "1", "2027-01-31")] == "valid" and ca[("dieu_khoan", "5", "1", "2027-02-01")] == "amended"
    assert not any(d == "2027-03-01" for *_, d in ca)  # q4 chưa tra → không sinh ca


def test_cham_qua_api():
    client = TestClient(main.app)

    def call(method, path):
        r = client.request(method, path)
        return r.status_code, r.json()
    ca = [dict(zip(dg.COT, x)) for x in [
        ("van_ban", "02/2026/TT-MINHHOA", "", "", "2026-02-28", "chua_co_hieu_luc", ""),
        ("van_ban", "02/2026/TT-MINHHOA", "", "", "2026-08-01", "!het_hieu_luc", ""),
        ("dieu_khoan", "02/2026/TT-MINHHOA", "2", "1", "2026-01-01", "not_in_force", ""),
        ("dieu_khoan", "02/2026/TT-MINHHOA", "2", "1", "2026-05-01", "valid", ""),
        ("dieu_khoan", "02/2026/TT-MINHHOA", "2", "1", "2026-08-01", "amended", ""),
        ("dieu_khoan", "02/2026/TT-MINHHOA", "9", "9", "2026-08-01", "not_found", ""),
        ("dieu_khoan", "02/2026/TT-MINHHOA", "2", "1", "2026-08-01", "valid", "ca cố ý sai"),
    ]]
    kq = dg.cham(ca, call)
    assert [ok for *_, ok in kq] == [True] * 6 + [False] and kq[-1][1] == "amended"


@pytest.mark.skipif(not ND206.exists(), reason="thiếu file văn bản gốc")
def test_thoi_gian(monkeypatch):
    for k in ("CORPUS", "DB_URL", "gui_webhook"):  # do_thoi_gian ghi đè các biến này → khôi phục sau test
        monkeypatch.setattr(main, k, getattr(main, k))
    (r,) = dg.do_thoi_gian([ND206])
    assert r["so_hieu"] == "206/2026/NĐ-CP" and r["quan_he"] == 10 and 0 < r["nap"] < r["tong"]
