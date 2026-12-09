from datetime import date
from pathlib import Path

import pytest

from app.docx_text import paragraphs
from app.parse import parse

DOCX = Path(__file__).parent.parent / "data" / "raw" / "206_2026_ND-CP_457659.docx"


@pytest.mark.skipif(not DOCX.exists(), reason="thiếu file văn bản gốc")
def test_parse_nd206():
    vb, dks, canh_bao = parse(paragraphs(DOCX))
    assert (vb.so_hieu, vb.loai, vb.co_quan_ban_hanh) == ("206/2026/NĐ-CP", "Nghị định", "CHÍNH PHỦ")
    assert (vb.ngay_ban_hanh, vb.ngay_hieu_luc) == (date(2026, 6, 15), date(2026, 7, 1))
    assert len({d.dieu for d in dks}) == 38 and not canh_bao
    k3 = next(d for d in dks if d.dieu == "38" and d.khoan == "3")
    assert k3.tieu_de == "Hiệu lực thi hành" and "10/2021/NĐ-CP" in k3.phien_ban[0].noi_dung
    k1 = next(d for d in dks if d.dieu == "5" and d.khoan == "1")
    assert "a) Chi phí bồi thường" in k1.phien_ban[0].noi_dung  # điểm gộp vào khoản


def test_thieu_so_hieu():
    with pytest.raises(ValueError):
        parse(["NGHỊ ĐỊNH", "Điều 1. X"])
