"""Parse Agent (SV1): đoạn văn bản → VanBan + DieuKhoan (Điều → Khoản, điểm gộp vào khoản).

Điều không chia khoản lưu với khoan="0" (cả điều). Mỗi khoản có 1 phiên bản từ ngày hiệu lực.
PDF (kể cả scan → OCR) đi qua `ocr.pdf_paragraphs()` trước khi vào đây.
ponytail: bảng định mức (phụ lục) chưa làm.
"""
import re
from datetime import date

from .models import DieuKhoan, PhienBan, VanBan
from .relations import NGAY, SO_HIEU, ngay_hieu_luc, split

KHOAN = re.compile(r"^(\d+[a-z]?)\.\s+")
LOAI = ("LUẬT", "NGHỊ ĐỊNH", "THÔNG TƯ", "QUYẾT ĐỊNH", "NGHỊ QUYẾT", "PHÁP LỆNH")


def _ngay(m: re.Match | None) -> date | None:
    return date(int(m[3]), int(m[2]), int(m[1])) if m else None


def parse(paras: list[str], minh_hoa: bool = True) -> tuple[VanBan, list[DieuKhoan], list[str]]:
    """Trả (văn bản, điều khoản, cảnh báo). Thiếu số hiệu / ngày → ValueError (không đoán)."""
    header, articles = split(paras)
    canh_bao: list[str] = []

    so_hieu = next((m[0] for h in header if h.startswith("Số") and (m := re.search(SO_HIEU, h))), None)
    if so_hieu is None:
        raise ValueError("Không tìm thấy dòng 'Số: …' ở phần đầu văn bản")
    loai = next((l for h in header for l in LOAI if h.upper().startswith(l)), "")
    if not loai:
        canh_bao.append("Không nhận ra loại văn bản")
    co_quan = header[0].strip("- ").rstrip("-").strip() if header else ""
    ngay_bh = next((d for h in header if (d := _ngay(NGAY.search(h)))), None)
    ngay_hl = ngay_hieu_luc(articles)
    if ngay_bh is None or ngay_hl is None:
        raise ValueError(f"Thiếu ngày ban hành ({ngay_bh}) hoặc ngày hiệu lực ({ngay_hl})")

    dks: list[DieuKhoan] = []
    for dieu, (tieu_de, body) in articles.items():
        khoans: dict[str, list[str]] = {}
        cur = "0"
        for p in body:
            if m := KHOAN.match(p):
                cur = m[1]
            khoans.setdefault(cur, []).append(p)
        if not khoans:
            canh_bao.append(f"Điều {dieu} không có nội dung")
        for k, lines in khoans.items():
            dks.append(DieuKhoan(van_ban=so_hieu, dieu=dieu, khoan=k, tieu_de=tieu_de,
                                 phien_ban=[PhienBan(noi_dung="\n".join(lines), hieu_luc_tu=ngay_hl)]))

    vb = VanBan(so_hieu=so_hieu, loai=loai.capitalize(), co_quan_ban_hanh=co_quan,
                ngay_ban_hanh=ngay_bh, ngay_hieu_luc=ngay_hl, tinh_trang="con_hieu_luc", minh_hoa=minh_hoa)
    return vb, dks, canh_bao
