# ĐỀ TÀI 07: THIẾT KẾ HẠ TẦNG CNTT CHO HỆ THỐNG THƯƠNG MẠI ĐIỆN TỬ

Lớp **RIPT1304-20261-02** · Nhóm **8** · Môi trường: Windows 10/11 64-bit

## 1. Thông tin nhóm & phân công (mô hình 3 người)

| Vai trò | Họ tên | MSSV | Kiểm thử phụ trách | Sản phẩm kỹ thuật |
|---|---|---|---|---|
| **TV1** | Vũ Duy Khánh | B24DCCC165 | KT1| Kiến trúc, Web/API, giao diện, sơ đồ kiến trúc (`TV1/`, `docs/`) |
| **TV2** | Trần Tiến Đạt | B24DCCC061 | KT3 | CSDL, phân quyền, sao lưu/phục hồi (`TV2/`) |
| **TV3** | Nguyễn Văn Hiệp | B24DCCC111 | KT2| Công cụ đo tải, phân tích, kiểm thử API (`TV3/`, `tests/`) |

## 2. Cấu trúc thư mục

```
README.md
docs/
  01_kien_truc.svg / .png          sơ đồ kiến trúc 3 tầng (hình vẽ thiết kế, không chứa số liệu đo)
TV1/                               tầng Web/API
  app.py  config.py  requirements.txt  templates/index.html
TV2/                               tầng dữ liệu, bảo mật, sao lưu
  init_db.sql  permissions.sql  reset_test_data.sql
  backup_db.bat  restore_db.bat  schedule_backup.bat  kt3_backup_restore_test.py
  backups/                         (tự tạo) bản sao lưu .sql + .sha256 + backup_history.log
TV3/                               đo tải và phân tích
  load_test.py  analyze_results.py
  results/                         (tự tạo) dữ liệu đo gốc + analysis/
tests/run_api_tests.py             kiểm thử API tự động (KT1 và các ca đồng thời/bảo mật)
evidence/                          (tự tạo) bằng chứng kiểm thử có dấu thời gian
```

## 3. Kiến trúc 3 tầng

Sơ đồ chi tiết: `docs/01_kien_truc.png`.

| Tầng | Công nghệ | Địa chỉ (demo) | Vị trí thật đề xuất |
|---|---|---|---|
| 1. Trình bày | HTML/CSS/JS (`templates/index.html`) | trình duyệt, do Flask phục vụ | CDN / Object Storage |
| 2. Ứng dụng | Python, Flask, waitress | `127.0.0.1:5000` | VM / Auto Scaling trong subnet riêng |
| 3. Dữ liệu | MySQL 8.0, CSDL `ecommerce_db` (3 bảng: `products`, `orders`, `order_items`) | `127.0.0.1:3306` | Managed DB trong subnet riêng |

Hai cải tiến hiệu năng ở tầng ứng dụng, bật/tắt độc lập để đo riêng từng tác động:
**Connection Pool** (có hàng chờ, quá tải trả 503) và **Cache danh mục sản phẩm** trong RAM (TTL 10 giây, hủy khi có đơn mới).

Tài khoản CSDL theo nguyên tắc đặc quyền tối thiểu:

| Tài khoản | Dùng để | Quyền |
|---|---|---|
| `ecom_app` | API | SELECT; INSERT đơn; UPDATE chỉ cột `stock` |
| `ecom_backup` | Sao lưu | SELECT, LOCK TABLES, SHOW VIEW, TRIGGER |
| `ecom_restore` | Phục hồi | toàn quyền, chỉ trên `ecommerce_db` |
| `ecom_ops` | Đặt lại dữ liệu thử, kiểm thử | SELECT, INSERT, UPDATE, DELETE |

Mật khẩu trong `permissions.sql` chỉ là mật khẩu demo.

## 4. Cài đặt và chạy (Windows)

**Yêu cầu:** Python 3.10+ (đã thử với 3.12), MySQL Server 8.0+, MySQL Workbench (hoặc `mysql` có trong PATH).

**Bước 1 — Nạp CSDL.** Đăng nhập `root`, chạy **lần lượt** `TV2\init_db.sql` rồi `TV2\permissions.sql`
(Workbench: File → Open SQL Script → bấm biểu tượng tia chớp; hoặc cmd:
`mysql -u root -p --default-character-set=utf8mb4 < TV2\init_db.sql`).
Cảnh báo: `init_db.sql` xóa và tạo lại 3 bảng; `permissions.sql` tạo lại 4 tài khoản `ecom_*`.
Nếu máy đã có CSDL/tài khoản trùng tên, đổi tên trước khi chạy (xem mục *Trùng tên* bên dưới).

**Bước 2 — Cài thư viện.**
```cmd
pip install -r TV1\requirements.txt
```

