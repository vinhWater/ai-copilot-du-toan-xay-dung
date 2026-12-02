"""Đánh giá Module 1 (README §5.4) — in bảng markdown ra màn hình (chuyển hướng `> file.md` để lưu).

  python scripts/danh_gia.py quan-he   [--xlsx BANG]                 P/R Relation Extraction trên data/raw/*.docx
  python scripts/danh_gia.py tao-ca    [--xlsx BANG] [--out CSV]      sinh ca kiểm thử hiệu lực từ bảng đối chiếu
  python scripts/danh_gia.py hieu-luc  [--cases CSV] [--api URL]      độ chính xác truy vấn theo ngày (chỉ đọc API)
  python scripts/danh_gia.py thoi-gian [FILE ...]                    thời gian cập nhật trọn vòng (RAM, không đụng DB)

Nhãn chuẩn chỉ lấy từ phần NGƯỜI đã điền trong bảng đối chiếu (Kết quả, Quan hệ bị sót, ngày hiệu lực chính thống),
không lấy từ chính hệ thống → không tự chấm điểm cho mình.
"""
import argparse
import csv
import re
import sys
import time
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(Path(__file__).resolve().parent)]

from ap_bang_doi_chieu import _fold, http  # noqa: E402
from app.models import QuanHe  # noqa: E402

BANG = ROOT.parent / "docs" / "xac-minh" / "bang-doi-chieu-quan-he.xlsx"
RAW = ROOT / "data" / "raw"
CASES = ROOT / "data" / "labels" / "hieu_luc.csv"
Call = Callable[[str, str], tuple[int, object]]


# ---------- đọc bảng đối chiếu ----------

def _key(h: object) -> str:
    return " ".join(_fold(str(h or "")).split())


def doc_sheet(path: Path, sheet: str) -> list[dict[str, object]]:
    """Mỗi dòng → {tiêu đề đã bỏ dấu: giá trị}; bỏ dòng trống."""
    import openpyxl
    rows = openpyxl.load_workbook(path, read_only=True, data_only=True)[sheet].iter_rows(values_only=True)
    head = [_key(h) for h in next(rows)]
    return [dict(zip(head, r)) for r in rows if any(v not in (None, "") for v in r)]


def _ngay(v: object) -> date | None:
    return v.date() if isinstance(v, datetime) else v if isinstance(v, date) else None


def _dich(s: object) -> tuple[str | None, str | None]:
    """'Đ.1 K.6' / 'Điều 1 khoản 6' → ('1', '6')."""
    s = str(s or "")
    d = re.search(r"(?:Đ\.?|[Đđ]iều)\s*(\d+[a-z]?)", s)
    k = re.search(r"(?:\bK\.?|[Kk]hoản)\s*(\d+[a-z]?)", s)
    return (d[1] if d else None), (k[1] if k else None)


def nhan_quan_he(xlsx: Path) -> tuple[dict[str, tuple[str, str, str]], list[QuanHe]]:
    """→ ({id: (dung|sai|trung, nguồn, loại)} chỉ dòng đã tra, [quan hệ bị sót])."""
    nhan = {}
    for r in doc_sheet(xlsx, "Quan hệ"):
        kq = _fold(str(r.get("ket qua") or ""))
        if kq in ("dung", "sai", "trung") and r.get("id"):
            nhan[str(r["id"]).strip()] = (kq, str(r["van ban nguon"]), str(r["loai"]))
    sot = []
    for r in doc_sheet(xlsx, "Quan hệ bị sót"):
        if r.get("van ban nguon") and r.get("loai") and r.get("van ban dich"):
            d, k = _dich(r.get("dieu/khoan dich"))
            sot.append(QuanHe(nguon=str(r["van ban nguon"]).strip(), dich=str(r["van ban dich"]).strip(),
                              loai=str(r["loai"]).strip(), trang_thai_duyet="da_duyet", dich_dieu=d, dich_khoan=k))
    return nhan, sot


# ---------- 1. Precision / Recall Relation Extraction ----------

def de_xuat_hien_tai(files: list[Path]) -> list[QuanHe]:
    """Chạy lại Relation Extraction (bản code hiện tại) trên văn bản gốc."""
    from app.docx_text import paragraphs
    from app.parse import parse
    from app.relations import extract
    out = []
    for f in files:
        paras = paragraphs(f)
        out += extract(parse(paras)[0].so_hieu, paras)
    return out


