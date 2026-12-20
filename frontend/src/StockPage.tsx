import {
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type ReactNode,
} from "react";

import {
  getStock,
  getAvailability,
  request,
  hasRole,
  ApiError,
  type User,
  type StockItem,
  type Availability,
} from "./api";

import "./stock.css";


// ==========================================
// Типы данных
// ==========================================

type Movement = {
  id: number;
  actor: string;
  kind: string;

  ingredient_id: number | null;
  dish_id: number | null;

  delta: string | null;
  balance: string | null;

  reason: string;
  created_at: string;
};


type Scan = {
  line: string;

  delivery: null | {
    ingredient_id: number;
    amount: string;
  };
};


type Action =
  | {
      item: StockItem;
      index?: number;
      amount?: string;
    }
  | {
      dish: Availability;
    };


// ==========================================
// Единицы измерения
// ==========================================

const units = {
  g: "г",
  ml: "мл",
  pcs: "шт.",
};


// ==========================================
// Типы складских операций
// ==========================================

const titles: Record<string, string> = {
  delivery: "Поставка",

  write_off: "Списание",

  adjustment: "Корректировка",

  consumption: "Приготовление",

  stop: "Стоп",

  resume: "Снятие стопа",
};


// ==========================================
// Вспомогательные функции
// ==========================================

const fmt = (value: string | null) =>
  value == null
    ? "—"
    : Number(value).toLocaleString(
        "ru-RU",
      );


