SET NAMES utf8mb4;
USE ecommerce_db;
DELETE FROM orders WHERE id > 0 AND (customer_name LIKE 'LT\_%' OR customer_name LIKE 'TEST\_%');
UPDATE products SET stock = initial_stock WHERE id > 0;
SELECT COUNT(*) AS don_hang_con_lai, (SELECT SUM(stock) FROM products) AS tong_ton_kho FROM orders;
