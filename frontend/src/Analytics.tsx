import {
  useEffect,
  useState,
  type ReactNode,
} from "react";

import {
  day,
  report,
  downloadReport,
  request,
  orderStatusNames,
  type ReportKind,
  type Availability,
} from "./api";

import "./analytics.css";


// ==========================================
// Названия отчётов
// ==========================================

const names: Record<ReportKind, string> = {
  summary: "Сводка",

  daily: "По дням",

  orders: "Статусы заказов",

  dishes: "Блюда",

  categories: "Категории",

  waiters: "Официанты",

  cancellations: "Отмены",

  ingredients: "Расход ингредиентов",

  preparation: "Время приготовления",
};


// ==========================================
// Русские названия столбцов
// ==========================================

const labels: Record<string, string> = {
  day: "Дата",

  completed: "Завершено",

  revenue: "Выручка",

  average_check: "Средний чек",

  status: "Статус",

  orders: "Заказы",

  dish_id: "ID блюда",

  name: "Название",

  portions: "Порции",

  popularity: "Место",

  category_id: "ID категории",

  subject: "ID сотрудника",

  username: "Логин",

  kind: "Тип",

  reason: "Причина",

  operations: "Операции",

  ingredient_id: "ID ингредиента",

  unit: "Ед.",

  used: "Расход",

  station: "Станция",

  positions: "Позиций",

  average_minutes: "В среднем, мин",

  actor: "ID сотрудника",

  recent: "За сутки",

  baseline: "Среднее за сутки",

  need: "Нужно",

  free: "Свободно",

  buy: "Докупить",
};


// ==========================================
// Переводы значений
// ==========================================

const values: Record<string, string> = {
  ...orderStatusNames,

  cook: "Кухня",

  barista: "Бар",

  full: "Весь заказ",

  item: "Позиция",

  automatic: "Автоматически",

  cancel: "Отмена",

  write_off: "Списание",

  pcs: "шт.",

  ml: "мл",

  g: "г",
};


// ==========================================
// Типы данных
// ==========================================

type Row = Record<
  string,
  string | number | null
>;


type Forecast = {
  dates: string[];

  orders: number[];

  history_days: number;

  orders_mae: number | null;

  dishes: {
    name: string;
    daily: number[];
  }[];

  purchases: Row[];
};


// ==========================================
// Вспомогательные функции
// ==========================================

const msg = (error: unknown) =>
  error instanceof Error
    ? error.message
    : "Не удалось получить данные";


const sum = (items: number[]) =>
  items.reduce(
    (total, value) =>
      total + value,
    0,
  );


// ==========================================
// Универсальная загрузка данных
// ==========================================

function useData<T>(
  path: string,
  rev: number,
) {
  const [data, set] =
    useState<T>();

  const [error, fail] =
    useState("");

  useEffect(() => {
    let active = true;

    set(undefined);

    fail("");

    if (path) {
      request<T>(path)
        .then((result) => {
          if (active) {
            set(result);
          }
        })
        .catch((e) => {
          if (active) {
            fail(msg(e));
          }
        });
    }

    return () => {
      active = false;
    };
  }, [path, rev]);

  return {
    data,
    error,
  };
}


// ==========================================
// Универсальная таблица
// ==========================================

function Grid({
  head,
  rows,
}: {
  head: string[];
  rows: ReactNode[][];
}) {
  return (
    <article>
      {!rows.length ? (
        <p>Нет записей</p>
      ) : (
        <div className="scroll">
          <table>
            <thead>
              <tr>
                {head.map(
                  (heading, index) => (
                    <th key={index}>
                      {heading}
                    </th>
                  ),
                )}
              </tr>
            </thead>

            <tbody>
              {rows.map(
                (row, index) => (
                  <tr key={index}>
                    {row.map(
                      (value, column) => (
                        <td key={column}>
                          {value}
                        </td>
                      ),
                    )}
                  </tr>
                ),
              )}
            </tbody>
          </table>
        </div>
      )}
    </article>
  );
}


// ==========================================
// Форматирование записей отчёта
// ==========================================

function Records({
  rows,
}: {
  rows: Row[];
}) {
  const keys = Object.keys(
    rows[0] ?? {},
  );

  return (
    <Grid
      head={keys.map(
        (key) => labels[key] ?? key,
      )}
      rows={rows.map((row) =>
        keys.map((key) => {
          const value = row[key];

          if (value === null) {
            return "—";
          }

          if (
            [
              "status",
              "kind",
              "unit",
              "station",
            ].includes(key)
          ) {
            return (
              values[value] ?? value
            );
          }

          if (
            [
              "revenue",
              "average_check",
            ].includes(key)
          ) {
            return (
              Number(
                value,
              ).toLocaleString("ru-RU") +
              " ₽"
            );
          }

          if (
            [
              "recent",
              "baseline",
              "need",
              "buy",
              "free",
              "used",
            ].includes(key)
          ) {
            return Number(
              value,
            ).toLocaleString("ru-RU");
          }

          return value;
        }),
      )}
    />
  );
}


