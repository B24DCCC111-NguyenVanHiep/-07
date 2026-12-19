import argparse
import csv
import json
import os
import platform
import random
import statistics
import sys
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path

import mysql.connector
import psutil
import requests

BASE_URL = os.getenv("BASE_URL", "http://127.0.0.1:5000")
RESULTS_DIR = Path(__file__).parent / "results"
OPS = dict(host=os.getenv("DB_HOST", "127.0.0.1"), port=int(os.getenv("DB_PORT", "3306")),
           database=os.getenv("DB_NAME", "ecommerce_db"),
           user=os.getenv("OPS_USER", "ecom_ops"), password=os.getenv("OPS_PASSWORD", "Ops@2026!"))
MODE_NAMES = {(False, False): "BASELINE", (True, False): "POOL_ONLY", (False, True): "CACHE_ONLY", (True, True): "POOL_CACHE"}
MATRIX = [("BASELINE", False, False), ("POOL_ONLY", True, False), ("CACHE_ONLY", False, True), ("POOL_CACHE", True, True)]


def hdr(args):
    return {"X-Admin-Token": args.admin_token} if args.admin_token else {}


def get_mode():
    return requests.get(f"{BASE_URL}/api/mode", timeout=5).json()


def set_mode(args, pool, cache):
    r = requests.post(f"{BASE_URL}/api/mode", json={"pool": pool, "cache": cache}, headers=hdr(args), timeout=5)
    if r.status_code != 200:
        sys.exit(f"[LỖI] Không đổi được chế độ (HTTP {r.status_code}). Chạy trên máy chủ hoặc dùng --admin-token.")
    return r.json()


def reset_data():
    c = mysql.connector.connect(**OPS)
    cur = c.cursor()
    cur.execute("DELETE FROM orders WHERE customer_name LIKE 'LT\\_%'")
    cur.execute("UPDATE products SET stock = initial_stock")
    c.commit(); cur.close(); c.close()


def consistency_check():
    c = mysql.connector.connect(**OPS)
    cur = c.cursor()
    cur.execute("SELECT COALESCE(SUM(oi.quantity),0) FROM order_items oi JOIN orders o ON o.id=oi.order_id "
                "WHERE o.customer_name LIKE 'LT\\_%'")
    sold = int(cur.fetchone()[0])
    cur.execute("SELECT COALESCE(SUM(initial_stock - stock),0) FROM products")
    dec = int(cur.fetchone()[0])
    cur.execute("SELECT COUNT(*) FROM products WHERE stock < 0")
    neg = int(cur.fetchone()[0])
    cur.close(); c.close()
    return sold == dec and neg == 0, sold, dec


def find_procs(args):
    server = None
    try:
        pid = requests.get(f"{BASE_URL}/metrics", headers=hdr(args), timeout=5).json().get("pid")
        if pid:
            server = psutil.Process(pid)
    except Exception:  # noqa: BLE001
        pass
    mysqld = [p for p in psutil.process_iter(["name"]) if (p.info["name"] or "").lower() in ("mysqld", "mysqld.exe")]
    return server, (mysqld[0] if mysqld else None)


class Sampler(threading.Thread):

    def __init__(self, server, mysqld, sink):
        super().__init__(daemon=True)
        self.procs = {"server": server, "mysqld": mysqld, "loadgen": psutil.Process()}
        self.sink = sink
        self.stop_evt = threading.Event()
        self.tag = {}
        self.samples = []

    def run(self):
        psutil.cpu_percent(None)
        for p in self.procs.values():
            if p:
                try:
                    p.cpu_percent(None)
                except psutil.Error:
                    pass
        while not self.stop_evt.wait(0.5):
            row = {"t": time.time(), "sys_cpu": psutil.cpu_percent(None), "sys_ram": psutil.virtual_memory().percent}
            for k, p in self.procs.items():
                try:
                    row[f"{k}_cpu"] = p.cpu_percent(None) if p else None
                    row[f"{k}_rss_mb"] = round(p.memory_info().rss / 1e6, 1) if p else None
                except psutil.Error:
                    row[f"{k}_cpu"] = row[f"{k}_rss_mb"] = None
            row.update(self.tag)
            self.samples.append(row)
            self.sink.append(row)

    def finish(self):
        self.stop_evt.set()
        self.join(timeout=2)


def pct(sorted_vals, p):
    return round(sorted_vals[min(len(sorted_vals) - 1, int(p * len(sorted_vals)))], 2) if sorted_vals else None


def classify(status):
    if status == 0:
        return "net_err"
    if 200 <= status < 300:
        return "ok"
    if status == 503:
        return "shed"
    if status >= 500:
        return "server_err"
    return "biz"


