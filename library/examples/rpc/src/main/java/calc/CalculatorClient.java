package calc;

import io.grpc.ManagedChannel;
import io.grpc.ManagedChannelBuilder;
import java.util.concurrent.TimeUnit;

public final class CalculatorClient {
    public static int sum(int port, int a, int b) throws InterruptedException {
        ManagedChannel channel = ManagedChannelBuilder.forAddress("127.0.0.1", port)
                .usePlaintext().disableRetry().build();
        try {
            AddRequest request = AddRequest.newBuilder().setA(a).setB(b).build();
            return CalculatorGrpc.newBlockingStub(channel)
                    .withDeadlineAfter(3, TimeUnit.SECONDS).add(request).getSum();
        } finally {
            channel.shutdownNow().awaitTermination(2, TimeUnit.SECONDS);
        }
    }

    public static void main(String[] args) throws InterruptedException {
        System.out.println("Received sum = " + sum(9090, 5, 7));
    }
}
