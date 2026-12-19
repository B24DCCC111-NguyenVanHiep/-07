import hmac
import logging
import os
import random
import re
import threading
import time
import uuid
from collections import deque
from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal
from logging.handlers import RotatingFileHandler

import mysql.connector
from flask import Flask, g, jsonify, render_template, request
from mysql.connector import Error, IntegrityError, pooling
from werkzeug.exceptions import HTTPException

from config import Config

try:
    import psutil
except ImportError:
    psutil = None


_fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("ecom")
logger.setLevel(logging.INFO)
logger.propagate = False
access_log = logging.getLogger("ecom.access")
if not logger.handlers:
    _fh = RotatingFileHandler(Config.LOG_FILE, maxBytes=5_000_000, backupCount=3, encoding="utf-8")
    _fh.setFormatter(_fmt)
    _sh = logging.StreamHandler()
    _sh.setFormatter(_fmt)
    logger.addHandler(_fh)
    logger.addHandler(_sh)
logging.getLogger("werkzeug").setLevel(logging.WARNING)

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 64 * 1024
app.json.ensure_ascii = False
START_TIME = time.time()


class State:
    def __init__(self):
        self.pool = Config.ENABLE_POOL
        self.cache = Config.ENABLE_CACHE


STATE = State()
_db_pool = None
_pool_init_lock = threading.Lock()
_pool_sem = threading.BoundedSemaphore(Config.POOL_SIZE)
_pool_stats = {"in_use": 0, "wait_timeouts": 0}
_pool_stats_lock = threading.Lock()


class PoolBusy(Exception):
    pass


def _init_pool():
    global _db_pool
    if _db_pool is None:
        with _pool_init_lock:
            if _db_pool is None:
                _db_pool = pooling.MySQLConnectionPool(
                    pool_name="ecom_pool",
                    pool_size=min(Config.POOL_SIZE, 32),
                    pool_reset_session=True,
                    host=Config.DB_HOST, port=Config.DB_PORT, database=Config.DB_NAME,
                    user=Config.DB_USER, password=Config.DB_PASSWORD,
                )


@contextmanager
def db_conn():
    if STATE.pool:
        if not _pool_sem.acquire(timeout=Config.POOL_WAIT_SECONDS):
            with _pool_stats_lock:
                _pool_stats["wait_timeouts"] += 1
            raise PoolBusy()
        try:
            _init_pool()
            conn = _db_pool.get_connection()
        except Exception:
            _pool_sem.release()
            raise
        with _pool_stats_lock:
            _pool_stats["in_use"] += 1
        try:
            yield conn
        finally:
            try:
                conn.close()
            finally:
                with _pool_stats_lock:
                    _pool_stats["in_use"] -= 1
                _pool_sem.release()
    else:
        conn = mysql.connector.connect(
            host=Config.DB_HOST, port=Config.DB_PORT, database=Config.DB_NAME,
            user=Config.DB_USER, password=Config.DB_PASSWORD, connection_timeout=5,
        )
        try:
            yield conn
        finally:
            if conn.is_connected():
                conn.close()


class ProductCache:

    def __init__(self):
        self.data = None
        self.expires_at = 0.0
        self.version = 0
        self.hits = 0
        self.misses = 0
        self.meta = threading.Lock()
        self.refresh = threading.Lock()

    def get_fresh(self):
        with self.meta:
            if self.data is not None and time.time() < self.expires_at:
                return self.data
        return None

    def current_version(self):
        with self.meta:
            return self.version

    def store(self, rows, version):
        with self.meta:
            if version == self.version:
                self.data = rows
                self.expires_at = time.time() + Config.CACHE_TTL_SECONDS

    def invalidate(self):
        with self.meta:
            self.data = None
            self.expires_at = 0.0
            self.version += 1


CACHE = ProductCache()


