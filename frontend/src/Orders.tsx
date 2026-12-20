import {
  SuggestionsBox,
} from "./Analytics";

import {
  useEffect,
  useRef,
  useState,
} from "react";

import {
  getCurrentShift,
  openShift,
  closeShift,
  getOrders,
  catalog,
  getAvailability,
  createOrder,
  updateOrder,
  duplicateOrder,
  confirmOrder,
  cancelOrder,
  completeOrder,
  createOperationKey,
  orderStatusNames,
  request,
  live,
  type Order,
  type Shift,
  type OrderLine,
  type Availability,
} from "./api";

import "./orders.css";


// ==========================================
// Типы данных
// ==========================================

type Dish = {
  id: number;
  name: string;
  price: string;

  category: {
    name: string;
  };
};


type Line = OrderLine & {
  name: string;
  price: string;
};


type Edit = {
  source?: Order;
  table: string;
  away: boolean;
  note: string;
  items: Line[];
};


// ==========================================
// Вспомогательные функции
// ==========================================

const rub = (value: number | string) =>
  Number(value).toLocaleString("ru-RU", {
    maximumFractionDigits: 2,
  }) + " ₽";


const errorText = (error: unknown) =>
  error instanceof Error
    ? error.message
    : "Не удалось выполнить операцию";


// ==========================================
// Страница заказов
// ==========================================

