-- Стартовые остатки заданы отдельно от истории проведённых здесь переводов.
INSERT INTO accounts (id, owner_id, type, currency, balance) VALUES
 ('00000000-0000-0000-0000-000000000001','00000000-0000-0000-0000-000000000011','USER','RUB',70),
 ('00000000-0000-0000-0000-000000000002','00000000-0000-0000-0000-000000000012','USER','RUB',10),
 ('00000000-0000-0000-0000-000000000003','00000000-0000-0000-0000-000000000012','USER','EUR',10),
 ('00000000-0000-0000-0000-000000000004',NULL,'CLEARING','RUB',0);
CREATE TABLE opening AS SELECT id, balance FROM accounts;

-- Сверяем каждую проводку, включая предыдущую, а не только общий ноль.
CREATE VIEW wallet_audit AS
WITH running AS (
  SELECT account_id, entries.balance_after,
         opening.balance + sum(amount) OVER (PARTITION BY account_id ORDER BY entries.id) AS expected
  FROM entries JOIN opening ON opening.id = entries.account_id
), balances AS (
  SELECT a.id, a.balance, a.version, a.held, b.balance + coalesce(sum(e.amount),0) AS expected,
         count(e.id) AS changes
  FROM accounts a JOIN opening b USING (id)
  LEFT JOIN entries e ON e.account_id = a.id GROUP BY a.id,b.balance
), pairs AS (
  SELECT t.id, count(e.id) AS rows, count(distinct account_id) AS accounts,
         sum(e.amount) AS net, count(distinct a.currency) AS currencies,
         count(*) FILTER (WHERE e.amount < 0 AND a.owner_id = t.initiator_id) AS debits
  FROM transactions t LEFT JOIN entries e ON t.id=e.transaction_id
  LEFT JOIN accounts a ON a.id=e.account_id GROUP BY t.id
)
SELECT
 (SELECT count(*) FROM running WHERE expected <> balance_after) AS bad_entries,
 (SELECT count(*) FROM balances WHERE balance <> expected OR version <> changes OR held <> 0) AS bad_accounts,
 (SELECT count(*) FROM pairs WHERE rows <> 2 OR accounts <> 2 OR net <> 0
                                   OR currencies <> 1 OR debits <> 1) AS bad_pairs,
 (SELECT count(*) FROM transactions t LEFT JOIN outbox o ON t.id=o.aggregate_id
  WHERE t.status <> 'POSTED' OR t.type <> 'TRANSFER' OR o.type IS DISTINCT FROM 'TransferPosted'
        OR o.payload IS DISTINCT FROM jsonb_build_object('transactionId', t.id)
        OR o.published_at IS NOT NULL) AS bad_events;

CREATE VIEW wallet_summary AS
SELECT
 (SELECT string_agg(balance::text, ',' ORDER BY id) FROM accounts) AS balances,
 (SELECT count(*) FROM transactions) AS operations,
 (SELECT count(*) FROM entries) AS postings,
 (SELECT count(*) FROM outbox) AS events;
