# Điểm bão hòa / suy giảm theo số liệu (KT2)

Quy tắc: bão hòa khi thông lượng tăng < 10% giữa hai mức liên tiếp; suy giảm độ trễ khi p95 tăng > 2 lần; suy giảm lỗi khi lỗi > 1%.

## Gốc (không Pool, không Cache)
- Thông lượng đỉnh: **402.5 req/s** tại 5 luồng.
- **Bão hòa thông lượng**: từ 5 lên 20 luồng chỉ đổi 402.5 → 322.0 req/s (-20%). Từ đây thêm luồng chỉ làm tăng hàng đợi (độ trễ ≈ số luồng ÷ thông lượng).
- Suy giảm độ trễ: p95 nhảy 18 → 109 ms khi tăng 5 → 20 luồng.
- Suy giảm lỗi: không mức nào vượt ngưỡng.
- Tại mức 100 luồng, CPU (% của 1 lõi): web **162**, mysqld **—**, công cụ đo **30**; hệ thống 60% tổng.

## Chỉ Connection Pool
- Thông lượng đỉnh: **537.4 req/s** tại 5 luồng.
- **Bão hòa thông lượng**: từ 5 lên 20 luồng chỉ đổi 537.4 → 506.4 req/s (-6%). Từ đây thêm luồng chỉ làm tăng hàng đợi (độ trễ ≈ số luồng ÷ thông lượng).
- Suy giảm độ trễ: p95 nhảy 6 → 18 ms khi tăng 1 → 5 luồng.
- Suy giảm lỗi: không mức nào vượt ngưỡng.
- Tại mức 100 luồng, CPU (% của 1 lõi): web **115**, mysqld **—**, công cụ đo **19**; hệ thống 39% tổng.

## Chỉ Cache
- Thông lượng đỉnh: **613.1 req/s** tại 5 luồng.
- **Bão hòa thông lượng**: từ 5 lên 20 luồng chỉ đổi 613.1 → 571.3 req/s (-7%). Từ đây thêm luồng chỉ làm tăng hàng đợi (độ trễ ≈ số luồng ÷ thông lượng).
- Suy giảm độ trễ: p95 nhảy 19 → 78 ms khi tăng 5 → 20 luồng.
- Suy giảm lỗi: không mức nào vượt ngưỡng.
- Tại mức 100 luồng, CPU (% của 1 lõi): web **118**, mysqld **—**, công cụ đo **31**; hệ thống 49% tổng.

## Pool + Cache
- Thông lượng đỉnh: **975.3 req/s** tại 5 luồng.
- **Bão hòa thông lượng**: từ 5 lên 20 luồng chỉ đổi 975.3 → 953.7 req/s (-2%). Từ đây thêm luồng chỉ làm tăng hàng đợi (độ trễ ≈ số luồng ÷ thông lượng).
- Suy giảm độ trễ: p95 nhảy 11 → 42 ms khi tăng 5 → 20 luồng.
- Suy giảm lỗi: không mức nào vượt ngưỡng.
- Tại mức 100 luồng, CPU (% của 1 lõi): web **112**, mysqld **—**, công cụ đo **24**; hệ thống 36% tổng.

## Cách đọc kết quả

- Thông lượng phẳng nhưng độ trễ tăng tuyến tính theo số luồng = hệ thống đã bão hòa ở một tài nguyên nào đó và request xếp hàng.
- Tiến trình có CPU gần 100% của một lõi (đặc biệt tiến trình Python) là **ứng viên** nút thắt; muốn kết luận phải thay đổi MỘT yếu tố rồi đo lại (đó chính là bước 'cải tiến trước/sau').
- Máy chỉ có ít lõi và cả 3 thành phần dùng chung -> kết luận chỉ mang tính định tính cho mô hình thử nghiệm.
