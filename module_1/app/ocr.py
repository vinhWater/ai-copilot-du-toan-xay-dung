"""PDF → đoạn văn bản (SV1). Trang có lớp chữ: đọc thẳng (tin cậy 100). Trang scan: Tesseract `vie` + độ tin cậy.

Đầu ra cùng dạng `docx_text.paragraphs()` để đi tiếp qua `parse()` / `extract()`.
ponytail: ghép dòng → đoạn bằng thụt đầu dòng + mẫu Điều/khoản; bảng (phụ lục định mức) chưa tách cột.
"""
import io
import os
import re
import threading
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from statistics import mean

import pypdfium2 as pdfium
import pytesseract

from .models import DieuKhoan

DPI = 300
NGUONG = 80.0  # độ tin cậy (%) dưới ngưỡng → cảnh báo cho người duyệt
WORKERS = min(8, os.cpu_count() or 1)

START = re.compile(r"^(Điều \d|Chương |Mục \d|Phụ lục|\d+[a-z]?\.\s|[a-zđ]\)\s|Căn cứ|Theo đề nghị|Số:|Nơi nhận)")
BO_DONG = re.compile(r"Cơ quan phát hành|Ký bởi|Thời gian ký|^[\W\d_]{0,6}$")  # dấu chữ ký số, số trang, rác
QUOC_HIEU = re.compile(r"CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM|Độc lập\s*-\s*Tự do\s*-\s*Hạnh phúc")
SO_HIEU_OCR = re.compile(r"\b(\d+)\s*[/⁄%]+\s*(\d{4})\s*[/⁄%]+\s*([A-ZĐ][A-ZĐIl0-9]*(?:-[A-ZĐIl0-9]+)*)")


def _sua_so_hieu(m: re.Match) -> str:
    # "QHI5" → "QH15" (I đọc nhầm số 1); "QHI15" → "QH15" (I thừa). Khóa Quốc hội luôn 2 chữ số.
    loai = re.sub(r"QH([Il]?)(\d*)", lambda q: "QH" + (q[2] if len(q[2]) == 2 else "1" * len(q[1]) + q[2]), m[3])
    return f"{m[1]}/{m[2]}/{loai}"


def lam_sach(s: str) -> str:
    """Sửa lỗi OCR có quy luật, không đoán nội dung."""
    s = unicodedata.normalize("NFC", s)
    s = re.sub(r"^(?:[^\w(]|_)+", "", s)  # "___ 1, Nghị định" → "1, Nghị định"
    s = re.sub(r"^Đi[êềé]u\s+(\d+[a-z]?)\s*[.,:]\s*", r"Điều \1. ", s)
    s = re.sub(r"^Chương\s+([IVXLCl1|]+)\b", lambda m: "Chương " + re.sub(r"[l1|]", "I", m[1]), s)
    s = re.sub(r"^(\d+[a-z]?)\s*[,;]\s+", r"\1. ", s)  # khoản "1, …" → "1. …"
    s = re.sub(r"\b(khoản|Điều|điều) [Il]\b", r"\1 1", s)  # "khoản I Điều 73" → "khoản 1 Điều 73"
    s = SO_HIEU_OCR.sub(_sua_so_hieu, s)
    return " ".join(s.split())


def _ocr_trang(img) -> list[tuple[int, str, float]]:
    """→ [(lề trái, dòng, độ tin cậy)] theo thứ tự đọc."""
    d = pytesseract.image_to_data(img, lang="vie", output_type=pytesseract.Output.DICT)
    lines: dict[tuple, list[int]] = {}
    for i, w in enumerate(d["text"]):
        if w.strip() and float(d["conf"][i]) >= 0:
            lines.setdefault((d["block_num"][i], d["par_num"][i], d["line_num"][i]), []).append(i)
    out = []
    for idx in lines.values():
        out.append((d["left"][idx[0]], " ".join(d["text"][i] for i in idx), mean(float(d["conf"][i]) for i in idx)))
    return out


def _thut_le(lines: list[tuple[int, str, float]], width: int) -> list[tuple[bool, str, float]]:
    """Bỏ dòng rác, đánh dấu dòng thụt đầu dòng so với lề trái của trang."""
    lines = [(x, t, c) for x, t, c in lines if not BO_DONG.search(t)]
    if not lines:
        return []
    le = sorted(x for x, _, _ in lines)[len(lines) // 10]  # lề trái (bỏ 10% dòng lệch)
    return [(x > le + 0.03 * width, t, c) for x, t, c in lines]


def _ghep_doan(lines: list[tuple[bool, str, float]]) -> list[tuple[str, float]]:
    """Dòng → đoạn (cả văn bản, để đoạn vắt qua trang không bị cắt). Đoạn mới khi: thụt đầu dòng,
    khớp mẫu đầu đoạn, dòng viết hoa toàn bộ hoặc ngay sau dòng viết hoa."""
    doan: list[tuple[list[str], list[float]]] = []
    prev_hoa = True
    for thut, t, c in lines:
        t = lam_sach(QUOC_HIEU.sub("", t).strip(" -—"))
        if not t:
            continue
        hoa = t.isupper()
        if not doan or thut or START.match(t) or hoa or prev_hoa:
            doan.append(([t], [c]))
        else:
            doan[-1][0].append(t)
            doan[-1][1].append(c)
        prev_hoa = hoa
    return [(lam_sach(" ".join(ts)), mean(cs)) for ts, cs in doan]


def pdf_paragraphs(data: bytes) -> tuple[list[str], dict[str, float], float]:
    """→ (đoạn, {đoạn: độ tin cậy}, độ tin cậy trung bình toàn văn bản)."""
    pdf = pdfium.PdfDocument(io.BytesIO(data))
    os.environ.setdefault("OMP_THREAD_LIMIT", "1")  # nhiều trang song song → mỗi tesseract 1 luồng
    lock = threading.Lock()  # pdfium không thread-safe: render tuần tự, OCR song song

    def doc(n: int) -> list[tuple[bool, str, float]]:
        with lock:
            page = pdf[n]
            text = page.get_textpage().get_text_bounded()
            width = int(page.get_width() * DPI / 72)
            # > 200 ký tự = có lớp chữ thật (trang scan chỉ có dòng chữ ký số)
            img = None if len(text.strip()) > 200 else page.render(scale=DPI / 72).to_pil()
        lines = [(0, t, 100.0) for t in text.splitlines() if t.strip()] if img is None else _ocr_trang(img)
        return _thut_le(lines, width)

    with ThreadPoolExecutor(WORKERS) as ex:
        doan = _ghep_doan([ln for page in ex.map(doc, range(len(pdf))) for ln in page])
    conf = {t: c for t, c in doan if t}
    return [t for t, _ in doan if t], conf, round(mean(conf.values()), 1) if conf else 0.0


def canh_bao_tin_cay(dks: list[DieuKhoan], conf: dict[str, float]) -> list[str]:
    """Điều khoản có đoạn tin cậy < NGUONG → cảnh báo (lấy đoạn thấp nhất)."""
    out = []
    for dk in dks:
        cs = [conf[p] for p in dk.phien_ban[0].noi_dung.split("\n") if p in conf]
        if cs and min(cs) < NGUONG:
            out.append(f"OCR Điều {dk.dieu} khoản {dk.khoan}: độ tin cậy {min(cs):.0f}% (< {NGUONG:.0f}%) — cần đối chiếu bản gốc")
    return out