def pr(pred: list[QuanHe], nhan: dict[str, tuple[str, str, str]], sot: list[QuanHe],
       nhom: Callable[[str, str], str]) -> dict[str, dict[str, float]]:
    """Nhóm theo `nhom(nguồn, loại)` + "Tổng". P = Đúng/(Đúng+Sai) như sheet Tổng hợp (Trùng đếm riêng);
    R = Đúng/(Đúng+Sót). Quan hệ bị sót mà code hiện tại đã bắt được → tính Đúng."""
    sot_id = {q.id: q for q in sot}
    vang = {i for i, (kq, *_) in nhan.items() if kq == "dung"} | set(sot_id)  # nhãn chuẩn dương tính
    g = defaultdict(lambda: dict.fromkeys(("de_xuat", "dung", "sai", "trung", "chua_nhan", "chuan"), 0))
    for i in vang:
        nguon, loai = nhan[i][1:] if i in nhan else (sot_id[i].nguon, sot_id[i].loai)
        for k in (nhom(nguon, loai), "Tổng"):
            g[k]["chuan"] += 1
    for q in pred:
        kq = "dung" if q.id in vang else nhan[q.id][0] if q.id in nhan else "chua_nhan"
        for k in (nhom(q.nguon, q.loai), "Tổng"):
            g[k]["de_xuat"] += 1
            g[k][kq] += 1
    for v in g.values():
        v["sot"] = v["chuan"] - v["dung"]
        v["P"] = v["dung"] / (v["dung"] + v["sai"]) if v["dung"] + v["sai"] else float("nan")
        v["R"] = v["dung"] / v["chuan"] if v["chuan"] else float("nan")
    return dict(sorted(g.items(), key=lambda kv: (kv[0] == "Tổng", kv[0])))


def _bang_pr(title: str, g: dict[str, dict[str, float]]) -> str:
    f = lambda x: "–" if x != x else f"{x:.2f}"  # noqa: E731  (nan → –)
    lines = [f"### {title}", "", "| Nhóm | Đề xuất | Đúng | Sai | Trùng | Chưa nhãn | Sót | Precision | Recall |",
             "|---|---|---|---|---|---|---|---|---|"]
    lines += [f"| {k} | {v['de_xuat']} | {v['dung']} | {v['sai']} | {v['trung']} | {v['chua_nhan']} | {v['sot']} "
              f"| {f(v['P'])} | {f(v['R'])} |" for k, v in g.items()]
    return "\n".join(lines)


def cmd_quan_he(a) -> int:
    nhan, sot = nhan_quan_he(a.xlsx)
    if not nhan and not sot:
        print("Bảng đối chiếu chưa có dòng nào ghi Kết quả (Đúng / Sai / Trùng) → chưa đo được.")
        return 1
    pred = de_xuat_hien_tai(sorted(RAW.glob("*.docx")))
    print(f"## Relation Extraction — {len(nhan)} quan hệ đã tra, {len(sot)} quan hệ bị sót\n")
    print(_bang_pr("Theo văn bản nguồn", pr(pred, nhan, sot, lambda n, l: n)) + "\n")
    print(_bang_pr("Theo loại quan hệ", pr(pred, nhan, sot, lambda n, l: l)))
    if (c := pr(pred, nhan, sot, lambda n, l: "x")["Tổng"]["chua_nhan"]):
        print(f"\n⚠ {c} đề xuất của code hiện tại chưa có nhãn (không có trong bảng) → Precision là tạm tính.")
    return 0


# ---------- 2. Độ chính xác truy vấn hiệu lực theo ngày ----------

COT = ["kieu", "so_hieu", "dieu", "khoan", "as_of_date", "ky_vong", "can_cu"]
# kieu = van_ban → ky_vong là tinh_trang (tiền tố "!" = KHÔNG phải); dieu_khoan → valid|amended|not_in_force|not_found


def _khoan_dau(f: Path, dieu: str | None = None) -> tuple[str, str] | None:
    from app.docx_text import paragraphs
    from app.parse import parse
    dks = [d for d in parse(paragraphs(f))[1] if not d.dieu.startswith("PL") and (dieu is None or d.dieu == dieu)]
    return (dks[0].dieu, dks[0].khoan) if dks else None