**Bước 3 — Chạy Web/API** (giữ cửa sổ này mở khi kiểm thử):
```cmd
cd TV1
python app.py
```
Mở `http://127.0.0.1:5000`; kiểm tra `http://127.0.0.1:5000/health` phải báo `"status":"UP"`.
Cho máy khác trong LAN truy cập: `set APP_HOST=0.0.0.0` trước khi chạy và mở cổng 5000 trong Windows Firewall.

**Biến môi trường** (đặt bằng `set TÊN=giá_trị` trong cmd trước khi chạy; không cần sửa mã):

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `DB_HOST`, `DB_PORT`, `DB_NAME` | `127.0.0.1`, `3306`, `ecommerce_db` | nơi và tên CSDL |
| `DB_USER`, `DB_PASSWORD` | `ecom_app`, (mật khẩu demo) | tài khoản API |
| `APP_HOST`, `APP_PORT` | `127.0.0.1`, `5000` | địa chỉ lắng nghe |
| `ENABLE_POOL`, `ENABLE_CACHE` | `false` | bật Pool / Cache khi khởi động |
| `POOL_SIZE`, `POOL_WAIT_SECONDS` | `16`, `5` | cỡ pool (tối đa 32), thời gian chờ kết nối |
| `CACHE_TTL_SECONDS`, `SERVER_THREADS` | `10`, `32` | thời hạn cache, số luồng waitress |
| `ADMIN_TOKEN` | (trống) | nếu đặt, endpoint quản trị cần header `X-Admin-Token` |

**API:** `GET /api/products` · `POST /api/orders` (header `Idempotency-Key` khuyến nghị) · `GET /api/orders` (đã che số điện thoại) · `GET|POST /api/mode` · `GET /health` · `GET /health/live` · `GET /metrics`.
`POST /api/mode` và `/metrics` chỉ dùng được từ chính máy chủ (hoặc có `X-Admin-Token`).

**Trùng tên với dự án cũ.** Muốn dùng tên CSDL khác (ví dụ `ecommerce_de07`): thay `ecommerce_db` trong 3 file `TV2\init_db.sql`, `TV2\permissions.sql`, `TV2\reset_test_data.sql` (sửa bằng VS Code/Notepad++, giữ UTF-8), rồi trong **mỗi cửa sổ cmd** chạy `set DB_NAME=ecommerce_de07` trước khi chạy app, test và các `.bat`.

**Workbench báo lỗi 1175 (Safe Updates):** các file SQL đã dùng `WHERE id > 0` nên không cần tắt tùy chọn này.

## 5. Cách chạy kiểm thử và nơi lưu kết quả

