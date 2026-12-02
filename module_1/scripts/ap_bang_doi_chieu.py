"""Áp bảng đối chiếu quan hệ (người đã tra nguồn chính thống) vào kho qua Legal Knowledge API.

Sheet "Quan hệ", cột "ID" + "Kết quả": Đúng → approve · Sai / Trùng → reject · trống → bỏ qua.
Mặc định CHẠY THỬ (chỉ in kế hoạch). Thêm --apply mới ghi.

    python scripts/ap_bang_doi_chieu.py ../docs/xac-minh/bang-doi-chieu-quan-he.xlsx [--api http://localhost:8000] [--apply]

Cần openpyxl trên máy chạy script (không cần trong container API).
"""
import argparse
import json
import sys
import unicodedata
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable

QUYET_DINH = {"dung": "approve", "sai": "reject", "trung": "reject"}
TRANG_THAI = {"approve": "da_duyet", "reject": "tu_choi"}
Call = Callable[[str, str], tuple[int, object]]


def _fold(s: str) -> str:
    s = unicodedata.normalize("NFD", s.replace("đ", "d").replace("Đ", "D"))
    return "".join(c for c in s if unicodedata.category(c) != "Mn").casefold().strip()


def doc_bang(path: Path, sheet: str = "Quan hệ") -> list[tuple[str, str]]:
    """→ [(id, kết quả gốc)] theo tên cột tiêu đề (không phụ thuộc vị trí cột)."""
    import openpyxl
    ws = openpyxl.load_workbook(path, read_only=True, data_only=True)[sheet]
    rows = ws.iter_rows(values_only=True)
    head = [_fold(str(h or "")) for h in next(rows)]
    i_id, i_kq = head.index("id"), head.index("ket qua")
    return [(str(r[i_id]).strip(), str(r[i_kq] or "").strip()) for r in rows if r[i_id]]


def ke_hoach(rows: list[tuple[str, str]], relations: list[dict]) -> dict[str, list]:
    tt = {q["id"]: q["trang_thai_duyet"] for q in relations}
    kh: dict[str, list] = {k: [] for k in
                           ("approve", "reject", "da_dung", "mau_thuan", "khong_co", "chua_tra", "khong_hieu", "ngoai_bang")}
    for rid, kq in rows:
        if rid not in tt:
            kh["khong_co"].append(rid)
        elif not kq:
            kh["chua_tra"].append(rid)
        elif (qd := QUYET_DINH.get(_fold(kq))) is None:
            kh["khong_hieu"].append((rid, kq))
        elif tt[rid] == "de_xuat":
            kh[qd].append(rid)
        elif tt[rid] == TRANG_THAI[qd]:
            kh["da_dung"].append(rid)
        else:  # đã duyệt/từ chối ngược với bảng → không tự đổi (API không cho đổi lại), người xử lý
            kh["mau_thuan"].append((rid, tt[rid], kq))
    trong_bang = {rid for rid, _ in rows}
    kh["ngoai_bang"] = [q["id"] for q in relations if q["id"] not in trong_bang]
    return kh


def ap(kh: dict[str, list], call: Call) -> list[str]:
    """Gọi approve / reject. → lỗi; cảnh báo của Validity Agent in ra ngay."""
    loi = []
    for qd in ("approve", "reject"):
        for rid in kh[qd]:
            status, body = call("POST", f"/relations/{rid}/{qd}")
            if status != 200:
                loi.append(f"{qd} {rid}: HTTP {status} {body}")
            elif qd == "approve" and body.get("canh_bao"):
                print(f"  ⚠ {rid}: {'; '.join(body['canh_bao'])}")
    return loi


def http(base: str) -> Call:
    def call(method: str, path: str) -> tuple[int, object]:
        req = urllib.request.Request(base.rstrip("/") + urllib.request.quote(path, safe="/?=&"), method=method)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            return e.code, json.load(e)
        except urllib.error.URLError as e:  # API chưa chạy
            return 0, str(e.reason)
    return call


def main() -> int:
    ap_ = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap_.add_argument("xlsx", type=Path, nargs="?",
                     default=Path(__file__).parents[2] / "docs" / "xac-minh" / "bang-doi-chieu-quan-he.xlsx")
    ap_.add_argument("--api", default="http://localhost:8000")
    ap_.add_argument("--apply", action="store_true", help="ghi thật (mặc định chỉ chạy thử)")
    a = ap_.parse_args()

    call = http(a.api)
    status, relations = call("GET", "/relations")
    if status != 200:
        print(f"Không gọi được {a.api}/relations (HTTP {status})")
        return 1
    kh = ke_hoach(doc_bang(a.xlsx), relations)
    nhan = {"approve": "Sẽ duyệt", "reject": "Sẽ từ chối", "da_dung": "Đã đúng trạng thái",
            "mau_thuan": "MÂU THUẪN (kho khác bảng, cần người xử lý)", "khong_co": "ID không có trong kho",
            "chua_tra": "Chưa tra (Kết quả trống)", "khong_hieu": "Kết quả không hiểu (dùng Đúng / Sai / Trùng)",
            "ngoai_bang": "Quan hệ trong kho chưa có dòng trong bảng"}
    for k, v in kh.items():
        print(f"{nhan[k]}: {len(v)}")
        for x in v if k in ("mau_thuan", "khong_co", "khong_hieu", "ngoai_bang") else []:
            print(f"    {x}")
    if not a.apply:
        print("\nChạy thử — chưa ghi gì. Thêm --apply để duyệt / từ chối.")
        return 0
    loi = ap(kh, call)
    for x in loi:
        print("  ✗", x)
    print(f"\nĐã duyệt {len(kh['approve'])}, từ chối {len(kh['reject'])}, lỗi {len(loi)}.")
    return 1 if loi else 0


if __name__ == "__main__":
    sys.exit(main())
