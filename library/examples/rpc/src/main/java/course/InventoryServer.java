package course;

import io.grpc.*;
import io.grpc.netty.shaded.io.grpc.netty.NettyServerBuilder;
import io.grpc.stub.StreamObserver;
import java.net.InetSocketAddress;
import java.sql.SQLException;
import java.util.concurrent.*;
import java.util.function.Function;
import static java.util.concurrent.TimeUnit.*;

/** Две редакции одного сервиса. В каждом опыте в сеть выставлена ровно одна из них. */
public final class InventoryServer implements AutoCloseable {
    enum Version { V1, V2 }
    private final Stock stock = new Stock();
    private final ScheduledExecutorService replies = Executors.newSingleThreadScheduledExecutor();
    private final Server server;
    private final int delayMs;

    InventoryServer(Version version, int delayMs) throws Exception {
        this.delayMs = delayMs;
        BindableService api = version == Version.V1 ? new V1() : new V2();
        server = NettyServerBuilder.forAddress(new InetSocketAddress("127.0.0.1", 0))
                .addService(api).build().start();
    }

    int port() { return server.getPort(); }
    Stock.Snapshot snapshot() throws SQLException { return stock.snapshot(); }

    // Замедляем только первую выдачу результата. Транзакция к этому моменту завершена.
    private <T> void answer(Callable<Stock.Result> operation,
                            Function<Stock.Result,T> encode, StreamObserver<T> out) {
        try {
            var call = Context.current();
            if (call.isCancelled()) return;
            Stock.Result result = operation.call();
            Runnable send = () -> {
                if (call.isCancelled()) return;
                out.onNext(encode.apply(result));
                out.onCompleted();
            };
            if (result.fresh() && delayMs > 0) {
                replies.schedule(send, delayMs, MILLISECONDS);
            } else {
                send.run();
            }
        } catch (StatusRuntimeException problem) {
            out.onError(problem);
        } catch (Exception problem) {
            out.onError(Status.INTERNAL.withCause(problem).asRuntimeException());
        }
    }

    private final class V1 extends course.v1.InventoryGrpc.InventoryImplBase {
        private course.v1.Contract.Receipt encode(Stock.Result r) {
            return course.v1.Contract.Receipt.newBuilder()
                    .setReservationId(r.request().reservation()).setOrderId(r.request().order())
                    .setStatus(course.v1.Contract.Receipt.Status.valueOf(r.status())).build();
        }
        @Override public void reserve(course.v1.Contract.Reservation r,
                                      StreamObserver<course.v1.Contract.Receipt> out) {
            answer(() -> stock.reserve(new Stock.Request(r.getReservationId(), r.getOrderId(),
                    r.getSku(), r.getQuantity())), this::encode, out);
        }
        @Override public void getReservation(course.v1.Contract.Lookup r,
                                             StreamObserver<course.v1.Contract.Receipt> out) {
            answer(() -> stock.get(r.getReservationId()), this::encode, out);
        }
    }

    private final class V2 extends course.v2.InventoryGrpc.InventoryImplBase {
        private course.v2.Contract.Receipt encode(Stock.Result r) {
            return course.v2.Contract.Receipt.newBuilder()
                    .setReservationId(r.request().reservation()).setOrderId(r.request().order())
                    .setStatus(course.v2.Contract.Receipt.Status.valueOf(r.status()))
                    .setCreatedAtMs(r.createdAt()).build();
        }
        @Override public void reserve(course.v2.Contract.Reservation r,
                                      StreamObserver<course.v2.Contract.Receipt> out) {
            answer(() -> stock.reserve(new Stock.Request(r.getReservationId(), r.getOrderId(),
                    r.getSku(), r.getQuantity())), this::encode, out);
        }
        @Override public void getReservation(course.v2.Contract.Lookup r,
                                             StreamObserver<course.v2.Contract.Receipt> out) {
            answer(() -> stock.get(r.getReservationId()), this::encode, out);
        }
    }

    @Override public void close() throws Exception {
        server.shutdownNow();
        replies.shutdownNow();
        if (!server.awaitTermination(3, SECONDS) || !replies.awaitTermination(3, SECONDS)) {
            throw new IllegalStateException("Сервер не остановился");
        }
        stock.close();
    }
}