def tao_ca(xlsx: Path, raw: Path = RAW) -> list[dict[str, str]]:
    """Ca kiểm thử từ phần người đã điền: ngày hiệu lực chính thống (sheet Văn bản) và quan hệ thay đổi hiệu lực
    ghi Đúng (sheet Quan hệ). Mỗi mốc ngày N kiểm 2 phía: N-1 và N."""
    ca: list[dict[str, str]] = []
    file_cua: dict[str, Path] = {}

    def them(kieu, so_hieu, dieu, khoan, d, ky_vong, can_cu):
        ca.append(dict(zip(COT, [kieu, so_hieu, dieu or "", khoan or "", d.isoformat(), ky_vong, can_cu])))

    for r in doc_sheet(xlsx, "Văn bản"):
        sh = str(r.get("so hieu") or "").strip()
        if not sh:
            continue
        if (f := raw / str(r.get("file goc (data/raw)") or "")).is_file():
            file_cua[sh] = f
        if (d := _ngay(r.get("ngay hieu luc (chinh thong)"))) is None:
            continue
        nguon = f"ngày hiệu lực chính thống {sh}"
        them("van_ban", sh, None, None, d - timedelta(1), "chua_co_hieu_luc", nguon)
        them("van_ban", sh, None, None, d, "con_hieu_luc", nguon)
        if sh in file_cua and (dk := _khoan_dau(file_cua[sh])):
            them("dieu_khoan", sh, *dk, d - timedelta(1), "not_in_force", nguon)
            them("dieu_khoan", sh, *dk, d, "valid", nguon)

    for r in doc_sheet(xlsx, "Quan hệ"):
        loai, dich = str(r.get("loai") or ""), str(r.get("van ban dich") or "").strip()
        d = _ngay(r.get("ngay hl quan he"))
        if _fold(str(r.get("ket qua") or "")) != "dung" or d is None or loai not in ("thay_the", "bai_bo", "sua_doi"):
            continue
        nguon = f"quan hệ {r.get('id')} ({r.get('van ban nguon')} {loai} {dich})"
        dieu, khoan = _dich(r.get("dieu/khoan dich"))
        if loai in ("thay_the", "bai_bo") and dieu is None:
            them("van_ban", dich, None, None, d - timedelta(1), "!het_hieu_luc", nguon)
            them("van_ban", dich, None, None, d, "het_hieu_luc", nguon)
        if dich not in file_cua:
            continue  # văn bản đích chưa có trong kho → không có điều khoản để hỏi
        dk = (dieu, khoan) if dieu and khoan else _khoan_dau(file_cua[dich], dieu)
        if dk:
            sau = "amended" if loai == "sua_doi" else "not_in_force"
            if loai == "sua_doi" and dieu is None:
                continue  # sửa đổi không rõ điều → không biết khoản nào đổi
            them("dieu_khoan", dich, *dk, d - timedelta(1), "valid", nguon)
            them("dieu_khoan", dich, *dk, d, sau, nguon)
    return ca


def thuc_te(c: dict[str, str], call: Call) -> str:
    """Hỏi API (chỉ GET) → tinh_trang (văn bản) hoặc valid/amended/not_in_force/not_found (điều khoản)."""
    q = f"?as_of_date={c['as_of_date']}"
    if c["kieu"] == "van_ban":
        st, body = call("GET", f"/documents/{c['so_hieu']}{q}")
        return str(body.get("tinh_trang")) if st == 200 else "not_found"
    st, body = call("GET", f"/articles/{c['so_hieu']}/{c['dieu']}/{c['khoan']}{q}")
    if st == 200:
        return "amended" if body.get("nguon_sua_doi") else "valid"
    code = body.get("detail", {}).get("code") if isinstance(body, dict) else None
    return "not_in_force" if code == "not_in_force" else "not_found"


def khop(ky_vong: str, tt: str) -> bool:
    return tt != ky_vong[1:] if ky_vong.startswith("!") else tt == ky_vong


def cham(cases: list[dict[str, str]], call: Call) -> list[tuple[dict[str, str], str, bool]]:
    return [(c, tt, khop(c["ky_vong"], tt)) for c in cases for tt in [thuc_te(c, call)]]


def cmd_tao_ca(a) -> int:
    ca = tao_ca(a.xlsx)
    if not ca:
        print("Bảng chưa có ngày hiệu lực chính thống / quan hệ thay đổi hiệu lực ghi Đúng → chưa sinh được ca nào.")
        return 1
    a.out.parent.mkdir(parents=True, exist_ok=True)
    with open(a.out, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, COT)
        w.writeheader()
        w.writerows(ca)
    print(f"Đã ghi {len(ca)} ca vào {a.out} — người duyệt xem lại / thêm ca tay trước khi chạy hieu-luc.")
    return 0


def cmd_hieu_luc(a) -> int:
    if not a.cases.is_file():
        print(f"Chưa có {a.cases}. Chạy `tao-ca` trước (hoặc tự viết CSV cột {', '.join(COT)}).")
        return 1
    with open(a.cases, encoding="utf-8-sig") as f:
        cases = list(csv.DictReader(f))
    call = http(a.api)
    if call("GET", "/openapi.json")[0] != 200:
        print(f"Không gọi được {a.api}")
        return 1
    kq = cham(cases, call)
    dung = sum(ok for *_, ok in kq)
    print(f"## Truy vấn hiệu lực theo thời điểm — {dung}/{len(kq)} đúng ({dung / len(kq):.1%})\n")
    theo = defaultdict(lambda: [0, 0])
    for c, _, ok in kq:
        theo[(c["kieu"], c["ky_vong"])][0] += ok
        theo[(c["kieu"], c["ky_vong"])][1] += 1
    print("| Loại | Kỳ vọng | Đúng / Tổng |\n|---|---|---|")
    for (k, kv), (d, n) in sorted(theo.items()):
        print(f"| {k} | {kv} | {d}/{n} |")
    if sai := [(c, tt) for c, tt, ok in kq if not ok]:
        print("\n### Ca sai\n\n| Văn bản | Điều/Khoản | Ngày | Kỳ vọng | Thực tế | Căn cứ |\n|---|---|---|---|---|---|")
        for c, tt in sai:
            print(f"| {c['so_hieu']} | {c['dieu']}/{c['khoan']} | {c['as_of_date']} | {c['ky_vong']} | {tt} | {c['can_cu']} |")
    return 0


