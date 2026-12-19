import glob
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path

import mysql.connector
import requests

ROOT = Path(__file__).resolve().parent.parent
BACKUP_DIR = Path(__file__).resolve().parent / "backups"
EVID = ROOT / "evidence"
BASE = os.getenv("BASE_URL", "http://127.0.0.1:5000")
H, P, DBN = os.getenv("DB_HOST", "127.0.0.1"), os.getenv("DB_PORT", "3306"), os.getenv("DB_NAME", "ecommerce_db")
U = {"ops": (os.getenv("OPS_USER", "ecom_ops"), os.getenv("OPS_PASSWORD", "Ops@2026!")),
     "backup": (os.getenv("BACKUP_USER", "ecom_backup"), os.getenv("BACKUP_PASSWORD", "Backup@2026!")),
     "restore": (os.getenv("RESTORE_USER", "ecom_restore"), os.getenv("RESTORE_PASSWORD", "Restore@2026!")),
     "app": (os.getenv("DB_USER", "ecom_app"), os.getenv("DB_PASSWORD", "EcomApp@2026!"))}
LOG = []


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def step(name, ok, detail):
    LOG.append({"time": now(), "step": name, "ok": ok, "detail": detail})
    print(f"[{'OK ' if ok else 'LOI'}] {now()} {name}: {detail}")
    if not ok:
        finish(False)


def find_exe(name):
    p = shutil.which(name)
    if p:
        return p
    for pat in (rf"C:\Program Files\MySQL\MySQL Server *\bin\{name}.exe", rf"C:\Program Files (x86)\MySQL\MySQL Server *\bin\{name}.exe"):
        hits = sorted(glob.glob(pat), reverse=True)
        if hits:
            return hits[0]
    return None


def conn(role):
    u, p = U[role]
    return mysql.connector.connect(host=H, port=int(P), user=u, password=p, database=DBN)


def snapshot():
    c = conn("ops"); cur = c.cursor()
    h = hashlib.sha256(); counts = {}
    for t in ("products", "orders", "order_items"):
        cur.execute(f"SELECT * FROM {t} ORDER BY id")
        rows = cur.fetchall(); counts[t] = len(rows)
        h.update(json.dumps(rows, default=str, ensure_ascii=False).encode("utf-8"))
    cur.close(); c.close()
    return h.hexdigest(), counts


