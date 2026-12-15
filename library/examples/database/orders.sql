-- Один продавец до М10. Отдельная учебная операция с фиксированным составом заказа.
CREATE TABLE orders (
    id bigint PRIMARY KEY,
    customer_id text NOT NULL,
    checkout_id text NOT NULL,
    total bigint NOT NULL CHECK (total > 0),
    shipping_address text NOT NULL,
    status text NOT NULL DEFAULT 'PENDING',
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (customer_id, checkout_id)
);
CREATE INDEX recent_orders ON orders(customer_id, created_at DESC, id DESC);
CREATE TABLE line_items (
    order_id bigint REFERENCES orders(id),
    sku text NOT NULL,
    quantity integer NOT NULL CHECK (quantity > 0),
    price bigint NOT NULL CHECK (price > 0),
    PRIMARY KEY (order_id, sku)
);
CREATE TABLE receipts (
    customer_id text NOT NULL,
    request_key text NOT NULL,
    body jsonb NOT NULL,
    order_id bigint NOT NULL REFERENCES orders(id) DEFERRABLE INITIALLY DEFERRED,
    PRIMARY KEY (customer_id, request_key)
);
CREATE TABLE order_outbox (
    event_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    order_id bigint NOT NULL REFERENCES orders(id),
    kind text NOT NULL,
    UNIQUE (order_id, kind)
);

-- Две цены заданы каталогом. Время очистки ключей в опыте управляется явно.
CREATE FUNCTION take_order(new_id bigint, checkout text, key text, address text, qty int)
RETURNS bigint LANGUAGE plpgsql AS $$
DECLARE
    body_in jsonb := jsonb_build_array(checkout, address, qty);
    receipt receipts%ROWTYPE;
BEGIN
    INSERT INTO receipts VALUES ('u7',key,body_in,new_id) ON CONFLICT DO NOTHING;
    IF NOT FOUND THEN
        SELECT * INTO STRICT receipt FROM receipts WHERE customer_id='u7' AND request_key=key;
        IF receipt.body <> body_in THEN RAISE EXCEPTION 'KEY_PAYLOAD_MISMATCH'; END IF;
        RETURN receipt.order_id;
    END IF;
    INSERT INTO orders(id,customer_id,checkout_id,total,shipping_address)
        VALUES(new_id,'u7',checkout,15500*qty+4900,address);
    INSERT INTO line_items VALUES(new_id,'tea',qty,15500),(new_id,'cup',1,4900);
    INSERT INTO order_outbox(order_id,kind) VALUES(new_id,'OrderCreated');
    RETURN new_id;
END;
$$;

CREATE VIEW order_counts AS
SELECT (SELECT count(*) FROM orders),
       (SELECT count(*) FROM line_items) AS positions,
       (SELECT count(*) FROM receipts) AS receipts,
       (SELECT count(*) FROM order_outbox WHERE kind='OrderCreated') AS events;

CREATE TABLE inbox_messages(message_id text PRIMARY KEY);
CREATE TABLE mail_jobs (
    message_id text PRIMARY KEY REFERENCES inbox_messages(message_id),
    payload text NOT NULL,
    sent_at timestamptz
);

CREATE FUNCTION receive_confirmation(event text, body text) RETURNS text LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO inbox_messages VALUES(event) ON CONFLICT DO NOTHING;
    IF NOT FOUND THEN RETURN 'REPLAY'; END IF;
    INSERT INTO mail_jobs(message_id,payload) VALUES(event,body);
    RETURN 'QUEUED';
END;
$$;
