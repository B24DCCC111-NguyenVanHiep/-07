import os
import sys
import uuid
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import mysql.connector
import requests

BASE = os.getenv("BASE_URL", "http://127.0.0.1:5000")
DB = dict(host=os.getenv("DB_HOST", "127.0.0.1"), port=int(os.getenv("DB_PORT", "3306")),
          database=os.getenv("DB_NAME", "ecommerce_db"),
          user=os.getenv("OPS_USER", "ecom_ops"), password=os.getenv("OPS_PASSWORD", "Ops@2026!"))
OUT = Path(__file__).resolve().parent.parent / "evidence"
OUT.mkdir(exist_ok=True)
RESULTS = []


def db():
    return mysql.connector.connect(**DB)


def db_scalar(sql, args=()):
    c = db(); cur = c.cursor(); cur.execute(sql, args); v = cur.fetchone()[0]; cur.close(); c.close(); return v


def db_exec(sql, args=()):
    c = db(); cur = c.cursor(); cur.execute(sql, args); c.commit(); cur.close(); c.close()


def reset():
    db_exec("DELETE FROM orders WHERE customer_name LIKE 'TEST\\_%' OR customer_name LIKE 'LT\\_%'")
    db_exec("UPDATE products SET stock = initial_stock")


def order(items, name="TEST_user", phone="0912345678", key=None, timeout=30):
    h = {"Idempotency-Key": key} if key else {}
    return requests.post(f"{BASE}/api/orders", headers=h, timeout=timeout, json={
        "customer_name": name, "customer_phone": phone, "shipping_address": "Ha Noi (kiem thu)", "items": items})


def check(test_id, title, inputs, expected, fn):
    ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    try:
        ok, actual = fn()
    except Exception as e:  # noqa: BLE001
        ok, actual = False, f"Ngoại lệ: {e!r}"
    RESULTS.append((test_id, title, inputs, expected, str(actual), "ĐẠT" if ok else "KHÔNG ĐẠT", ts))
    print(f"[{'ĐẠT' if ok else 'KHÔNG ĐẠT'}] {test_id} {title} -> {actual}")


def kt1_read():
    r = requests.get(f"{BASE}/api/products", timeout=10); j = r.json()
    return r.status_code == 200 and j["count"] >= 8, f"HTTP {r.status_code}, {j.get('count')} sản phẩm, nguồn {j.get('source')}"


def kt1_write():
    before = db_scalar("SELECT stock FROM products WHERE id=1")
    r = order([{"product_id": 1, "quantity": 1}])
    after = db_scalar("SELECT stock FROM products WHERE id=1")
    code = r.json().get("order", {}).get("order_code")
    in_db = db_scalar("SELECT COUNT(*) FROM orders WHERE order_code=%s", (code,)) if code else 0
    return r.status_code == 201 and after == before - 1 and in_db == 1, f"HTTP {r.status_code}, mã {code}, tồn {before}->{after}, có trong DB: {in_db}"


def validation():
    cases = [("product_id không phải số", [{"product_id": "abc", "quantity": 1}], "0912345678"),
             ("số lượng quá lớn", [{"product_id": 1, "quantity": 999999999999}], "0912345678"),
             ("số lượng âm", [{"product_id": 1, "quantity": -3}], "0912345678"),
             ("số điện thoại sai", [{"product_id": 1, "quantity": 1}], "abc"),
             ("danh sách items rỗng", [], "0912345678")]
    got = []
    for label, items, phone in cases:
        r = order(items, phone=phone); got.append(f"{label}:{r.status_code}")
    ok = all(g.endswith(":400") for g in got)
    return ok, "; ".join(got)


def not_found_and_stock():
    r1 = order([{"product_id": 9999, "quantity": 1}])
    r2 = order([{"product_id": 1, "quantity": 100}] * 6)
    return r1.status_code == 404 and r2.status_code in (400, 409), f"SP không tồn tại -> {r1.status_code}; vượt tồn -> {r2.status_code}"


def no_info_leak():
    r = requests.post(f"{BASE}/api/orders", data="{bad json", headers={"Content-Type": "application/json"}, timeout=10)
    return r.status_code == 400 and "mysql" not in r.text.lower() and "Traceback" not in r.text, f"HTTP {r.status_code}, thân: {r.text.strip()[:80]}"


def pii_masked():
    order([{"product_id": 2, "quantity": 1}], phone="0987654321")
    o = requests.get(f"{BASE}/api/orders", timeout=10).json()["orders"][0]
    return "****" in o["customer_phone"] and "0987654321" not in o["customer_phone"], f"phone hiển thị: {o['customer_phone']}"


def idempotency():
    k = "test-" + uuid.uuid4().hex
    before = db_scalar("SELECT stock FROM products WHERE id=3")
    r1 = order([{"product_id": 3, "quantity": 1}], key=k); r2 = order([{"product_id": 3, "quantity": 1}], key=k)
    after = db_scalar("SELECT stock FROM products WHERE id=3")
    same = r1.json()["order"]["order_code"] == r2.json()["order"]["order_code"]
    cnt = db_scalar("SELECT COUNT(*) FROM orders WHERE idempotency_key=%s", (k,))
    return (r1.status_code, r2.status_code) == (201, 200) and same and cnt == 1 and after == before - 1, \
        f"lần 1 HTTP {r1.status_code}, lần 2 HTTP {r2.status_code}, cùng mã đơn: {same}, số đơn: {cnt}, tồn {before}->{after}"


