package calc;

import io.grpc.Status;
import io.grpc.stub.StreamObserver;

public final class CalculatorService extends CalculatorGrpc.CalculatorImplBase {
    @Override
    public void add(AddRequest request, StreamObserver<AddResponse> out) {
        final int sum;
        try {
            sum = Math.addExact(request.getA(), request.getB());
        } catch (ArithmeticException overflow) {
            out.onError(Status.OUT_OF_RANGE
                    .withDescription("Сумма вне диапазона int32")
                    .asRuntimeException());
            return;
        }
        out.onNext(AddResponse.newBuilder().setSum(sum).build());
        out.onCompleted();
    }
}
