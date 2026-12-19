SET NAMES utf8mb4;

DROP USER IF EXISTS 'ecom_app'@'localhost', 'ecom_app'@'127.0.0.1',
                    'ecom_backup'@'localhost', 'ecom_backup'@'127.0.0.1',
                    'ecom_ops'@'localhost', 'ecom_ops'@'127.0.0.1',
                    'ecom_restore'@'localhost', 'ecom_restore'@'127.0.0.1';

CREATE USER 'ecom_app'@'localhost'  IDENTIFIED BY 'EcomApp@2026!';
CREATE USER 'ecom_app'@'127.0.0.1'  IDENTIFIED BY 'EcomApp@2026!';
GRANT SELECT                 ON ecommerce_db.products    TO 'ecom_app'@'localhost', 'ecom_app'@'127.0.0.1';
GRANT UPDATE (stock)         ON ecommerce_db.products    TO 'ecom_app'@'localhost', 'ecom_app'@'127.0.0.1';
GRANT SELECT, INSERT         ON ecommerce_db.orders      TO 'ecom_app'@'localhost', 'ecom_app'@'127.0.0.1';
GRANT SELECT, INSERT         ON ecommerce_db.order_items TO 'ecom_app'@'localhost', 'ecom_app'@'127.0.0.1';

CREATE USER 'ecom_backup'@'localhost'  IDENTIFIED BY 'Backup@2026!';
CREATE USER 'ecom_backup'@'127.0.0.1'  IDENTIFIED BY 'Backup@2026!';
GRANT SELECT, LOCK TABLES, SHOW VIEW, TRIGGER ON ecommerce_db.* TO 'ecom_backup'@'localhost', 'ecom_backup'@'127.0.0.1';

CREATE USER 'ecom_restore'@'localhost' IDENTIFIED BY 'Restore@2026!';
CREATE USER 'ecom_restore'@'127.0.0.1' IDENTIFIED BY 'Restore@2026!';
GRANT ALL PRIVILEGES ON ecommerce_db.* TO 'ecom_restore'@'localhost', 'ecom_restore'@'127.0.0.1';

CREATE USER 'ecom_ops'@'localhost' IDENTIFIED BY 'Ops@2026!';
CREATE USER 'ecom_ops'@'127.0.0.1' IDENTIFIED BY 'Ops@2026!';
GRANT SELECT, INSERT, UPDATE, DELETE ON ecommerce_db.* TO 'ecom_ops'@'localhost', 'ecom_ops'@'127.0.0.1';

FLUSH PRIVILEGES;

SHOW GRANTS FOR 'ecom_app'@'localhost';
SHOW GRANTS FOR 'ecom_backup'@'localhost';
SHOW GRANTS FOR 'ecom_restore'@'localhost';
SHOW GRANTS FOR 'ecom_ops'@'localhost';