# ---------- 3. Thời gian cập nhật một văn bản ----------

def do_thoi_gian(files: list[Path]) -> list[dict[str, object]]:
    """Nạp lần lượt vào kho RAM trống: nạp (parse + trích quan hệ + định mức) → duyệt mọi đề xuất (máy, không tính
    thời gian người đọc) → impact → truy vấn. Không ghi DB, không gửi webhook."""
    from fastapi.testclient import TestClient
    import app.main as main
    from app.models import Corpus
    main.DB_URL, main.gui_webhook = None, lambda p: None
    main.CORPUS = Corpus(van_ban=[], dieu_khoan=[], quan_he=[], dinh_muc=[])
    client = TestClient(main.app)
    out = []
    for f in files:
        t0 = time.perf_counter()
        r = client.post("/ingest", content=f.read_bytes())
        t1 = time.perf_counter()
        if r.status_code != 200:
            out.append({"file": f.name, "loi": f"HTTP {r.status_code} {r.text[:120]}"})
            continue
        body = r.json()
        sh = body["van_ban"]["so_hieu"]
        for q in body["de_xuat"]:
            client.post(f"/relations/{q['id']}/approve")
        t2 = time.perf_counter()
        client.get(f"/impact/{sh}")
        t3 = time.perf_counter()
        client.get(f"/documents/{sh}")
        client.get(f"/graph/{sh}")
        client.post("/search", json={"query": sh, "top_k": 5})
        t4 = time.perf_counter()
        out.append({"file": f.name, "so_hieu": sh, "dieu_khoan": body["so_dieu_khoan"],
                    "dinh_muc": body.get("so_dinh_muc", 0), "quan_he": len(body["de_xuat"]),
                    "nap": t1 - t0, "duyet": t2 - t1, "impact": t3 - t2, "truy_van": t4 - t3, "tong": t4 - t0})
    return out


def cmd_thoi_gian(a) -> int:
    import app.main as main
    if "/ingest" not in main.app.openapi()["paths"]:
        print("Không có /ingest (thiếu app/ingest.py của SV1) → không đo được.")
        return 1
    rows = do_thoi_gian(a.files or sorted(RAW.glob("*.docx")))
    print("## Thời gian cập nhật một văn bản (máy; chưa gồm thời gian người duyệt đọc)\n")
    print("| File | Số hiệu | Điều khoản | Định mức | Quan hệ | Nạp (s) | Duyệt (s) | Impact (s) | Truy vấn (s) | Tổng (s) |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for r in rows:
        if "loi" in r:
            print(f"| {r['file']} | lỗi: {r['loi']} |||||||||")
            continue
        print(f"| {r['file']} | {r['so_hieu']} | {r['dieu_khoan']} | {r['dinh_muc']} | {r['quan_he']} | {r['nap']:.2f} "
              f"| {r['duyet']:.2f} | {r['impact']:.3f} | {r['truy_van']:.3f} | {r['tong']:.2f} |")
    if ok := [r for r in rows if "loi" not in r]:
        print(f"\nTrung bình {sum(r['tong'] for r in ok) / len(ok):.2f} s / văn bản, lâu nhất "
              f"{max(r['tong'] for r in ok):.2f} s (yêu cầu dưới 30 phút). Không gồm ghi PostgreSQL.")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("quan-he")
    s.add_argument("--xlsx", type=Path, default=BANG)
    s = sub.add_parser("tao-ca")
    s.add_argument("--xlsx", type=Path, default=BANG)
    s.add_argument("--out", type=Path, default=CASES)
    s = sub.add_parser("hieu-luc")
    s.add_argument("--cases", type=Path, default=CASES)
    s.add_argument("--api", default="http://localhost:8000")
    s = sub.add_parser("thoi-gian")
    s.add_argument("files", type=Path, nargs="*")
    a = p.parse_args()
    return {"quan-he": cmd_quan_he, "tao-ca": cmd_tao_ca, "hieu-luc": cmd_hieu_luc, "thoi-gian": cmd_thoi_gian}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