def load_products_from_db():
    with db_conn() as conn:
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute("SELECT id, sku, name, category, CAST(price AS DOUBLE) AS price, stock "
                        "FROM products ORDER BY id ASC")
            return cur.fetchall()
        finally:
            cur.close()


class Metrics:
    def __init__(self, window=20000):
        self.lock = threading.Lock()
        self.samples = deque(maxlen=window)
        self.total = 0
        self.by_status = {}

    def record(self, route, status, ms):
        with self.lock:
            self.samples.append((time.time(), route, status, ms))
            self.total += 1
            self.by_status[str(status)] = self.by_status.get(str(status), 0) + 1

    def snapshot(self, seconds=60):
        cutoff = time.time() - seconds
        with self.lock:
            rows = [s for s in self.samples if s[0] >= cutoff]
        lat = sorted(r[3] for r in rows)

        def pct(p):
            return round(lat[min(len(lat) - 1, int(p * len(lat)))], 2) if lat else None

        return {
            "window_seconds": seconds, "requests": len(rows),
            "rps": round(len(rows) / seconds, 2),
            "p50_ms": pct(0.50), "p95_ms": pct(0.95), "p99_ms": pct(0.99),
            "errors_5xx": sum(1 for r in rows if r[2] >= 500),
        }


METRICS = Metrics()


def is_admin() -> bool:
    if Config.ADMIN_TOKEN:
        return hmac.compare_digest(request.headers.get("X-Admin-Token", ""), Config.ADMIN_TOKEN)
    return request.remote_addr in ("127.0.0.1", "::1")


def err(status, message, **extra):
    body = {"error": message}
    body.update(extra)
    return jsonify(body), status


class OrderError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status, self.message = status, message


_PHONE_RE = re.compile(r"^\+?[0-9][0-9 .\-]{7,18}$")
_IDEM_RE = re.compile(r"^[A-Za-z0-9._\-]{8,64}$")


def validate_order(data):
    if not isinstance(data, dict):
        raise OrderError(400, "Dữ liệu gửi lên phải là JSON object hợp lệ")
    name = str(data.get("customer_name", "")).strip()
    phone = str(data.get("customer_phone", "")).strip()
    addr = str(data.get("shipping_address", "")).strip()
    items = data.get("items")
    if not name or not phone or not addr or not items:
        raise OrderError(400, "Thiếu thông tin khách hàng hoặc danh sách sản phẩm")
    if len(name) > 120 or len(addr) > 255:
        raise OrderError(400, "Họ tên (<=120) hoặc địa chỉ (<=255 ký tự) quá dài")
    if not _PHONE_RE.match(phone):
        raise OrderError(400, "Số điện thoại không hợp lệ")
    if not isinstance(items, list) or len(items) > Config.MAX_ITEMS_PER_ORDER:
        raise OrderError(400, f"items phải là danh sách tối đa {Config.MAX_ITEMS_PER_ORDER} dòng")

    merged = {}
    for it in items:
        try:
            pid, qty = int(it.get("product_id")), int(it.get("quantity"))
        except (TypeError, ValueError, AttributeError):
            raise OrderError(400, "product_id và quantity phải là số nguyên")
        if pid <= 0 or not (1 <= qty <= Config.MAX_QTY_PER_ITEM):
            raise OrderError(400, f"Mã sản phẩm không hợp lệ hoặc số lượng ngoài khoảng 1..{Config.MAX_QTY_PER_ITEM}")
        merged[pid] = merged.get(pid, 0) + qty
        if merged[pid] > Config.MAX_QTY_PER_ITEM:
            raise OrderError(400, f"Tổng số lượng một sản phẩm tối đa {Config.MAX_QTY_PER_ITEM}")

    key = request.headers.get("Idempotency-Key") or data.get("idempotency_key")
    if key is not None:
        key = str(key).strip()
        if not _IDEM_RE.match(key):
            raise OrderError(400, "Idempotency-Key phải gồm 8-64 ký tự [A-Za-z0-9._-]")
    return {"name": name, "phone": phone, "addr": addr, "items": merged, "key": key}


