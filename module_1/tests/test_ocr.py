"""OCR (SV1). Test nhanh: làm sạch lỗi OCR. Test chậm (~1,5 phút, cần tesseract): RUN_OCR=1."""
import os
import shutil
from pathlib import Path

import pytest

from app.ocr import _ghep_doan, lam_sach

RAW = Path(__file__).parent.parent / "data" / "raw"
PDF = next(RAW.glob("206_2026_ND-CP*.pdf"), None)


@pytest.mark.parametrize("vao, ra", [
    ("Luật sô 90/2025%⁄QHI5,", "Luật sô 90/2025/QH15,"),
    ("số 135/2025/QHI15.", "số 135/2025/QH15."),
    ("Số: 206 / 2026 / NĐ-CP", "Số: 206/2026/NĐ-CP"),
    ("___ 1, Nghị định này áp dụng", "1. Nghị định này áp dụng"),
    ("Điêu 3, Nguyên tắc", "Điều 3. Nguyên tắc"),
    ("Chương l", "Chương I"),
    ("tại khoản I Điêu 73", "tại khoản 1 Điêu 73"),
    ("a) Chi phí bồi thường", "a) Chi phí bồi thường"),
])
def test_lam_sach(vao, ra):
    assert lam_sach(vao) == ra


def test_ghep_doan():
    lines = [(False, "CHÍNH PHỦ CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM", 95), (False, "Điều 38. Hiệu lực thi hành", 90),
             (True, "Nghị định này có hiệu lực thi hành từ ngày 01 tháng 7", 80), (False, "năm 2026.", 60),
             (False, "2. Bãi bỏ", 99)]
    assert _ghep_doan(lines) == [("CHÍNH PHỦ", 95), ("Điều 38. Hiệu lực thi hành", 90),
                                 ("Nghị định này có hiệu lực thi hành từ ngày 01 tháng 7 năm 2026.", 70), ("2. Bãi bỏ", 99)]


@pytest.mark.skipif(not (os.environ.get("RUN_OCR") and shutil.which("tesseract") and PDF), reason="RUN_OCR=1 + tesseract + PDF")
def test_ocr_nd206_khop_docx():
    from app.docx_text import paragraphs
    from app.ocr import pdf_paragraphs
    from app.parse import parse
    from app.relations import extract

    paras, _, tin_cay = pdf_paragraphs(PDF.read_bytes())
    vb, dks, _ = parse(paras)
    goc = paragraphs(RAW / "206_2026_ND-CP_457659.docx")
    vb2, dks2, _ = parse(goc)
    assert vb.model_dump() == vb2.model_dump() and tin_cay > 90
    assert len({d.dieu for d in dks}) == 38
    assert len({(d.dieu, d.khoan) for d in dks} & {(d.dieu, d.khoan) for d in dks2}) >= 165  # 176 khoản gốc
    assert {(q.loai, q.dich) for q in extract(vb.so_hieu, paras)} == {(q.loai, q.dich) for q in extract(vb2.so_hieu, goc)}
