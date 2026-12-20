import {
  Reports,
  Insights,
} from "./Analytics";

import {
  ChartColumn,
  Sparkles,
} from "lucide-react";

import {
  useEffect,
  useState,
  type ReactNode,
} from "react";

import { createRoot } from "react-dom/client";

import {
  Coffee,
  LayoutDashboard,
  ReceiptText,
  ChefHat,
  Boxes,
  ShieldCheck,
  UserRound,
  LogOut,
  RefreshCw,
  Menu,
  X,
  BookOpen,
  Users,
} from "lucide-react";

import "@fontsource-variable/manrope";

import "./style.css";

import Orders from "./Orders";

import MenuPage from "./MenuPage";

import StockPage from "./StockPage";

import Kitchen, {
  ReadyNotice,
} from "./Kitchen";

import {
  Staff,
  Audit,
} from "./Access";

import {
  login,
  logout,
  request,
  roleNames,
  day,
  report,
  type User,
  type Role,
} from "./api";


// ==========================================
// Типы данных
// ==========================================

type Sale = {
  revenue: string;
  average_check: string;
  completed: number;
};


type Daily = {
  day: string;
  revenue: string;
};


type Dish = {
  name: string;
  portions: number;
};


// ==========================================
// Форматирование
// ==========================================

const money = (value: string | number) =>
  Number(value).toLocaleString("ru-RU", {
    style: "currency",
    currency: "RUB",
    minimumFractionDigits: 0,
    maximumFractionDigits: 2,
  });


const message = (error: unknown) =>
  error instanceof Error
    ? error.message
    : "Не удалось получить данные";


// ==========================================
// Карточки показателей
// ==========================================

function cards(
  items: Record<string, ReactNode>,
) {
  return (
    <div className="cards">
      {Object.entries(items).map(
        ([title, value]) => (
          <article key={title}>
            <small>{title}</small>

            <strong>{value}</strong>
          </article>
        ),
      )}
    </div>
  );
}


// ==========================================
// Панель управления
// ==========================================

async function dashboard(
  n: number,
) {
  const today = day();

  const from = day(1 - n);

  const [
    summary,
    daily,
    top,
    stop,
  ] = await Promise.all([
    request<Sale[]>(
      report(
        "summary",
        today,
        today,
      ),
    ),

    request<Daily[]>(
      report(
        "daily",
        from,
        today,
      ),
    ),

    request<Dish[]>(
      report(
        "dishes",
        from,
        today,
      ),
    ),

    request<unknown[]>(
      "/stock/availability?only_stopped=true",
    ),
  ]);


  const s = summary[0];


  // Формирование данных графика

  const points = Array.from(
    { length: n },
    (_, index) => {
      const d = day(index + 1 - n);

      return {
        d,

        v: Number(
          daily.find(
            (item) => item.day === d,
          )?.revenue ?? 0,
        ),
      };
    },
  );


  const max = Math.max(
    1,
    ...points.map(
      (point) => point.v,
    ),
  );


  return (
    <>
      <h2>Сегодня в кафе</h2>

      {cards({
        "Выручка": money(
          s?.revenue ?? 0,
        ),

        "Завершено заказов":
          s?.completed ?? 0,

        "Средний чек": money(
          s?.average_check ?? 0,
        ),

        "Сейчас в стоп-листе":
          stop.length,
      })}


      {/* График выручки */}

      <div className="split">
        <article>
          <h2>
            Выручка за {n} дней
          </h2>

          <strong>
            {money(
              points.reduce(
                (sum, point) =>
                  sum + point.v,
                0,
              ),
            )}
          </strong>

          <div className="bars">
            {points.map(
              ({ d, v }, index) => (
                <div
                  key={d}
                  title={
                    d + " · " + money(v)
                  }
                >
                  <i
                    style={{
                      height:
                        (100 * v) /
                          max +
                        "%",
                    }}
                  />

                  <small>
                    {n === 7 ||
                    index % 6 === 0 ||
                    index === n - 1
                      ? d.slice(8)
                      : ""}
                  </small>
                </div>
              ),
            )}
          </div>

          <small>
            {from} — {today} · по Москве
          </small>
        </article>


        {/* Популярные блюда */}

        <article>
          <h2>
            Топ блюд за {n} дней
          </h2>

          {!top.length && (
            <p>Продаж пока нет</p>
          )}

          {top.slice(0, 5).map(
            (item, index) => (
              <div
                className="line"
                key={index}
              >
                <span>
                  {item.name}
                </span>

                <b>
                  {item.portions} шт.
                </b>
              </div>
            ),
          )}
        </article>
      </div>
    </>
  );
}


