# Карта курса

[Выбрать маршрут](README.md) · [Как начать работу](start.md) · [Как продолжить после обновления](continue.md)

В [программе курса](https://education.proselyte.net/student/course/89805) 64 лекции, 12 тестов и 12 практикумов. Чтобы открыть занятие, войдите в кабинет ученика. Если вы ещё не записались, откройте [страницу курса](https://education.proselyte.net/l/system-design).

Лекции и тесты открываются на платформе. Условия и инструкции к практикумам можно читать и без входа по ссылкам под списком занятий.

[Введение](#введение) · [М1](#м1-нефункциональные-требования) · [М2](#м2-монолитная-архитектура) · [М3](#м3-масштабирование-систем) · [М4](#м4-микросервисная-архитектура) · [М5](#м5-фундамент-распределённых-систем) · [М6](#м6-межсервисное-взаимодействие) · [М7](#м7-хранение-данных) · [М8](#м8-паттерны-надёжности-и-согласованности) · [М9](#м9-инфраструктура-и-поставка-изменений) · [М10](#м10-безопасность-систем) · [М11](#м11-наблюдаемость-и-отказоустойчивость-систем) · [М12](#м12-системы-в-жизни) · [Завершение](#завершение-курса)

## Введение

Магазин записал заказ, но ответ потерялся. Как выяснить, принял ли магазин повторный запрос за новую покупку?

- [Общие сведения о курсе](https://education.proselyte.net/student/course/89805/2219300)
- [Почему современные системы сложные](https://education.proselyte.net/student/course/89805/2219303)
- [Обзор курса и подходов к системному дизайну](https://education.proselyte.net/student/course/89805/2225216)
- [Глоссарий](https://education.proselyte.net/student/course/89805/3110250)

## М1. Нефункциональные требования

Что магазин обещает покупателю, когда возвращает номер заказа?

- [Нефункциональные требования (НФТ, Non-Functional Requirements)](https://education.proselyte.net/student/course/89805/2225214)
- [Доступность](https://education.proselyte.net/student/course/89805/2225491)
- [Надёжность](https://education.proselyte.net/student/course/89805/2225494)
- [Доступность vs Надёжность](https://education.proselyte.net/student/course/89805/3027031)
- [Latency и время ответа (Response Time)](https://education.proselyte.net/student/course/89805/3027340)
- [Масштабируемость](https://education.proselyte.net/student/course/89805/2225496)
- [Сопровождаемость](https://education.proselyte.net/student/course/89805/2225498)
- [Что такое высоконагруженная система (highload)?](https://education.proselyte.net/student/course/89805/2225213)
- [Нотация C4 и концепция Architecture First](https://education.proselyte.net/student/course/89805/3023491)
- [ADR (Architecture Decision Records)](https://education.proselyte.net/student/course/89805/3026944)
- [НФТ. Мини-квиз.](https://education.proselyte.net/student/course/89805/3027729)
- [Практикум. Что гарантирует ответ 201 в Orders](https://education.proselyte.net/student/course/89805/3003023)

[Условие на GitHub](practice/01/task.md) · [Инструкция и данные](practice/01/README.md) · [Схемы М1 до и после](orders/docs/evolution/01.md) · [Разбор ошибок М1](orders/docs/cases/01.md)

## М2. Монолитная архитектура

Кто продолжит обработку, если приложение остановилось после ответа 201 и ещё не успело обратиться в банк?

- [Монолитная архитектура](https://education.proselyte.net/student/course/89805/2225512)
- [Модульный монолит (Modular Monolith)](https://education.proselyte.net/student/course/89805/3027711)
- [Монолитная архитектура. Мини-квиз.](https://education.proselyte.net/student/course/89805/3027822)
- [Практикум. Обработка заказа после перезапуска](https://education.proselyte.net/student/course/89805/3023439)

[Условие на GitHub](practice/02/task.md) · [Инструкция и данные](practice/02/README.md) · [Схемы М2 до и после](orders/docs/evolution/02.md) · [Разбор ошибок М2](orders/docs/cases/02.md)

## М3. Масштабирование систем

Почему покупатели получают отказы, хотя p99 времени успешных ответов укладывается в 800 мс?

- [Масштабирование](https://education.proselyte.net/student/course/89805/2225551)
- [Rate Limiter](https://education.proselyte.net/student/course/89805/2219347)
- [Балансировка нагрузки](https://education.proselyte.net/student/course/89805/2219346)
- [API Gateway](https://education.proselyte.net/student/course/89805/2219348)
- [Масштабирование систем. Мини-квиз.](https://education.proselyte.net/student/course/89805/3027882)
- [Практикум. Расчёт мощности на час распродажи](https://education.proselyte.net/student/course/89805/3027883)

[Условие на GitHub](practice/03/task.md) · [Инструкция и данные](practice/03/README.md) · [Схемы М3 до и после](orders/docs/evolution/03.md) · [Разбор ошибок М3](orders/docs/cases/03.md)

## М4. Микросервисная архитектура

Два покупателя получили номера заказов. Кто решит, кому достанется последняя упаковка чая?

- [Микросервисная архитектура](https://education.proselyte.net/student/course/89805/2289509)
- [Микросервисная архитектура. Мини-квиз](https://education.proselyte.net/student/course/89805/2342260)
- [Практикум. Границы сервисов и последний товар на складе](https://education.proselyte.net/student/course/89805/2330667)

[Условие на GitHub](practice/04/task.md) · [Инструкция и данные](practice/04/README.md) · [Схемы М4 до и после](orders/docs/evolution/04.md) · [Разбор ошибок М4](orders/docs/cases/04.md)

## М5. Фундамент распределённых систем

Банк уже списал деньги. Как отличить задержку подтверждения от чтения устаревшей копии заказа?

- [Теорема CAP](https://education.proselyte.net/student/course/89805/2225243)
- [Модель PACELC](https://education.proselyte.net/student/course/89805/2225244)
- [Модели согласованности данных](https://education.proselyte.net/student/course/89805/2225245)
- [Время в распределённых системах](https://education.proselyte.net/student/course/89805/2225246)
- [Backpressure](https://education.proselyte.net/student/course/89805/2225247)
- [Фундамент распределенных систем. Мини-квиз.](https://education.proselyte.net/student/course/89805/3027885)
- [Практикум. Заказ оплачен, подтверждение задержалось](https://education.proselyte.net/student/course/89805/2343042)

[Условие на GitHub](practice/05/task.md) · [Инструкция и данные](practice/05/README.md) · [Схемы М5 до и после](orders/docs/evolution/05.md) · [Разбор ошибок М5](orders/docs/cases/05.md)

## М6. Межсервисное взаимодействие

Почему покупатель получил два письма и как найти место повторной отправки по журналам?

- [OSI](https://education.proselyte.net/student/course/89805/2225249)
- [DNS](https://education.proselyte.net/student/course/89805/2225248)
- [HTTP](https://education.proselyte.net/student/course/89805/2219324)
- [HTTPS](https://education.proselyte.net/student/course/89805/2219325)
- [mTLS](https://education.proselyte.net/student/course/89805/2219326)
- [gRPC](https://education.proselyte.net/student/course/89805/2219327)
- [Sync vs async](https://education.proselyte.net/student/course/89805/2219352)
- [Очереди сообщений](https://education.proselyte.net/student/course/89805/2219350)
- [Концепция pub/sub](https://education.proselyte.net/student/course/89805/2219351)
- [Межсервисное взаимодействие. Мини-квиз.](https://education.proselyte.net/student/course/89805/3027887)
- [Практикум. Два письма об одном заказе](https://education.proselyte.net/student/course/89805/2348133)

[Условие на GitHub](practice/06/task.md) · [Инструкция и данные](practice/06/README.md) · [Схемы М6 до и после](orders/docs/evolution/06.md) · [Разбор ошибок М6](orders/docs/cases/06.md)

## М7. Хранение данных

Хватит ли одного основного узла базы данных на час распродажи?

- [Основы БД](https://education.proselyte.net/student/course/89805/2219332)
- [Репликация БД](https://education.proselyte.net/student/course/89805/2219334)
- [Шардирование БД](https://education.proselyte.net/student/course/89805/2219336)
- [Кэширование данных](https://education.proselyte.net/student/course/89805/2219344)
- [CDN](https://education.proselyte.net/student/course/89805/2219353)
- [Хранение данных. Мини-квиз.](https://education.proselyte.net/student/course/89805/3027886)
- [Практикум. Объём данных и нагрузка на хранилище Orders](https://education.proselyte.net/student/course/89805/2366043)

[Условие на GitHub](practice/07/task.md) · [Инструкция и данные](practice/07/README.md) · [Схемы М7 до и после](orders/docs/evolution/07.md) · [Разбор ошибок М7](orders/docs/cases/07.md)

## М8. Паттерны надёжности и согласованности

Как убедиться, что при повторной доставке события склад не зарезервировал последнюю упаковку дважды?

- [Saga](https://education.proselyte.net/student/course/89805/2225251)
- [Outbox/Inbox](https://education.proselyte.net/student/course/89805/2225252)
- [CDC (Change Data Capture)](https://education.proselyte.net/student/course/89805/2225253)
- [Идемпотентность операций](https://education.proselyte.net/student/course/89805/2225254)
- [Транзакции и уровни изоляции](https://education.proselyte.net/student/course/89805/2225255)
- [Дедупликация](https://education.proselyte.net/student/course/89805/2225256)
- [CQRS](https://education.proselyte.net/student/course/89805/3014614)
- [Паттерны надежности и согласованности. Мини-квиз.](https://education.proselyte.net/student/course/89805/3027888)
- [Практикум. Повтор запроса и конкуренция за резерв](https://education.proselyte.net/student/course/89805/3027889)

[Условие на GitHub](practice/08/task.md) · [Инструкция и данные](practice/08/README.md) · [Схемы М8 до и после](orders/docs/evolution/08.md) · [Разбор ошибок М8](orders/docs/cases/08.md)

## М9. Инфраструктура и поставка изменений

Что произойдёт с новыми заказами, если откатить приложение после изменения схемы данных?

- [Контейнеризация и оркестрация](https://education.proselyte.net/student/course/89805/2225259)
- [Service Mesh](https://education.proselyte.net/student/course/89805/2225260)
- [GitOps](https://education.proselyte.net/student/course/89805/2225261)
- [Стратегии релизов без downtime](https://education.proselyte.net/student/course/89805/2225262)
- [Миграции баз данных без остановки сервиса](https://education.proselyte.net/student/course/89805/2225263)
- [Инфраструктура и поставка изменений. Мини-квиз.](https://education.proselyte.net/student/course/89805/3027897)
- [Практикум. Откат Orders после изменения схемы данных](https://education.proselyte.net/student/course/89805/3027909)

[Условие на GitHub](practice/09/task.md) · [Инструкция и данные](practice/09/README.md) · [Схемы М9 до и после](orders/docs/evolution/09.md) · [Разбор ошибок М9](orders/docs/cases/09.md)

## М10. Безопасность систем

В обоих магазинах есть заказ 42. Почему сотрудник одного магазина видит сумму из другого?

- [OAuth2 и OIDC](https://education.proselyte.net/student/course/89805/2225265)
- [Multi-tenancy и изоляция данных](https://education.proselyte.net/student/course/89805/2225266)
- [Базовая модель угроз](https://education.proselyte.net/student/course/89805/2225267)
- [Безопасность систем. Мини-квиз.](https://education.proselyte.net/student/course/89805/3027904)
- [Практикум. Изоляция заказов двух магазинов](https://education.proselyte.net/student/course/89805/3027908)

[Условие на GitHub](practice/10/task.md) · [Инструкция и данные](practice/10/README.md) · [Схемы М10 до и после](orders/docs/evolution/10.md) · [Разбор ошибок М10](orders/docs/cases/10.md)

## М11. Наблюдаемость и отказоустойчивость систем

Один магазин сообщает об отказе банка, другой ждёт подтверждения оплаты. Нужно ли останавливать приём заказов?

- [Наблюдаемость: метрики, логи и трассировки](https://education.proselyte.net/student/course/89805/4585900)
- [SLI, SLO и алертинг](https://education.proselyte.net/student/course/89805/4585901)
- [High Availability](https://education.proselyte.net/student/course/89805/2219356)
- [Disaster recovery / RTO / RPO](https://education.proselyte.net/student/course/89805/2219357)
- [Наблюдаемость и отказоустойчивость систем. Мини-квиз](https://education.proselyte.net/student/course/89805/3027911)
- [Практикум. Расследование задержки оплаты и восстановление](https://education.proselyte.net/student/course/89805/3027912)

[Условие на GitHub](practice/11/task.md) · [Инструкция и данные](practice/11/README.md) · [Схемы М11 до и после](orders/docs/evolution/11.md) · [Разбор ошибок М11](orders/docs/cases/11.md)

## М12. Системы в жизни

Как показать команде, что ваша система выполнит обещание клиенту, даже если следующий вызов завершится по таймауту?

- [Трёхзвенная архитектура на практике](https://education.proselyte.net/student/course/89805/2219359)
- [Event-Driven системы на практике](https://education.proselyte.net/student/course/89805/2219360)
- [Потоковая обработка данных](https://education.proselyte.net/student/course/89805/2225257)
- [Платёжный кошелёк](https://education.proselyte.net/student/course/89805/2225258)
- [Системы в жизни. Мини-квиз](https://education.proselyte.net/student/course/89805/3027913)
- [Итоговый проект. Две версии решения и защита архитектуры](https://education.proselyte.net/student/course/89805/3027062)

[Условие на GitHub](practice/12/task.md) · [Инструкция и данные](practice/12/README.md) · [Схемы М12 до и после](orders/docs/evolution/12.md) · [Разбор ошибок М12](orders/docs/cases/12.md)

## Завершение курса

Что вы измерите через месяц, чтобы решить, пора ли пересмотреть архитектуру?

- [Итоги курса и что дальше](https://education.proselyte.net/student/course/89805/4585903)

[Проверить статус завершения курса](https://education.proselyte.net/student/course/89805/completion)
