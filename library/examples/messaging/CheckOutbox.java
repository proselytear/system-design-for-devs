/*
 * Из каталога messaging на JDK 17 или новее
 * java --source 17 CheckOutbox.java
 *
 * Пользователь и событие его регистрации уже зафиксированы вместе.
 * Один издатель, один потребитель и один обработчик почты. В примере одно
 * событие порождает одно письмо, поэтому ключом служит идентификатор события.
 * Считаем, что успешный результат send означает подтверждение брокера.
 *
 * Настоящие здесь CompletableFuture, ожидание с таймаутом и второй поток.
 * Брокер, хранилища и почтовый провайдер заменены объектами в памяти.
 * Атомарность моделируется заменой снимка. Остановку имитирует исключение.
 * Тест не проверяет конфигурацию Kafka, SQL, изоляцию транзакций, смещения
 * в Kafka, перезапуск JVM или доставку письма в почтовый ящик.
 */
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.*;

public class CheckOutbox {
    static final String TOPIC = "user.events";
    record Event(String id, String payload) {}
    static final Event EVENT = new Event("evt-42", "UserRegistered:42");

    static void check(boolean ok, String message) {
        if (!ok) throw new AssertionError(message);
    }

    static class Crash extends RuntimeException {
        private static final long serialVersionUID = 1L;
    }

    static class Outbox {
        final Event event = EVENT;
        volatile boolean published;
        void markPublished(String id) {
            check(event.id().equals(id), "Попытка отметить другое событие");
            published = true;
        }
    }

    // Поток теста узнаёт, когда издатель начал ждать результат send.
    static class Reply extends CompletableFuture<Void> {
        final CountDownLatch waiting = new CountDownLatch(1);
        @Override public Void get(long timeout, TimeUnit unit)
                throws InterruptedException, ExecutionException, TimeoutException {
            check(timeout == 5 && unit == TimeUnit.SECONDS, "Неверный таймаут");
            waiting.countDown();
            return super.get(timeout, unit);
        }
    }

    static class FakeKafkaTemplate {
        final List<Event> attempts = new ArrayList<>();
        final List<Event> accepted = new ArrayList<>();
        Reply next = new Reply();

        CompletableFuture<Void> send(String topic, String id, String payload) {
            check("user.events".equals(topic), "Другое имя топика");
            attempts.add(new Event(id, payload));
            return next;
        }

        void acknowledge() {
            accepted.add(attempts.get(attempts.size() - 1));
            check(next.complete(null), "Результат уже задан");
        }
    }

    static void publish(Outbox store, FakeKafkaTemplate kafkaTemplate, boolean crashAfterAck)
            throws InterruptedException, ExecutionException, TimeoutException {
        if (store.published) return;
        Event e = store.event;
        kafkaTemplate.send(TOPIC, e.id(), e.payload()).get(5, TimeUnit.SECONDS);
        if (crashAfterAck) throw new Crash();
        store.markPublished(e.id());
    }

    enum Result { SUCCESS, ASYNC_ERROR, TIMEOUT, CRASH_AFTER_ACK }

    static void attempt(Outbox store, FakeKafkaTemplate kafka, Result result) throws Exception {
        Reply reply = kafka.next = new Reply();
        FutureTask<Void> task = new FutureTask<>(() -> {
            publish(store, kafka, result == Result.CRASH_AFTER_ACK);
            return null;
        });
        Thread publisher = new Thread(task, "publisher");
        publisher.setDaemon(true);
        publisher.start();
        check(reply.waiting.await(3, TimeUnit.SECONDS), "Издатель не ждёт подтверждения");
        check(!store.published, "Преждевременная отметка");
        var refusal = new IllegalStateException("Отправка отклонена");
        switch (result) {
            case ASYNC_ERROR -> reply.completeExceptionally(refusal);
            case SUCCESS, CRASH_AFTER_ACK -> kafka.acknowledge();
            case TIMEOUT -> { /* Подтверждение придёт после завершения ожидания. */ }
        }
        try {
            task.get(8, TimeUnit.SECONDS);
            check(result == Result.SUCCESS && store.published, "Неожиданный результат публикации");
        } catch (ExecutionException ex) {
            Throwable cause = ex.getCause();
            boolean expected = switch (result) {
                case ASYNC_ERROR -> cause instanceof ExecutionException && cause.getCause() == refusal;
                case TIMEOUT -> cause instanceof TimeoutException;
                case CRASH_AFTER_ACK -> cause instanceof Crash;
                case SUCCESS -> false;
            };
            if (!expected) throw ex;
            check(!store.published, "Повтор заблокирован после сбоя");
        }
    }

    static List<Event> testPublisher(Result result) throws Exception {
        Outbox store = new Outbox();
        FakeKafkaTemplate kafka = new FakeKafkaTemplate();
        attempt(store, kafka, result);
        if (result == Result.TIMEOUT) {
            kafka.acknowledge();
            check(!store.published, "Запоздалый ответ изменил локальную отметку");
        }
        if (result != Result.SUCCESS) attempt(store, kafka, Result.SUCCESS);
        publish(store, kafka, false);
        int sends = result == Result.SUCCESS ? 1 : 2;
        int copies = result == Result.TIMEOUT || result == Result.CRASH_AFTER_ACK ? 2 : 1;
        check(kafka.attempts.size() == sends && kafka.attempts.stream().allMatch(EVENT::equals),
              "Изменились число попыток, ключ или данные события");
        check(kafka.accepted.size() == copies, "Неверное число принятых записей");
        System.out.printf("PASS %s. Попыток %d, записей в топике %d%n", result, sends, copies);
        return kafka.accepted;
    }

