-- Отдельная учебная база Inventory представлена своими таблицами.
CREATE TABLE stock (
    sku text PRIMARY KEY,
    available int NOT NULL CHECK (available >= 0)
);
INSERT INTO stock VALUES ('tea',1);
CREATE TABLE stock_inbox (
    event_id text PRIMARY KEY,
    reservation_id text NOT NULL
);
CREATE TABLE reservations (
    id text PRIMARY KEY,
    status text NOT NULL CHECK (status IN ('PENDING','RESERVED','REJECTED'))
);
CREATE TABLE stock_outbox (
    reservation_id text PRIMARY KEY REFERENCES reservations(id),
    kind text NOT NULL
);

-- В стенде один SKU и одна единица на каждый запрос.
-- Сначала владелец резерва, затем условная запись остатка и результат в Outbox.
CREATE FUNCTION reserve(eid text, rid text) RETURNS text LANGUAGE plpgsql AS $$
DECLARE
    result text;
BEGIN
    INSERT INTO stock_inbox VALUES(eid,rid) ON CONFLICT DO NOTHING;
    IF NOT FOUND THEN
        IF NOT EXISTS (SELECT 1 FROM stock_inbox WHERE event_id=eid AND reservation_id=rid) THEN
            RAISE EXCEPTION 'EVENT_MISMATCH';
        END IF;
        RETURN 'REPLAY';
    END IF;
    INSERT INTO reservations VALUES(rid,'PENDING') ON CONFLICT DO NOTHING;
    IF NOT FOUND THEN RETURN 'SAME_RESERVATION'; END IF;
    UPDATE stock SET available=available-1 WHERE sku='tea' AND available>=1;
    result := CASE WHEN FOUND THEN 'RESERVED' ELSE 'REJECTED' END;
    UPDATE reservations SET status=result WHERE id=rid;
    INSERT INTO stock_outbox VALUES (rid, CASE WHEN result='RESERVED'
        THEN 'StockReserved' ELSE 'StockRejected' END);
    RETURN result;
END;
$$;

CREATE VIEW stock_summary AS
SELECT available,
       (SELECT count(*) FROM stock_inbox) AS seen,
       (SELECT string_agg(id || '=' || status, ',' ORDER BY id) FROM reservations) AS results,
       (SELECT string_agg(reservation_id || '=' || kind, ',' ORDER BY reservation_id)
        FROM stock_outbox) AS events
FROM stock WHERE sku='tea';

CREATE TABLE duty(doctor text PRIMARY KEY, present boolean NOT NULL);
INSERT INTO duty VALUES('A',true),('B',true);