def sha_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def finish(ok):
    EVID.mkdir(exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    (EVID / f"kt3_{ts}.json").write_text(json.dumps(LOG, ensure_ascii=False, indent=2), encoding="utf-8")
    md = [f"# Bằng chứng KT3 — sao lưu / mất dữ liệu / phục hồi ({now()})", "",
          f"Kết luận: **{'ĐẠT' if ok else 'KHÔNG ĐẠT'}**", "", "| Thời điểm | Bước | Kết quả | Chi tiết |", "|---|---|---|---|"]
    md += [f"| {e['time']} | {e['step']} | {'ĐẠT' if e['ok'] else 'LỖI'} | {str(e['detail']).replace('|', '/')} |" for e in LOG]
    (EVID / f"kt3_{ts}.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"\nKẾT LUẬN: {'ĐẠT' if ok else 'KHÔNG ĐẠT'} — bằng chứng: {EVID / ('kt3_' + ts + '.md')}")
    sys.exit(0 if ok else 1)


def main():
    dump, mysql_cli = find_exe("mysqldump"), find_exe("mysql")
    step("Tìm công cụ", bool(dump and mysql_cli), f"mysqldump={dump}; mysql={mysql_cli}")
    BACKUP_DIR.mkdir(exist_ok=True)


    marker = f"TEST_KT3_{uuid.uuid4().hex[:6]}"
    r = requests.post(f"{BASE}/api/orders", timeout=10, headers={"Idempotency-Key": uuid.uuid4().hex}, json={
        "customer_name": marker, "customer_phone": "0912345678", "shipping_address": "KT3 - Ha Noi",
        "items": [{"product_id": 1, "quantity": 1}, {"product_id": 3, "quantity": 2}]})
    code = r.json().get("order", {}).get("order_code")
    step("Tạo đơn mốc qua API", r.status_code == 201, f"HTTP {r.status_code}, mã đơn {code}, khách {marker}")
    h0, c0 = snapshot()
    step("Chụp trạng thái trước sao lưu", True, f"SHA-256 dữ liệu {h0[:16]}…, số dòng {c0}")


    out = BACKUP_DIR / f"{DBN}_{datetime.now():%Y%m%d_%H%M%S}.sql"
    env = {**os.environ, "MYSQL_PWD": U["backup"][1]}
    t0 = time.perf_counter()
    p = subprocess.run([dump, "-h", H, "-P", P, "-u", U["backup"][0], "--single-transaction", "--no-tablespaces",
                        "--default-character-set=utf8mb4", f"--result-file={out}", DBN], env=env, capture_output=True, text=True)
    t_backup = time.perf_counter() - t0
    step("Sao lưu bằng ecom_backup", p.returncode == 0 and out.exists(), f"{out.name}, {out.stat().st_size if out.exists() else 0} bytes, {t_backup:.2f}s, lỗi: {p.stderr.strip()[:120] or 'không'}")
    fh = sha_file(out)
    Path(str(out) + ".sha256").write_text(f"{fh}  {out.name}\n")
    step("Ghi SHA-256 của file sao lưu", True, fh)


    c = conn("ops"); cur = c.cursor()
    cur.execute("DELETE FROM order_items"); cur.execute("DELETE FROM orders"); c.commit(); cur.close(); c.close()
    h1, c1 = snapshot()
    step("Giả lập mất dữ liệu (xóa toàn bộ đơn)", c1["orders"] == 0 and h1 != h0, f"số dòng sau sự cố {c1}")
    lst = requests.get(f"{BASE}/api/orders", timeout=10).json()["orders"]
    step("Web hiển thị lịch sử đơn rỗng", len(lst) == 0, f"{len(lst)} đơn")


    step("Kiểm tra toàn vẹn file sao lưu trước phục hồi", sha_file(out) == fh, "SHA-256 khớp")
    env = {**os.environ, "MYSQL_PWD": U["restore"][1]}
    t0 = time.perf_counter()
    with open(out, "rb") as fin:
        p = subprocess.run([mysql_cli, "-h", H, "-P", P, "-u", U["restore"][0], "--default-character-set=utf8mb4", DBN],
                           stdin=fin, env=env, capture_output=True, text=True)
    t_restore = time.perf_counter() - t0
    step("Phục hồi bằng ecom_restore", p.returncode == 0, f"{t_restore:.2f}s, lỗi: {p.stderr.strip()[:120] or 'không'}")


    h2, c2 = snapshot()
    step("Đối chiếu mã băm dữ liệu trước/sau", h2 == h0, f"trước {h0[:16]}… | sau {h2[:16]}… | số dòng {c2}")
    c = conn("ops"); cur = c.cursor()
    cur.execute("SELECT customer_name FROM orders WHERE order_code=%s", (code,)); row = cur.fetchone()
    cur.execute("SELECT COUNT(*) FROM order_items oi JOIN orders o ON o.id=oi.order_id WHERE o.order_code=%s", (code,)); n_items = cur.fetchone()[0]
    cur.close(); c.close()
    step("Đơn mốc đã trở lại nguyên vẹn", bool(row) and row[0] == marker and n_items == 2, f"khách {row}, số dòng hàng {n_items}")
    lst = requests.get(f"{BASE}/api/orders", timeout=10).json()["orders"]
    step("Web hiển thị lại đơn mốc", any(o["order_code"] == code for o in lst), f"{len(lst)} đơn trong danh sách")


    for sql, what in (("DELETE FROM orders", "DELETE"), ("UPDATE products SET price=1", "UPDATE price")):
        try:
            c = conn("app"); cur = c.cursor(); cur.execute(sql); c.rollback(); denied = False
        except mysql.connector.Error as e:
            denied = e.errno == 1142 or e.errno == 1143
        step(f"Quyền sau phục hồi: ecom_app bị từ chối {what}", denied, "bị từ chối (đúng)" if denied else "KHÔNG bị từ chối!")


    c = conn("ops"); cur = c.cursor()
    cur.execute("DELETE FROM orders WHERE customer_name LIKE 'TEST\\_%'"); cur.execute("UPDATE products SET stock = initial_stock"); c.commit(); cur.close(); c.close()
    LOG.append({"time": now(), "step": "Thời gian đo được", "ok": True,
                "detail": f"sao lưu {t_backup:.2f}s; phục hồi {t_restore:.2f}s (RTO thực đo trên dữ liệu mẫu, chưa phản ánh dữ liệu lớn)"})
    finish(True)


if __name__ == "__main__":
    main()
