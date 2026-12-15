-- PostgreSQL 14 и выше. Таблицы accounts, transactions и entries заданы выше.
CREATE TABLE outbox (
    aggregate_id uuid PRIMARY KEY REFERENCES transactions(id),
    type text NOT NULL,
    payload jsonb NOT NULL,
    published_at timestamptz
);

CREATE OR REPLACE FUNCTION transfer(
    actor uuid, src uuid, dst uuid, units bigint, ccy text, idem text
) RETURNS uuid LANGUAGE plpgsql AS $$
DECLARE
    op uuid;
    prev transactions%ROWTYPE;
    debited bigint;
    credited bigint;
    fingerprint text;
BEGIN
    IF actor IS NULL OR src IS NULL OR dst IS NULL OR src = dst
       OR units IS NULL OR units <= 0 OR ccy IS NULL OR ccy !~ '^[A-Z]{3}$'
       OR idem IS NULL OR btrim(idem) = '' THEN
        RAISE EXCEPTION 'Проверьте параметры перевода';
    END IF;

    fingerprint := encode(sha256(convert_to(
        jsonb_build_array('TRANSFER', src, dst, units, ccy)::text, 'UTF8'
    )), 'hex');

    INSERT INTO transactions
        (id, type, status, idempotency_key, initiator_id, request_hash)
    VALUES (gen_random_uuid(), 'TRANSFER', 'POSTED', idem, actor, fingerprint)
    ON CONFLICT (initiator_id, idempotency_key) DO NOTHING
    RETURNING id INTO op;

    IF NOT FOUND THEN
        SELECT * INTO STRICT prev FROM transactions
        WHERE initiator_id = actor AND idempotency_key = idem;
        IF prev.type <> 'TRANSFER' OR prev.request_hash <> fingerprint THEN
            RAISE EXCEPTION 'Ключ уже использован для другого запроса';
        END IF;
        RETURN prev.id;
    END IF;

    -- Обе строки блокируем в одном порядке для всех переводов.
    PERFORM id FROM accounts
    WHERE id IN (src, dst) ORDER BY id FOR UPDATE;

    UPDATE accounts SET balance = balance - units, version = version + 1
    WHERE id = src AND owner_id = actor AND type = 'USER'
      AND currency = ccy AND balance >= units
    RETURNING balance INTO debited;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Списание отклонено';
    END IF;

    UPDATE accounts SET balance = balance + units, version = version + 1
    WHERE id = dst AND type = 'USER' AND currency = ccy
    RETURNING balance INTO credited;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Зачисление отклонено';
    END IF;

    INSERT INTO entries (transaction_id, account_id, amount, balance_after)
    VALUES (op, src, -units, debited), (op, dst, units, credited);
    INSERT INTO outbox (aggregate_id, type, payload)
    VALUES (op, 'TransferPosted', jsonb_build_object('transactionId', op));
    RETURN op;
END;
$$;