// ==========================================
// Страница отчётов
// ==========================================

export function Reports({
  rev,
}: {
  rev: number;
}) {
  const [kind, pick] =
    useState<ReportKind>("summary");

  const [from, start] =
    useState(day(-6));

  const [to, end] =
    useState(day());

  const [busy, lock] =
    useState(false);

  const [warning, warn] =
    useState("");


  // ========================================
  // Проверка периода
  // ========================================

  const span =
    (
      Date.parse(to) -
      Date.parse(from)
    ) / 86400000;

  const valid =
    span >= 0 &&
    span < 366;


  const { data, error } =
    useData<Row[]>(
      valid
        ? report(kind, from, to)
        : "",
      rev,
    );


  // ========================================
  // Выгрузка CSV
  // ========================================

  async function csv() {
    lock(true);

    warn("");

    try {
      const blob =
        await downloadReport(
          kind,
          from,
          to,
        );

      const link =
        document.createElement("a");

      link.href =
        URL.createObjectURL(blob);

      link.download =
        kind +
        "_" +
        from +
        "_" +
        to +
        ".csv";

      link.click();

      window.setTimeout(
        () =>
          URL.revokeObjectURL(
            link.href,
          ),
        30000,
      );
    } catch (e) {
      warn(msg(e));
    } finally {
      lock(false);
    }
  }


  // ========================================
  // Интерфейс отчётов
  // ========================================

  return (
    <div className="analytics">
      <div className="aTools">

        {/* Тип отчёта */}

        <select
          aria-label="Отчёт"
          value={kind}
          onChange={(event) =>
            pick(
              event.target
                .value as ReportKind,
            )
          }
        >
          {Object.entries(names).map(
            ([value, title]) => (
              <option
                key={value}
                value={value}
              >
                {title}
              </option>
            ),
          )}
        </select>


        {/* Начало периода */}

        <label>
          С{" "}

          <input
            type="date"
            value={from}
            onChange={(event) =>
              start(event.target.value)
            }
          />
        </label>


        {/* Конец периода */}

        <label>
          По{" "}

          <input
            type="date"
            value={to}
            onChange={(event) =>
              end(event.target.value)
            }
          />
        </label>


        {/* Экспорт */}

        <button
          disabled={
            !valid ||
            busy ||
            !data
          }
          onClick={csv}
        >
          {busy
            ? "Экспорт…"
            : "Скачать CSV"}
        </button>
      </div>


      <small>
        Даты включительно · Москва
      </small>


      {warning && (
        <p role="alert">
          {warning}
        </p>
      )}


      {!valid ? (
        <p>
          Выберите период от 1 до 366 дней.
        </p>
      ) : error ? (
        <p role="alert">
          {error}
        </p>
      ) : data ? (
        <Records rows={data} />
      ) : (
        <p>Загрузка…</p>
      )}
    </div>
  );
}


// ==========================================
// Страница AI-аналитики
// ==========================================

export function Insights({
  rev,
  forecast,
}: {
  rev: number;
  forecast: boolean;
}) {
  const [days, choose] =
    useState(7);


  // ========================================
  // Прогнозирование
  // ========================================

  const f = useData<Forecast>(
    forecast
      ? "/insights/forecast?days=" +
          days
      : "",

    rev,
  );


  // ========================================
  // Анализ аномалий
  // ========================================

  const a = useData<Row[]>(
    "/insights/anomalies",
    rev,
  );

  const d = f.data;


  return (
    <div className="analytics">

      {/* Прогнозирование спроса */}

      {forecast && (
        <>
          <div className="aTools">
            <h2>
              Прогноз спроса
            </h2>

            <select
              aria-label="Горизонт"
              value={days}
              onChange={(event) =>
                choose(
                  Number(
                    event.target.value,
                  ),
                )
              }
            >
              <option value="1">
                Завтра
              </option>

              <option value="7">
                Следующие 7 дней
              </option>
            </select>
          </div>


          {/* Состояние прогноза */}

          {f.error ? (
            <p role="alert">
              {f.error}
            </p>
          ) : !d ? (
            <p>Расчёт…</p>
          ) : !d.orders.length ? (
            <article>
              Для прогноза нужны продажи
              за завершённые дни.
            </article>
          ) : (
            <>

              {/* Карточки прогноза */}

              <div className="cards">
                <article>
                  Ожидается заказов

                  <strong>
                    {sum(d.orders)}
                  </strong>
                </article>

                <article>
                  Дней истории

                  <strong>
                    {d.history_days}
                  </strong>
                </article>

                <article>
                  Средняя ошибка,
                  заказов в день

                  <strong>
                    {d.orders_mae ??
                      "Нет оценки"}
                  </strong>
                </article>
              </div>


              <small>
                Прогноз строится по истории
                продаж. Средняя абсолютная
                ошибка рассчитывается за
                последние 7 дней при наличии
                истории минимум за 14 дней.
              </small>


              {/* Таблица прогноза */}

              <Grid
                head={[
                  "Показатель",

                  ...d.dates,

                  "Итого",
                ]}
                rows={[
                  [
                    "Заказы",

                    ...d.orders,

                    sum(d.orders),
                  ],

                  ...d.dishes.map(
                    (dish) => [
                      dish.name +
                        " · порции",

                      ...dish.daily,

                      sum(dish.daily),
                    ],
                  ),
                ]}
              />


              {/* Закупки */}

              <h2>
                Рекомендуемые закупки
              </h2>

              {d.purchases.length ? (
                <Records
                  rows={d.purchases}
                />
              ) : (
                <article>
                  Расчётного дефицита нет.
                </article>
              )}
            </>
          )}
        </>
      )}


      {/* Аномалии */}

      <h2>
        Аномалии за последние сутки
      </h2>

      <small>
        Сравнение отмен и списаний со
        средним за предыдущие 28 дней.
        Сигнал требует проверки.
      </small>


      {a.error ? (
        <p role="alert">
          {a.error}
        </p>
      ) : a.data ? (
        <Records rows={a.data} />
      ) : (
        <p>Загрузка…</p>
      )}
    </div>
  );
}


