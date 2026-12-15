package calc;

import io.grpc.Server;
import io.grpc.netty.shaded.io.grpc.netty.NettyServerBuilder;
import java.io.IOException;
import java.net.InetSocketAddress;
import java.util.concurrent.TimeUnit;

public final class CalculatorServer {
    public static Server start(int port) throws IOException {
        return NettyServerBuilder.forAddress(new InetSocketAddress("127.0.0.1", port))
                .addService(new CalculatorService()).build().start();
    }

    public static void main(String[] args) throws Exception {
        Server server = start(9090);
        try {
            server.awaitTermination(30, TimeUnit.SECONDS);
        } finally {
            server.shutdownNow().awaitTermination(3, TimeUnit.SECONDS);
        }
    }
}
