SET NAMES utf8mb4;

CREATE DATABASE IF NOT EXISTS ecommerce_db
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE ecommerce_db;

DROP TABLE IF EXISTS order_items;
DROP TABLE IF EXISTS orders;
DROP TABLE IF EXISTS products;

CREATE TABLE products (
    id INT AUTO_INCREMENT PRIMARY KEY,
    sku VARCHAR(32) NOT NULL UNIQUE,
    name VARCHAR(150) NOT NULL,
    category VARCHAR(80) NOT NULL,
    price DECIMAL(12, 2) NOT NULL CHECK (price >= 0),
    stock INT NOT NULL DEFAULT 0 CHECK (stock >= 0),
    initial_stock INT NOT NULL DEFAULT 0,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

CREATE TABLE orders (
    id INT AUTO_INCREMENT PRIMARY KEY,
    order_code VARCHAR(40) NOT NULL UNIQUE,
    customer_name VARCHAR(120) NOT NULL,
    customer_phone VARCHAR(20) NOT NULL,
    shipping_address VARCHAR(255) NOT NULL,
    total_amount DECIMAL(12, 2) NOT NULL DEFAULT 0,
    idempotency_key VARCHAR(64) NULL UNIQUE,
    status ENUM('PENDING', 'CONFIRMED', 'CANCELLED') NOT NULL DEFAULT 'CONFIRMED',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_orders_created_at (created_at)
) ENGINE=InnoDB;

CREATE TABLE order_items (
    id INT AUTO_INCREMENT PRIMARY KEY,
    order_id INT NOT NULL,
    product_id INT NOT NULL,
    quantity INT NOT NULL CHECK (quantity > 0),
    unit_price DECIMAL(12, 2) NOT NULL,
    CONSTRAINT fk_order_items_order FOREIGN KEY (order_id) REFERENCES orders(id) ON DELETE CASCADE,
    CONSTRAINT fk_order_items_product FOREIGN KEY (product_id) REFERENCES products(id)
) ENGINE=InnoDB;

INSERT INTO products (sku, name, category, price, stock) VALUES
('SP001', 'Laptop Dell Inspiron 15 3530 (i5-1335U/16GB/512GB)', 'Laptop', 16490000, 500),
('SP002', 'Bàn phím cơ không dây Keychron K2 Pro', 'Phụ kiện', 2150000, 1200),
('SP003', 'Chuột công thái học Logitech MX Master 3S', 'Phụ kiện', 2490000, 1000),
('SP004', 'Màn hình LG UltraGear 24GN65R-B 24 inch 144Hz', 'Màn hình', 3890000, 800),
('SP005', 'Tai nghe chống ồn Sony WH-1000XM5', 'Âm thanh', 6490000, 600),
('SP006', 'Ổ cứng SSD Samsung 980 PRO 1TB NVMe PCIe 4.0', 'Linh kiện', 2390000, 1500),
('SP007', 'Router Wi-Fi 6 ASUS RT-AX53U Băng tần kép', 'Thiết bị mạng', 1290000, 900),
('SP008', 'Balo chống sốc Laptop 15.6 inch Tomtoc A60', 'Phụ kiện', 890000, 2000);

UPDATE products SET initial_stock = stock WHERE id > 0;

INSERT INTO orders (order_code, customer_name, customer_phone, shipping_address, total_amount, status) VALUES
('ORD-INIT-001', 'Nguyễn Văn An', '0912345678', 'Km10 Nguyễn Trãi, Hà Đông, Hà Nội', 18640000, 'CONFIRMED'),
('ORD-INIT-002', 'Trần Thị Bình', '0987654321', '144 Xuân Thủy, Cầu Giấy, Hà Nội', 2490000, 'CONFIRMED');

INSERT INTO order_items (order_id, product_id, quantity, unit_price) VALUES
(1, 1, 1, 16490000),
(1, 2, 1, 2150000),
(2, 3, 1, 2490000);

SELECT 'Khoi tao CSDL ecommerce_db thanh cong!' AS status;
