import argparse
import csv
import json
import statistics
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

SAT_GAIN = 0.10
LAT_JUMP = 2.0
ERR_LIMIT = 1.0
ORDER = ["BASELINE", "POOL_ONLY", "CACHE_ONLY", "POOL_CACHE"]
VI = {"BASELINE": "Gốc (không Pool, không Cache)", "POOL_ONLY": "Chỉ Connection Pool",
      "CACHE_ONLY": "Chỉ Cache", "POOL_CACHE": "Pool + Cache"}
COLOR = {"BASELINE": "#ef4444", "POOL_ONLY": "#f59e0b", "CACHE_ONLY": "#3b82f6", "POOL_CACHE": "#16a34a"}
NUM = ["throughput_rps", "avg_ms", "p50_ms", "p95_ms", "p99_ms", "read_p95_ms", "write_p95_ms", "error_rate_pct",
       "server_cpu_pct", "mysqld_cpu_pct", "loadgen_cpu_pct", "sys_cpu_pct", "ok", "biz_4xx", "shed_503",
       "server_5xx", "net_err", "total_requests"]


def f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def load_latest(root: Path):
    runs = {}
    for d in sorted(root.glob("*_*")):
        if (d / "summary.csv").exists() and (d / "meta.json").exists():
            label = json.loads((d / "meta.json").read_text(encoding="utf-8"))["label"]
            runs[label] = d
    data, metas = {}, {}
    for label, d in runs.items():
        rows = list(csv.DictReader(open(d / "summary.csv", encoding="utf-8-sig")))
        by = {}
        for r in rows:
            by.setdefault(int(r["load_level"]), []).append(r)
        data[label] = by
        metas[label] = json.loads((d / "meta.json").read_text(encoding="utf-8"))
        metas[label]["dir"] = d.name
    return data, metas


def agg(rows):
    out = {"n": len(rows)}
    for k in NUM:
        v = [f(r.get(k)) for r in rows if f(r.get(k)) is not None]
        out[k] = statistics.mean(v) if v else None
        out[k + "_sd"] = statistics.stdev(v) if len(v) > 1 else 0.0
    out["consistent"] = all(r["stock_consistent"] == "True" for r in rows)
    out["loadgen_limited"] = any(r["loadgen_limited"] == "True" for r in rows)
    return out


def knee(table):
    lv = sorted(table)
    res = {"peak_rps": max(table[l]["throughput_rps"] or 0 for l in lv), "sat": None, "lat": None, "err": None}
    res["peak_at"] = [l for l in lv if (table[l]["throughput_rps"] or 0) == res["peak_rps"]][0]
    for a, b in zip(lv, lv[1:]):
        ta, tb = table[a]["throughput_rps"] or 0, table[b]["throughput_rps"] or 0
        if res["sat"] is None and ta > 0 and (tb - ta) / ta < SAT_GAIN:
            res["sat"] = (a, b, ta, tb)
        pa, pb = table[a]["p95_ms"], table[b]["p95_ms"]
        if res["lat"] is None and pa and pb and pb / pa > LAT_JUMP:
            res["lat"] = (a, b, pa, pb)
    for l in lv:
        if res["err"] is None and (table[l]["error_rate_pct"] or 0) > ERR_LIMIT:
            res["err"] = (l, table[l]["error_rate_pct"])
    return res


