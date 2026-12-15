package course;

import course.v2.Contract;
import course.v2.InventoryGrpc;
import io.grpc.*;
import static java.util.concurrent.TimeUnit.*;

/** Этот клиент запускается отдельной JVM из InventoryTest. */
public final class OrdersClient {
    static final int RESERVE_MS = 500 - 180 - 70;

    static Contract.Reservation tea(String id, String order, int qty) {
        return Contract.Reservation.newBuilder().setReservationId(id).setOrderId(order)
                .setSku("tea").setQuantity(qty).build();
    }

    static ManagedChannel connect(int port) {
        return ManagedChannelBuilder.forAddress("127.0.0.1", port)
                .usePlaintext().disableRetry().build();
    }

    public static void main(String[] args) throws Exception {
        ManagedChannel channel = connect(Integer.parseInt(args[0]));
        try {
            var client = InventoryGrpc.newBlockingStub(channel);
            var reserve = tea("R-100", "O-100", 1);
            var lookup = Contract.Lookup.newBuilder().setReservationId("R-100").build();

            // Прогрев соединения и проверка пустой базы до замера.
            try {
                client.withDeadlineAfter(4, SECONDS).getReservation(lookup);
                throw new AssertionError("Ожидалась пустая база");
            } catch (StatusRuntimeException ex) {
                if (ex.getStatus().getCode() != Status.Code.NOT_FOUND) throw ex;
            }

            try {
                client.withDeadlineAfter(RESERVE_MS, MILLISECONDS).reserve(reserve);
                throw new AssertionError("Ожидалось истечение срока Reserve");
            } catch (StatusRuntimeException ex) {
                if (ex.getStatus().getCode() != Status.Code.DEADLINE_EXCEEDED) throw ex;
                System.out.printf("Reserve R-100. DEADLINE_EXCEEDED через лимит %d мс%n", RESERVE_MS);
            }

            // Сверка и контрольный повтор выполняются как отдельные вызовы.
            var known = client.withDeadlineAfter(2, SECONDS).getReservation(lookup);
            if (known.getStatus() != Contract.Receipt.Status.RESERVED || !known.hasCreatedAtMs()) {
                throw new AssertionError("Не найден сохранённый результат");
            }
            System.out.println("GetReservation R-100. RESERVED");
            var replay = client.withDeadlineAfter(2, SECONDS).reserve(reserve);
            if (!known.equals(replay)) throw new AssertionError("Изменился ответ на повторную команду");
            System.out.println("Повтор R-100. Получен исходный результат с тем же временем");
        } finally {
            channel.shutdownNow().awaitTermination(2, SECONDS);
        }
    }
}
