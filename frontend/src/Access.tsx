import {
  useEffect,
  useState,
} from "react";

import {
  getEmployees,
  changeEmployeeAccess,
  request,
  type Employee,
  type User,
} from "./api";

import "./access.css";


// ==========================================
// Типы данных
// ==========================================

type EventRow = {
  id: number;
  actor: string | null;
  request_id: string;
  method: string;
  route: string;
  status: number;
  created_at: string;
};


// ==========================================
// Обработка ошибок
// ==========================================

const msg = (error: unknown) =>
  error instanceof Error
    ? error.message
    : "Не удалось получить данные";


// ==========================================
// Управление сотрудниками
// ==========================================

export function Staff({
  user,
}: {
  user: User;
}) {
  const [rows, set] =
    useState<Employee[] | null>(null);

  const [q, search] =
    useState("");

  const [mode, filter] =
    useState("");

  const [busy, lock] =
    useState(false);

  const [err, error] =
    useState("");

  const [info, tell] =
    useState("");


  // ========================================
  // Загрузка сотрудников
  // ========================================

  useEffect(() => {
    let active = true;

    getEmployees()
      .then((employees) => {
        if (active) {
          set(employees);
        }
      })
      .catch((e) => {
        if (active) {
          error(msg(e));
        }
      });

    return () => {
      active = false;
    };
  }, []);


  // ========================================
  // Блокировка и разблокировка
  // ========================================

  async function toggle(
    employee: Employee,
  ) {
    if (
      busy ||
      employee.subject === user.sub
    ) {
      return;
    }

    const verb = employee.blocked
      ? "Разблокировать"
      : "Заблокировать";

    if (
      !confirm(
        verb +
          " доступ к Smart Cafe для " +
          employee.username +
          "?",
      )
    ) {
      return;
    }

    lock(true);

    error("");

    tell("");

    try {
      const result =
        await changeEmployeeAccess(
          employee.subject,
          !employee.blocked,
        );

      set((old) =>
        old &&
        old.map((current) =>
          current.subject ===
          result.subject
            ? result
            : current,
        ),
      );

      tell(
        result.username +
          (
            result.blocked
              ? " — доступ закрыт"
              : " — доступ восстановлен"
          ),
      );
    } catch (e) {
      error(
        msg(e) +
          " Обновите список перед повтором.",
      );
    } finally {
      lock(false);
    }
  }


  // ========================================
  // Проверка загрузки
  // ========================================

  if (!rows) {
    return (
      <article>
        {err || "Загрузка сотрудников…"}
      </article>
    );
  }


  // ========================================
  // Статистика
  // ========================================

  const blocked = rows.filter(
    (employee) => employee.blocked,
  ).length;


  // ========================================
  // Поиск и фильтрация
  // ========================================

  const visible = rows.filter(
    (employee) =>
      (
        !mode ||
        mode ===
          (
            employee.blocked
              ? "blocked"
              : "active"
          )
      ) &&
      (
        employee.username +
        " " +
        employee.subject
      )
        .toLowerCase()
        .includes(
          q.trim().toLowerCase(),
        ),
  );


  // ========================================
  // Интерфейс сотрудников
  // ========================================

  return (
    <div className="access">

      {/* Статистика */}

      <div className="cards">
        <article>
          Сотрудники

          <strong>
            {rows.length}
          </strong>
        </article>

        <article>
          Доступ открыт

          <strong>
            {rows.length - blocked}
          </strong>
        </article>

        <article>
          Заблокированы

          <strong>
            {blocked}
          </strong>
        </article>
      </div>


      {/* Панель поиска */}

      <div className="accessTools">
        <input
          type="search"
          placeholder="Логин или ID"
          value={q}
          onChange={(event) =>
            search(event.target.value)
          }
        />

        <select
          aria-label="Доступ"
          value={mode}
          onChange={(event) =>
            filter(event.target.value)
          }
        >
          <option value="">
            Все сотрудники
          </option>

          <option value="active">
            Доступ открыт
          </option>

          <option value="blocked">
            Заблокированы
          </option>
        </select>
      </div>


      {/* Информация */}

      <small>
        Профиль появляется после первого
        обращения к API. Роли и пароли
        меняются в Keycloak.
      </small>


      {/* Уведомления */}

      {info && (
        <div role="status">
          {info}
        </div>
      )}

      {err && (
        <div
          className="bad"
          role="alert"
        >
          {err}
        </div>
      )}


      {/* Пустой результат */}

      {!visible.length && (
        <article>
          Сотрудники не найдены
        </article>
      )}


      {/* Список сотрудников */}

      {visible.map((employee) => (
        <article
          key={employee.subject}
          className="accessRow"
        >
          <div>
            <b>
              {employee.username}
            </b>

            <small>
              {employee.subject}
            </small>
          </div>


          {/* Состояние доступа */}

          <b
            className={
              employee.blocked
                ? "bad"
                : "ready"
            }
          >
            {employee.blocked
              ? "Заблокирован"
              : "Доступ открыт"}
          </b>


          {/* Действия администратора */}

          {employee.subject ===
          user.sub ? (
            <small>
              Ваш профиль
            </small>
          ) : (
            <button
              disabled={busy || !!err}
              onClick={() =>
                toggle(employee)
              }
            >
              {employee.blocked
                ? "Разблокировать"
                : "Заблокировать"}
            </button>
          )}
        </article>
      ))}
    </div>
  );
}