def fmt(x, nd=1):
    return "—" if x is None else f"{x:.{nd}f}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=str(Path(__file__).parent / "results"))
    root = Path(ap.parse_args().dir)
    data, metas = load_latest(root)
    if not data:
        raise SystemExit("[LỖI] Chưa có dữ liệu. Chạy load_test.py trước (khuyến nghị: --matrix).")
    out = root / "analysis"
    out.mkdir(exist_ok=True)
    modes = [m for m in ORDER if m in data]
    T = {m: {lv: agg(rows) for lv, rows in data[m].items()} for m in modes}
    levels = sorted({lv for m in modes for lv in T[m]})


    with open(out / "comparison.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(["mode", "concurrency", "reps"] + [x for k in NUM for x in (k, k + "_sd")])
        for m in modes:
            for lv in sorted(T[m]):
                a = T[m][lv]
                w.writerow([m, lv, a["n"]] + [round(a[x], 2) if a[x] is not None else "" for k in NUM for x in (k, k + "_sd")])


    md = ["# Kết quả đo tải KT2 (tổng hợp từ dữ liệu gốc)", "",
          "Nguồn: " + "; ".join(f"`{metas[m]['dir']}`" for m in modes), ""]
    h = metas[modes[0]]["host"]
    md += [f"Máy đo: {h['os']}, {h['logical_cpus']} CPU logic, {h['ram_gb']} GB RAM, Python {h['python']}, MySQL {metas[modes[0]].get('mysql_version')}.",
           "Web/API, MySQL và công cụ đo cùng chạy trên một máy -> **chỉ so sánh tương đối giữa các chế độ**, "
           "không suy ra sức chịu tải của hệ thống thật.", ""]
    md += ["## 1. Thông lượng (req/s, thành công) — trung bình ± độ lệch chuẩn giữa các lần lặp", "",
           "| Số luồng | " + " | ".join(VI[m] for m in modes) + " |", "|---|" + "---|" * len(modes)]
    for lv in levels:
        md.append(f"| {lv} | " + " | ".join(f"{fmt(T[m][lv]['throughput_rps'])} ± {fmt(T[m][lv]['throughput_rps_sd'])}" if lv in T[m] else "—" for m in modes) + " |")
    md += ["", "## 2. Độ trễ p95 (ms) — chỉ tính request thành công", "",
           "| Số luồng | " + " | ".join(VI[m] for m in modes) + " |", "|---|" + "---|" * len(modes)]
    for lv in levels:
        md.append(f"| {lv} | " + " | ".join(f"{fmt(T[m][lv]['p95_ms'])} ± {fmt(T[m][lv]['p95_ms_sd'])}" if lv in T[m] else "—" for m in modes) + " |")
    md += ["", "## 3. Độ trễ p95 riêng đọc / ghi (ms)", "",
           "| Số luồng | " + " | ".join(f"{VI[m]} (đọc / ghi)" for m in modes) + " |", "|---|" + "---|" * len(modes)]
    for lv in levels:
        md.append(f"| {lv} | " + " | ".join(f"{fmt(T[m][lv]['read_p95_ms'])} / {fmt(T[m][lv]['write_p95_ms'])}" if lv in T[m] else "—" for m in modes) + " |")
    md += ["", "## 4. Tỷ lệ lỗi (%) = (503 + 5xx + lỗi mạng/timeout) / tổng request; 409/400 là lỗi nghiệp vụ, tính riêng", "",
           "| Số luồng | " + " | ".join(VI[m] for m in modes) + " |", "|---|" + "---|" * len(modes)]
    for lv in levels:
        md.append(f"| {lv} | " + " | ".join(fmt(T[m][lv]["error_rate_pct"], 2) if lv in T[m] else "—" for m in modes) + " |")
    md += ["", "## 5. CPU theo tiến trình (% của MỘT lõi; > 100% nghĩa là dùng nhiều lõi) — web / mysqld / công cụ đo", "",
           "| Số luồng | " + " | ".join(VI[m] for m in modes) + " |", "|---|" + "---|" * len(modes)]
    for lv in levels:
        md.append(f"| {lv} | " + " | ".join(f"{fmt(T[m][lv]['server_cpu_pct'], 0)} / {fmt(T[m][lv]['mysqld_cpu_pct'], 0)} / {fmt(T[m][lv]['loadgen_cpu_pct'], 0)}" if lv in T[m] else "—" for m in modes) + " |")

    if "BASELINE" in T and "POOL_CACHE" in T:
        md += ["", "## 6. So sánh trước/sau cải tiến (Gốc → Pool + Cache), cùng điều kiện", "",
               "| Số luồng | Thông lượng trước | sau | Δ% | p95 trước (ms) | sau (ms) | Δ% |", "|---|---|---|---|---|---|---|"]
        for lv in levels:
            if lv in T["BASELINE"] and lv in T["POOL_CACHE"]:
                b, a = T["BASELINE"][lv], T["POOL_CACHE"][lv]
                dt = 100 * (a["throughput_rps"] - b["throughput_rps"]) / b["throughput_rps"] if b["throughput_rps"] else None
                dp = 100 * (a["p95_ms"] - b["p95_ms"]) / b["p95_ms"] if b["p95_ms"] and a["p95_ms"] else None
                md.append(f"| {lv} | {fmt(b['throughput_rps'])} | {fmt(a['throughput_rps'])} | {fmt(dt, 0)}% | {fmt(b['p95_ms'])} | {fmt(a['p95_ms'])} | {fmt(dp, 0)}% |")
        md += ["", "Cột Pool-only / Cache-only ở các bảng trên cho biết cải tiến nào đóng góp bao nhiêu (đo riêng từng yếu tố).", ""]

    warn = []
    for m in modes:
        for lv, a in sorted(T[m].items()):
            if a["n"] < 3:
                warn.append(f"{m}@{lv}: chỉ {a['n']} lần lặp (< 3) — chưa đủ để nói về biến thiên.")
            if not a["consistent"]:
                warn.append(f"{m}@{lv}: **tồn kho lệch** giữa số bán và số giảm — kiểm tra lỗi ghi!")
            if a["loadgen_limited"]:
                warn.append(f"{m}@{lv}: công cụ đo dùng ≥ 90% một lõi — kết quả có thể bị chính công cụ đo giới hạn.")
            if (a["net_err"] or 0) > 0:
                warn.append(f"{m}@{lv}: có lỗi mạng/timeout (trung bình {a['net_err']:.0f} request/lần đo).")
    md += ["## 7. Cảnh báo về độ tin cậy của phép đo", ""] + ([f"- {w}" for w in warn] if warn else ["- Không có cảnh báo."])
    (out / "comparison.md").write_text("\n".join(md) + "\n", encoding="utf-8")


    kn = ["# Điểm bão hòa / suy giảm theo số liệu (KT2)", "",
          f"Quy tắc: bão hòa khi thông lượng tăng < {int(SAT_GAIN * 100)}% giữa hai mức liên tiếp; "
          f"suy giảm độ trễ khi p95 tăng > {LAT_JUMP:g} lần; suy giảm lỗi khi lỗi > {ERR_LIMIT:g}%.", ""]
    for m in modes:
        k = knee(T[m])
        kn.append(f"## {VI[m]}")
        kn.append(f"- Thông lượng đỉnh: **{k['peak_rps']:.1f} req/s** tại {k['peak_at']} luồng.")
        if k["sat"]:
            a, b, ta, tb = k["sat"]
            kn.append(f"- **Bão hòa thông lượng**: từ {a} lên {b} luồng chỉ đổi {ta:.1f} → {tb:.1f} req/s "
                      f"({100 * (tb - ta) / ta:+.0f}%). Từ đây thêm luồng chỉ làm tăng hàng đợi (độ trễ ≈ số luồng ÷ thông lượng).")
        else:
            kn.append("- Chưa thấy bão hòa trong các mức đã đo — cần thêm mức tải cao hơn.")
        kn.append("- Suy giảm độ trễ: " + (f"p95 nhảy {k['lat'][2]:.0f} → {k['lat'][3]:.0f} ms khi tăng {k['lat'][0]} → {k['lat'][1]} luồng." if k["lat"] else "chưa vượt ngưỡng."))
        kn.append("- Suy giảm lỗi: " + (f"lỗi {k['err'][1]:.1f}% tại {k['err'][0]} luồng." if k["err"] else "không mức nào vượt ngưỡng."))
        top = max(T[m])
        a = T[m][top]
        kn.append(f"- Tại mức {top} luồng, CPU (% của 1 lõi): web **{fmt(a['server_cpu_pct'], 0)}**, mysqld **{fmt(a['mysqld_cpu_pct'], 0)}**, "
                  f"công cụ đo **{fmt(a['loadgen_cpu_pct'], 0)}**; hệ thống {fmt(a['sys_cpu_pct'], 0)}% tổng.")
        kn.append("")
    kn += ["## Cách đọc kết quả", "",
           "- Thông lượng phẳng nhưng độ trễ tăng tuyến tính theo số luồng = hệ thống đã bão hòa ở một tài nguyên nào đó và request xếp hàng.",
           "- Tiến trình có CPU gần 100% của một lõi (đặc biệt tiến trình Python) là **ứng viên** nút thắt; "
           "muốn kết luận phải thay đổi MỘT yếu tố rồi đo lại (đó chính là bước 'cải tiến trước/sau').",
           "- Máy chỉ có ít lõi và cả 3 thành phần dùng chung -> kết luận chỉ mang tính định tính cho mô hình thử nghiệm."]
    (out / "knee_analysis.md").write_text("\n".join(kn) + "\n", encoding="utf-8")


    fig, ax = plt.subplots(2, 3, figsize=(18, 9.5))
    panels = [("throughput_rps", "Thông lượng (req/s) — cao hơn là tốt"), ("p95_ms", "Độ trễ p95 (ms) — thấp hơn là tốt"),
              ("error_rate_pct", "Tỷ lệ lỗi (%)"), ("server_cpu_pct", "CPU máy chủ Web/API (% của 1 lõi)"),
              ("mysqld_cpu_pct", "CPU mysqld (% của 1 lõi)"), ("write_p95_ms", "Độ trễ p95 của thao tác GHI (ms)")]
    for axx, (key, title) in zip(ax.flat, panels):
        for m in modes:
            lv = sorted(T[m])
            y = [T[m][l][key] or 0 for l in lv]
            e = [T[m][l][key + "_sd"] or 0 for l in lv]
            axx.errorbar(lv, y, yerr=e, marker="o", capsize=3, label=VI[m], color=COLOR[m])
        axx.set_title(title)
        axx.set_xlabel("Số luồng đồng thời")
        axx.set_xscale("symlog", linthresh=1)
        axx.set_xticks(levels)
        axx.set_xticklabels([str(l) for l in levels])
        axx.grid(alpha=.3)
    ax[0][0].legend(fontsize=9, loc="center right")
    fig.suptitle("Đo tải API thương mại điện tử — trung bình ± độ lệch chuẩn giữa các lần lặp (một máy, chỉ so sánh tương đối)")
    fig.tight_layout()
    fig.savefig(out / "benchmark_chart.png", dpi=140)
    print(f"[XONG] {out / 'comparison.md'}\n[XONG] {out / 'knee_analysis.md'}\n[XONG] {out / 'benchmark_chart.png'}")


if __name__ == "__main__":
    main()