def idempotency_parallel():
    k = "par-" + uuid.uuid4().hex
    with ThreadPoolExecutor(20) as ex:
        rs = list(ex.map(lambda _: order([{"product_id": 4, "quantity": 1}], key=k), range(20)))
    c = Counter(r.status_code for r in rs)
    cnt = db_scalar("SELECT COUNT(*) FROM orders WHERE idempotency_key=%s", (k,))
    return cnt == 1 and c.get(201, 0) == 1 and set(c) <= {200, 201}, f"20 request song song cùng khóa -> {dict(c)}, số đơn trong DB: {cnt}"


def last_item_race():
    db_exec("UPDATE products SET stock=1 WHERE id=5")
    with ThreadPoolExecutor(50) as ex:
        rs = list(ex.map(lambda _: order([{"product_id": 5, "quantity": 1}]), range(50)))
    c = Counter(r.status_code for r in rs); left = db_scalar("SELECT stock FROM products WHERE id=5")
    return c.get(201, 0) == 1 and c.get(409, 0) == 49 and left == 0, f"50 request tranh 1 chỗ cuối -> {dict(c)}, tồn cuối {left}"


def no_deadlock():
    codes = Counter(); lock = threading.Lock()

    def worker(items):
        for _ in range(40):
            r = order(items)
            with lock:
                codes[r.status_code] += 1
    a = [{"product_id": 6, "quantity": 1}, {"product_id": 7, "quantity": 1}]
    with ThreadPoolExecutor(8) as ex:
        list(ex.map(worker, [a, a[::-1]] * 4))
    return all(k < 500 for k in codes), f"320 đơn nhiều dòng đảo thứ tự khóa -> {dict(codes)}"


def pool_saturation():
    reset()
    m0 = requests.get(f"{BASE}/api/mode", timeout=5).json()
    admin = requests.post(f"{BASE}/api/mode", json={"pool": True, "cache": False}, timeout=5)
    if admin.status_code != 200:
        return False, f"không bật được Pool (HTTP {admin.status_code}); chạy test trên máy chủ hoặc đặt ADMIN_TOKEN"
    import random
    with ThreadPoolExecutor(120) as ex:
        rs = list(ex.map(lambda i: order([{"product_id": random.randint(1, 8), "quantity": 1}], name=f"TEST_sat{i}"), range(400)))
    c = Counter(r.status_code for r in rs)
    requests.post(f"{BASE}/api/mode", json={"pool": m0["pool"], "cache": m0["cache"]}, timeout=5)
    ok = c.get(500, 0) == 0
    return ok, f"400 đơn, 120 luồng, Pool=16 -> {dict(c)} (nếu pool không có hàng chờ, pool cạn sẽ gây HTTP 500)"


def run():
    reset()
    check("KT1-a", "Đọc danh mục sản phẩm", "GET /api/products", "HTTP 200, >= 8 sản phẩm", kt1_read)
    check("KT1-b", "Ghi đơn hàng hợp lệ và trừ tồn kho", "POST /api/orders: SP1 x1", "HTTP 201, tồn kho giảm đúng 1, đơn có trong DB", kt1_write)
    check("FN-1", "Từ chối đầu vào sai/bất thường", "5 payload sai", "Tất cả HTTP 400 (không HTTP 500)", validation)
    check("FN-2", "Sản phẩm không tồn tại / vượt tồn kho", "SP 9999; 6 dòng x100", "SP lạ -> 404; tổng SL vượt giới hạn hoặc tồn -> 400/409", not_found_and_stock)
    check("SEC-1", "Không lộ chi tiết lỗi nội bộ", "JSON sai cú pháp", "HTTP 400, không có chuỗi mysql/Traceback", no_info_leak)
    check("SEC-2", "Che số điện thoại ở danh sách công khai", "GET /api/orders", "Số điện thoại bị che", pii_masked)
    check("IDEM-1", "Gửi lại cùng Idempotency-Key không tạo đơn trùng", "2 POST cùng khóa", "201 rồi 200, 1 đơn, kho giảm 1", idempotency)
    check("IDEM-2", "20 request song song cùng khóa", "20 POST song song", "Đúng 1 đơn", idempotency_parallel)
    check("CON-1", "Tranh chấp chỗ cuối (tồn=1)", "50 POST song song", "Đúng 1 x 201, 49 x 409, tồn=0", last_item_race)
    check("CON-2", "Không deadlock khi đơn nhiều dòng đảo thứ tự", "320 đơn SP6/SP7", "Không có HTTP 5xx", no_deadlock)
    check("LOAD-1", "Pool 16 chịu 120 luồng ghi đồng thời", "400 đơn / 120 luồng", "Không có HTTP 500", pool_saturation)
    reset()

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = OUT / f"api_tests_{ts}.md"
    ok = sum(1 for r in RESULTS if r[5] == "ĐẠT")
    lines = [f"# Kết quả kiểm thử API — {datetime.now():%Y-%m-%d %H:%M:%S}", "",
             f"Máy chủ: `{BASE}`. Tổng: **{ok}/{len(RESULTS)} đạt**. Dữ liệu thử đã được đặt lại sau khi chạy.", "",
             "| Mã | Nội dung | Đầu vào / thao tác | Kết quả mong đợi | Thực tế | Kết luận | Thời điểm |", "|---|---|---|---|---|---|---|"]
    for r in RESULTS:
        lines.append("| " + " | ".join(x.replace("|", "\\|") for x in r) + " |")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nTổng: {ok}/{len(RESULTS)} đạt. Bằng chứng: {path}")
    return 0 if ok == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(run())
