package calc;

import example.GreeterGrpc;
import example.Greeting;
import io.grpc.*;
import io.grpc.netty.shaded.io.grpc.netty.NettyServerBuilder;
import io.grpc.stub.StreamObserver;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.Timeout;
import java.net.InetSocketAddress;
import static java.util.concurrent.TimeUnit.SECONDS;
import static org.junit.jupiter.api.Assertions.*;

@Timeout(12)
class LectureTest {
    @Test void calculator() throws Exception {
        Server server = CalculatorServer.start(0);
        try {
            int sum = CalculatorClient.sum(server.getPort(), 5, 7);
            assertEquals(12, sum);
            System.out.println("PASS Calculator. Received sum = " + sum);
            var overflow = assertThrows(StatusRuntimeException.class, () ->
                CalculatorClient.sum(server.getPort(), Integer.MAX_VALUE, 1));
            assertEquals(Status.Code.OUT_OF_RANGE, overflow.getStatus().getCode());
            System.out.println("PASS Calculator. Переполнение int32 отклонено с OUT_OF_RANGE");
        } finally {
            server.shutdownNow().awaitTermination(2, SECONDS);
        }
    }

    @Test void greeting() throws Exception {
        var service = new GreeterGrpc.GreeterImplBase() {
            @Override public void sayHello(Greeting.HelloRequest in, StreamObserver<Greeting.HelloReply> out) {
                out.onNext(Greeting.HelloReply.newBuilder().setGreeting("Привет, " + in.getName()).build());
                out.onCompleted();
            }
        };
        Server server = NettyServerBuilder.forAddress(new InetSocketAddress("127.0.0.1", 0))
                .addService(service).build().start();
        ManagedChannel channel = ManagedChannelBuilder.forAddress("127.0.0.1", server.getPort())
                .usePlaintext().disableRetry().build();
        try {
            var request = Greeting.HelloRequest.newBuilder().setName("Лена").build();
            var response = GreeterGrpc.newBlockingStub(channel).withDeadlineAfter(3, SECONDS).sayHello(request);
            assertEquals("Привет, Лена", response.getGreeting());
            System.out.println("PASS Greeter. " + response.getGreeting());
        } finally {
            channel.shutdownNow().awaitTermination(2, SECONDS);
            server.shutdownNow().awaitTermination(2, SECONDS);
        }
    }
}