// ==========================================
// Журнал аудита
// ==========================================

export function Audit() {
  const [rows, set] =
    useState<EventRow[]>([]);

  const [status, apply] =
    useState("");

  const [q, search] =
    useState("");

  const [before, cursor] =
    useState(0);

  const [more, next] =
    useState(false);

  const [busy, lock] =
    useState(true);

  const [err, error] =
    useState("");

  const [tick, retry] =
    useState(0);


  // ========================================
  // Загрузка событий
  // ========================================

  useEffect(() => {
    let active = true;

    lock(true);

    error("");


    // Получаем 51 запись, чтобы определить,
    // существует ли следующая страница.

    const params = new URLSearchParams({
      limit: "51",
    });


    if (status) {
      params.set(
        "status",
        status,
      );
    }


    if (before) {
      params.set(
        "before_id",
        String(before),
      );
    }


    request<EventRow[]>(
      "/audit?" + params.toString(),
    )
      .then((data) => {
        if (!active) {
          return;
        }

        const chunk = data.slice(
          0,
          50,
        );

        set((old) =>
          before
            ? [
                ...old,
                ...chunk,
              ]
            : chunk,
        );

        next(data.length > 50);
      })
      .catch((e) => {
        if (active) {
          error(msg(e));
        }
      })
      .finally(() => {
        if (active) {
          lock(false);
        }
      });


    return () => {
      active = false;
    };
  }, [
    before,
    status,
    tick,
  ]);


  // ========================================
  // Поиск по загруженным событиям
  // ========================================

  const visible = rows.filter(
    (event) =>
      [
        event.request_id,
        event.actor,
        event.method,
        event.route,
      ]
        .join(" ")
        .toLowerCase()
        .includes(
          q.trim().toLowerCase(),
        ),
  );


  // ========================================
  // Интерфейс аудита
  // ========================================

  return (
    <div className="access">

      {/* Фильтрация по HTTP-статусу */}

      <form
        className="accessTools"
        onSubmit={(event) => {
          event.preventDefault();

          const form = new FormData(
            event.currentTarget,
          );

          apply(
            String(
              form.get("code") || "",
            ),
          );

          cursor(0);

          set([]);

          next(false);

          retry(
            (value) => value + 1,
          );
        }}
      >
        <input
          name="code"
          type="number"
          min="100"
          max="4999"
          placeholder="Код, например 403"
        />

        <button disabled={busy}>
          Применить код
        </button>

        <button
          type="reset"
          disabled={busy}
          onClick={() => {
            apply("");

            search("");

            cursor(0);

            set([]);

            next(false);

            retry(
              (value) => value + 1,
            );
          }}
        >
          Сбросить
        </button>
      </form>


      {/* Поиск */}

      <input
        type="search"
        placeholder="Поиск по загруженным событиям"
        value={q}
        onChange={(event) =>
          search(event.target.value)
        }
      />


      {/* Статистика */}

      <small>
        Код {status || "любой"} ·{" "}
        Загружено {rows.length} ·{" "}
        Найдено {visible.length} ·{" "}
        Время МСК
      </small>


      {/* События аудита */}

      {visible.map((event) => (
        <article key={event.id}>
          <details>
            <summary>
              <b
                className={
                  event.status >= 400
                    ? "bad"
                    : "ready"
                }
              >
                {event.status}
              </b>

              {" "}

              {event.method}{" "}

              {event.route} ·{" "}

              {new Date(
                event.created_at,
              ).toLocaleString(
                "ru-RU",
                {
                  timeZone:
                    "Europe/Moscow",
                },
              )}
            </summary>


            {/* Подробная информация */}

            <p>
              Событие №{event.id}
            </p>

            <p>
              ID запроса ·{" "}

              <code>
                {event.request_id}
              </code>
            </p>

            <p>
              ID инициатора ·{" "}

              <code>
                {event.actor ??
                  "Не указан"}
              </code>
            </p>
          </details>
        </article>
      ))}


      {/* Пустой результат */}

      {!visible.length &&
        !busy &&
        !err && (
          <article>
            Совпадений нет
          </article>
        )}


      {/* Загрузка, ошибки и пагинация */}

      {busy ? (
        <p>Загрузка журнала…</p>
      ) : err ? (
        <article role="alert">
          {err}

          <button
            onClick={() =>
              retry(
                (value) => value + 1,
              )
            }
          >
            Повторить
          </button>
        </article>
      ) : (
        more && (
          <button
            onClick={() =>
              cursor(
                rows[rows.length - 1].id,
              )
            }
          >
            Загрузить ещё
          </button>
        )
      )}
    </div>
  );
}