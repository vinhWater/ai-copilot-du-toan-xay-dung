"""Pipeline nạp văn bản (SV1): .docx / .pdf (có lớp chữ hoặc scan → OCR) → Parse Agent → Relation Extraction → quan hệ chờ duyệt.

Gửi file: body = nội dung .docx hoặc .pdf (Content-Type: application/octet-stream), không cần multipart.
"""
import io
import zipfile
from xml.etree.ElementTree import ParseError

from fastapi import APIRouter, HTTPException, Request
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel

from . import main
from .docx_text import paragraphs
from .models import QuanHe, VanBan
from .parse import parse
from .relations import extract
from .store import tim_van_ban

router = APIRouter(tags=["ingest (SV1)"])
MAX_BYTES = 20 * 1024 * 1024


class IngestOut(BaseModel):
    van_ban: VanBan
    so_dieu_khoan: int
    de_xuat: list[QuanHe]
    canh_bao: list[str]
    do_tin_cay_ocr: float | None = None  # % trung bình; None = không qua OCR (.docx)


@router.post("/ingest")
async def ingest(request: Request, xac_minh: bool = False) -> IngestOut:
    """`xac_minh=true` chỉ khi đã đối chiếu nguồn chính thống; mặc định văn bản gắn `minh_hoa: true`."""
    data = await request.body()
    if len(data) > MAX_BYTES:
        raise HTTPException(413, {"code": "file_too_large", "message": "File quá 20 MB"})
    conf, tin_cay = None, None
    if data[:5] == b"%PDF-":
        from .ocr import pdf_paragraphs  # chỉ nạp khi cần (tesseract / pdfium)
        try:
            paras, conf, tin_cay = await run_in_threadpool(pdf_paragraphs, data)  # OCR vài phút: không chặn API
        except Exception as e:  # pdfium báo lỗi bằng nhiều kiểu exception
            raise HTTPException(400, {"code": "not_pdf", "message": f"Không đọc được .pdf: {e}"})
    else:
        try:
            paras = paragraphs(io.BytesIO(data))
        except (zipfile.BadZipFile, KeyError, ParseError):
            raise HTTPException(400, {"code": "not_docx", "message": "Không đọc được .docx / .pdf (file .doc cũ: Save As .docx)"})
    try:
        vb, dks, canh_bao = parse(paras, minh_hoa=not xac_minh)
    except ValueError as e:
        raise HTTPException(422, {"code": "parse_failed", "message": str(e)})
    if conf is not None:
        from .ocr import canh_bao_tin_cay
        canh_bao += [f"Văn bản qua OCR, độ tin cậy trung bình {tin_cay}%"] + canh_bao_tin_cay(dks, conf)
    rels = extract(vb.so_hieu, paras)

    with main.LOCK:
        c = main.CORPUS
        if tim_van_ban(c, vb.so_hieu):
            raise HTTPException(409, {"code": "document_exists", "message": f"{vb.so_hieu} đã có trong kho"})
        c.van_ban.append(vb)
        c.dieu_khoan.extend(dks)
        known = {q.id for q in c.quan_he}
        moi = [q for q in rels if q.id not in known]
        c.quan_he.extend(moi)
        main.persist()
    return IngestOut(van_ban=vb, so_dieu_khoan=len(dks), de_xuat=moi, canh_bao=canh_bao, do_tin_cay_ocr=tin_cay)