// ==========================================
// Основной интерфейс
// ==========================================

function Workspace({
  user,
}: {
  user: User;
}) {
  const can = (...roles: Role[]) =>
    roles.some((role) =>
      user.cafe_roles.includes(role),
    );


  // ========================================
  // Навигация с разграничением прав
  // ========================================

  const nav = (
    [
      [
        "Обзор",
        LayoutDashboard,
        can("admin", "manager"),
      ],

      [
        "Моя смена",
        ReceiptText,
        can("waiter", "manager"),
      ],

      [
        "Кухня",
        ChefHat,
        can("cook", "manager"),
      ],

      [
        "Бар",
        Coffee,
        can("barista", "manager"),
      ],

            [
        "Отчёты",
        ChartColumn,
        can("admin", "manager"),
      ],

      [
        "Аналитика",
        Sparkles,
        can(
          "admin",
          "manager",
          "security",
        ),
      ],

[
        "Сотрудники",
        Users,
        can("admin"),
      ],

      [
        "Аудит",
        ShieldCheck,
        can("security", "admin"),
      ],

      [
        "Склад",
        Boxes,
        can(
          "admin",
          "manager",
          "cook",
          "barista",
          "security",
        ),
      ],

      [
        "Меню",
        BookOpen,
        can(
          "admin",
          "manager",
          "waiter",
          "cook",
          "barista",
        ),
      ],

      [
        "Профиль",
        UserRound,
        true,
      ],
    ] as const
  ).filter((item) => item[2]);


  // ========================================
  // Состояние
  // ========================================

  const [page, setPage] =
    useState<string>(nav[0][0]);

  const [open, toggle] =
    useState(false);

  const [n, setN] =
    useState(7);

  const [rev, refresh] =
    useState(0);

  const [view, setView] =
    useState<ReactNode>(null);

  const [err, error] =
    useState("");

  const [stamp, time] =
    useState("");


  const roles = user.cafe_roles
    .map((role) => roleNames[role])
    .join(", ");


  // ========================================
  // Загрузка главной страницы
  // ========================================

  useEffect(() => {
    let active = true;

    setView(null);

    error("");

    time("");


    if (page !== "Обзор") {
      return;
    }


    async function update() {
      try {
        const result =
          await dashboard(n);

        if (active) {
          setView(result);

          error("");

          time(
            new Date().toLocaleTimeString(
              "ru-RU",
            ),
          );
        }
      } catch (e) {
        if (active) {
          error(message(e));

          setView(null);

          time("");
        }
      }
    }

    void update();

    return () => {
      active = false;
    };
  }, [
    page,
    n,
    rev,
  ]);


  // ========================================
  // Интерфейс сайта
  // ========================================

  return (
    <>
      {open && (
        <div
          className="shade"
          onClick={() => toggle(false)}
        />
      )}


      {/* Боковая панель */}

      <aside
        className={open ? "open" : ""}
      >
        <div className="brand">
          <Coffee />

          Smart Cafe

          <button
            className="mobile"
            aria-label="Закрыть"
            onClick={() => toggle(false)}
          >
            <X />
          </button>
        </div>

        <small>
          РАБОЧЕЕ МЕСТО
        </small>


        {/* Разделы */}

        {nav.map(([title, Icon]) => (
          <button
            key={title}
            className={
              page === title
                ? "active"
                : ""
            }
            onClick={() => {
              setView(null);

              setPage(title);

              refresh(
                (value) => value + 1,
              );

              toggle(false);
            }}
          >
            <Icon />

            {title}
          </button>
        ))}


        {/* Пользователь */}

        <footer>
          <b>
            {user.preferred_username}
          </b>

          <small>{roles}</small>

          <button
            onClick={() => void logout()}
          >
            <LogOut />

            Выйти
          </button>
        </footer>
      </aside>


      {/* Основная область */}

      <main>
        <header>
          <button
            className="mobile"
            aria-label="Меню"
            onClick={() => toggle(true)}
          >
            <Menu />
          </button>

          <h1>{page}</h1>


          {/* Выбор периода */}

          {page === "Обзор" && (
            <select
              aria-label="Период"
              value={n}
              onChange={(event) =>
                setN(
                  Number(
                    event.target.value,
                  ),
                )
              }
            >
              <option value="7">
                7 дней
              </option>

              <option value="30">
                30 дней
              </option>
            </select>
          )}


          {/* Обновление */}

          {page !== "Профиль" && (
            <button
              aria-label="Обновить"
              title="Обновить данные"
              onClick={() =>
                refresh(
                  (value) => value + 1,
                )
              }
            >
              <RefreshCw />
            </button>
          )}
        </header>


        {/* Уведомления о готовности */}

        {can("manager", "waiter") &&
          page !== "Моя смена" && (
            <ReadyNotice />
          )}


        {/* Управление сотрудниками */}

        
        {/* Финансовые отчёты */}

        {page === "Отчёты" &&
          can("admin", "manager") && (
            <Reports rev={rev} />
          )}


        {/* AI-аналитика */}

        {page === "Аналитика" &&
          can(
            "admin",
            "manager",
            "security",
          ) && (
            <Insights
              rev={rev}
              forecast={can(
                "admin",
                "manager",
              )}
            />
          )}

{page === "Сотрудники" &&
          can("admin") && (
            <Staff
              key={rev}
              user={user}
            />
          )}


        {/* Журнал аудита */}

        {page === "Аудит" &&
          can("admin", "security") && (
            <Audit key={rev} />
          )}


        {/* Склад */}

        {page === "Склад" && (
          <StockPage
            user={user}
            rev={rev}
          />
        )}


        {/* Кухня и бар */}

        {(page === "Кухня" ||
          page === "Бар") && (
          <Kitchen
            key={page}
            rev={rev}
            station={
              page === "Кухня"
                ? "cook"
                : "barista"
            }
          />
        )}


        {/* Меню */}

        {page === "Меню" && (
          <MenuPage
            admin={can("admin")}
            rev={rev}
          />
        )}


        {/* Рабочее место официанта */}

        {page === "Моя смена" && (
          <Orders
            rev={rev}
            manager={can("manager")}
          />
        )}


        {/* Профиль */}

        {page === "Профиль" && (
          <article>
            <h2>
              {user.preferred_username}
            </h2>

            <p>{roles}</p>

            <small>
              Идентификатор сотрудника
            </small>

            <p
              style={{
                overflowWrap: "anywhere",
              }}
            >
              {user.sub}
            </p>

            <button
              onClick={() => void logout()}
            >
              Сменить пользователя
            </button>
          </article>
        )}


        {/* Главная страница */}

        {page === "Обзор" && (
          err ? (
            <article
              role="alert"
              className="bad"
            >
              {err}

              <p>
                <button
                  onClick={() =>
                    refresh(
                      (value) =>
                        value + 1,
                    )
                  }
                >
                  Повторить
                </button>
              </p>
            </article>
          ) : (
            view ?? <p>Загрузка…</p>
          )
        )}


        {/* Время обновления */}

        {stamp &&
          page === "Обзор" && (
            <small>
              Обновлено в {stamp} ·
              местное время
            </small>
          )}
      </main>
    </>
  );
}


// ==========================================
// Запуск приложения
// ==========================================

const root = createRoot(
  document.getElementById("root")!,
);

root.render(
  <article>
    Вход в Smart Cafe…
  </article>,
);

login()
  .then((user) => {
    root.render(
      <Workspace user={user} />,
    );
  })
  .catch((error) => {
    root.render(
      <article>
        <h2>Не удалось войти</h2>

        <p>{message(error)}</p>

        <button
          onClick={() => void logout()}
        >
          Повторить вход
        </button>
      </article>,
    );
  });