Mở cmd ở thư mục gốc của dự án; Web/API (bước 3) phải đang chạy. Ảnh chụp các bước thủ công do nhóm tự lưu cùng với thư mục `evidence\`.

| Kiểm thử | Phụ trách | Lệnh | Kết quả lưu ở |
|---|---|---|---|
| **KT1** Đọc danh mục, ghi đơn | TV1, TV2 | `python tests\run_api_tests.py` (+ thao tác thủ công trên giao diện, chụp ảnh) | `evidence\api_tests_<thời gian>.md` |
| **KT2** Tăng tải, tìm điểm bão hòa, so sánh trước/sau | TV1, TV3 | `cd TV3` → `python load_test.py --matrix` → `python analyze_results.py` | `TV3\results\<CHẾ_ĐỘ>_<thời gian>\` và `TV3\results\analysis\` |
| **KT3** Sao lưu, mất dữ liệu, phục hồi | TV2, TV3 | `python TV2\kt3_backup_restore_test.py` (+ quy trình thủ công bên dưới) | `evidence\kt3_<thời gian>.md`, `TV2\backups\` |

### KT1
Thủ công: (1) mở trang chủ, chụp danh mục; (2) đặt một đơn (số điện thoại ví dụ `0912345678`), chụp thông báo và tồn kho giảm; (3) trong MySQL chạy `SELECT * FROM ecommerce_db.orders ORDER BY id DESC LIMIT 1;` và chụp; (4) chụp `/health`.
Tự động: kết quả cuối phải là `Tổng: 11/11 đạt`.

### KT2
```cmd
cd TV3
python load_test.py --matrix --levels 1,10,50 --duration 5 --reps 2   (chạy thử nhanh, vài phút)
python load_test.py --matrix                                          (đo thật, khoảng 20–30 phút, để máy yên)
python analyze_results.py
```
Mặc định: 1/5/20/50/100 luồng, 15 giây/mức, khởi động nóng 3 giây, lặp 3 lần, đọc/ghi 80/20, đặt lại dữ liệu trước mỗi lần đo. Máy nhiều lõi nên thêm mức nhỏ: `--levels 1,2,4,8,16,32,64,128`.
`--matrix` đo lần lượt 4 chế độ: Gốc, chỉ Pool, chỉ Cache, Pool+Cache.
Tranh chấp hàng tồn kho: `python load_test.py --set-mode both --hot-product 1`.
Đầu ra trong `TV3\results\analysis\`: `comparison.md` (đọc mục 7 "cảnh báo độ tin cậy" trước), `knee_analysis.md` (điểm bão hòa), `benchmark_chart.png`. Dữ liệu gốc từng request, tài nguyên và `meta.json` nằm trong từng thư mục `TV3\results\<CHẾ_ĐỘ>_<thời gian>\`.
Lỗi `Không đổi được chế độ`: chạy lệnh trên chính máy đang chạy `app.py`.

### KT3
Tự động: tạo đơn mốc → sao lưu → xóa đơn → phục hồi → đối chiếu mã băm; kết quả cuối phải là `ĐẠT`.
Thủ công (để quay video):
1. Đặt một đơn có tên khách đặc trưng (ví dụ `Khach KT3`).
2. `TV2\backup_db.bat` → có `.sql` và `.sha256` trong `TV2\backups\`, dòng `SUCCESS` trong `backup_history.log`.
3. Giả lập sự cố:
   `mysql -u ecom_ops -pOps@2026! ecommerce_db -e "DELETE FROM order_items WHERE id > 0; DELETE FROM orders WHERE id > 0;"` → Web hiển thị rỗng.
4. `TV2\restore_db.bat TV2\backups\ecommerce_db_<thời gian>.sql`, gõ `YES` → đơn xuất hiện lại.
5. Lịch tự động (cmd chạy bằng Administrator): `TV2\schedule_backup.bat` (hằng ngày 02:00) hoặc `TV2\schedule_backup.bat HOURLY`; chụp `schtasks /Query /TN EcomBackup`.

## 6. Hạn chế

* Web/API, MySQL và công cụ đo cùng chạy trên **một máy** qua loopback: không có độ trễ mạng thật, không chịu lỗi phần cứng. Số liệu đo chỉ để **so sánh tương đối** trước/sau cải tiến, không suy ra sức chịu tải của hệ thống thật. Công cụ đo viết bằng Python nên có thể tự giới hạn kết quả (xem cột `loadgen_cpu_pct`).
* Cache nằm trong RAM của một tiến trình nên không chia sẻ giữa nhiều node (cần Redis); dữ liệu cache có thể lệch tối đa bằng TTL.
* Sao lưu lưu cùng máy, không chống được hỏng ổ đĩa; dữ liệu phát sinh sau lần sao lưu cuối sẽ mất (RPO bằng khoảng cách giữa hai lần sao lưu).
* Chỉ dùng HTTP (chưa TLS), CSP còn `unsafe-inline`, mật khẩu mẫu nằm trong tệp, chưa có giới hạn tốc độ và cảnh báo tự động: là hướng cải thiện chưa thực hiện.
* `/api/products` trả toàn bộ danh mục, chưa phân trang (ảnh hưởng băng thông khi danh mục lớn).
* Thêm Web server **không** khắc phục được mọi quá tải: nếu nút thắt ở tầng dữ liệu (tranh chấp ghi một hàng tồn kho, cạn kết nối, I/O) thì thêm node Web chỉ làm DB quá tải nhanh hơn. Phải đo để xác định nút thắt trước khi chọn giải pháp.

## 7. Tham khảo (công cụ và thư viện)

| Công cụ / thư viện | Phiên bản | Dùng cho |
|---|---|---|
| Python | 3.10+ | ngôn ngữ chính |
| Flask | 3.0.3 | khung Web/API |
| waitress | 3.0.2 | máy chủ WSGI |
| mysql-connector-python | 9.0.0 | kết nối MySQL, connection pool |
| requests | 2.32.3 | công cụ đo tải, kiểm thử API |
| psutil | 6.0.0 | đo CPU/RAM theo tiến trình |
| matplotlib | 3.9.2 | biểu đồ kết quả đo |
| MySQL Server / mysqldump / MySQL Workbench | 8.0+ | CSDL, sao lưu, quản trị |
| Windows Task Scheduler (`schtasks`), PowerShell, `certutil` | có sẵn trong Windows | lịch sao lưu, lấy thời gian, mã băm SHA-256 |

Tài liệu: Flask (https://flask.palletsprojects.com), waitress (https://docs.pylonsproject.org/projects/waitress), MySQL 8.0 Reference Manual (https://dev.mysql.com/doc/refman/8.0/en/), MySQL Connector/Python (https://dev.mysql.com/doc/connector-python/en/).
