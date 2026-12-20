import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  Coffee,
  LayoutDashboard,
  ReceiptText,
  BookOpen,
  ChefHat,
  Boxes,
  Users,
  ChartColumn,
  ShieldCheck,
  LogOut,
  Menu,
  Plus,
  ChevronRight,
  ArrowRight,
  CalendarDays,
  Bell,
  RefreshCw,
  Clock3,
  Download,
  ScanLine,
} from "lucide-react";
import "@fontsource-variable/manrope";
import "./style.css";
import {
  login,
  logout,
  live,
  request,
  catalog,
  report,
  day,
  demo,
  type User,
  type Row,
} from "./api";
import {
  rub,
  time,
  place,
  status,
  Badge,
  Modal,
  Table,
  Records,
  SearchBox,
  Form,
  units,
} from "./ui";
import { Draft, MenuEditor, kinds } from "./editors";
import { Dashboard } from "./dashboard";
const names: Record<string, string> = {
  manager: "Управляющий",
  admin: "Администратор",
  cook: "Повар",
  barista: "Бариста",
  waiter: "Официант",
  security: "Безопасность",
};
const reports: Record<string, string> = {
  summary: "Сводка",
  daily: "По дням",
  orders: "Статусы заказов",
  dishes: "Блюда",
  categories: "Категории",
  waiters: "Официанты",
  cancellations: "Отмены",
  ingredients: "Расход",
  preparation: "Приготовление",
  forecast: "Прогноз на 7 дней",
  anomalies: "Аномалии",
};
function App({ user: u }: { user: User }) {
  const has = (...roles: string[]) =>
    roles.some((r) => u.cafe_roles.includes(r));
  const sales = has("manager", "admin"),
    orders = has("manager", "waiter"),
    admin = has("admin"),
    manager = has("manager");
  const nav = (
    [
      ["Обзор", LayoutDashboard, sales],
      ["Заказы", ReceiptText, orders],
      ["Кухня и бар", ChefHat, has("manager", "cook", "barista")],
      ["Меню", BookOpen, has("admin", "waiter", "manager", "cook", "barista")],
      ["Склад", Boxes, has("manager", "cook", "barista", "admin", "security")],
      ["Отчёты", ChartColumn, sales],
      ["Сотрудники", Users, admin],
      ["Аудит", ShieldCheck, has("security", "admin")],
    ] as const
  ).filter((n) => n[2]);
  const [page, setPage] = useState<string>(nav[0][0]),
    [mobile, toggle] = useState(false),
    [d, data] = useState<Row>({}),
    [q, search] = useState(""),
    [filter, setFilter] = useState(""),
    [m, modal] = useState<Row | null>(null),
    [busy, lock] = useState(false),
    [err, error] = useState(""),
    [loading, load] = useState(false),
    [rev, refresh] = useState(0),
    [n, setN] = useState(7),
    [range, period] = useState(1),
    [kind, category] = useState("summary"),
    [from, start] = useState(day(-6)),
    [to, end] = useState(day()),
    [ready, notice] = useState<Row[]>([]);
  const home = page === "Обзор",
    list = page === "Заказы",
    kds = page === "Кухня и бар",
    menu = page === "Меню",
    stock = page === "Склад",
    analytics = page === "Отчёты",
    tab = filter || "dishes";
  const reload = () => refresh((i) => i + 1);
  function go(p: string) {
    toggle(false);
    setPage(p);
    search("");
    setFilter("");
    modal(null);
    error("");
    data({});
    reload();
  }
  const close = () => {
    if (!busy) {
      modal(null);
      error("");
    }
  };
  const open = (title: string, r: Row = {}, type = "details") => {
    error("");
    modal({ title, r, type });
  };
  const reportPath = report(kind, from, to);
  useEffect(() => {
    let active = true;
    async function fetchPage() {
      const next: Row = { page };
      if (orders) {
        next.shift = await request("/shifts/current");
        if ((home || list) && next.shift)
          next.orders = (
            await request("/orders?shift_id=" + next.shift.id)
          ).reverse();
        const notifications = await request("/kitchen/notifications");
        if (active) notice(notifications);
      }
      if (home) {
        const paths = [
          report("summary", day(1 - range), day()),
          report("summary", day(1 - 2 * range), day(-range)),
          report("dishes", day(1 - range), day()),
          report("dishes", day(1 - 2 * range), day(-range)),
          report("daily", day(1 - n), day()),
        ];
        [next.summary, next.prev, next.top, next.oldTop, next.daily] =
          await Promise.all(paths.map((p) => request(p)));
      }
      if (menu || ((list || home) && orders)) {
        [next.dishes, next.avail] = await Promise.all([
          catalog("dishes"),
          request("/stock/availability"),
        ]);
        if (menu && admin)
          await Promise.all(
            ["categories", "ingredients", "tags"].map(
              async (k) => (next[k] = await catalog(k)),
            ),
          );
      }
      if (kds) next.queue = await request("/kitchen/queue");
      if (stock)
        next.stock = await request(
          filter === "history" ? "/stock/movements" : "/stock",
        );
      if (analytics)
        next.report = await request(
          ["forecast", "anomalies"].includes(kind)
            ? "/insights/" + kind
            : reportPath,
        );
      if (page === "Сотрудники") next.staff = await request("/employees");
      if (page === "Аудит")
        next.audit = await request(
          filter === "a" ? "/insights/anomalies" : "/audit?limit=100",
        );
      if (active) data(next);
    }
    load(true);
    fetchPage()
      .catch((e) => {
        if (active) {
          error(e.message);
          modal(null);
          data({});
        }
      })
      .finally(() => {
        if (active) load(false);
      });
    return () => {
      active = false;
    };
  }, [rev, page, n, range, from, to, kind, filter]);
  useEffect(() => {
    if (orders)
      return live((rows) => {
        notice(rows);
        reload();
      });
  }, []);
  useEffect(() => {
    if ((list || kds) && !m && !busy && !err && !loading) {
      const t = setTimeout(reload, kds ? 6000 : 15000);
      return () => clearTimeout(t);
    }
  }, [list, kds, m, busy, err, loading]);
  async function run(fn: () => Promise<void>) {
    if (busy) return;
    lock(true);
    error("");
    try {
      await fn();
    } catch (e) {
      error((e as Error).message);
    } finally {
      lock(false);
    }
  }
  const retry = React.useRef({ sig: "", key: "" });
  function save(path: string, method = "POST", body?: unknown) {
    void run(async () => {
      const sig = JSON.stringify([path, method, body]);
      if (retry.current.sig !== sig)
        retry.current = { sig, key: crypto.randomUUID() };
      await request(path, method, body, retry.current.key);
      retry.current.sig = "";
      modal(null);
      reload();
    });
  }
  function act(r: Row, action: string, extra: Row = {}) {
    save(
      (["work", "complete", "abort"].includes(action)
        ? "/kitchen/"
        : "/orders/") +
        (r.order_id || r.id) +
        "/" +
        action,
      "POST",
      { version: r.version, ...extra },
    );
  }
  function changeShift() {
    if (!d.shift) save("/shifts");
    else if (confirm("Закрыть смену? Все её черновики будут отменены."))
      save("/shifts/" + d.shift.id + "/close");
  }
  const match = (...v: any[]) =>
    v.join(" ").toLowerCase().includes(q.trim().toLowerCase());
  const selected = nav.find((x) => x[0] === page)!;
  const r = m?.r || {},
    t = m?.type;
  const findBox = <SearchBox value={q} set={search} />;
  const issue = err && (
    <p role="alert">
      {err}{" "}
      {m && (
        <button
          onClick={() => {
            close();
            reload();
          }}
        >
          Закрыть и обновить
        </button>
      )}
    </p>
  );
  const orderTable = (rows: Row[]) => (
    <Table
      cols={["Заказ", "Время, МСК", "Тип", "Состав", "Сумма", "Статус", ""]}
      rows={rows.map((x) => [
        <button className="link" onClick={() => open("Заказ №" + x.id, x)}>
          № {x.id}
        </button>,
        time(x.created_at),
        place(x),
        <div className="clip">
          {x.items.map((a: Row) => a.name + " × " + a.quantity).join(", ") ||
            "—"}
        </div>,
        <b>{rub(x.total)}</b>,
        <Badge s={x.status} />,
        <button
          aria-label="Подробнее"
          className="link"
          onClick={() => open("Заказ №" + x.id, x)}
        >
          <ChevronRight />
        </button>,
      ])}
    />
  );
  const avatar = u.preferred_username
    .split(/[ ._-]/)
    .slice(0, 2)
    .map((s) => s[0])
    .join("")
    .toUpperCase();
  return (
    <div className={busy ? "busy" : ""}>
      {mobile && <div className="shade" onClick={() => toggle(false)} />}
      <aside className={mobile ? "visible" : ""}>
        <div className="brand">
          <span>
            <Coffee />
          </span>
          Smart Cafe
        </div>
        <small className="caption">РАБОЧЕЕ МЕСТО</small>
        {nav.map(([title, Icon]) => (
          <button
            key={title}
            className={page === title ? "active" : ""}
            onClick={() => go(title)}
          >
            <Icon />
            {title}
          </button>
        ))}
        <div className="bottom">
          {orders && d.page && (
            <section>
              <b className="flex">
                <Clock3 />
                {d.shift ? "Смена №" + d.shift.id : "Смена закрыта"}
              </b>
              {d.shift && (
                <small>Открыта в {time(d.shift.opened_at)} МСК</small>
              )}
              <button onClick={changeShift}>
                {d.shift ? "Закрыть" : "Открыть"} смену
              </button>
            </section>
          )}
          <div className="flex profile">
            <span>{avatar}</span>
            <div>
              <b>{u.preferred_username}</b>
              <small>{u.cafe_roles.map((x) => names[x]).join(", ")}</small>
            </div>
            <button aria-label="Выйти" onClick={logout}>
              <LogOut />
            </button>
          </div>
        </div>
      </aside>
      <main>
        <header className="row">
          <div className="flex">
            <button
              className="hamb"
              aria-label="Навигация"
              onClick={() => toggle(true)}
            >
              <Menu />
            </button>
            <h1>{page}</h1>
            {demo && <small>Демо</small>}
          </div>
          <div className="flex">
            <span className="today">
              <CalendarDays />
              {new Date().toLocaleDateString("ru-RU", {
                day: "numeric",
                month: "long",
                year: "numeric",
                timeZone: "Europe/Moscow",
              })}
            </span>
            <button
              title="Обновить"
              aria-label="Обновить"
              onClick={() => {
                error("");
                reload();
              }}
            >
              <RefreshCw className={loading ? "spin" : ""} />
            </button>
            {orders && (
              <button
                className="bell"
                aria-label="Готовые заказы"
                onClick={() => open("Готовы к выдаче", {}, "ready")}
              >
                <Bell />
                {ready.length > 0 && <i />}
              </button>
            )}
            {orders && (home || list) && d.page && (
              <button
                className="primary"
                onClick={() =>
                  d.shift ? open("Новый заказ", {}, "draft") : changeShift()
                }
              >
                <Plus />
                {d.shift ? "Новый заказ" : "Открыть смену"}
              </button>
            )}
          </div>
        </header>
        {!m && issue}
        {d.page !== page ? (
          loading ? (
            <p>Загрузка…</p>
          ) : (
            <button
              onClick={() => {
                category("summary");
                start(day(-6));
                end(day());
                go(selected[0]);
              }}
            >
              Сбросить фильтры и повторить
            </button>
          )
        ) : (
          <>
            {home && (
              <>
                <div className="row">
                  <h2>Показатели кафе</h2>
                  <div className="tabs">
                    {[1, 7, 30].map((v, i) => (
                      <button
                        key={v}
                        className={v === range ? "chosen" : ""}
                        onClick={() => period(v)}
                      >
                        {["Сегодня", "7 дней", "30 дней"][i]}
                      </button>
                    ))}
                  </div>
                </div>
                <Dashboard
                  d={d}
                  n={n}
                  setN={setN}
                  go={() => {
                    category("dishes");
                    start(day(1 - range));
                    end(day());
                    go("Отчёты");
                  }}
                />
              </>
            )}
            {orders && (home || list) && (
              <article className="wide">
                <div className="row">
                  <h2>
                    {home ? "Последние заказы" : "Моя смена"}
                    {d.shift ? " · №" + d.shift.id : ""}
                  </h2>
                  {home ? (
                    <button className="link" onClick={() => go("Заказы")}>
                      Все заказы <ArrowRight />
                    </button>
                  ) : (
                    <div className="flex">
                      {findBox}
                      <select
                        aria-label="Статус"
                        value={filter}
                        onChange={(e) => setFilter(e.target.value)}
                      >
                        <option value="">Все статусы</option>
                        {Object.entries(status).map(([v, s]) => (
                          <option key={v} value={v}>
                            {s}
                          </option>
                        ))}
                      </select>
                    </div>
                  )}
                </div>
                {d.shift ? (
                  orderTable(
                    home
                      ? d.orders.slice(0, 5)
                      : d.orders.filter(
                          (x: Row) =>
                            (!filter || x.status === filter) &&
                            match(
                              x.id,
                              place(x),
                              ...x.items.map((a: Row) => a.name),
                            ),
                        ),
                  )
                ) : (
                  <p className="empty">
                    Откройте смену, чтобы принимать заказы.
                  </p>
                )}
              </article>
            )}
            {kds && (
              <>
                <div className="flex">
                  {[
                    ["", "Все"],
                    ["cook", "Кухня"],
                    ["barista", "Бар"],
                  ]
                    .filter(([s]) => !s || manager || has(s))
                    .map(([s, title]) => (
                      <button
                        key={s}
                        onClick={() => setFilter(s)}
                        className={filter === s ? "primary" : ""}
                      >
                        {title}
                      </button>
                    ))}
                </div>
                <div className="cards">
                  {d.queue
                    .filter((x: Row) => !filter || x.station === filter)
                    .map((x: Row) => (
                      <article key={x.item_id}>
                        <div className="row">
                          <b>
                            № {x.order_id} ·{" "}
                            {x.station === "cook" ? "Кухня" : "Бар"}
                          </b>
                          <Badge
                            s={x.state === "waiting" ? "confirmed" : "cooking"}
                          />
                        </div>
                        <h2>
                          {x.name} × {x.quantity}
                        </h2>
                        <p>
                          {[x.order_comment, x.comment]
                            .filter(Boolean)
                            .join(" · ")}
                        </p>
                        <button
                          className="primary"
                          onClick={() =>
                            act(x, "work", {
                              item_id: x.item_id,
                              action:
                                x.state === "waiting" ? "start" : "finish",
                            })
                          }
                        >
                          {x.state === "waiting"
                            ? "Начать приготовление"
                            : "Готово"}
                        </button>
                      </article>
                    ))}
                </div>
                {!d.queue.some((x: Row) => !filter || x.station === filter) && (
                  <p className="empty">Очередь пуста</p>
                )}
              </>
            )}
            {menu && (
              <article>
                <div className="row">
                  <div className="flex">
                    {admin && (
                      <select
                        value={tab}
                        onChange={(e) => {
                          setFilter(e.target.value);
                          search("");
                        }}
                      >
                        {Object.entries(kinds).map(([k, v]) => (
                          <option key={k} value={k}>
                            {v}
                          </option>
                        ))}
                      </select>
                    )}
                    {findBox}
                  </div>
                  {admin && (
                    <button
                      className="primary"
                      onClick={() =>
                        open("Добавить · " + kinds[tab], {}, "menu")
                      }
                    >
                      <Plus />
                      Добавить
                    </button>
                  )}
                </div>
                <Table
                  cols={
                    tab === "dishes"
                      ? ["Блюдо", "Категория", "Цена", "Порции", ""]
                      : ["Название", "Ед.", ""]
                  }
                  rows={d[tab]
                    .filter((x: Row) => match(x.name, x.category?.name))
                    .map((x: Row) => {
                      const a = d.avail.find((y: Row) => y.dish_id === x.id);
                      return [
                        <b>{x.name}</b>,
                        ...(tab === "dishes"
                          ? [
                              x.category.name,
                              rub(x.price),
                              a?.stopped ? "Стоп" : (a?.portions ?? "—"),
                            ]
                          : [units[x.unit] || "—"]),
                        <div className="flex">
                          {tab === "dishes" && (
                            <button
                              onClick={() => open(x.name, { ...x, a }, "dish")}
                            >
                              Состав
                            </button>
                          )}
                          {admin && (
                            <>
                              <button
                                onClick={() => open("Изменить", x, "menu")}
                              >
                                Изменить
                              </button>
                              <button
                                onClick={() =>
                                  confirm("Убрать из меню «" + x.name + "»?") &&
                                  save("/menu/" + tab + "/" + x.id, "DELETE")
                                }
                              >
                                В архив
                              </button>
                            </>
                          )}
                        </div>,
                      ];
                    })}
                />
              </article>
            )}
            {stock && (
              <article>
                <div className="row">
                  <div className="flex">
                    {has("manager", "security", "admin") && (
                      <button
                        onClick={() => setFilter(filter ? "" : "history")}
                      >
                        {filter ? "К остаткам" : "История операций"}
                      </button>
                    )}
                    {!filter && findBox}
                  </div>
                  {manager && (
                    <button
                      onClick={() => open("Распознать накладную", {}, "ocr")}
                    >
                      <ScanLine />
                      Накладная
                    </button>
                  )}
                </div>
                {filter ? (
                  <Records data={d.stock} />
                ) : (
                  <Table
                    cols={[
                      "Ингредиент",
                      "Всего",
                      "Резерв",
                      "Свободно",
                      "Ед.",
                      "",
                    ]}
                    rows={d.stock
                      .filter((x: Row) => match(x.name))
                      .map((x: Row) => [
                        x.name,
                        +x.total,
                        +x.reserved,
                        +x.free,
                        units[x.unit],
                        has("manager", "cook", "barista") && (
                          <button onClick={() => open(x.name, x, "move")}>
                            Операция
                          </button>
                        ),
                      ])}
                  />
                )}
              </article>
            )}
            {d.staff && (
              <article>
                {findBox}
                <Table
                  cols={["Логин", "Доступ", ""]}
                  rows={d.staff
                    .filter((x: Row) => match(x.username))
                    .map((x: Row) => [
                      x.username,
                      x.blocked ? "Заблокирован" : "Открыт",
                      u.sub !== x.subject && (
                        <button
                          onClick={() =>
                            confirm(
                              "Изменить доступ для " + x.username + "?",
                            ) &&
                            save(
                              "/employees/" + encodeURIComponent(x.subject),
                              "PATCH",
                              { blocked: !x.blocked },
                            )
                          }
                        >
                          {x.blocked ? "Разблокировать" : "Заблокировать"}
                        </button>
                      ),
                    ])}
                />
              </article>
            )}
            {d.audit && (
              <article>
                <button onClick={() => setFilter(filter ? "" : "a")}>
                  {filter ? "К журналу" : "Аномалии"}
                </button>
                <Records data={d.audit} />
              </article>
            )}
            {analytics && (
              <article>
                <div className="flex">
                  <select
                    value={kind}
                    onChange={(e) => {
                      error("");
                      category(e.target.value);
                    }}
                  >
                    {Object.entries(reports).map(([k, v]) => (
                      <option key={k} value={k}>
                        {v}
                      </option>
                    ))}
                  </select>
                  {!["forecast", "anomalies"].includes(kind) && (
                    <>
                      <input
                        aria-label="С"
                        type="date"
                        value={from}
                        max={to}
                        onChange={(e) =>
                          e.target.value && start(e.target.value)
                        }
                      />
                      <input
                        aria-label="По"
                        type="date"
                        value={to}
                        min={from}
                        onChange={(e) => e.target.value && end(e.target.value)}
                      />
                      <button
                        onClick={() =>
                          run(async () => {
                            const a = document.createElement("a");
                            a.href = URL.createObjectURL(
                              await request(reportPath + "&format=csv"),
                            );
                            a.download = kind + "-" + from + ".csv";
                            a.click();
                            setTimeout(() => URL.revokeObjectURL(a.href), 1000);
                          })
                        }
                      >
                        <Download />
                        CSV
                      </button>
                    </>
                  )}
                </div>
                {d.report?.dates ? (
                  <>
                    <Records
                      data={d.report.dates.map((day: string, i: number) => ({
                        day,
                        orders: d.report.orders[i],
                      }))}
                    />
                    <h2>Рекомендуемые закупки</h2>
                    <Records data={d.report.purchases} />
                  </>
                ) : (
                  <Records data={d.report} />
                )}
              </article>
            )}
          </>
        )}
      </main>
      {m && (
        <Modal title={m.title} close={close}>
          {t === "draft" && <Draft d={d} order={r} add={m.add} save={save} />}
          {t === "menu" && <MenuEditor d={d} kind={tab} r={r} save={save} />}
          {t === "dish" && (
            <>
              <p>
                {r.minutes} мин · {rub(r.price)} ·{" "}
                {r.tags.map((x: Row) => x.name).join(", ")}
              </p>
              {r.recipe.map((x: Row) => (
                <p key={x.ingredient.id}>
                  {x.ingredient.name} — {+x.amount} {units[x.ingredient.unit]}
                </p>
              ))}
              <p>{r.a?.manual_reason || r.a?.missing?.join(", ")}</p>
              {sales && (
                <button
                  onClick={() => {
                    const reason = prompt("Причина изменения стоп-листа");
                    if (reason)
                      save("/stock/stop/" + r.id, "PUT", {
                        reason,
                        stopped: !r.a?.manual_reason,
                      });
                  }}
                >
                  {r.a?.manual_reason ? "Снять ручной стоп" : "В стоп-лист"}
                </button>
              )}
              {(sales || orders) && (
                <button
                  onClick={() =>
                    run(async () =>
                      modal({
                        ...m,
                        s: await request("/insights/suggest/" + r.id),
                      }),
                    )
                  }
                >
                  Рекомендации
                </button>
              )}
              {m.s && (
                <>
                  <p>
                    Дополнения ·{" "}
                    {m.s.upsell.map((x: Row) => x.name).join(", ") || "нет"}
                  </p>
                  <p>
                    Замены ·{" "}
                    {m.s.alternatives.map((x: Row) => x.name).join(", ") ||
                      "нет"}
                  </p>
                </>
              )}
            </>
          )}
          {t === "move" && (
            <Form
              submit={(f) =>
                save("/stock/movements", "POST", {
                  ingredient_id: r.ingredient_id,
                  ...Object.fromEntries(f),
                })
              }
            >
              <select name="kind">
                {manager && <option value="delivery">Поставка</option>}
                <option value="write_off">Списание</option>
                {manager && (
                  <option value="adjustment">Корректировка (+/−)</option>
                )}
              </select>
              <input
                name="amount"
                type="number"
                step={r.unit === "pcs" ? 1 : 0.001}
                required
                placeholder={"Количество, " + units[r.unit]}
              />
              <input
                name="reason"
                maxLength={250}
                required
                placeholder="Причина"
              />
            </Form>
          )}
          {t === "ocr" && (
            <>
              <input
                type="file"
                accept="image/png,image/jpeg"
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  if (file && file.size > 262144)
                    return error("Максимальный размер файла — 256 КБ");
                  if (file)
                    run(async () =>
                      modal({
                        ...m,
                        rows: await request("/insights/invoice", "POST", file),
                      }),
                    );
                }}
              />
              <p>Проверьте результат. Поставки оформляются отдельно.</p>
              {m.rows && <Records data={m.rows} />}
            </>
          )}
          {t === "ready" && (
            <>
              {!ready.length && <p>Готовых заказов пока нет</p>}
              {ready.map((x) => (
                <p className="row" key={x.order_id}>
                  № {x.order_id} · {place(x)}
                  <button onClick={() => act(x, "complete")}>Выдан</button>
                </p>
              ))}
            </>
          )}
          {t === "details" && (
            <>
              <div className="row">
                <b>
                  {place(r)} · {time(r.created_at)}
                </b>
                <Badge s={r.status} />
              </div>
              <p>
                {r.comment} {r.cancel_reason}
              </p>
              {r.items.map((x: Row) => (
                <section key={x.id}>
                  <div className="row">
                    <b>
                      {x.name} × {x.quantity}
                    </b>
                    {rub(x.price * x.quantity)}
                  </div>
                  {x.comment}
                  {r.status === "confirmed" && (
                    <button
                      onClick={() => {
                        const reason = prompt("Причина отмены позиции");
                        if (reason) act(r, "cancel", { item_id: x.id, reason });
                      }}
                    >
                      Отменить позицию
                    </button>
                  )}
                </section>
              ))}
              <h2>Итого {rub(r.total)}</h2>
              <div className="flex">
                {r.status === "draft" && (
                  <>
                    <button
                      className="primary"
                      onClick={() => act(r, "confirm")}
                    >
                      Подтвердить
                    </button>
                    <button onClick={() => open("Изменить заказ", r, "draft")}>
                      Изменить
                    </button>
                  </>
                )}
                {r.status === "ready" && (
                  <button
                    className="primary"
                    onClick={() => act(r, "complete")}
                  >
                    Выдан
                  </button>
                )}
                {r.status === "confirmed" && (
                  <button
                    onClick={() =>
                      modal({
                        title: "Добавить блюдо",
                        r,
                        type: "draft",
                        add: true,
                      })
                    }
                  >
                    Добавить блюдо
                  </button>
                )}
                <button onClick={() => save("/orders/" + r.id + "/duplicate")}>
                  Повторить
                </button>
                {(["draft", "confirmed"].includes(r.status) ||
                  (manager && r.status === "cooking")) && (
                  <button
                    onClick={() => {
                      const reason = prompt("Причина отмены заказа");
                      if (reason)
                        act(r, r.status === "cooking" ? "abort" : "cancel", {
                          reason,
                        });
                    }}
                  >
                    Отменить заказ
                  </button>
                )}
              </div>
            </>
          )}
          {issue}
        </Modal>
      )}
    </div>
  );
}
const root = createRoot(document.getElementById("root")!);
login()
  .then((user) => root.render(<App user={user} />))
  .catch((e) =>
    root.render(
      <article>
        <h2>Вход в Smart Cafe</h2>
        <p>Проверьте доступность API, адрес Keycloak и роль сотрудника.</p>
        <p>{String(e)}</p>
        <button onClick={logout}>Повторить вход</button>
      </article>,
    ),
  );
