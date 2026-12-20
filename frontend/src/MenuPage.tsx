import {
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react"

import {
  Plus,
  Utensils,
} from "lucide-react"

import {
  catalog,
  getAvailability,
  request,
  type Availability,
} from "./api"

import "./menu.css"

const names = {
  dishes: "Блюда",
  categories: "Категории",
  ingredients: "Ингредиенты",
  tags: "Теги",
}

const units = {
  g: "г",
  ml: "мл",
  pcs: "шт.",
}

type Kind = keyof typeof names

type Entry = {
  id: number
  name: string
  unit?: keyof typeof units | null
}

type Dish = Entry & {
  price: string
  minutes: number
  photo_url: string | null
  category: Entry
  tags: Entry[]
  recipe: {
    ingredient: Entry
    amount: string
  }[]
}

type Data = {
  dishes: Dish[]
  categories: Entry[]
  ingredients: Entry[]
  tags: Entry[]
  stock: Availability[]
}

type Part = {
  id: number
  amount: string
}

const empty = (): Part => ({
  id: 0,
  amount: "",
})

const unit = (x?: Entry) =>
  x?.unit ? units[x.unit] : ""

const message = (e: unknown) => {
  const s =
    e instanceof Error
      ? e.message
      : "Ошибка запроса"

  if (s === "Ingredient has stock") {
    return "На складе есть остаток этого ингредиента."
  }

  if (s === "Used by an active dish") {
    return "Сначала измените блюда, в которых используется запись."
  }

  return s
}

// Определение места приготовления блюда

const isBar = (tag: Entry) => tag.name === "bar"

const stationOf = (dish: Dish | null) =>
  dish?.tags.some(isBar) ? "bar" : "cook"

// Получение или автоматическое создание служебного тега

async function ensureBarTag(tags: Entry[]) {
  const current = tags.find(isBar)

  if (current) {
    return current.id
  }

  try {
    const created = await request<Entry>(
      "/menu/tags",
      "POST",
      { name: "bar" },
    )

    return created.id
  } catch (e) {
    if (
      !(
        e instanceof Error &&
        "status" in e &&
        e.status === 409
      )
    ) {
      throw e
    }

    // Другой администратор мог уже создать тег

    const existing = (
      await catalog<Entry>("tags")
    ).find(isBar)

    if (existing) {
      return existing.id
    }

    throw new Error(
      "Служебный тег bar недоступен. Проверьте, не находится ли он в архиве. Блюдо не сохранено.",
    )
  }
}

function Editor({
  kind,
  data,
  item,
  close,
  done,
}: {
  kind: Kind
  data: Data
  item: Entry | null
  close: () => void
  done: () => void
}) {
  const ref = useRef<HTMLDialogElement>(null)

  const dish =
    item && "recipe" in item
      ? (item as Dish)
      : null

  const ordinaryTags = data.tags.filter(
    (t) => !isBar(t),
  )

  const [parts, setParts] = useState<Part[]>(
    dish?.recipe.map((p) => ({
      id: p.ingredient.id,
      amount: p.amount,
    })) ?? [empty()],
  )

  const [busy, lock] = useState(false)
  const [err, error] = useState("")

  useEffect(() => {
    const el = ref.current!

    el.showModal()

    return () => el.close()
  }, [])

  function change(
    i: number,
    value: Partial<Part>,
  ) {
    setParts(
      parts.map((p, j) =>
        i === j ? { ...p, ...value } : p,
      ),
    )
  }

  async function save(
    e: FormEvent<HTMLFormElement>,
  ) {
    e.preventDefault()

    if (busy) return

    const f = new FormData(e.currentTarget)

    const name = String(f.get("name")).trim()

    if (!name) {
      return error("Введите название")
    }

    // Защита служебного тега

    if (
      kind === "tags" &&
      (name === "bar" || (item && isBar(item)))
    ) {
      return error(
        "Тег bar управляется через поле «Место приготовления» в карточке блюда.",
      )
    }

    let body: Record<string, unknown> = {
      name,
    }

    const tags = f.getAll("tags").map(Number)

    const toBar =
      kind === "dishes" &&
      f.get("station") === "bar"

    if (kind === "ingredients") {
      body.unit = item?.unit ?? f.get("unit")
    }

    if (kind === "dishes") {
      if (tags.length + Number(toBar) > 50) {
        return error(
          toBar
            ? "Для бара можно выбрать до 49 обычных тегов."
            : "Максимум 50 тегов",
        )
      }

      if (
        new Set(parts.map((p) => p.id)).size !==
        parts.length
      ) {
        return error(
          "Ингредиенты не должны повторяться",
        )
      }

      body = {
        name,
        price: f.get("price"),
        minutes: Number(f.get("minutes")),
        category_id: Number(f.get("category")),
        photo_url: f.get("photo") || null,
        tag_ids: tags,

        recipe: parts.map((p) => ({
          ingredient_id: p.id,
          amount: p.amount,
        })),
      }
    }

    lock(true)
    error("")

    try {
      // Автоматическое назначение места приготовления

      if (toBar) {
        const barId = await ensureBarTag(
          data.tags,
        )

        tags.push(barId)
      }

      await request(
        "/menu/" +
          kind +
          (item ? "/" + item.id : ""),
        item ? "PUT" : "POST",
        body,
      )

      done()
    } catch (e) {
      error(message(e))
      lock(false)
    }
  }

  return (
    <dialog
      ref={ref}
      onCancel={(e) => {
        e.preventDefault()

        if (!busy) close()
      }}
    >
      <form onSubmit={save}>
        <fieldset disabled={busy}>
          <div className="tools">
            <h2>
              {names[kind]} ·{" "}
              {item ? "Изменение" : "Создание"}
            </h2>

            <button
              type="button"
              onClick={close}
            >
              Закрыть
            </button>
          </div>

          <label>
            Название

            <input
              name="name"
              required
              maxLength={100}
              defaultValue={item?.name}
            />
          </label>

          {kind === "ingredients" && (
            <label>
              Единица измерения

              <select
                name="unit"
                disabled={!!item}
                defaultValue={item?.unit ?? "g"}
              >
                <option value="g">
                  Граммы
                </option>

                <option value="ml">
                  Миллилитры
                </option>

                <option value="pcs">
                  Штуки
                </option>
              </select>
            </label>
          )}

          {kind === "dishes" && (
            <>
              <label>
                Место приготовления

                <select
                  name="station"
                  required
                  defaultValue={stationOf(dish)}
                >
                  <option value="cook">
                    Кухня
                  </option>

                  <option value="bar">
                    Бар
                  </option>
                </select>
              </label>

              <small>
                Выбор определяет, кто увидит блюдо
                в очереди. Начатые позиции останутся
                у текущего исполнителя.
              </small>

              <label>
                Категория

                <select
                  name="category"
                  required
                  defaultValue={
                    dish?.category.id ?? ""
                  }
                >
                  <option value="">
                    Выберите категорию
                  </option>

                  {data.categories.map((x) => (
                    <option
                      key={x.id}
                      value={x.id}
                    >
                      {x.name}
                    </option>
                  ))}
                </select>
              </label>

              <div className="tools">
                <label>
                  Цена, ₽

                  <input
                    name="price"
                    type="number"
                    step="0.01"
                    min="0.01"
                    required
                    defaultValue={dish?.price}
                  />
                </label>

                <label>
                  Время, мин

                  <input
                    name="minutes"
                    type="number"
                    min="1"
                    max="1440"
                    required
                    defaultValue={dish?.minutes}
                  />
                </label>
              </div>

              <label>
                Ссылка на фото

                <input
                  name="photo"
                  type="url"
                  pattern="https?://.+"
                  placeholder="https://…"
                  defaultValue={
                    dish?.photo_url ?? ""
                  }
                />
              </label>

              <b>Теги</b>

              <div className="tools">
                {!ordinaryTags.length && (
                  <small>
                    Тегов пока нет
                  </small>
                )}

                {ordinaryTags.map((x) => (
                  <label key={x.id}>
                    <input
                      type="checkbox"
                      name="tags"
                      value={x.id}
                      defaultChecked={
                        dish?.tags.some(
                          (t) => t.id === x.id,
                        )
                      }
                    />

                    {" "}
                    {x.name}
                  </label>
                ))}
              </div>

              <b>Состав на одну порцию</b>

              {parts.map((p, i) => {
                const ing =
                  data.ingredients.find(
                    (x) => x.id === p.id,
                  )

                return (
                  <div
                    key={i}
                    className="tools part"
                  >
                    <select
                      aria-label="Ингредиент"
                      required
                      value={p.id || ""}
                      onChange={(e) =>
                        change(i, {
                          id: +e.target.value,
                        })
                      }
                    >
                      <option value="">
                        Выберите ингредиент
                      </option>

                      {data.ingredients.map(
                        (x) => (
                          <option
                            key={x.id}
                            value={x.id}
                            disabled={parts.some(
                              (a, j) =>
                                j !== i &&
                                a.id === x.id,
                            )}
                          >
                            {x.name} ({unit(x)})
                          </option>
                        ),
                      )}
                    </select>

                    <input
                      aria-label="Количество"
                      required
                      type="number"
                      placeholder="Кол-во"
                      min={
                        ing?.unit === "pcs"
                          ? 1
                          : 0.001
                      }
                      step={
                        ing?.unit === "pcs"
                          ? 1
                          : 0.001
                      }
                      value={p.amount}
                      onChange={(e) =>
                        change(i, {
                          amount: e.target.value,
                        })
                      }
                    />

                    <button
                      type="button"
                      disabled={
                        parts.length === 1
                      }
                      onClick={() =>
                        setParts(
                          parts.filter(
                            (_, j) => i !== j,
                          ),
                        )
                      }
                    >
                      Убрать
                    </button>
                  </div>
                )
              })}

              <button
                type="button"
                disabled={
                  parts.length >=
                  Math.min(
                    100,
                    data.ingredients.length,
                  )
                }
                onClick={() =>
                  setParts([...parts, empty()])
                }
              >
                + Ингредиент
              </button>
            </>
          )}

          {err && (
            <p role="alert" className="bad">
              {err}
            </p>
          )}

          <button
            type="submit"
            className="save"
          >
            {busy
              ? "Сохранение…"
              : "Сохранить"}
          </button>
        </fieldset>
      </form>
    </dialog>
  )
}

export default function MenuPage({
  admin,
  rev,
}: {
  admin: boolean
  rev: number
}) {
  const [kind, tab] = useState<Kind>("dishes")

  const [data, set] = useState<Data | null>(
    null,
  )

  const [edit, open] = useState<
    Entry | null | undefined
  >(undefined)

  const [q, search] = useState("")
  const [cat, category] = useState("")

  const [err, error] = useState("")
  const [busy, lock] = useState(false)

  const [tick, reload] = useState(0)

  useEffect(() => {
    let active = true

    set(null)
    error("")

    Promise.all([
      catalog<Dish>("dishes"),

      catalog<Entry>("categories"),

      admin
        ? catalog<Entry>("ingredients")
        : [],

      admin
        ? catalog<Entry>("tags")
        : [],

      getAvailability(),
    ])
      .then(
        ([
          dishes,
          categories,
          ingredients,
          tags,
          stock,
        ]) => {
          if (active) {
            set({
              dishes,
              categories,
              ingredients,
              tags,
              stock,
            })
          }
        },
      )
      .catch((e) => {
        if (active) error(message(e))
      })

    return () => {
      active = false
    }
  }, [admin, rev, tick])

  function done() {
    open(undefined)
    search("")
    category("")
    reload((v) => v + 1)
  }

  async function archive(x: Entry) {
    if (
      !confirm(
        "Перенести в архив «" + x.name + "»?",
      )
    ) {
      return
    }

    lock(true)
    error("")

    try {
      await request(
        "/menu/" + kind + "/" + x.id,
        "DELETE",
      )

      done()
    } catch (e) {
      error(message(e))
    } finally {
      lock(false)
    }
  }

  if (!data) {
    return (
      <article>
        {err || "Загрузка меню…"}
      </article>
    )
  }

  const rows: (Entry | Dish)[] =
    kind === "dishes"
      ? data.dishes.filter(
          (d) =>
            !cat ||
            String(d.category.id) === cat,
        )
      : kind === "tags"
        ? data.tags.filter((t) => !isBar(t))
        : data[kind]

  const shown = rows.filter((x) =>
    x.name
      .toLowerCase()
      .includes(q.trim().toLowerCase()),
  )

  const missing =
    kind === "dishes" &&
    (!data.categories.length ||
      !data.ingredients.length)

  return (
    <div className="food">
      {admin && (
        <div className="tools">
          {(Object.keys(names) as Kind[]).map(
            (k) => (
              <button
                key={k}
                disabled={busy}
                className={
                  kind === k ? "save" : ""
                }
                onClick={() => {
                  tab(k)
                  search("")
                  category("")
                  error("")
                }}
              >
                {names[k]}
              </button>
            ),
          )}
        </div>
      )}

      <div className="tools">
        <input
          type="search"
          aria-label="Поиск"
          placeholder="Поиск по названию"
          value={q}
          onChange={(e) =>
            search(e.target.value)
          }
        />

        {kind === "dishes" && (
          <select
            aria-label="Фильтр категорий"
            value={cat}
            onChange={(e) =>
              category(e.target.value)
            }
          >
            <option value="">
              Все категории
            </option>

            {data.categories.map((x) => (
              <option
                key={x.id}
                value={x.id}
              >
                {x.name}
              </option>
            ))}
          </select>
        )}

        {admin && (
          <button
            disabled={busy || missing}
            className="save"
            onClick={() => open(null)}
          >
            <Plus />
            Добавить
          </button>
        )}
      </div>

      {missing && admin && (
        <article>
          Для создания блюда добавьте категорию
          и хотя бы один ингредиент.
        </article>
      )}

      {err && (
        <p className="bad" role="alert">
          {err}
        </p>
      )}

      {!shown.length && (
        <article>
          {q || cat
            ? "Ничего не найдено"
            : "Записей пока нет"}
        </article>
      )}

      <div className="foodGrid">
        {shown.map((x) => {
          const d = "recipe" in x ? x : null

          const a = data.stock.find(
            (y) => y.dish_id === x.id,
          )

          return (
            <article key={kind + x.id}>
              {d && (
                <div className="photo">
                  <Utensils />

                  {d.photo_url && (
                    <img
                      key={d.photo_url}
                      src={d.photo_url}
                      referrerPolicy="no-referrer"
                      alt=""
                      onError={(e) => {
                        e.currentTarget.hidden =
                          true
                      }}
                    />
                  )}
                </div>
              )}

              <h2>{x.name}</h2>

              {x.unit && (
                <small>
                  Единица измерения · {unit(x)}
                </small>
              )}

              {d && (
                <>
                  <small>
                    {d.category.name} ·{" "}
                    {d.minutes} мин
                  </small>

                  <div className="tools">
                    <b>{Number(d.price)} ₽</b>

                    <span
                      className={
                        a?.stopped
                          ? "bad"
                          : "ready"
                      }
                    >
                      {!a
                        ? "Нет данных"
                        : a.stopped
                          ? "Стоп-лист"
                          : "Доступно: " +
                            a.portions}
                    </span>
                  </div>

                  <b>
                    Место приготовления —{" "}
                    {stationOf(d) === "bar"
                      ? "Бар"
                      : "Кухня"}
                  </b>

                  <small>
                    {d.tags
                      .filter((t) => !isBar(t))
                      .map((t) => t.name)
                      .join(" · ")}
                  </small>

                  <details>
                    <summary>
                      Состав · {d.recipe.length}
                    </summary>

                    {d.recipe.map((p) => (
                      <p key={p.ingredient.id}>
                        {p.ingredient.name} —{" "}
                        {Number(p.amount)}{" "}
                        {unit(p.ingredient)}
                      </p>
                    ))}
                  </details>
                </>
              )}

              {admin && (
                <div className="tools">
                  <button
                    disabled={busy}
                    onClick={() => open(x)}
                  >
                    Изменить
                  </button>

                  <button
                    disabled={busy}
                    onClick={() => archive(x)}
                  >
                    В архив
                  </button>
                </div>
              )}
            </article>
          )
        })}
      </div>

      {admin && edit !== undefined && (
        <Editor
          kind={kind}
          data={data}
          item={edit}
          close={() => open(undefined)}
          done={done}
        />
      )}
    </div>
  )
}