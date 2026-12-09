"use client";

// Màn hình duyệt quan hệ do AI đề xuất (human-in-the-loop) + nạp văn bản .docx — phần SV1.
import { ChangeEvent, useCallback, useEffect, useState } from "react";
import { api, dieuKhoan, LOAI_LABEL, QuanHe } from "@/lib/api";

interface IngestOut {
  van_ban: { so_hieu: string };
  so_dieu_khoan: number;
  de_xuat: QuanHe[];
  canh_bao: string[];
}

export default function ReviewPage() {
  const [items, setItems] = useState<QuanHe[]>([]);
  const [msg, setMsg] = useState<string>("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    api<QuanHe[]>("/relations?trang_thai=de_xuat").then(setItems).catch((e: Error) => setMsg(e.message));
  }, []);
  useEffect(load, [load]);

  const upload = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setBusy(true);
    try {
      const r = await api<IngestOut>("/ingest", {
        method: "POST",
        body: file,
        headers: { "Content-Type": "application/octet-stream" },
      });
      setMsg(
        `Đã nạp ${r.van_ban.so_hieu}: ${r.so_dieu_khoan} điều/khoản, ${r.de_xuat.length} quan hệ đề xuất.` +
          (r.canh_bao.length ? ` Cảnh báo: ${r.canh_bao.join("; ")}` : ""),
      );
      load();
    } catch (err) {
      setMsg((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  const act = async (q: QuanHe, action: "approve" | "reject") => {
    setBusy(true);
    try {
      const r = await api<{ canh_bao?: string[] }>(`/relations/${q.id}/${action}`, { method: "POST" });
      setMsg(r.canh_bao?.length ? `Đã duyệt. Cảnh báo: ${r.canh_bao.join("; ")}` : action === "approve" ? "Đã duyệt." : "Đã từ chối.");
      setItems((xs) => xs.filter((x) => x.id !== q.id));
    } catch (err) {
      setMsg((err as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <main>
      <h1>Duyệt quan hệ đề xuất</h1>
      <p className="sub">
        AI chỉ đề xuất. Đối chiếu câu trích dẫn với văn bản gốc trước khi duyệt — duyệt xong quan hệ mới vào lược đồ.{" "}
        <a href="/">← Lược đồ</a>
      </p>
      <div className="toolbar">
        <label>
          Nạp văn bản mới (.docx)
          <input type="file" accept=".docx" onChange={upload} disabled={busy} />
        </label>
      </div>
      {msg && <p role="status">{msg}</p>}

      <section className="panel">
        {items.length === 0 && <p className="sub">Không có quan hệ nào chờ duyệt.</p>}
        {items.map((q) => (
          <article key={q.id} className="card">
            <div>
              <b>{q.nguon}</b> <span className="badge">{LOAI_LABEL[q.loai]}</span> <b>{q.dich}</b>{" "}
              {dieuKhoan(q) && <span>({dieuKhoan(q)})</span>}
              {q.ngay_hieu_luc && <span className="sub"> · từ {q.ngay_hieu_luc}</span>}
            </div>
            {q.trich_dan && <blockquote>{q.trich_dan}</blockquote>}
            {q.noi_dung_moi && (
              <blockquote>
                <b>Nội dung mới:</b> {q.noi_dung_moi}
              </blockquote>
            )}
            <div className="actions">
              <button className="primary" disabled={busy} onClick={() => act(q, "approve")}>
                Duyệt
              </button>
              <button className="danger" disabled={busy} onClick={() => act(q, "reject")}>
                Từ chối
              </button>
            </div>
          </article>
        ))}
      </section>
    </main>
  );
}
