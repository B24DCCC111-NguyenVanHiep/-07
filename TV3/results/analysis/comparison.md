# Kết quả đo tải KT2 (tổng hợp từ dữ liệu gốc)

Nguồn: `BASELINE_20261220_041514`; `POOL_ONLY_20261220_042004`; `CACHE_ONLY_20261220_042455`; `POOL_CACHE_20261220_042944`

Máy đo: macOS-26.6.2-arm64-arm-64bit-Mach-O, 8 CPU logic, 8.6 GB RAM, Python 3.13.2, MySQL 9.3.0.
Web/API, MySQL và công cụ đo cùng chạy trên một máy -> **chỉ so sánh tương đối giữa các chế độ**, không suy ra sức chịu tải của hệ thống thật.

## 1. Thông lượng (req/s, thành công) — trung bình ± độ lệch chuẩn giữa các lần lặp

| Số luồng | Gốc (không Pool, không Cache) | Chỉ Connection Pool | Chỉ Cache | Pool + Cache |
|---|---|---|---|---|
| 1 | 89.2 ± 2.3 | 295.8 ± 1.1 | 210.5 ± 3.5 | 440.9 ± 28.7 |
| 5 | 402.5 ± 16.6 | 537.4 ± 101.7 | 613.1 ± 48.4 | 975.3 ± 37.2 |
| 20 | 322.0 ± 24.8 | 506.4 ± 23.4 | 571.3 ± 32.8 | 953.7 ± 19.6 |
| 50 | 282.9 ± 12.9 | 301.8 ± 16.6 | 483.4 ± 47.2 | 426.0 ± 191.6 |
| 100 | 253.2 ± 25.8 | 207.8 ± 85.2 | 323.5 ± 43.6 | 287.8 ± 11.0 |

## 2. Độ trễ p95 (ms) — chỉ tính request thành công

| Số luồng | Gốc (không Pool, không Cache) | Chỉ Connection Pool | Chỉ Cache | Pool + Cache |
|---|---|---|---|---|
| 1 | 16.3 ± 0.7 | 6.0 ± 0.0 | 14.0 ± 0.3 | 5.6 ± 0.2 |
| 5 | 17.8 ± 1.5 | 18.3 ± 3.6 | 18.9 ± 2.2 | 10.7 ± 0.4 |
| 20 | 109.4 ± 11.3 | 72.6 ± 4.8 | 78.0 ± 6.6 | 41.6 ± 1.5 |
| 50 | 317.6 ± 42.6 | 355.4 ± 41.0 | 283.4 ± 99.3 | 398.0 ± 209.9 |
| 100 | 713.4 ± 43.8 | 1252.5 ± 842.3 | 760.1 ± 155.9 | 857.1 ± 66.0 |

## 3. Độ trễ p95 riêng đọc / ghi (ms)

| Số luồng | Gốc (không Pool, không Cache) (đọc / ghi) | Chỉ Connection Pool (đọc / ghi) | Chỉ Cache (đọc / ghi) | Pool + Cache (đọc / ghi) |
|---|---|---|---|---|
| 1 | 13.2 / 19.3 | 3.3 / 6.8 | 10.3 / 15.7 | 3.0 / 7.0 |
| 5 | 15.3 / 20.6 | 15.8 / 25.2 | 16.8 / 24.2 | 7.0 / 14.5 |
| 20 | 92.6 / 137.9 | 67.9 / 87.1 | 78.0 / 78.3 | 41.8 / 40.2 |
| 50 | 278.6 / 402.1 | 351.3 / 370.5 | 291.0 / 255.1 | 413.1 / 313.0 |
| 100 | 687.4 / 795.0 | 1242.2 / 1419.8 | 758.5 / 841.1 | 920.8 / 788.6 |

## 4. Tỷ lệ lỗi (%) = (503 + 5xx + lỗi mạng/timeout) / tổng request; 409/400 là lỗi nghiệp vụ, tính riêng

| Số luồng | Gốc (không Pool, không Cache) | Chỉ Connection Pool | Chỉ Cache | Pool + Cache |
|---|---|---|---|---|
| 1 | 0.00 | 0.00 | 0.00 | 0.00 |
| 5 | 0.00 | 0.00 | 0.00 | 0.00 |
| 20 | 0.00 | 0.00 | 0.00 | 0.00 |
| 50 | 0.00 | 0.00 | 0.00 | 0.00 |
| 100 | 0.00 | 0.00 | 0.00 | 0.00 |

## 5. CPU theo tiến trình (% của MỘT lõi; > 100% nghĩa là dùng nhiều lõi) — web / mysqld / công cụ đo

| Số luồng | Gốc (không Pool, không Cache) | Chỉ Connection Pool | Chỉ Cache | Pool + Cache |
|---|---|---|---|---|
| 1 | 32 / — / 9 | 33 / — / 19 | 29 / — / 15 | 33 / — / 29 |
| 5 | 175 / — / 40 | 118 / — / 54 | 103 / — / 50 | 105 / — / 77 |
| 20 | 183 / — / 40 | 127 / — / 48 | 125 / — / 62 | 123 / — / 75 |
| 50 | 171 / — / 36 | 122 / — / 27 | 128 / — / 47 | 119 / — / 33 |
| 100 | 162 / — / 30 | 115 / — / 19 | 118 / — / 31 | 112 / — / 24 |

## 6. So sánh trước/sau cải tiến (Gốc → Pool + Cache), cùng điều kiện

| Số luồng | Thông lượng trước | sau | Δ% | p95 trước (ms) | sau (ms) | Δ% |
|---|---|---|---|---|---|---|
| 1 | 89.2 | 440.9 | 394% | 16.3 | 5.6 | -66% |
| 5 | 402.5 | 975.3 | 142% | 17.8 | 10.7 | -40% |
| 20 | 322.0 | 953.7 | 196% | 109.4 | 41.6 | -62% |
| 50 | 282.9 | 426.0 | 51% | 317.6 | 398.0 | 25% |
| 100 | 253.2 | 287.8 | 14% | 713.4 | 857.1 | 20% |

Cột Pool-only / Cache-only ở các bảng trên cho biết cải tiến nào đóng góp bao nhiêu (đo riêng từng yếu tố).

## 7. Cảnh báo về độ tin cậy của phép đo

- Không có cảnh báo.