def _order_payload(row):
    return {"id": row["id"], "order_code": row["order_code"], "customer_name": row["customer_name"],
            "total_amount": float(row["total_amount"]), "status": row["status"]}


def _find_by_key(cur, key):
    cur.execute("SELECT id, order_code, customer_name, total_amount, status FROM orders "
                "WHERE idempotency_key=%s", (key,))
    return cur.fetchone()


def place_order_once(o):
    with db_conn() as conn:
        cur = conn.cursor(dictionary=True)
        try:
            if o["key"]:
                row = _find_by_key(cur, o["key"])
                conn.rollback()
                if row:
                    return 200, {"message": "Đơn đã được ghi nhận trước đó (gửi lại cùng Idempotency-Key)",
                                 "idempotent_replay": True, "order": _order_payload(row)}
            conn.start_transaction()
            total = Decimal("0")
            lines = []

            for pid in sorted(o["items"]):
                qty = o["items"][pid]

                cur.execute("UPDATE products SET stock = stock - %s WHERE id = %s AND stock >= %s",
                            (qty, pid, qty))
                if cur.rowcount == 0:
                    cur.execute("SELECT name, stock FROM products WHERE id = %s", (pid,))
                    p = cur.fetchone()
                    if not p:
                        raise OrderError(404, f"Không tìm thấy sản phẩm ID={pid}")
                    raise OrderError(409, f"Sản phẩm '{p['name']}' không đủ tồn kho (còn {p['stock']})")
                cur.execute("SELECT price FROM products WHERE id = %s", (pid,))
                price = Decimal(str(cur.fetchone()["price"]))
                total += price * qty
                lines.append((pid, qty, price))

            code = f"ORD-{datetime.now().strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6].upper()}"
            try:
                cur.execute(
                    "INSERT INTO orders (order_code, customer_name, customer_phone, shipping_address, "
                    "total_amount, status, idempotency_key) VALUES (%s,%s,%s,%s,%s,'CONFIRMED',%s)",
                    (code, o["name"], o["phone"], o["addr"], total, o["key"]))
            except IntegrityError as e:
                conn.rollback()
                if o["key"] and "idempotency_key" in str(e):
                    row = _find_by_key(cur, o["key"])
                    conn.rollback()
                    if row:
                        return 200, {"message": "Đơn đã được ghi nhận trước đó", "idempotent_replay": True,
                                     "order": _order_payload(row)}
                raise
            order_id = cur.lastrowid
            cur.executemany("INSERT INTO order_items (order_id, product_id, quantity, unit_price) "
                            "VALUES (%s,%s,%s,%s)", [(order_id, p, q, pr) for p, q, pr in lines])
            conn.commit()
            CACHE.invalidate()
            logger.info("Tao don hang thanh cong: %s | Tong tien: %s VND", code, f"{total:,.0f}")
            return 201, {"message": "Đặt hàng thành công",
                         "order": {"id": order_id, "order_code": code, "customer_name": o["name"],
                                   "total_amount": float(total), "status": "CONFIRMED"}}
        except BaseException:
            try:
                conn.rollback()
            except Exception:
                pass
            raise
        finally:
            try:
                cur.close()
            except Exception:
                pass


def place_order(o):
    for attempt in range(1, Config.DB_MAX_RETRIES + 1):
        try:
            return place_order_once(o)
        except Error as e:
            if e.errno in (1213, 1205) and attempt < Config.DB_MAX_RETRIES:
                time.sleep(random.uniform(0.01, 0.05) * attempt)
                continue
            raise


@app.before_request
def _start_timer():
    g.t0 = time.perf_counter()