    enum Stop { AFTER_INBOX, BEFORE_COMMIT, NONE }
    enum Status { PENDING, UNKNOWN, ACCEPTED }
    record Tables(Set<String> inbox, Map<String, Status> mailJobs) {}

    static class Consumer {
        Tables committed = new Tables(Set.of(), Map.of());

        boolean receive(Event e, Stop stop) {
            var inbox = new HashSet<>(committed.inbox());
            var jobs = new HashMap<>(committed.mailJobs());
            if (!inbox.add(e.id())) return false;
            if (stop == Stop.AFTER_INBOX) throw new Crash();
            jobs.put(e.id(), Status.PENDING);
            if (stop == Stop.BEFORE_COMMIT) throw new Crash();
            committed = new Tables(Set.copyOf(inbox), Map.copyOf(jobs));
            return true;
        }

        void update(String id, Status status) {
            var jobs = new HashMap<>(committed.mailJobs());
            check(jobs.replace(id, status) != null, "Нет почтовой задачи");
            committed = new Tables(committed.inbox(), Map.copyOf(jobs));
        }
    }

    static void testConsumer(List<Event> copies) {
        Consumer db = new Consumer();
        for (Stop stop : List.of(Stop.AFTER_INBOX, Stop.BEFORE_COMMIT)) {
            try {
                db.receive(copies.get(0), stop);
                throw new AssertionError("Ожидался откат");
            } catch (Crash expected) {
                check(db.committed.inbox().isEmpty() && db.committed.mailJobs().isEmpty(),
                      "Частичная фиксация");
            }
        }
        check(db.receive(copies.get(0), Stop.NONE), "Потерян повтор после отката");
        check(!db.receive(copies.get(1), Stop.NONE), "Дубль обработан повторно");
        check(db.committed.equals(new Tables(Set.of(EVENT.id()), Map.of(EVENT.id(), Status.PENDING))),
              "Ожидалась одна запись inbox и одна задача mail_jobs");
        System.out.println("PASS Два отката и повторная доставка. В inbox и mail_jobs по одной записи");
    }

    enum MailResult { REQUEST_LOST, RESPONSE_LOST, CRASH_AFTER_ACCEPT, SUCCESS }

    static class Provider {
        final Set<String> keys = new HashSet<>();
        final boolean idempotent;
        int accepted;
        Provider(boolean idempotent) { this.idempotent = idempotent; }

        void send(String key, MailResult result) throws TimeoutException {
            if (result == MailResult.REQUEST_LOST) throw new TimeoutException();
            // Повтор с тем же ключом и содержимым попадает в срок хранения ключа.
            if (!idempotent || keys.add(key)) accepted++;
            if (result == MailResult.RESPONSE_LOST) throw new TimeoutException();
        }
    }

    static void deliver(Consumer db, String id, Provider provider, MailResult result) {
        if (db.committed.mailJobs().get(id) == Status.ACCEPTED) return;
        try {
            provider.send(id, result);
            if (result == MailResult.CRASH_AFTER_ACCEPT) throw new Crash();
            db.update(id, Status.ACCEPTED);
        } catch (TimeoutException unknown) {
            db.update(id, Status.UNKNOWN);
        }
    }

    static void testMail(boolean idempotent, MailResult result) {
        Consumer db = new Consumer();
        db.receive(EVENT, Stop.NONE);
        Provider provider = new Provider(idempotent);
        String id = EVENT.id();
        try {
            deliver(db, id, provider, result);
            check(result != MailResult.CRASH_AFTER_ACCEPT, "Ожидалась остановка");
        } catch (Crash expected) {
            check(result == MailResult.CRASH_AFTER_ACCEPT, "Неожиданная остановка");
        }
        Status before = db.committed.mailJobs().get(id);
        int acceptedBefore = provider.accepted;
        check(before == (result == MailResult.CRASH_AFTER_ACCEPT ? Status.PENDING : Status.UNKNOWN),
              "Ошибочный локальный статус");
        check(provider.accepted == (result == MailResult.REQUEST_LOST ? 0 : 1), "Неверный приём");
        // Намеренный повтор даже без гарантии провайдера, чтобы воспроизвести дубль.
        deliver(db, id, provider, MailResult.SUCCESS);
        check(db.committed.mailJobs().get(id) == Status.ACCEPTED, "Нет результата повтора");
        check(provider.accepted == (idempotent || result == MailResult.REQUEST_LOST ? 1 : 2),
              "Неверное число принятых отправлений");
        System.out.printf("PASS %s. Ключ у шлюза %s. Статус %s, принято %d. После повтора %s, принято %d%n",
                result, idempotent ? "есть" : "отсутствует", before, acceptedBefore,
                db.committed.mailJobs().get(id), provider.accepted);
    }

    public static void main(String[] args) throws Exception {
        testPublisher(Result.SUCCESS);
        testPublisher(Result.ASYNC_ERROR);
        testConsumer(testPublisher(Result.CRASH_AFTER_ACK));
        testPublisher(Result.TIMEOUT);
        for (boolean idempotent : List.of(true, false)) {
            testMail(idempotent, MailResult.REQUEST_LOST);
            testMail(idempotent, MailResult.RESPONSE_LOST);
            testMail(idempotent, MailResult.CRASH_AFTER_ACCEPT);
        }
    }
}