export default function Orders({
  rev,
  manager,
}: {
  rev: number;
  manager: boolean;
}) {

  // ========================================
  // Состояние смены и заказов
  // ========================================

  const [shift, setShift] =
    useState<Shift | null>();

  const [orders, setOrders] =
    useState<Order[]>([]);

  const [edit, setEdit] =
    useState<Edit | null>(null);

  const [menu, setMenu] =
    useState<Dish[]>([]);

  const [stock, setStock] =
    useState<Availability[]>([]);

  const [q, search] = useState("");

  const [cat, category] = useState("");

  const [busy, lock] = useState(false);

  const [err, error] = useState("");

  const [tick, refresh] = useState(0);

  const dialog =
    useRef<HTMLDialogElement>(null);

  const last = useRef({
    sig: "",
    key: "",
  });

  const reload = () =>
    refresh((value) => value + 1);


  // ========================================
  // WebSocket
  // ========================================

  useEffect(() => {
    return live(() => reload());
  }, []);


  // ========================================
  // Загрузка текущей смены
  // ========================================

  useEffect(() => {
    let active = true;

    let timer = 0;

    async function load() {
      try {
        const current =
          await getCurrentShift();

        const rows = current
          ? await getOrders(current.id)
          : [];

        if (active) {
          setShift(current);

          setOrders(rows.reverse());
        }
      } catch (e) {
        if (active) {
          error(errorText(e));
        }
      }

      if (active) {
        timer = window.setTimeout(
          load,
          15000,
        );
      }
    }

    void load();

    return () => {
      active = false;

      window.clearTimeout(timer);
    };
  }, [rev, tick]);


  // ========================================
  // Модальное окно заказа
  // ========================================

  useEffect(() => {
    if (
      edit &&
      !dialog.current?.open
    ) {
      dialog.current?.showModal();
    }
  }, [edit]);


  // ========================================
  // Выполнение операций
  // ========================================

  async function run(
    operation: () => Promise<unknown>,
  ) {
    if (busy) {
      return;
    }

    lock(true);

    error("");

    try {
      await operation();

      reload();
    } catch (e) {
      error(errorText(e));
    } finally {
      lock(false);
    }
  }


  // ========================================
  // Ключ идемпотентности
  // ========================================

  function key(signature: string) {
    if (
      last.current.sig !== signature
    ) {
      last.current = {
        sig: signature,
        key: createOperationKey(),
      };
    }

    return last.current.key;
  }


  // ========================================
  // Создание или редактирование заказа
  // ========================================

  function start(source?: Order) {
    void run(async () => {
      const [dishes, availability] =
        await Promise.all([
          catalog<Dish>("dishes"),

          getAvailability(),
        ]);

      setMenu(dishes);

      setStock(availability);

      search("");

      category("");

      setEdit({
        source,

        table: String(
          source?.table_number ?? "",
        ),

        away:
          source?.kind === "takeaway",

        note: source?.comment ?? "",

        items: source?.items ?? [],
      });
    });
  }


  // ========================================
  // Обновление корзины
  // ========================================

  function patch(data: Partial<Edit>) {
    if (edit) {
      setEdit({
        ...edit,
        ...data,
      });
    }
  }


  function line(
    index: number,
    data: Partial<Line>,
  ) {
    if (edit) {
      patch({
        items: edit.items.map(
          (item, position) =>
            index === position
              ? {
                  ...item,
                  ...data,
                }
              : item,
        ),
      });
    }
  }


  // ========================================
  // Сохранение черновика
  // ========================================

  function save(current: Edit) {
    const payload = {
      kind: current.away
        ? ("takeaway" as const)
        : ("hall" as const),

      table_number: current.away
        ? null
        : Number(current.table),

      comment: current.note,

      items: current.items.map(
        ({
          id,
          dish_id,
          quantity,
          comment,
        }) => ({
          id,
          dish_id,
          quantity,
          comment,
        }),
      ),
    };

    void run(async () => {
      if (current.source) {
        await updateOrder(
          current.source.id,
          payload,
          current.source.version,
        );
      } else {
        await createOrder(payload);
      }

      setEdit(null);
    });
  }


  // ========================================
  // Отмена заказа или позиции
  // ========================================

  function cancel(
    order: Order,
    itemId?: number,
  ) {
    const reason = prompt(
      itemId
        ? "Причина отмены позиции"
        : "Причина отмены заказа",
    )?.trim();

    if (!reason) {
      return;
    }

    const operationKey = key(
      JSON.stringify([
        "cancel",
        order.id,
        order.version,
        itemId,
        reason,
      ]),
    );

    void run(() =>
      order.status === "cooking"
        ? request(
            "/kitchen/" +
              order.id +
              "/abort",

            "POST",

            {
              version: order.version,
              reason,
            },

            operationKey,
          )
        : cancelOrder(
            order.id,

            order.version,

            reason,

            operationKey,

            itemId,
          ),
    );
  }


  // ========================================
  // Закрытие формы
  // ========================================

  function dismiss() {
    if (
      !busy &&
      confirm(
        "Закрыть без сохранения изменений?",
      )
    ) {
      setEdit(null);

      error("");
    }
  }


  const warning = err && (
    <p
      role="alert"
      className="bad"
    >
      {err}
    </p>
  );


  // ========================================
  // Интерфейс страницы
  // ========================================

  return (
    <div className="orders">
      {!edit && warning}

      {shift === undefined ? (
        <p>Проверяем смену…</p>
      ) : !shift ? (
        <article>
          <h2>Смена закрыта</h2>

          <p>
            Откройте смену для приёма
            заказов.
          </p>

          <button
            className="green"
            disabled={busy}
            onClick={() => run(openShift)}
          >
            Открыть смену
          </button>
        </article>
      ) : (
        <>
          <article className="actions">
            <b>
              Смена №{shift.id} · с{" "}

              {new Date(
                shift.opened_at,
              ).toLocaleTimeString(
                "ru-RU",
                {
                  timeZone:
                    "Europe/Moscow",
                },
              )}{" "}

              МСК
            </b>

            <button
              className="green"
              disabled={busy}
              onClick={() => start()}
            >
              + Новый заказ
            </button>

            <button
              disabled={busy}
              onClick={() =>
                confirm(
                  "Закрыть смену? Все черновики будут отменены.",
                ) &&
                run(() =>
                  closeShift(shift.id),
                )
              }
            >
              Закрыть смену
            </button>
          </article>

          <h2>
            Заказов {orders.length} ·
            К выдаче{" "}

            {
              orders.filter(
                (order) =>
                  order.status === "ready",
              ).length
            }
          </h2>


          {/* Список заказов */}

          {orders.map((order) => {
            const draft =
              order.status === "draft";

            const accepted =
              order.status === "confirmed";

            return (
              <article key={order.id}>
                <div className="actions">
                  <h2>
                    №{order.id} ·{" "}

                    {order.table_number
                      ? "Стол " +
                        order.table_number
                      : "С собой"}
                  </h2>

                  <b
                    className={order.status}
                  >
                    {
                      orderStatusNames[
                        order.status
                      ]
                    }
                  </b>

                  <b>
                    {rub(order.total)}
                  </b>
                </div>

                <p>
                  {order.comment}{" "}
                  {order.cancel_reason}
                </p>


                {/* Позиции заказа */}

                {order.items.map((item) => (
                  <div
                    className="line"
                    key={item.id}
                  >
                    <span>
                      {item.name} ×{" "}
                      {item.quantity}

                      <small>
                        {item.comment}
                      </small>
                    </span>

                    <b>
                      {rub(
                        Number(item.price) *
                          item.quantity,
                      )}
                    </b>

                    {accepted &&
                      order.items.length >
                        1 && (
                        <button
                          disabled={busy}
                          onClick={() =>
                            cancel(
                              order,
                              item.id,
                            )
                          }
                        >
                          Отменить позицию
                        </button>
                      )}
                  </div>
                ))}


                {/* Действия с заказом */}

                <fieldset
                  className="actions"
                  disabled={busy}
                >
                  {draft && (
                    <>
                      <button
                        className="green"
                        disabled={
                          !order.items.length
                        }
                        onClick={() =>
                          run(() =>
                            confirmOrder(
                              order.id,

                              order.version,

                              key(
                                "confirm:" +
                                  order.id +
                                  ":" +
                                  order.version,
                              ),
                            ),
                          )
                        }
                      >
                        Подтвердить
                      </button>

                      <button
                        onClick={() =>
                          start(order)
                        }
                      >
                        Изменить
                      </button>
                    </>
                  )}

                  {order.status ===
                    "ready" && (
                    <button
                      className="green"
                      onClick={() =>
                        run(() =>
                          completeOrder(
                            order.id,

                            order.version,

                            key(
                              "issue:" +
                                order.id +
                                ":" +
                                order.version,
                            ),
                          ),
                        )
                      }
                    >
                      Выдать заказ
                    </button>
                  )}

                  <button
                    onClick={() =>
                      run(() =>
                        duplicateOrder(
                          order.id,
                        ),
                      )
                    }
                  >
                    Повторить
                  </button>

                  {(draft ||
                    accepted ||
                    (manager &&
                      order.status ===
                        "cooking")) && (
                    <button
                      className="bad"
                      onClick={() =>
                        cancel(order)
                      }
                    >
                      Отменить заказ
                    </button>
                  )}
                </fieldset>
              </article>
            );
          })}
        </>
      )}


      {/* Модальное окно создания заказа */}

      {edit && (
        <dialog
          ref={dialog}
          onCancel={(event) => {
            event.preventDefault();

            dismiss();
          }}
        >
          <form
            onSubmit={(event) => {
              event.preventDefault();

              save(edit);
            }}
          >
            <fieldset disabled={busy}>
              <div className="actions">
                <h2>
                  {edit.source
                    ? "Заказ №" +
                      edit.source.id
                    : "Новый заказ"}
                </h2>

                <button
                  type="button"
                  onClick={dismiss}
                >
                  Закрыть
                </button>
              </div>


              {/* Параметры заказа */}

              <div className="actions">
                <select
                  aria-label="Тип заказа"
                  value={
                    edit.away
                      ? "away"
                      : "hall"
                  }
                  onChange={(event) =>
                    patch({
                      away:
                        event.target
                          .value ===
                        "away",
                    })
                  }
                >
                  <option value="hall">
                    В зале
                  </option>

                  <option value="away">
                    С собой
                  </option>
                </select>

                {!edit.away && (
                  <input
                    type="number"
                    placeholder="Номер стола"
                    min={1}
                    max={2147483647}
                    required
                    value={edit.table}
                    onChange={(event) =>
                      patch({
                        table:
                          event.target
                            .value,
                      })
                    }
                  />
                )}

                <input
                  placeholder="Комментарий к заказу"
                  maxLength={500}
                  value={edit.note}
                  onChange={(event) =>
                    patch({
                      note:
                        event.target.value,
                    })
                  }
                />
              </div>


              <div className="columns">

                {/* Каталог блюд */}

                <section>
                  <div className="actions">
                    <input
                      type="search"
                      placeholder="Поиск блюда"
                      value={q}
                      onChange={(event) =>
                        search(
                          event.target.value,
                        )
                      }
                    />

                    <select
                      aria-label="Категория"
                      value={cat}
                      onChange={(event) =>
                        category(
                          event.target.value,
                        )
                      }
                    >
                      <option value="">
                        Все категории
                      </option>

                      {[
                        ...new Set(
                          menu.map(
                            (dish) =>
                              dish.category
                                .name,
                          ),
                        ),
                      ].map((name) => (
                        <option key={name}>
                          {name}
                        </option>
                      ))}
                    </select>
                  </div>

                  <div className="picker">
                    {!menu.length && (
                      <p>
                        В меню нет блюд
                      </p>
                    )}

                    {menu
                      .filter(
                        (dish) =>
                          (!cat ||
                            cat ===
                              dish.category
                                .name) &&
                          dish.name
                            .toLowerCase()
                            .includes(
                              q
                                .trim()
                                .toLowerCase(),
                            ),
                      )
                      .map((dish) => {
                        const availability =
                          stock.find(
                            (item) =>
                              item.dish_id ===
                              dish.id,
                          );

                        return (
                          <button
                            type="button"
                            key={dish.id}
                            disabled={
                              !availability ||
                              availability.stopped ||
                              edit.items.length >=
                                100
                            }
                            onClick={() =>
                              patch({
                                items: [
                                  ...edit.items,

                                  {
                                    dish_id:
                                      dish.id,

                                    name:
                                      dish.name,

                                    price:
                                      dish.price,

                                    quantity: 1,

                                    comment: "",
                                  },
                                ],
                              })
                            }
                          >
                            <span>
                              {dish.name}

                              <small>
                                {!availability
                                  ? "Нет данных"
                                  : availability.stopped
                                    ? "Стоп-лист"
                                    : "Доступно: " +
                                      availability.portions}
                              </small>
                            </span>

                            <b>
                              {rub(
                                dish.price,
                              )}
                            </b>
                          </button>
                        );
                      })}
                  </div>
                </section>


                {/* Корзина */}

                <section>
                  <h2>Корзина</h2>

                  {!edit.items.length && (
                    <p>
                      Выберите блюда из
                      меню.
                    </p>
                  )}

                  {edit.items.map(
                    (item, index) => (
                      <div
                        key={index}
                        className="basket"
                      >
                        <b>
                          {item.name} ·{" "}

                          {rub(
                            Number(
                              item.price,
                            ) *
                              item.quantity,
                          )}
                        </b>

                        <div className="actions">
                          <input
                            aria-label="Количество"
                            required
                            type="number"
                            min={1}
                            max={999}
                            value={
                              item.quantity ||
                              ""
                            }
                            onChange={(
                              event,
                            ) =>
                              line(index, {
                                quantity:
                                  Number(
                                    event
                                      .target
                                      .value,
                                  ),
                              })
                            }
                          />

                          <button
                            type="button"
                            onClick={() =>
                              patch({
                                items:
                                  edit.items.filter(
                                    (
                                      _,
                                      position,
                                    ) =>
                                      index !==
                                      position,
                                  ),
                              })
                            }
                          >
                            Убрать
                          </button>
                        </div>

                        <input
                          placeholder="Пожелания"
                          maxLength={500}
                          value={
                            item.comment ??
                            ""
                          }
                          onChange={(
                            event,
                          ) =>
                            line(index, {
                              comment:
                                event.target
                                  .value,
                            })
                          }
                        />

                        <SuggestionsBox
                          key={item.dish_id}
                          id={item.dish_id}
                          menu={menu}
                          stock={stock}
                          full={
                            edit.items.length >= 100
                          }
                          onPick={(
                            dish,
                            replace,
                          ) => {
                            const entry = {
                              dish_id: dish.id,
                              name: dish.name,
                              price: dish.price,

                              quantity: replace
                                ? item.quantity
                                : 1,

                              comment: "",
                            };

                            patch({
                              items: replace
                                ? edit.items.map(
                                    (old, position) =>
                                      position === index
                                        ? entry
                                        : old,
                                  )
                                : [
                                    ...edit.items,
                                    entry,
                                  ],
                            });
                          }}
                        />

                      </div>
                    ),
                  )}

                  <strong>
                    Итого{" "}

                    {rub(
                      edit.items.reduce(
                        (sum, item) =>
                          sum +
                          Math.round(
                            Number(
                              item.price,
                            ) * 100,
                          ) *
                            item.quantity,

                        0,
                      ) / 100,
                    )}
                  </strong>

                  {warning}

                  <button
                    className="green"
                    type="submit"
                    disabled={
                      !edit.items.length
                    }
                  >
                    Сохранить черновик
                  </button>
                </section>
              </div>
            </fieldset>
          </form>
        </dialog>
      )}
    </div>
  );
}