@app.after_request
def _after(resp):
    ms = (time.perf_counter() - getattr(g, "t0", time.perf_counter())) * 1000
    route = request.url_rule.rule if request.url_rule else "(404)"
    if route != "/metrics":
        METRICS.record(route, resp.status_code, ms)
    access_log.info("%s %s %s %s %.1fms", request.remote_addr, request.method, request.path,
                    resp.status_code, ms)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; frame-ancestors 'none'")
    if request.path.startswith("/api/") or request.path in ("/health", "/metrics"):
        resp.headers["Cache-Control"] = "no-store"
    return resp


@app.errorhandler(PoolBusy)
def _pool_busy(_e):
    resp = jsonify({"error": "Hệ thống đang quá tải, vui lòng thử lại sau giây lát"})
    resp.status_code = 503
    resp.headers["Retry-After"] = "1"
    return resp


@app.errorhandler(OrderError)
def _order_error(e):
    return err(e.status, e.message)


@app.errorhandler(HTTPException)
def _http_error(e):
    return err(e.code or 500, e.description or e.name)


@app.errorhandler(Exception)
def _unhandled(e):
    error_id = uuid.uuid4().hex[:8]
    logger.exception("Loi khong xu ly [%s] %s %s", error_id, request.method, request.path)
    return err(500, "Lỗi hệ thống", error_id=error_id)


@app.route("/")
def index():
    return render_template("index.html", pool_enabled=STATE.pool, cache_enabled=STATE.cache,
                           db_host=Config.DB_HOST, db_name=Config.DB_NAME)


@app.route("/health/live")
def live():
    return jsonify({"status": "UP"}), 200


@app.route("/health")
def health():
    t0 = time.perf_counter()
    try:
        with db_conn() as conn:
            cur = conn.cursor()
            cur.execute("SELECT VERSION()")
            version = cur.fetchone()[0]
            cur.close()
    except PoolBusy:
        return jsonify({"status": "DEGRADED", "error": "pool busy"}), 503
    except Error as e:
        logger.error("Health check DB error: %s", e)
        return jsonify({"status": "DEGRADED", "error": "database unreachable"}), 503
    return jsonify({
        "status": "UP", "web_server": "waitress/Flask",
        "database": f"{Config.DB_NAME}@{Config.DB_HOST}:{Config.DB_PORT}",
        "mysql_version": version, "pool": STATE.pool, "cache": STATE.cache,
        "db_ping_ms": round((time.perf_counter() - t0) * 1000, 2), "timestamp": datetime.now().isoformat(),
    }), 200


def _mode_json():
    label = {(False, False): "GỐC (Baseline)", (True, False): "Chỉ Connection Pool",
             (False, True): "Chỉ Cache", (True, True): "CẢI TIẾN (Pool + Cache)"}[(STATE.pool, STATE.cache)]
    return {"pool": STATE.pool, "cache": STATE.cache,
            "improvement_enabled": STATE.pool and STATE.cache, "mode_label": label}


@app.route("/api/mode", methods=["GET", "POST"])
def mode():
    if request.method == "POST":
        if not is_admin():
            return err(403, "Chỉ quản trị viên được đổi chế độ")
        body = request.get_json(silent=True) or {}
        if "enabled" in body:
            STATE.pool = STATE.cache = bool(body["enabled"])
        if "pool" in body:
            STATE.pool = bool(body["pool"])
        if "cache" in body:
            STATE.cache = bool(body["cache"])
        CACHE.invalidate()
        logger.info("Chuyen che do: pool=%s cache=%s", STATE.pool, STATE.cache)
    return jsonify(_mode_json()), 200


