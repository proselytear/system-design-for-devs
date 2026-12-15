package course;

import io.grpc.Status;
import java.sql.*;

/** Один магазин, один вид чая, одна позиция на заказ. Каждый опыт начинает с одной упаковки. */
final class Stock implements AutoCloseable {
    record Request(String reservation, String order, String sku, int quantity) {}
    record Result(Request request, String status, long createdAt, boolean fresh) {}

    private final Connection db;

    Stock() throws SQLException {
        db = DriverManager.getConnection("jdbc:h2:mem:");
        try (Statement s = db.createStatement()) {
            s.execute("CREATE TABLE inventory(sku VARCHAR PRIMARY KEY, available INT NOT NULL CHECK(available >= 0))");
            s.execute("INSERT INTO inventory VALUES('tea', 1)");
            s.execute("""
                CREATE TABLE reservations(
                  id VARCHAR PRIMARY KEY, order_id VARCHAR NOT NULL UNIQUE,
                  sku VARCHAR NOT NULL, quantity INT NOT NULL CHECK(quantity > 0),
                  status VARCHAR NOT NULL, created_at_ms BIGINT NOT NULL
                )""");
        }
        db.setAutoCommit(false);
    }

    private Result find(String id) throws SQLException {
        try (var query = db.prepareStatement("SELECT * FROM reservations WHERE id = ?")) {
            query.setString(1, id);
            try (var rs = query.executeQuery()) {
                if (!rs.next()) return null;
                var request = new Request(id, rs.getString("order_id"), rs.getString("sku"),
                                          rs.getInt("quantity"));
                return new Result(request, rs.getString("status"), rs.getLong("created_at_ms"), false);
            }
        }
    }

    synchronized Result get(String id) throws SQLException {
        if (id.isBlank()) throw Status.INVALID_ARGUMENT.asRuntimeException();
        try {
            var result = find(id);
            if (result == null) throw Status.NOT_FOUND.asRuntimeException();
            return result;
        } finally {
            db.rollback(); // Закрываем транзакцию чтения.
        }
    }

    // Одно соединение на весь учебный сервер. Между вызовами одной транзакции
    // другой обработчик не может начать свою работу на этом соединении.
    synchronized Result reserve(Request r) throws SQLException {
        if (r.reservation().isBlank() || r.order().isBlank()
                || !r.sku().equals("tea") || r.quantity() <= 0) {
            throw Status.INVALID_ARGUMENT.withDescription("Проверьте ID, товар и количество")
                    .asRuntimeException();
        }
        try {
            Result previous = find(r.reservation());
            if (previous != null) {
                if (!previous.request().equals(r)) {
                    throw Status.ALREADY_EXISTS.withDescription("Содержимое команды изменилось")
                            .asRuntimeException();
                }
                db.commit();
                return previous;
            }
            int changed;
            try (var update = db.prepareStatement("""
                    UPDATE inventory SET available = available - ?
                    WHERE sku = ? AND available >= ?""")) {
                update.setInt(1, r.quantity());
                update.setString(2, r.sku());
                update.setInt(3, r.quantity());
                changed = update.executeUpdate();
            }
            String status = changed == 1 ? "RESERVED" : "REJECTED";
            long createdAt = System.currentTimeMillis();
            try (var insert = db.prepareStatement("INSERT INTO reservations VALUES (?, ?, ?, ?, ?, ?)")) {
                insert.setString(1, r.reservation());
                insert.setString(2, r.order());
                insert.setString(3, r.sku());
                insert.setInt(4, r.quantity());
                insert.setString(5, status);
                insert.setLong(6, createdAt);
                insert.executeUpdate();
            }
            db.commit();
            return new Result(r, status, createdAt, true);
        } catch (SQLException | RuntimeException error) {
            db.rollback();
            if (error instanceof SQLException sql && "23505".equals(sql.getSQLState())) {
                throw Status.ALREADY_EXISTS.withDescription("Заказ уже связан с другим резервом")
                        .asRuntimeException();
            }
            throw error;
        }
    }

    record Snapshot(int remaining, int decisions, int reserved) {}

    synchronized Snapshot snapshot() throws SQLException {
        try (var q = db.createStatement(); var rs = q.executeQuery("""
                SELECT available, (SELECT count(*) FROM reservations),
                       (SELECT count(*) FROM reservations WHERE status='RESERVED')
                FROM inventory WHERE sku='tea'""")) {
            rs.next();
            return new Snapshot(rs.getInt(1), rs.getInt(2), rs.getInt(3));
        } finally {
            db.rollback();
        }
    }

    public synchronized void close() throws SQLException {
        db.close();
    }
}
