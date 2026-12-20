import { useState } from "react";
import { Plus, Trash2 } from "lucide-react";
import type { Row } from "./api";
import { Form, Options, rub, units, type Save } from "./ui";
export function Draft({
  order: o = {},
  d,
  save,
  add = false,
}: {
  order?: Row;
  d: Row;
  save: Save;
  add?: boolean;
}) {
  const [hall, set] = useState(o.kind !== "takeaway");
  const [items, change] = useState<Row[]>(
    o.items && !add
      ? o.items.map(({ id, dish_id, comment, quantity }: Row) => ({
          id,
          dish_id,
          comment,
          quantity,
        }))
      : [],
  );
  const [q, search] = useState("");
  const dishes: Row[] = d.dishes;
  const price = (r: Row) =>
    o.items?.find((x: Row) => x.id === r.id)?.price ??
    dishes.find((x) => x.id === r.dish_id)?.price ??
    0;
  return (
    <Form
      text={add ? "Добавить позицию" : "Сохранить черновик"}
      submit={(f) => {
        if (!items.length) return alert("Выберите блюдо");
        if (add)
          return save("/orders/" + o.id + "/items", "POST", {
            version: o.version,
            ...items[0],
          });
        save("/orders" + (o.id ? "/" + o.id : ""), o.id ? "PUT" : "POST", {
          version: o.version,
          kind: hall ? "hall" : "takeaway",
          table_number: hall ? Number(f.get("table")) : null,
          comment: f.get("comment"),
          items,
        });
      }}
    >
      {!add && (
        <>
          <div className="flex">
            <select
              aria-label="Тип заказа"
              value={hall ? "hall" : "takeaway"}
              onChange={(e) => set(e.target.value === "hall")}
            >
              <option value="hall">В зале</option>
              <option value="takeaway">С собой</option>
            </select>
            {hall && (
              <input
                name="table"
                type="number"
                placeholder="№ стола"
                defaultValue={o.table_number}
                min="1"
                required
              />
            )}
          </div>
          <input
            name="comment"
            placeholder="Комментарий к заказу"
            maxLength={500}
            defaultValue={o.comment}
          />
        </>
      )}
      <input
        placeholder="Найти блюдо"
        value={q}
        onChange={(e) => search(e.target.value)}
      />
      <div className="picker">
        {dishes
          .filter((x) => x.name.toLowerCase().includes(q.toLowerCase()))
          .map((x) => (
            <button
              type="button"
              className="row"
              key={x.id}
              disabled={
                d.avail.find((a: Row) => a.dish_id === x.id)?.stopped ||
                (!add && items.length >= 100)
              }
              onClick={() =>
                change([
                  ...(add ? [] : items),
                  { dish_id: x.id, quantity: 1, comment: "" },
                ])
              }
            >
              {x.name}{" "}
              <span className="flex">
                {rub(x.price)} <Plus />
              </span>
            </button>
          ))}
      </div>
      {items.map((r, i) => {
        const patch = (a: Row) =>
          change(items.map((x, j) => (i === j ? { ...x, ...a } : x)));
        return (
          <section key={i}>
            <div className="row">
              <b>
                {dishes.find((x) => x.id === r.dish_id)?.name ||
                  o.items?.find((x: Row) => x.id === r.id)?.name}
              </b>
              <div className="flex">
                <input
                  aria-label="Количество"
                  type="number"
                  min="1"
                  max="999"
                  required
                  value={r.quantity || ""}
                  onChange={(e) => patch({ quantity: +e.target.value })}
                />
                <button
                  type="button"
                  aria-label="Удалить"
                  onClick={() => change(items.filter((_, j) => i !== j))}
                >
                  <Trash2 />
                </button>
              </div>
            </div>
            <input
              placeholder="Пожелания"
              value={r.comment}
              maxLength={500}
              onChange={(e) => patch({ comment: e.target.value })}
            />
          </section>
        );
      })}
      <h2>Итого {rub(items.reduce((s, r) => s + price(r) * r.quantity, 0))}</h2>
    </Form>
  );
}
export const kinds: Record<string, string> = {
  dishes: "Блюда",
  categories: "Категории",
  ingredients: "Ингредиенты",
  tags: "Теги",
};
export function MenuEditor({
  kind: k,
  r,
  d,
  save,
}: {
  kind: string;
  r: Row;
  d: Row;
  save: Save;
}) {
  const [parts, set] = useState<Row[]>(
    r.recipe?.map((x: Row) => ({
      ingredient_id: x.ingredient.id,
      amount: x.amount,
    })) || [{}],
  );
  return (
    <Form
      submit={(f) => {
        const data: Row = { name: f.get("name") };
        if (k === "ingredients") data.unit = r.unit || f.get("unit");
        if (k === "dishes")
          Object.assign(data, {
            category_id: Number(f.get("category")),
            minutes: Number(f.get("minutes")),
            price: f.get("price"),
            photo_url: f.get("photo") || null,
            tag_ids: f.getAll("tags").map(Number),
            recipe: parts.map((x) => ({
              ingredient_id: Number(x.ingredient_id),
              amount: x.amount,
            })),
          });
        save(
          "/menu/" + k + (r.id ? "/" + r.id : ""),
          r.id ? "PUT" : "POST",
          data,
        );
      }}
    >
      <label>
        Название
        <input name="name" required maxLength={100} defaultValue={r.name} />
      </label>
      {k === "ingredients" && (
        <label>
          Единицы
          <select name="unit" disabled={!!r.id} defaultValue={r.unit}>
            {Object.entries(units).map(([v, t]) => (
              <option key={v} value={v}>
                {t}
              </option>
            ))}
          </select>
        </label>
      )}
      {k === "dishes" && (
        <>
          <label>
            Категория
            <select name="category" required defaultValue={r.category?.id}>
              <Options rows={d.categories} />
            </select>
          </label>
          <div className="flex">
            <label>
              Цена, ₽
              <input
                name="price"
                type="number"
                min=".01"
                step=".01"
                required
                defaultValue={r.price}
              />
            </label>
            <label>
              Минуты
              <input
                name="minutes"
                type="number"
                min="1"
                max="1440"
                required
                defaultValue={r.minutes}
              />
            </label>
          </div>
          <input
            placeholder="Ссылка на фото"
            type="url"
            name="photo"
            defaultValue={r.photo_url}
          />
          <div className="flex">
            {d.tags.map((t: Row) => (
              <label key={t.id}>
                <input
                  type="checkbox"
                  name="tags"
                  value={t.id}
                  defaultChecked={r.tags?.some((x: Row) => x.id === t.id)}
                />
                {t.name}
              </label>
            ))}
          </div>
          <b>Состав на порцию</b>
          {parts.map((p, i) => {
            const patch = (a: Row) =>
              set(parts.map((x, j) => (j === i ? { ...x, ...a } : x)));
            return (
              <div className="flex" key={i}>
                <select
                  required
                  value={p.ingredient_id || ""}
                  onChange={(e) => patch({ ingredient_id: e.target.value })}
                >
                  <option value="">Ингредиент</option>
                  <Options rows={d.ingredients} />
                </select>
                <input
                  placeholder="Количество"
                  required
                  type="number"
                  min=".001"
                  step=".001"
                  value={p.amount || ""}
                  onChange={(e) => patch({ amount: e.target.value })}
                />
                <button
                  type="button"
                  disabled={parts.length === 1}
                  onClick={() => set(parts.filter((_, j) => j !== i))}
                >
                  <Trash2 />
                </button>
              </div>
            );
          })}
          <button type="button" onClick={() => set([...parts, {}])}>
            Добавить ингредиент
          </button>
        </>
      )}
    </Form>
  );
}
