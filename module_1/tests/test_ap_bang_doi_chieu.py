"""Script áp bảng đối chiếu (SV2): cột "Kết quả" do người điền → approve / reject qua API. Dữ liệu MINH HỌA."""
import importlib.util
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app.main as main

_p = Path(__file__).parents[1] / "scripts" / "ap_bang_doi_chieu.py"
_spec = importlib.util.spec_from_file_location("ap_bang_doi_chieu", _p)
s = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(s)


def _rel(i: str, tt: str) -> dict:
    return {"id": i, "trang_thai_duyet": tt, "nguon": "x", "loai": "can_cu", "dich": "y"}


def test_ke_hoach():
    rows = [("a", "Đúng"), ("b", "sai"), ("c", "Trùng"), ("d", "Đúng"), ("e", "Sai"),
            ("zz", "Đúng"), ("f", ""), ("g", "đúng rồi?")]
    rels = [_rel("a", "de_xuat"), _rel("b", "de_xuat"), _rel("c", "de_xuat"), _rel("d", "da_duyet"),
            _rel("e", "da_duyet"), _rel("f", "de_xuat"), _rel("g", "de_xuat"), _rel("h", "de_xuat")]
    kh = s.ke_hoach(rows, rels)
    assert kh["approve"] == ["a"] and kh["reject"] == ["b", "c"] and kh["da_dung"] == ["d"]
    assert kh["mau_thuan"] == [("e", "da_duyet", "Sai")] and kh["khong_co"] == ["zz"]
    assert kh["chua_tra"] == ["f"] and kh["khong_hieu"] == [("g", "đúng rồi?")] and kh["ngoai_bang"] == ["h"]


@pytest.fixture
def call(monkeypatch):
    monkeypatch.setattr(main, "gui_webhook", lambda p: None)
    client = TestClient(main.app)

    def _call(method: str, path: str):
        r = client.request(method, path)
        return r.status_code, r.json()
    return _call


def test_ap_qua_api(call):
    from app.models import QuanHe
    main.CORPUS.quan_he.append(QuanHe(nguon="02/2026/TT-MINHHOA", dich="9/2099/TT-MINHHOA", loai="can_cu",
                                      trang_thai_duyet="de_xuat"))
    rels = call("GET", "/relations?trang_thai=de_xuat")[1]
    a, b = rels[0]["id"], rels[1]["id"]
    kh = s.ke_hoach([(a, "Đúng"), (b, "Sai")], rels)
    loi = s.ap(kh, call)
    assert loi == []
    tt = {q.id: q.trang_thai_duyet for q in main.CORPUS.quan_he}
    assert (tt[a], tt[b]) == ("da_duyet", "tu_choi")


def test_doc_bang(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Quan hệ"
    ws.append(["STT", "Kết quả", "ID", "Ghi chú"])  # thứ tự cột khác bảng thật: đọc theo tên cột
    ws.append([1, "Đúng", "abc123", None])
    ws.append([2, None, "def456", None])
    ws.append([None, None, None, None])
    f = tmp_path / "bang.xlsx"
    wb.save(f)
    assert s.doc_bang(f) == [("abc123", "Đúng"), ("def456", "")]
