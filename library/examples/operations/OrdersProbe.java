import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicReference;

/** Учебная граница HTTP. Реальных заказов и обращений к банку здесь нет. */
public final class OrdersProbe {
    enum Phase { STARTING, READY, DRAINING }

    private static final AtomicReference<Phase> phase = new AtomicReference<>(Phase.STARTING);
    private static final AtomicInteger completed = new AtomicInteger();

    private static int number(String key, int fallback, int limit) {
        int value = Integer.parseInt(System.getenv().getOrDefault(key, Integer.toString(fallback)));
        if (value < 0 || value > limit) throw new IllegalArgumentException(key);
        return value;
    }

    private static void reply(HttpExchange exchange, int code, String text) throws IOException {
        byte[] body = (text + "\n").getBytes(StandardCharsets.UTF_8);
        exchange.getResponseHeaders().set("Content-Type", "text/plain; version=0.0.4; charset=utf-8");
        exchange.sendResponseHeaders(code, body.length);
        try (var stream = exchange.getResponseBody()) {
            stream.write(body);
        }
    }

    private static void handle(HttpExchange exchange, int workMs) throws IOException {
        try (exchange) {
            if (!"GET".equals(exchange.getRequestMethod())) {
                exchange.getResponseHeaders().add("Allow", "GET");
                reply(exchange, 405, "method");
                return;
            }
            boolean ready = phase.get() == Phase.READY;
            switch (exchange.getRequestURI().getPath()) {
                case "/live" -> reply(exchange, 200, "alive");
                case "/ready" -> reply(exchange, ready ? 200 : 503, ready ? "ready" : "not ready");
                case "/metrics" -> reply(exchange, 200,
                    "# HELP orders_demo_ready Whether this instance accepts new work.\n" +
                    "# TYPE orders_demo_ready gauge\norders_demo_ready " + (ready ? 1 : 0) +
                    "\n# HELP orders_demo_completed_total Completed units of simulated work.\n" +
                    "# TYPE orders_demo_completed_total counter\norders_demo_completed_total " + completed.get());
                case "/demo" -> {
                    if (!ready) {
                        reply(exchange, 503, "not ready");
                        return;
                    }
                    System.out.println("ACCEPTED");
                    try {
                        Thread.sleep(workMs);
                    } catch (InterruptedException stopped) {
                        Thread.currentThread().interrupt();
                        reply(exchange, 503, "interrupted");
                        return;
                    }
                    completed.incrementAndGet();
                    reply(exchange, 200, "done");
                    System.out.println("COMPLETED");
                }
                default -> reply(exchange, 404, "not found");
            }
        }
    }

    public static void main(String[] args) throws Exception {
        int port = number("PORT", 8080, 65535);
        int startMs = number("STARTUP_MS", 1500, 30000);
        int workMs = number("WORK_MS", 3500, 4000);
        String bind = System.getenv().getOrDefault("BIND", "127.0.0.1");
        var server = HttpServer.create(new InetSocketAddress(bind, port), 32);
        var pool = Executors.newFixedThreadPool(8);
        server.setExecutor(pool);
        server.createContext("/", exchange -> handle(exchange, workMs));
        Runtime.getRuntime().addShutdownHook(new Thread(() -> {
            phase.set(Phase.DRAINING);
            System.out.println("DRAINING");
            // Пока обновляются маршруты, новые запросы на /demo получают 503.
            try {
                Thread.sleep(2500);
            } catch (InterruptedException interrupted) {
                Thread.currentThread().interrupt();
            }
            server.stop(5);
            pool.shutdown();
            System.out.println("STOPPED");
        }));
        server.start();
        System.out.println("LISTEN " + server.getAddress().getPort());
        Thread.sleep(startMs);
        if (phase.compareAndSet(Phase.STARTING, Phase.READY)) System.out.println("READY");
        new CountDownLatch(1).await();
    }
}
