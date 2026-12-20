import {
  useEffect,
  useRef,
  useState,
} from "react";

import {
  Bell,
  Check,
  Play,
} from "lucide-react";

import {
  getKitchenQueue,
  getKitchenNotifications,
  kitchenWork,
  live,
  createOperationKey,
  ApiError,
  type KitchenItem,
  type KitchenNotification,
} from "./api";

import "./kitchen.css";


// ==========================================
// Уведомления о готовых заказах
// ==========================================

export function ReadyNotice() {
  const [rows, set] =
    useState<KitchenNotification[]>([]);

  const [offline, warn] =
    useState(false);


  useEffect(() => {
    let active = true;

    let version = 0;

    let timer = 0;


    // Подключение WebSocket

    const stop = live((items) => {
      if (active) {
        version++;

        set(items);

        warn(false);
      }
    });


    // Резервное обновление через REST API

    async function read() {
      const start = version;

      try {
        const next =
          await getKitchenNotifications();

        if (
          active &&
          start === version
        ) {
          set(next);

          warn(false);
        }
      } catch {
        if (
          active &&
          start === version
        ) {
          warn(true);
        }
      }

      if (active) {
        timer = window.setTimeout(
          read,
          30000,
        );
      }
    }

    void read();

    return () => {
      active = false;

      stop();

      window.clearTimeout(timer);
    };
  }, []);


  return (
    <div
      role="status"
      aria-live="polite"
    >
      {offline ? (
        <p className="bad">
          Не удалось обновить уведомления
        </p>
      ) : (
        rows.length > 0 && (
          <div className="readyBox">
            <Bell />

            <b>
              К выдаче · {rows.length}
            </b>

            {rows.map((item) => (
              <span key={item.order_id}>
                №{item.order_id} ·{" "}

                {item.table_number
                  ? "Стол " +
                    item.table_number
                  : "С собой"}
              </span>
            ))}
          </div>
        )
      )}
    </div>
  );
}


// ==========================================
// Рабочее место кухни и бара
// ==========================================

