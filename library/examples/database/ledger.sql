CREATE TABLE accounts (
    id          uuid PRIMARY KEY,
    owner_id    uuid,                      -- NULL для служебных счетов
    type        text NOT NULL,             -- USER, PROVIDER_CLEARING, FEES, PAYOUT_PENDING
    currency    char(3) NOT NULL,
    balance     bigint NOT NULL DEFAULT 0, -- доступный остаток в минимальных единицах
    held        bigint NOT NULL DEFAULT 0, -- зарезервировано
    version     bigint NOT NULL DEFAULT 0,
    CONSTRAINT balance_non_negative CHECK (type <> 'USER' OR balance >= 0),
    CONSTRAINT held_non_negative CHECK (held >= 0)
);

CREATE TABLE transactions (
    id               uuid PRIMARY KEY,
    type             text NOT NULL,        -- TOPUP, TRANSFER, PAYMENT, PAYOUT, REFUND
    status           text NOT NULL,        -- PENDING, POSTED, FAILED, REVERSED
    idempotency_key  text NOT NULL,
    initiator_id     uuid NOT NULL,
    request_hash     text NOT NULL,
    created_at       timestamptz NOT NULL DEFAULT now(),
    UNIQUE (initiator_id, idempotency_key)
);

CREATE TABLE entries (
    id              bigserial PRIMARY KEY,
    transaction_id  uuid NOT NULL REFERENCES transactions(id),
    account_id      uuid NOT NULL REFERENCES accounts(id),
    amount          bigint NOT NULL,       -- знак: минус списание, плюс зачисление
    balance_after   bigint NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX entries_account_idx ON entries (account_id, id DESC);