def run_phase(conc, duration, args):
    deadline = time.perf_counter() + duration
    out, out_lock = [], threading.Lock()

    def worker(widx):
        rnd = random.Random(args.seed * 1000 + widx)
        sess = requests.Session()
        local = []
        while time.perf_counter() < deadline:
            is_read = rnd.random() < args.read_ratio
            t0, ts, err = time.perf_counter(), time.time(), ""
            try:
                if is_read:
                    resp = sess.get(f"{BASE_URL}/api/products", timeout=args.timeout)
                else:
                    pid = args.hot_product or rnd.randint(1, 8)
                    resp = sess.post(f"{BASE_URL}/api/orders", timeout=args.timeout,
                                     headers={"Idempotency-Key": uuid.uuid4().hex},
                                     json={"customer_name": f"LT_load_{widx}", "customer_phone": "0988000111",
                                           "shipping_address": "Ha Noi - Load Test KT2",
                                           "items": [{"product_id": pid, "quantity": 1}]})
                status = resp.status_code
            except requests.RequestException as e:
                status, err = 0, type(e).__name__
            ms = (time.perf_counter() - t0) * 1000
            local.append((ts, "READ" if is_read else "WRITE", status, round(ms, 2), err))
        with out_lock:
            out.extend(local)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(conc)]
    t_start = time.perf_counter()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return out, time.perf_counter() - t_start


def summarize(label, level, rep, results, elapsed, samples, consistent, sold, dec):
    n = len(results)
    cls = [classify(r[2]) for r in results]
    ok_lat = sorted(r[3] for r, c in zip(results, cls) if c == "ok")
    rd = sorted(r[3] for r, c in zip(results, cls) if c == "ok" and r[1] == "READ")
    wr = sorted(r[3] for r, c in zip(results, cls) if c == "ok" and r[1] == "WRITE")
    cnt = {k: cls.count(k) for k in ("ok", "biz", "shed", "server_err", "net_err")}

    def avg(key, agg=statistics.mean):
        v = [s[key] for s in samples if s.get(key) is not None]
        return round(agg(v), 1) if v else None

    gen_cpu = avg("loadgen_cpu")
    return {
        "mode": label, "load_level": level, "rep": rep, "duration_s": round(elapsed, 2),
        "total_requests": n, "ok": cnt["ok"], "biz_4xx": cnt["biz"], "shed_503": cnt["shed"],
        "server_5xx": cnt["server_err"], "net_err": cnt["net_err"],
        "throughput_rps": round(cnt["ok"] / elapsed, 2) if elapsed else 0,
        "error_rate_pct": round(100 * (cnt["shed"] + cnt["server_err"] + cnt["net_err"]) / n, 2) if n else 0,
        "avg_ms": round(statistics.mean(ok_lat), 2) if ok_lat else None,
        "p50_ms": pct(ok_lat, 0.50), "p95_ms": pct(ok_lat, 0.95), "p99_ms": pct(ok_lat, 0.99),
        "read_p95_ms": pct(rd, 0.95), "write_p95_ms": pct(wr, 0.95),
        "server_cpu_pct": avg("server_cpu"), "server_cpu_max": avg("server_cpu", max),
        "mysqld_cpu_pct": avg("mysqld_cpu"), "mysqld_cpu_max": avg("mysqld_cpu", max),
        "loadgen_cpu_pct": gen_cpu, "sys_cpu_pct": avg("sys_cpu"), "sys_ram_pct": avg("sys_ram"),
        "server_rss_mb": avg("server_rss_mb"), "mysqld_rss_mb": avg("mysqld_rss_mb"),
        "loadgen_limited": bool(gen_cpu is not None and gen_cpu >= 90),
        "stock_consistent": consistent, "sold_units": sold, "stock_decrease": dec,
    }