export default function Kitchen({
  station,
  rev,
}: {
  station: "cook" | "barista";
  rev: number;
}) {

  // ========================================
  // Состояние очереди
  // ========================================

  const [rows, set] =
    useState<KitchenItem[] | null>(
      null,
    );

  const [filter, choose] =
    useState("all");

  const [busy, lock] =
    useState<number | null>(null);

  const [stamp, time] =
    useState("");

  const [failure, fail] =
    useState("");

  const [notice, say] =
    useState("");

  const [tick, reload] =
    useState(0);


  // ========================================
  // Защита от повторных операций
  // ========================================

  const pending = useRef(false);

  const keys = useRef(
    new Map<string, string>(),
  );


  // ========================================
  // Сигнатура операции
  // ========================================

  function signature(
    item: KitchenItem,
  ) {
    return [
      item.order_id,
      item.item_id,
      item.version,
      item.state,
    ].join(":");
  }


  // ========================================
  // Загрузка очереди
  // ========================================

  useEffect(() => {
    if (busy !== null) {
      return;
    }

    let active = true;

    let timer = 0;


    async function read() {
      try {
        const data =
          await getKitchenQueue();

        if (
          !active ||
          pending.current
        ) {
          return;
        }


        // Разделение кухни и бара

        const items = data.filter(
          (item) =>
            item.station === station,
        );

        set(items);

        fail("");

        time(
          new Date().toLocaleTimeString(
            "ru-RU",
          ),
        );


        // Очистка ключей завершённых операций

        for (
          const key of keys.current.keys()
        ) {
          if (
            !items.some(
              (item) =>
                key === signature(item),
            )
          ) {
            keys.current.delete(key);
          }
        }
      } catch (error) {
        if (active) {
          fail(
            error instanceof Error
              ? error.message
              : "Не удалось обновить очередь",
          );
        }
      } finally {
        if (active) {
          timer = window.setTimeout(
            read,
            5000,
          );
        }
      }
    }


    void read();


    return () => {
      active = false;

      window.clearTimeout(timer);
    };
  }, [
    station,
    rev,
    tick,
    busy,
  ]);


  // ========================================
  // Начало и завершение приготовления
  // ========================================

  async function work(
    item: KitchenItem,
  ) {
    if (pending.current) {
      return;
    }

    pending.current = true;

    lock(item.item_id);

    say("");


    const start =
      item.state === "waiting";


    try {
      const sig = signature(item);

      const key =
        keys.current.get(sig) ??
        createOperationKey();

      keys.current.set(sig, key);


      // Запрос к backend

      const result = await kitchenWork(
        item.order_id,

        item.item_id,

        item.version,

        start ? "start" : "finish",

        key,
      );


      // Уведомление об успешной операции

      say(
        "№" +
          item.order_id +
          " · " +
          (
            start
              ? "В работе: " +
                item.name

              : result.status === "ready"
                ? "Весь заказ готов к выдаче"

                : "Позиция готова: " +
                  item.name
          ),
      );
    } catch (error) {

      // Обработка конфликта версий

      say(
        error instanceof ApiError &&
        error.status === 409
          ? "Конфликт при обработке заказа. " +
            error.message +
            " Проверьте обновлённую очередь."

          : error instanceof Error
            ? error.message

            : "Ошибка операции",
      );
    } finally {
      pending.current = false;

      set(null);

      lock(null);

      reload(
        (value) => value + 1,
      );
    }
  }


  // ========================================
  // Подсчёт позиций
  // ========================================

  const waiting =
    rows?.filter(
      (item) =>
        item.state === "waiting",
    ).length ?? 0;


  const shown = (rows ?? []).filter(
    (item) =>
      filter === "all" ||
      filter === item.state,
  );


  // ========================================
  // Группировка по заказам
  // ========================================

  const ids = [
    ...new Set(
      shown.map(
        (item) => item.order_id,
      ),
    ),
  ];


  // ========================================
  // Интерфейс KDS
  // ========================================

  return (
    <div
      className="kds"
      aria-busy={busy !== null}
    >

      {/* Фильтры */}

      <div className="kFilters">
        {[
          [
            "all",
            "Все",
            rows?.length,
          ],

          [
            "waiting",
            "Ожидают",
            waiting,
          ],

          [
            "cooking",
            "Готовятся",
            (rows?.length ?? 0) -
              waiting,
          ],
        ].map(
          ([value, label, count]) => (
            <button
              key={value}
              aria-pressed={
                filter === value
              }
              onClick={() =>
                choose(String(value))
              }
            >
              {label} ·{" "}
              {rows ? count : "…"}
            </button>
          ),
        )}

        <small>
          Обновление каждые 5 с

          {stamp && " · " + stamp}
        </small>
      </div>


      {/* Уведомление об операции */}

      {notice && (
        <div
          className="kNotice"
          role="status"
        >
          {notice}

          <button
            onClick={() => say("")}
          >
            Скрыть
          </button>
        </div>
      )}


      {/* Ошибка подключения */}

      {failure && (
        <article
          role="alert"
          className="bad"
        >
          {failure} · Действия
          приостановлены до обновления.
        </article>
      )}


      {/* Состояние загрузки */}

      {!failure && !rows && (
        <p>Загрузка очереди…</p>
      )}


      {/* Пустая очередь */}

      {rows && !ids.length && (
        <article>
          {rows.length
            ? "Нет позиций с таким статусом"
            : "Очередь пуста"}
        </article>
      )}


      {/* Карточки заказов */}

      <div className="tickets">
        {ids.map((id) => {
          const items = shown.filter(
            (item) =>
              item.order_id === id,
          );

          return (
            <article key={id}>

              {/* Номер заказа */}

              <h2>
                Заказ №{id}
              </h2>


              {/* Общий комментарий */}

              {items[0].order_comment && (
                <p className="note">
                  {
                    items[0]
                      .order_comment
                  }
                </p>
              )}


              {/* Позиции заказа */}

              {items.map((item) => {
                const waiting =
                  item.state ===
                  "waiting";

                return (
                  <section
                    key={item.item_id}
                  >

                    {/* Статус */}

                    <small
                      className={
                        waiting
                          ? "confirmed"
                          : "cooking"
                      }
                    >
                      {waiting
                        ? "Ожидает"
                        : "Готовится"}
                    </small>


                    {/* Название и количество */}

                    <h3>
                      {item.name} ×{" "}
                      {item.quantity}
                    </h3>


                    {/* Комментарий к блюду */}

                    {item.comment && (
                      <p>
                        {item.comment}
                      </p>
                    )}


                    {/* Управление приготовлением */}

                    <button
                      disabled={
                        busy !== null ||
                        !!failure
                      }
                      className={
                        waiting
                          ? "start"
                          : "finish"
                      }
                      onClick={() =>
                        work(item)
                      }
                    >
                      {waiting ? (
                        <Play />
                      ) : (
                        <Check />
                      )}

                      {busy ===
                      item.item_id
                        ? "Отправка…"

                        : waiting
                          ? "Начать приготовление"

                          : "Готово"}
                    </button>

                  </section>
                );
              })}

            </article>
          );
        })}
      </div>
    </div>
  );
}