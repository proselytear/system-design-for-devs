package course;

import course.v2.Contract.Receipt;
import course.v2.InventoryGrpc;
import io.grpc.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.Timeout;
import static course.InventoryServer.Version.*;
import static course.OrdersClient.*;
import static java.util.concurrent.TimeUnit.*;
import static org.junit.jupiter.api.Assertions.*;

@Timeout(20)
class InventoryTest {
    @FunctionalInterface interface Trial {
        void run(InventoryServer server, ManagedChannel channel) throws Exception;
    }

    private void runWith(InventoryServer.Version version, Trial trial) throws Exception {
        try (var server = new InventoryServer(version, 0)) {
            var channel = connect(server.port());
            try {
                trial.run(server, channel);
            } finally {
                channel.shutdownNow().awaitTermination(2, SECONDS);
            }
        }
    }

    @Test void oldClientReadsNewServer() throws Exception {
        runWith(V2, (server, channel) -> {
            var oldRequest = course.v1.Contract.Reservation.newBuilder().setOrderId("O-100")
                    .setReservationId("R-100").setSku("tea").setQuantity(1).build();
            var response = course.v1.InventoryGrpc.newBlockingStub(channel)
                    .withDeadlineAfter(4, SECONDS).reserve(oldRequest);
            assertEquals("R-100", response.getReservationId());
            assertEquals("O-100", response.getOrderId());
            assertEquals(course.v1.Contract.Receipt.Status.RESERVED, response.getStatus());
            assertTrue(response.getUnknownFields().hasField(5));
            System.out.println("PASS Клиент v1 читает ответ v2. Поле 5 неизвестно, статус RESERVED");
        });
    }

    @Test void newClientReadsOldServer() throws Exception {
        runWith(V1, (server, channel) -> {
            var response = InventoryGrpc.newBlockingStub(channel).withDeadlineAfter(4, SECONDS)
                    .reserve(tea("R-100", "O-100", 1));
            assertEquals("R-100", response.getReservationId());
            assertEquals("O-100", response.getOrderId());
            assertEquals(Receipt.Status.RESERVED, response.getStatus());
            assertFalse(response.hasCreatedAtMs());
            System.out.println("PASS Клиент v2 читает ответ v1. Время отсутствует, статус RESERVED");
        });
    }

    @Test void invalidQuantityAndChangedCommand() throws Exception {
        runWith(V2, (server, channel) -> {
            var c = InventoryGrpc.newBlockingStub(channel);
            var bad = assertThrows(StatusRuntimeException.class, () ->
                c.withDeadlineAfter(4, SECONDS).reserve(tea("R-100", "O-100", 0)));
            assertEquals(Status.Code.INVALID_ARGUMENT, bad.getStatus().getCode());
            assertEquals(new Stock.Snapshot(1, 0, 0), server.snapshot());
            assertEquals(Receipt.Status.RESERVED, c.withDeadlineAfter(2, SECONDS)
                    .reserve(tea("R-100", "O-100", 1)).getStatus());
            var conflict = assertThrows(StatusRuntimeException.class, () ->
                c.withDeadlineAfter(2, SECONDS).reserve(tea("R-100", "O-100", 2)));
            assertEquals(Status.Code.ALREADY_EXISTS, conflict.getStatus().getCode());
            assertEquals(new Stock.Snapshot(0, 1, 1), server.snapshot());
            System.out.println("PASS Ноль штук даёт INVALID_ARGUMENT, изменённый повтор ALREADY_EXISTS");
        });
    }

    @Test void insufficientStockGivesKnownResult() throws Exception {
        runWith(V2, (server, channel) -> {
            var c = InventoryGrpc.newBlockingStub(channel);
            var request = tea("R-101", "O-101", 2);
            var response = c.withDeadlineAfter(4, SECONDS).reserve(request);
            assertEquals(Receipt.Status.REJECTED, response.getStatus());
            assertEquals(response, c.withDeadlineAfter(2, SECONDS).reserve(request));
            assertEquals(new Stock.Snapshot(1, 1, 0), server.snapshot());
            System.out.println("PASS Запрошено две упаковки, на складе одна. REJECTED и остаток 1");
        });
    }

    @Test void secondIdForSameOrderRollsBackStockUpdate() throws Exception {
        runWith(V2, (server, channel) -> {
            var c = InventoryGrpc.newBlockingStub(channel);
            c.withDeadlineAfter(4, SECONDS).reserve(tea("R-100", "O-100", 2));
            var conflict = assertThrows(StatusRuntimeException.class, () ->
                c.withDeadlineAfter(2, SECONDS).reserve(tea("R-other", "O-100", 1)));
            assertEquals(Status.Code.ALREADY_EXISTS, conflict.getStatus().getCode());
            assertEquals(new Stock.Snapshot(1, 1, 0), server.snapshot());
            System.out.println("PASS Второй ID того же заказа отклонён. Изменение остатка откатилось");
        });
    }

    @Test void deadlineAfterCommitInTwoProcesses() throws Exception {
        try (var server = new InventoryServer(V2, 1000)) {
            String java = Path.of(System.getProperty("java.home"), "bin", "java").toString();
            String cp = System.getProperty("surefire.test.class.path", System.getProperty("java.class.path"));
            Process orders = new ProcessBuilder(java, "-Dfile.encoding=UTF-8", "-cp", cp,
                    OrdersClient.class.getName(), Integer.toString(server.port()))
                    .redirectErrorStream(true).start();
            try {
                assertTrue(orders.waitFor(14, SECONDS), "Клиент не завершился за 14 секунд");
                String trace = new String(orders.getInputStream().readAllBytes(), StandardCharsets.UTF_8);
                System.out.print(trace);
                assertEquals(0, orders.exitValue(), trace);
                assertEquals(new Stock.Snapshot(0, 1, 1), server.snapshot());
                System.out.println("PASS Две JVM. В H2 один резерв, на складе 0");
            } finally {
                if (orders.isAlive()) orders.destroyForcibly().waitFor(1, SECONDS);
            }
        }
    }
}