def dump(run_dir, name, rows):
    if not rows:
        return
    with open(run_dir / name, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()), extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def run_benchmark(args, label, pool, cache):
    run_dir = RESULTS_DIR / f"{label}_{datetime.now():%Y%m%d_%H%M%S}"
    run_dir.mkdir(parents=True, exist_ok=True)
    server, mysqld = find_procs(args)
    health = requests.get(f"{BASE_URL}/health", timeout=5).json()
    meta = {
        "label": label, "started": datetime.now().isoformat(timespec="seconds"), "base_url": BASE_URL,
        "mode": {"pool": pool, "cache": cache}, "args": {**vars(args), "admin_token": "***" if args.admin_token else ""},
        "host": {"os": platform.platform(), "cpu": platform.processor(), "logical_cpus": psutil.cpu_count(),
                 "ram_gb": round(psutil.virtual_memory().total / 1e9, 1), "python": platform.python_version()},
        "mysql_version": health.get("mysql_version"), "server_pid": server.pid if server else None,
        "mysqld_found": bool(mysqld),
        "note": "Web/API, MySQL và công cụ đo cùng chạy trên MỘT máy: số liệu chỉ so sánh tương đối, "
                "không suy ra sức chịu tải của hệ thống thật.",
    }
    (run_dir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    print("=" * 78)
    print(f"ĐO TẢI | chế độ {label} (pool={pool}, cache={cache}) | {datetime.now():%H:%M:%S}")
    print(f"mức tải {args.levels} | {args.duration}s/mức | khởi động nóng {args.warmup}s | lặp {args.reps} lần | "
          f"đọc/ghi = {int(args.read_ratio * 100)}/{100 - int(args.read_ratio * 100)}"
          + (f" | ghi dồn vào SP{args.hot_product}" if args.hot_product else ""))
    if not mysqld:
        print("  (không thấy tiến trình mysqld trên máy này -> bỏ qua đo CPU của MySQL)")
    print("=" * 78)

    raw_rows, res_rows, summaries = [], [], []
    for level in args.levels:
        for rep in range(1, args.reps + 1):
            if not args.no_reset:
                reset_data()
            if args.warmup > 0:
                run_phase(level, args.warmup, args)
            sampler = Sampler(server, mysqld, res_rows)
            sampler.tag = {"mode": label, "load_level": level, "rep": rep}
            sampler.start()
            results, elapsed = run_phase(level, args.duration, args)
            sampler.finish()
            ok, sold, dec = consistency_check()
            for r in results:
                raw_rows.append({"timestamp": datetime.fromtimestamp(r[0]).isoformat(timespec="milliseconds"),
                                 "mode": label, "load_level": level, "rep": rep, "op": r[1], "status_code": r[2],
                                 "latency_ms": r[3], "error": r[4]})
            s = summarize(label, level, rep, results, elapsed, sampler.samples, ok, sold, dec)
            summaries.append(s)
            warn = " [CÔNG CỤ ĐO NGHẼN]" if s["loadgen_limited"] else ""
            warn += "" if ok else " [LỆCH TỒN KHO!]"
            print(f"  {level:>4} luồng, lần {rep}: {s['throughput_rps']:>8.1f} req/s | p95 {s['p95_ms']} ms | "
                  f"lỗi {s['error_rate_pct']}% (503:{s['shed_503']} 5xx:{s['server_5xx']} mạng:{s['net_err']} 4xx:{s['biz_4xx']}) | "
                  f"CPU web {s['server_cpu_pct']}% mysqld {s['mysqld_cpu_pct']}% đo {s['loadgen_cpu_pct']}%{warn}")
            time.sleep(1)

    dump(run_dir, "raw_requests.csv", raw_rows)
    dump(run_dir, "resources.csv", [{**r, "t": datetime.fromtimestamp(r["t"]).isoformat(timespec="milliseconds")} for r in res_rows])
    dump(run_dir, "summary.csv", summaries)
    if not args.no_reset:
        reset_data()
    print(f"[XONG] Dữ liệu gốc: {run_dir}")
    return run_dir


def parse():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--levels", default="1,5,20,50,100", help="các mức số luồng đồng thời, cách nhau bằng dấu phẩy")
    ap.add_argument("--duration", type=float, default=15, help="giây đo mỗi mức")
    ap.add_argument("--warmup", type=float, default=3, help="giây khởi động nóng (không tính)")
    ap.add_argument("--reps", type=int, default=3, help="số lần lặp mỗi mức")
    ap.add_argument("--read-ratio", type=float, default=0.8, help="tỷ lệ đọc (còn lại là ghi)")
    ap.add_argument("--hot-product", type=int, default=0, help="nếu >0, mọi đơn ghi chỉ mua sản phẩm này")
    ap.add_argument("--timeout", type=float, default=10)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--matrix", action="store_true", help="đo lần lượt 4 chế độ (cần quyền quản trị)")
    ap.add_argument("--set-mode", choices=["baseline", "pool", "cache", "both"], help="đổi chế độ trước khi đo")
    ap.add_argument("--admin-token", default=os.getenv("ADMIN_TOKEN", ""))
    ap.add_argument("--no-reset", action="store_true", help="không đặt lại dữ liệu (không khuyến nghị)")
    a = ap.parse_args()
    a.levels = [int(x) for x in a.levels.split(",") if x.strip()]
    return a


def main():
    args = parse()
    try:
        requests.get(f"{BASE_URL}/health", timeout=5).raise_for_status()
        if not args.no_reset:
            reset_data()
    except Exception as e:  # noqa: BLE001
        sys.exit(f"[LỖI] Chưa sẵn sàng: Web/API ({BASE_URL}) hoặc MySQL/tài khoản ecom_ops. Chi tiết: {e}")

    original = get_mode()
    try:
        if args.matrix:
            for label, pool, cache in MATRIX:
                set_mode(args, pool, cache)
                run_benchmark(args, label, pool, cache)
        else:
            if args.set_mode:
                m = {"baseline": (False, False), "pool": (True, False), "cache": (False, True), "both": (True, True)}[args.set_mode]
                set_mode(args, *m)
            m = get_mode()
            run_benchmark(args, MODE_NAMES[(m["pool"], m["cache"])], m["pool"], m["cache"])
    finally:
        if args.matrix or args.set_mode:
            try:
                set_mode(args, original["pool"], original["cache"])
            except SystemExit:
                pass
    print("\nBước tiếp theo:  python analyze_results.py")


if __name__ == "__main__":
    main()
