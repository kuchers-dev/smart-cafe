# Smart Cafe

Асинхронный API кафе на FastAPI. Версия 0.1.0.dev8. Ветка dev.
Один этап включает реализацию, тесты и документацию.

## Windows

В PowerShell из корня проекта при запущенном Docker Desktop выполните

```powershell
docker compose up --build -d
docker compose exec api python -m alembic current
Invoke-RestMethod http://localhost:8000/ready
```

Compose использует compose.yaml и compose.override.yaml. Оставьте настройки
PostgreSQL и Redis в .env и задайте непустой KC_ADMIN_PASSWORD для первого
запуска Keycloak. Не коммитьте .env. API применяет миграции при старте.
Остановка с сохранением данных в томах pgdata и kcdata — docker compose down.

Для запуска API из локальной .venv с установленными зависимостями выполните

```powershell
docker compose stop api
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

## Доступ

В http://localhost:8080/admin войдите как local-admin в master.
В realm smart-cafe создайте пользователей, задайте пароли и роли realm.
В http://localhost:8000/docs нажмите Authorize. Клиент smart-cafe-swagger
использует Authorization Code с PKCE. После смены роли обновите токен.

GET /health проверяет процесс, GET /ready проверяет PostgreSQL и Redis.
GET /api/employees/me и GET /api/employees доступны активным сотрудникам.
Профиль создаётся при первом защищённом запросе. Только admin может
отправить PATCH /api/employees/{subject} с {"blocked":true} или
{"blocked":false} для другого сотрудника. Блокировка действует сразу.

## Меню

Под /api/menu доступны categories, tags, ingredients и dishes.
GET и POST работают с коллекцией, GET, PUT и DELETE — с записью по ID.
PUT заменяет запись, DELETE архивирует её с сохранением уникальности имени.
Чтение доступно всем ролям, поиск по названию исключает роль security
без других ролей. Изменения и просмотр архива блюд доступны admin.

Создайте категорию и тег с name, ингредиенты с name и unit (g, ml, pcs).
Единица неизменна. Связанные с активными блюдами записи нельзя архивировать.
Пример POST /api/menu/dishes

```json
{
  "name": "Латте",
  "category_id": 1,
  "price": "220.50",
  "minutes": 5,
  "tag_ids": [1],
  "recipe": [{"ingredient_id": 1, "amount": "120.000"}]
}
```

Рецепт задаётся на порцию. Для pcs нужны целые числа. Цена имеет до двух
знаков после запятой, количество до трёх. Повторы тегов и ингредиентов
запрещены. Фото задаётся ссылкой photo_url. GET /api/menu/dishes принимает
q, category_id, tag_id, sort (name, price, minutes), desc, offset,
limit (1–100) и archived.

## Склад

GET /api/stock показывает активные ингредиенты. free = total - reserved.
До первой поставки остаток равен нулю. POST /api/stock/movements принимает
kind, ingredient_id, amount и reason. delivery и write_off принимают
положительное количество, adjustment — ненулевое изменение со знаком.
Повтор создаёт новое движение. Архивирование с остатком запрещено.

Менеджер проводит все операции. Повар и бариста могут списывать продукты.
GET /api/stock/movements доступен manager, admin и security с фильтрами
ingredient_id и limit. GET /api/stock/availability показывает порции,
only_stopped=true оставляет стоп-лист. PUT /api/stock/stop/{dish_id}
принимает stopped и reason от manager и admin. Снятие ручного стопа
не отменяет нехватку продуктов.

## Смены и заказы

POST /api/shifts открывает одну смену сотрудника. GET /api/shifts/current
показывает её. Официант работает со своими заказами, менеджер также с чужими.
POST /api/orders создаёт черновик в открытой смене.

```json
{"kind":"hall","table_number":4,"items":[{"dish_id":1,"quantity":2}]}
```

Для takeaway пропустите table_number. Заказ и позиции допускают comment.
Цена и рецепт сохраняются при добавлении. Черновик не резервирует продукты.
GET /api/orders выбирает текущую смену или указанную в shift_id.
GET /api/orders/{key} возвращает один заказ. PUT /api/orders/{key} заменяет
черновик целиком. Передайте version и весь массив items с id старых строк.
Новые строки идут без id, пропущенные удаляются.

POST /api/orders/{key}/duplicate копирует заказ по актуальному меню.
POST /api/shifts/{key}/close закрывает свою смену и отменяет черновики
с причиной shift_closed. Незавершённые подтверждённые заказы мешают закрытию.

## Резервы и отмены

Для каждого нового действия передайте текущую version и новый заголовок
Idempotency-Key из 1–100 латинских букв, цифр или символов . _ : -
Повтор успешного действия с тем же телом, ключом, сотрудником и заказом
возвращает сохранённый ответ. За актуальным состоянием обращайтесь к GET.

| POST под /api/orders/{key} | Тело запроса |
| --- | --- |
| /confirm | {"version":1} |
| /items | {"version":2,"dish_id":1,"quantity":1} |
| /cancel | {"version":3,"item_id":2,"reason":"Отказ от позиции"} |
| /cancel | {"version":4,"reason":"Отказ от заказа"} |

Подтверждение резервирует все ингредиенты одной транзакцией. Дозаказ
резервирует только новую строку. При нехватке или стопе операция откатывается.
Отмена позиции снимает всю строку. Отмена последней строки или всего заказа
оставляет состав и сумму для истории, меняет статус на cancelled и снимает
остаток резерва. Отмена черновика склад не меняет. До готовки total на складе
не уменьшается. В reservations.amount хранится активный резерв, в released
сумма освобождений. order_events хранит запрос, изменение резерва и ответ.

## Кухня, бар и выдача

Путь /api/kitchen. GET /queue возвращает незавершённые позиции.
Тег bar направляет блюдо бариста (barista), остальные блюда получает
повар (cook). При старте станция фиксируется. Менеджер видит обе очереди.
Для каждого POST нужны Idempotency-Key и текущая версия всего заказа.

| POST | Пример тела |
| --- | --- |
| /{key}/work | {"action":"start","item_id":7,"version":2} |
| /{key}/work | {"action":"finish","item_id":7,"version":3} |
| /{key}/complete | {"version":4} |
| /{key}/abort | {"version":3,"reason":"Гость ушёл"} |

start списывает всю позицию по сохранённому рецепту, уменьшает total
и reserved, создаёт движения consumption. После первого старта заказ
переходит в cooking. finish последней позиции переводит его в ready.
Официант видит свои готовые заказы через GET /notifications, менеджер
видит все. После выдачи через complete заказ получает статус completed
и исчезает из уведомлений. При конфликте версии обновите очередь.

Отмену во время cooking выполняет менеджер через abort. Уже списанные
ингредиенты остаются в расходе. Резерв неначатых позиций освобождается.
До начала готовки используйте /api/orders/{key}/cancel.

PostgreSQL отправляет события order_events в канал cafe_orders при
фиксации транзакции. LISTEN получает только новые сообщения. После
переподключения перечитайте очередь и уведомления через GET. Поле
published_at отмечает публикацию и не подтверждает получение.

401 означает проблему авторизации, 403 — нехватку прав, 404 — недоступную
запись, 409 — конфликт состояния, версии, ключа или остатка, 422 — ошибку ввода.

## Тесты

Python 3.13 или 3.14 с dev-зависимостями. Для тестов с RUN_DB_TESTS нужен Docker.

```powershell
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m mypy
$env:RUN_DB_TESTS = "1"
.\.venv\Scripts\python.exe -m pytest -v
Remove-Item Env:RUN_DB_TESTS
```

Testcontainers запускает отдельные базы. При 100 подтверждениях на 10 порций
ожидаются 10 успешных заказов и 90 конфликтов. При двух списаниях по 80
из 100 ожидаются один конфликт и остаток 20. Десять одинаковых запросов
start должны привести к одному списанию по рецепту.

## Миграции

- 0001 — начало истории.
- 0002 — employees и block_events.
- 0003 — categories, tags, ingredients, dishes, dish_tags и recipes.
- 0004 — inventory, manual_stops и stock_movements.
- 0005 — shifts, orders и order_items.
- 0006 — reservations и order_events.
- 0007 — preparations и публикация событий PostgreSQL.

## Этапы

1. FastAPI, настройки, ошибки и логи.
2. Docker, PostgreSQL, Redis, Alembic, Repository и Unit of Work.
3. Keycloak, сотрудники, роли и аудит блокировок.
4. Меню, рецептуры, теги и архивирование.
5. Поставки, остатки, списания и стоп-лист.
6. Смены и черновики заказов.
7. Резервы, дозаказы, идемпотентность и отмены.
8. Кухня, бар, уведомления и выдача — текущий этап.
9. Фоновые задачи и кеш.
10. Выручка, расход, отмены и CSV.
11. Аудит и защитные тесты SQL-инъекций, IDOR и массового присваивания.
12. Нагрузочные тесты и конкурентное резервирование.
13. Метрики, логи и трассировка.
14. Рекомендации, замены, прогноз спроса, аномалии и OCR.
15. CI/CD и выпуск.