const msg = (error: unknown) =>
  error instanceof Error
    ? error.message
    : "Ошибка операции";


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
      {rows.length ? (
        <div className="scroll">
          <table>
            <thead>
              <tr>
                {head.map((heading) => (
                  <th key={heading}>
                    {heading}
                  </th>
                ))}
              </tr>
            </thead>

            <tbody>
              {rows.map((row, index) => (
                <tr key={index}>
                  {row.map(
                    (value, column) => (
                      <td key={column}>
                        {value}
                      </td>
                    ),
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p>Нет записей</p>
      )}
    </article>
  );
}


// ==========================================
// Основная страница склада
// ==========================================

export default function StockPage({
  user,
  rev,
}: {
  user: User;
  rev: number;
}) {

  // ========================================
  // Права доступа
  // ========================================

  const manager = hasRole(
    user,
    "manager",
  );

  const move = hasRole(
    user,
    "manager",
    "cook",
    "barista",
  );

  const stop = hasRole(
    user,
    "admin",
    "manager",
  );

  const history = hasRole(
    user,
    "admin",
    "manager",
    "security",
  );


  // ========================================
  // Доступные вкладки
  // ========================================

  const tabs = [
    "Остатки",

    "Стоп-лист",

    ...(history
      ? ["История"]
      : []),

    ...(manager
      ? ["Накладная"]
      : []),
  ];


  // ========================================
  // Состояние приложения
  // ========================================

  const [tab, select] =
    useState("Остатки");

  const [q, search] =
    useState("");

  const [filter, pick] =
    useState("");

  const [items, setItems] =
    useState<StockItem[]>([]);

  const [dishes, setDishes] =
    useState<Availability[]>([]);

  const [log, setLog] =
    useState<Movement[]>([]);

  const [scan, setScan] =
    useState<Scan[]>([]);

  const [used, mark] =
    useState<number[]>([]);

  const [action, edit] =
    useState<Action | null>(null);

  const [kind, choose] =
    useState("delivery");

  const [busy, lock] =
    useState(false);

  const [loading, load] =
    useState(true);

  const [err, error] =
    useState("");

  const [info, tell] =
    useState("");

  const [tick, refresh] =
    useState(0);


  const dialog =
    useRef<HTMLDialogElement>(null);

  const pending = useRef(false);


  const retry = () =>
    refresh((value) => value + 1);


  // ========================================
  // Загрузка данных склада
  // ========================================

  useEffect(() => {
    let active = true;

    load(true);

    error("");

    Promise.all([
      getStock(),

      getAvailability(),

      tab === "История" && history
        ? request<Movement[]>(
            "/stock/movements?limit=200",
          )
        : [],
    ])
      .then(
        ([
          stock,
          availability,
          movements,
        ]) => {
          if (active) {
            setItems(stock);

            setDishes(availability);

            setLog(movements);
          }
        },
      )
      .catch((e) => {
        if (active) {
          error(msg(e));
        }
      })
      .finally(() => {
        if (active) {
          load(false);
        }
      });

    return () => {
      active = false;
    };
  }, [
    rev,
    tick,
    tab,
    history,
  ]);


  // ========================================
  // Модальное окно
  // ========================================

  useEffect(() => {
    if (action) {
      dialog.current?.showModal();
    }
  }, [action]);


  function open(
    current: Action,
  ) {
    choose(
      manager
        ? "delivery"
        : "write_off",
    );

    tell("");

    edit(current);
  }


  // ========================================
  // Поиск
  // ========================================

  const match = (value: string) =>
    value
      .toLowerCase()
      .includes(
        q.trim().toLowerCase(),
      );


  const find = (
    id: number | null,
  ) =>
    items.find(
      (item) =>
        item.ingredient_id === id,
    );


  // ========================================
  // Проведение складской операции
  // ========================================

  async function save(
    event: FormEvent<HTMLFormElement>,
  ) {
    event.preventDefault();

    if (
      !action ||
      pending.current
    ) {
      return;
    }

    const form = new FormData(
      event.currentTarget,
    );

    const reason = String(
      form.get("reason"),
    ).trim();

    if (!reason) {
      return tell(
        "Укажите причину",
      );
    }

    const amount = String(
      form.get("amount"),
    );


    // Проверка количества

    if ("item" in action) {
      if (!Number(amount)) {
        return tell(
          "Введите ненулевое количество",
        );
      }

      if (
        (
          kind === "write_off" &&
          Number(amount) >
            Number(action.item.free)
        ) ||
        (
          kind === "adjustment" &&
          -Number(amount) >
            Number(action.item.free)
        )
      ) {
        return tell(
          "Недостаточно свободного остатка",
        );
      }
    }


    pending.current = true;

    lock(true);

    tell("");


    try {

      // ======================================
      // Управление стоп-листом
      // ======================================

      if ("dish" in action) {
        await request(
          "/stock/stop/" +
            action.dish.dish_id,

          "PUT",

          {
            stopped:
              !action.dish.manual_reason,

            reason,
          },
        );
      } else {

        // ====================================
        // Поставка, списание, корректировка
        // ====================================

        await request(
          "/stock/movements",

          "POST",

          {
            ingredient_id:
              action.item.ingredient_id,

            kind,

            amount,

            reason,
          },
        );


        // Отмечаем обработанную
        // строку накладной

        if (
          action.index !== undefined
        ) {
          const index = action.index;

          mark((old) => [
            ...old,
            index,
          ]);
        }
      }


      edit(null);

      tell("Операция сохранена");

      retry();
    } catch (e) {

      // Ошибка бизнес-логики

      if (
        e instanceof ApiError &&
        e.status >= 400 &&
        e.status < 500
      ) {
        tell(msg(e));
      } else {

        // При потере соединения неизвестно,
        // успел ли сервер провести операцию.

        if (
          "item" in action &&
          action.index !== undefined
        ) {
          const index = action.index;

          mark((old) => [
            ...old,
            index,
          ]);
        }

        edit(null);

        tell(
          "Результат неизвестен. " +
          "Проверьте остатки и историю " +
          "перед повтором.",
        );

        retry();
      }
    } finally {
      pending.current = false;

      lock(false);
    }
  }


  // ========================================
  // Распознавание накладной OCR
  // ========================================

  async function recognize(
    file: File,
  ) {
    if (pending.current) {
      return;
    }

    setScan([]);

    mark([]);

    tell("");


    if (
      file.size > 262144 ||
      ![
        "image/png",
        "image/jpeg",
      ].includes(file.type)
    ) {
      return tell(
        "Нужен PNG или JPEG до 256 КБ",
      );
    }


    pending.current = true;

    lock(true);


    try {
      const rows = await request<Scan[]>(
        "/insights/invoice",

        "POST",

        file,
      );

      setScan(rows);

      tell(
        rows.length
          ? "Проверьте каждую строку перед поставкой."
          : "Строки не найдены",
      );
    } catch (e) {
      tell(msg(e));
    } finally {
      pending.current = false;

      lock(false);
    }
  }


  // ========================================
  // Подготовка данных
  // ========================================

  const missing = dishes.filter(
    (dish) => dish.stopped,
  ).length;


  const item =
    action && "item" in action
      ? action.item
      : null;


  const dish =
    action && "dish" in action
      ? action.dish
      : null;


  const invoice =
    action &&
    "item" in action &&
    action.index !== undefined;


  const step =
    item?.unit === "pcs"
      ? 1
      : 0.001;


  // ========================================
  // Отображение страницы
  // ========================================

  return (
    <div className="warehouse">

      {/* Вкладки */}

      <div className="whTools">
        {tabs.map((current) => (
          <button
            key={current}
            disabled={busy}
            aria-pressed={
              tab === current
            }
            onClick={() => {
              select(current);

              search("");

              pick("");

              tell("");
            }}
          >
            {current}
          </button>
        ))}
      </div>


      {/* Сообщения */}

      {info && !action && (
        <article role="status">
          {info}
        </article>
      )}


      {/* Загрузка и ошибки */}

      {loading ? (
        <p>Загрузка склада…</p>
      ) : err ? (
        <article role="alert">
          {err}

          <button onClick={retry}>
            Повторить
          </button>
        </article>
      ) : (
        <>

          {/* Основные показатели */}

          <div className="cards">
            <article>
              Ингредиенты

              <strong>
                {items.length}
              </strong>
            </article>

            <article>
              Нет свободного остатка

              <strong>
                {
                  items.filter(
                    (current) =>
                      Number(
                        current.free,
                      ) <= 0,
                  ).length
                }
              </strong>
            </article>

            <article>
              Блюд в стоп-листе

              <strong>
                {missing}
              </strong>
            </article>
          </div>


          {/* Поиск и фильтрация */}

          {tab !== "Накладная" && (
            <div className="whTools">
              <input
                type="search"
                placeholder="Поиск"
                value={q}
                onChange={(event) =>
                  search(
                    event.target.value,
                  )
                }
              />

              <select
                aria-label="Фильтр"
                value={filter}
                onChange={(event) =>
                  pick(
                    event.target.value,
                  )
                }
              >
                <option value="">
                  Все
                </option>

                {tab === "Остатки" ? (
                  <>
                    <option value="empty">
                      Нет свободного остатка
                    </option>

                    <option value="reserved">
                      Есть резерв
                    </option>
                  </>
                ) : tab === "Стоп-лист" ? (
                  <>
                    <option value="stop">
                      Недоступные
                    </option>

                    <option value="manual">
                      Ручной стоп
                    </option>
                  </>
                ) : (
                  Object.entries(
                    titles,
                  ).map(
                    ([value, title]) => (
                      <option
                        key={value}
                        value={value}
                      >
                        {title}
                      </option>
                    ),
                  )
                )}
              </select>
            </div>
          )}


          {/* Остатки ингредиентов */}

          {tab === "Остатки" && (
            <Grid
              head={[
                "Ингредиент",
                "Ед.",
                "Всего",
                "Резерв",
                "Свободно",
                "Действие",
              ]}
              rows={items
                .filter(
                  (current) =>
                    match(current.name) &&
                    (
                      !filter ||
                      (
                        filter === "empty"
                          ? Number(
                              current.free,
                            ) <= 0
                          : Number(
                              current.reserved,
                            ) > 0
                      )
                    ),
                )
                .map((current) => [
                  current.name,

                  units[current.unit],

                  fmt(current.total),

                  fmt(current.reserved),

                  <b
                    className={
                      Number(
                        current.free,
                      ) <= 0
                        ? "bad"
                        : "ready"
                    }
                  >
                    {fmt(current.free)}
                  </b>,

                  move ? (
                    <button
                      onClick={() =>
                        open({
                          item: current,
                        })
                      }
                    >
                      {manager
                        ? "Операция"
                        : "Списать"}
                    </button>
                  ) : (
                    "—"
                  ),
                ])}
            />
          )}


          {/* Стоп-лист */}

          {tab === "Стоп-лист" && (
            <Grid
              head={[
                "Блюдо",
                "Статус",
                "По рецепту, порций",
                "Причина",
                "Действие",
              ]}
              rows={dishes
                .filter(
                  (current) =>
                    match(current.name) &&
                    (
                      !filter ||
                      (
                        filter === "stop"
                          ? current.stopped
                          : current.manual_reason
                      )
                    ),
                )
                .map((current) => [
                  current.name,

                  <b
                    className={
                      current.stopped
                        ? "bad"
                        : "ready"
                    }
                  >
                    {current.stopped
                      ? "Стоп"
                      : "Доступно"}
                  </b>,

                  current.portions,

                  [
                    current.manual_reason,

                    current.missing.length
                      ? "Не хватает: " +
                        current.missing.join(
                          ", ",
                        )
                      : "",
                  ]
                    .filter(Boolean)
                    .join(" · ") || "—",

                  stop ? (
                    <button
                      onClick={() =>
                        open({
                          dish: current,
                        })
                      }
                    >
                      {current.manual_reason
                        ? "Снять ручной стоп"
                        : "В стоп-лист"}
                    </button>
                  ) : (
                    "—"
                  ),
                ])}
            />
          )}


          {/* История операций */}

          {tab === "История" && (
            <>
              <small>
                Последние 200 операций ·
                время московское
              </small>

              <Grid
                head={[
                  "Время",
                  "Тип",
                  "Позиция",
                  "Изменение",
                  "Остаток",
                  "Причина",
                  "ID сотрудника",
                ]}
                rows={log
                  .map((current) => {
                    const ingredient =
                      find(
                        current.ingredient_id,
                      );

                    const name =
                      current.ingredient_id
                        ? (
                            ingredient?.name ??
                            "Ингредиент №" +
                              current.ingredient_id
                          )
                        : (
                            dishes.find(
                              (entry) =>
                                entry.dish_id ===
                                current.dish_id,
                            )?.name ??
                            "Блюдо №" +
                              current.dish_id
                          );

                    return {
                      ...current,
                      name,
                    };
                  })
                  .filter(
                    (current) =>
                      (
                        !filter ||
                        current.kind ===
                          filter
                      ) &&
                      match(
                        [
                          current.name,
                          current.reason,
                          current.actor,
                        ].join(" "),
                      ),
                  )
                  .map((current) => [
                    new Date(
                      current.created_at,
                    ).toLocaleString(
                      "ru-RU",
                      {
                        timeZone:
                          "Europe/Moscow",
                      },
                    ),

                    titles[current.kind] ??
                      current.kind,

                    current.name,

                    fmt(current.delta),

                    fmt(current.balance),

                    current.reason,

                    current.actor,
                  ])}
              />
            </>
          )}


          {/* Распознавание накладных */}

          {tab === "Накладная" &&
            manager && (
              <>
                <article>
                  <h2>
                    Распознавание накладной
                  </h2>

                  <p>
                    PNG или JPEG до 256 КБ.
                    Пример строки — Молоко 2 л
                  </p>

                  <input
                    type="file"
                    accept="image/png,image/jpeg"
                    disabled={busy}
                    onChange={(event) => {
                      const file =
                        event.target
                          .files?.[0];

                      event.target.value =
                        "";

                      if (file) {
                        void recognize(
                          file,
                        );
                      }
                    }}
                  />

                  {busy && !action && (
                    <p>Распознавание…</p>
                  )}
                </article>


                {/* Результат OCR */}

                {scan.length > 0 && (
                  <Grid
                    head={[
                      "Строка",
                      "Ингредиент",
                      "Количество",
                      "Действие",
                    ]}
                    rows={scan.map(
                      (current, index) => {
                        const delivery =
                          current.delivery;

                        const ingredient =
                          delivery &&
                          find(
                            delivery.ingredient_id,
                          );

                        return [
                          current.line,

                          ingredient?.name ??
                            "Не распознано",

                          ingredient &&
                          delivery
                            ? fmt(
                                delivery.amount,
                              ) +
                              " " +
                              units[
                                ingredient.unit
                              ]
                            : "—",

                          used.includes(
                            index,
                          ) ? (
                            "Проверьте историю"
                          ) : ingredient &&
                            delivery ? (
                            <button
                              onClick={() =>
                                open({
                                  item:
                                    ingredient,

                                  index,

                                  amount:
                                    delivery.amount,
                                })
                              }
                            >
                              Проверить поставку
                            </button>
                          ) : (
                            "—"
                          ),
                        ];
                      },
                    )}
                  />
                )}
              </>
            )}
        </>
      )}


      {/* Модальное окно операции */}

      {action && (
        <dialog
          ref={dialog}
          onCancel={(event) => {
            event.preventDefault();

            if (!busy) {
              edit(null);

              tell("");
            }
          }}
        >
          <form onSubmit={save}>
            <fieldset disabled={busy}>
              <h2>
                {item?.name ?? dish?.name}
              </h2>


              {/* Операция с ингредиентом */}

              {item && (
                <>
                  <small>
                    Свободно{" "}
                    {fmt(item.free)}{" "}
                    {units[item.unit]}
                  </small>

                  <select
                    aria-label="Операция"
                    value={kind}
                    onChange={(event) =>
                      choose(
                        event.target.value,
                      )
                    }
                    disabled={!!invoice}
                  >
                    {manager && (
                      <option value="delivery">
                        Поставка
                      </option>
                    )}

                    <option value="write_off">
                      Списание
                    </option>

                    {manager && (
                      <option value="adjustment">
                        Корректировка
                      </option>
                    )}
                  </select>

                  <label>
                    {kind === "adjustment"
                      ? "Изменение со знаком (+/−)"
                      : "Количество"}

                    {" · "}

                    {units[item.unit]}

                    <input
                      name="amount"
                      type="number"
                      step={step}
                      min={
                        kind === "adjustment"
                          ? -999999999.999
                          : step
                      }
                      max={999999999.999}
                      required
                      defaultValue={
                        "amount" in action
                          ? action.amount
                          : ""
                      }
                    />
                  </label>
                </>
              )}


              {/* Изменение стоп-листа */}

              {dish && (
                <p>
                  {dish.manual_reason
                    ? (
                        "Снять ручной стоп? " +
                        "При нехватке ингредиентов " +
                        "блюдо останется недоступным."
                      )
                    : "Приостановить продажу блюда?"}
                </p>
              )}


              {/* Причина операции */}

              <label>
                Причина

                <input
                  name="reason"
                  required
                  maxLength={250}
                  defaultValue={
                    invoice
                      ? "Поставка по накладной"
                      : ""
                  }
                />
              </label>


              {/* Ошибка */}

              {info && (
                <p
                  className="bad"
                  role="alert"
                >
                  {info}
                </p>
              )}


              {/* Подтверждение */}

              <div className="whTools">
                <button
                  type="submit"
                  className="whSave"
                >
                  Подтвердить
                </button>

                <button
                  type="button"
                  onClick={() => {
                    edit(null);

                    tell("");
                  }}
                >
                  Отмена
                </button>
              </div>
            </fieldset>
          </form>
        </dialog>
      )}
    </div>
  );
}