// ==========================================
// Типы рекомендаций
// ==========================================

type Dish = {
  id: number;
  name: string;
  price: string;
};


type Suggestions = {
  upsell: {
    dish_id: number;
    pairs: number;
  }[];

  alternatives: {
    dish_id: number;
    similarity: number;
  }[];
};


// ==========================================
// Рекомендации в корзине официанта
// ==========================================

export function SuggestionsBox({
  id,
  menu,
  stock,
  full,
  onPick,
}: {
  id: number;

  menu: Dish[];

  stock: Availability[];

  full: boolean;

  onPick: (
    dish: Dish,
    replace: boolean,
  ) => void;
}) {
  const [show, toggle] =
    useState(false);


  const { data, error } =
    useData<Suggestions>(
      show
        ? "/insights/suggest/" + id
        : "",

      0,
    );


  // ========================================
  // Формирование варианта рекомендации
  // ========================================

  function option(
    dishId: number,
    replace: boolean,
    hint: string,
  ) {
    const dish = menu.find(
      (item) => item.id === dishId,
    );

    if (
      !dish ||
      !stock.some(
        (item) =>
          item.dish_id === dishId &&
          !item.stopped,
      )
    ) {
      return null;
    }

    return (
      <button
        key={dishId}
        type="button"
        disabled={
          full && !replace
        }
        onClick={() => {
          if (
            replace &&
            !confirm(
              "Заменить на «" +
                dish.name +
                "»? Количество сохранится, " +
                "пожелания нужно указать заново.",
            )
          ) {
            return;
          }

          onPick(dish, replace);

          toggle(false);
        }}
      >
        {replace
          ? "Заменить"
          : "Добавить"}

        {" · "}

        {dish.name}

        {" · "}

        {Number(dish.price)} ₽

        {" · "}

        {hint}
      </button>
    );
  }


  // ========================================
  // Дополнительные товары
  // ========================================

  const extras = data?.upsell
    .map((item) =>
      option(
        item.dish_id,

        false,

        "вместе: " + item.pairs,
      ),
    )
    .filter(Boolean);


  // ========================================
  // Альтернативные блюда
  // ========================================

  const alternatives =
    data?.alternatives
      .map((item) =>
        option(
          item.dish_id,

          true,

          "сходство " +
            Math.round(
              100 * item.similarity,
            ) +
            "%",
        ),
      )
      .filter(Boolean);


  // ========================================
  // Интерфейс рекомендаций
  // ========================================

  return (
    <div className="suggest">
      <button
        type="button"
        onClick={() =>
          toggle(!show)
        }
      >
        {show
          ? "Скрыть"
          : "Рекомендации"}
      </button>


      {show && (
        error ? (
          <small>{error}</small>
        ) : !data ? (
          <small>Загрузка…</small>
        ) : (
          <>
            <b>
              Дополнения · совместные
              заказы за 90 дней
            </b>

            {extras?.length ? (
              extras
            ) : (
              <small>
                Нет дополнений
              </small>
            )}

            <b>
              Замены по составу
            </b>

            {alternatives?.length ? (
              alternatives
            ) : (
              <small>
                Нет замен
              </small>
            )}
          </>
        )
      )}
    </div>
  );
}