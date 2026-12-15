-- Выполняется после вывода старых писателей и читателей.
-- Сначала полная проверка без долгого эксклюзивного захвата.
SET lock_timeout='2s';
ALTER TABLE orders VALIDATE CONSTRAINT currency_required;
ALTER TABLE orders VALIDATE CONSTRAINT amount_required;
ALTER TABLE orders VALIDATE CONSTRAINT amount_ok;
ALTER TABLE orders VALIDATE CONSTRAINT rub_during_rollout;
DO $$
BEGIN
    IF EXISTS (SELECT FROM migration_audit WHERE bad_currency+bad_amount+bad_address>0) THEN
        RAISE EXCEPTION 'MIGRATION_MISMATCH';
    END IF;
END;
$$;

-- Удаляем обратную совместимость в одной короткой транзакции.
BEGIN;
DROP VIEW migration_audit;
DROP FUNCTION migrate_batch(int);
DROP FUNCTION take_order(bigint,text,text,text,int);
DROP TRIGGER copy_total ON orders;
DROP TRIGGER copy_address ON orders;
DROP FUNCTION copy_total();
DROP FUNCTION copy_address();
ALTER TABLE orders ALTER COLUMN total_amount SET NOT NULL,
                   ALTER COLUMN currency SET NOT NULL,
                   ALTER COLUMN currency DROP DEFAULT;
ALTER TABLE orders DROP CONSTRAINT currency_required, DROP CONSTRAINT amount_required,
                   DROP COLUMN total, DROP COLUMN shipping_address;
COMMIT;
RESET lock_timeout;