@app.route("/api/products")
def get_products():
    if STATE.cache:
        rows = CACHE.get_fresh()
        if rows is not None:
            CACHE.hits += 1
            return jsonify({"source": "MEMORY_CACHE", "count": len(rows), "products": rows})
        with CACHE.refresh:
            rows = CACHE.get_fresh()
            if rows is not None:
                CACHE.hits += 1
                return jsonify({"source": "MEMORY_CACHE", "count": len(rows), "products": rows})
            version = CACHE.current_version()
            rows = load_products_from_db()
            CACHE.store(rows, version)
            CACHE.misses += 1
            return jsonify({"source": "MYSQL_DB", "count": len(rows), "products": rows})
    rows = load_products_from_db()
    return jsonify({"source": "MYSQL_DB", "count": len(rows), "products": rows})


@app.route("/api/orders", methods=["POST"])
def create_order():
    o = validate_order(request.get_json(silent=True))
    status, payload = place_order(o)
    return jsonify(payload), status


def _mask_phone(p):
    return p[:3] + "****" + p[-3:] if len(p) >= 8 else "***"


@app.route("/api/orders", methods=["GET"])
def list_orders():
    full = is_admin() and request.args.get("full") == "1"
    with db_conn() as conn:
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute("SELECT id, order_code, customer_name, customer_phone, shipping_address, "
                        "CAST(total_amount AS DOUBLE) AS total_amount, status, "
                        "DATE_FORMAT(created_at, '%Y-%m-%d %H:%i:%s') AS created_at "
                        "FROM orders ORDER BY id DESC LIMIT 20")
            rows = cur.fetchall()
        finally:
            cur.close()
    if not full:
        for r in rows:
            r["customer_phone"] = _mask_phone(r["customer_phone"])
            a = r["shipping_address"]
            r["shipping_address"] = (a[:20] + "…") if len(a) > 20 else a
    return jsonify({"orders": rows}), 200


@app.route("/metrics")
def metrics():
    if not is_admin():
        return err(403, "Chỉ quản trị viên được xem metrics")
    out = {
        "pid": os.getpid(), "uptime_s": round(time.time() - START_TIME, 1), "mode": _mode_json(),
        "requests_total": METRICS.total, "by_status": METRICS.by_status,
        "last_60s": METRICS.snapshot(60), "last_10s": METRICS.snapshot(10),
        "pool": {"size": Config.POOL_SIZE, **_pool_stats},
        "cache": {"hits": CACHE.hits, "misses": CACHE.misses,
                  "hit_ratio": round(CACHE.hits / (CACHE.hits + CACHE.misses), 3) if (CACHE.hits + CACHE.misses) else None,
                  "ttl_s": Config.CACHE_TTL_SECONDS},
    }
    if psutil:
        p = psutil.Process()
        out["process"] = {"cpu_percent": p.cpu_percent(interval=None),
                          "rss_mb": round(p.memory_info().rss / 1e6, 1), "threads": p.num_threads()}
    try:
        with db_conn() as conn:
            cur = conn.cursor()
            cur.execute("SHOW GLOBAL STATUS WHERE Variable_name IN "
                        "('Threads_connected','Threads_running','Max_used_connections','Slow_queries',"
                        "'Innodb_row_lock_waits')")
            out["mysql"] = {k: int(v) for k, v in cur.fetchall()}
            cur.close()
    except Exception:  # noqa: BLE001
        out["mysql"] = {"error": "không đọc được"}
    return jsonify(out), 200


def main():
    logger.info("Khoi dong Web/API tai http://%s:%s | DB %s:%s/%s | pool=%s cache=%s",
                Config.APP_HOST, Config.APP_PORT, Config.DB_HOST, Config.DB_PORT, Config.DB_NAME,
                STATE.pool, STATE.cache)
    try:
        from waitress import serve
    except ImportError:
        logger.warning("Chua cai waitress -> dung Flask dev server (khong dung de do tai/trien khai that)")
        app.run(host=Config.APP_HOST, port=Config.APP_PORT, threaded=True)
        return
    serve(app, host=Config.APP_HOST, port=Config.APP_PORT, threads=Config.SERVER_THREADS,
          connection_limit=2000, backlog=2048, ident="ecom-app")


if __name__ == "__main__":
    main()
