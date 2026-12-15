-- Старое приложение продолжает писать total и shipping_address.
-- Во время совместимости обе версии работают только с RUB.
BEGIN;
SET LOCAL lock_timeout='2s';
ALTER TABLE orders ADD COLUMN total_amount bigint, ADD COLUMN currency text;
ALTER TABLE orders ALTER COLUMN currency SET DEFAULT 'RUB';
ALTER TABLE orders ADD CONSTRAINT amount_ok CHECK (total_amount>0) NOT VALID;
ALTER TABLE orders ADD CONSTRAINT rub_during_rollout CHECK (currency='RUB') NOT VALID;

CREATE TABLE order_addresses (
    order_id bigint PRIMARY KEY REFERENCES orders(id),
    address text NOT NULL
);
CREATE FUNCTION copy_total() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    NEW.total_amount := NEW.total;
    -- Прежняя версия может обновить ещё не перенесённую строку.
    IF TG_OP='UPDATE' AND OLD.currency IS NULL AND NEW.currency IS NULL THEN
        NEW.currency := 'RUB';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER copy_total BEFORE INSERT OR UPDATE ON orders
    FOR EACH ROW EXECUTE FUNCTION copy_total();
CREATE FUNCTION copy_address() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO order_addresses VALUES (NEW.id,NEW.shipping_address)
    ON CONFLICT(order_id) DO UPDATE SET address=EXCLUDED.address;
    RETURN NULL;
END;
$$;
CREATE TRIGGER copy_address AFTER INSERT OR UPDATE OF shipping_address ON orders
    FOR EACH ROW EXECUTE FUNCTION copy_address();

-- NOT VALID допускает старые пропуски. Новые строки уже проверяются.
ALTER TABLE orders ADD CONSTRAINT currency_required CHECK(currency IS NOT NULL) NOT VALID;
ALTER TABLE orders ADD CONSTRAINT amount_required CHECK(total_amount IS NOT NULL) NOT VALID;
CREATE TABLE progress (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    last_id bigint NOT NULL,
    upper_id bigint NOT NULL
);
INSERT INTO progress(last_id,upper_id) SELECT 0,max(id) FROM orders;
COMMIT;

CREATE FUNCTION migrate_batch(batch_size int) RETURNS int LANGUAGE plpgsql AS $$
DECLARE
    start_id bigint;
    end_id bigint;
    hi bigint;
    batch_count int;
BEGIN
    IF batch_size IS NULL OR batch_size<=0 THEN RAISE EXCEPTION 'BAD_BATCH'; END IF;
    SELECT last_id,upper_id INTO STRICT start_id,hi FROM progress FOR UPDATE;
    -- Фиксируем границу только по заблокированным строкам, без SKIP LOCKED.
    SELECT max(id),count(*) INTO end_id,batch_count FROM (
        SELECT id FROM orders WHERE id>start_id AND id<=hi ORDER BY id LIMIT batch_size FOR UPDATE
    ) AS packet;
    IF batch_count=0 THEN RETURN 0; END IF;
    UPDATE orders SET currency=coalesce(currency,'RUB'), total_amount=coalesce(total_amount,total)
    WHERE id>start_id AND id<=end_id AND (currency IS NULL OR total_amount IS NULL);
    INSERT INTO order_addresses SELECT id,shipping_address FROM orders
    WHERE id>start_id AND id<=end_id ON CONFLICT(order_id) DO NOTHING;
    UPDATE progress SET last_id=end_id;
    RETURN batch_count;
END;
$$;

CREATE VIEW migration_audit AS
SELECT count(*) FILTER (WHERE o.currency IS DISTINCT FROM 'RUB') AS bad_currency,
       count(*) FILTER (WHERE o.total_amount IS DISTINCT FROM o.total) AS bad_amount,
       count(*) FILTER (WHERE a.address IS DISTINCT FROM o.shipping_address) AS bad_address
FROM orders o LEFT JOIN order_addresses a ON a.order_id=o.id;
