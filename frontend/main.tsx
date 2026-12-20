import { day, type Row } from "./api";
const names = [
  "Капучино",
  "Круассан с миндалём",
  "Латте",
  "Сырники со сметаной",
  "Авокадо-тост",
];
const dishes = names.map((name, i) => ({
  name,
  id: i + 1,
  price: [240, 310, 280, 420, 460][i],
  category: { id: 1, name: i === 0 || i === 2 ? "Кофе" : "Завтраки" },
  minutes: 5,
  recipe: [{ ingredient: { id: 1, name: "Молоко", unit: "ml" }, amount: 100 }],
  tags: [],
}));
const orders = ["cooking", "ready", "confirmed", "completed", "completed"].map(
  (status, i) => {
    const items = [i, (i + 2) % 5].map((j, id) => ({
      ...dishes[j],
      dish_id: j + 1,
      id: id + 1,
      quantity: id === 0 ? 2 : 1,
      comment: "",
    }));
    return {
      status,
      items,
      id: 1048 - i,
      version: 1,
      created_at: new Date(Date.now() - 60000 * (3 + 9 * i)),
      kind: i === 2 ? "takeaway" : "hall",
      table_number: [4, 7, null, 2, 5][i],
      total: items.reduce((s, x) => s + x.price * x.quantity, 0),
    };
  },
);
const stock = ["Молоко", "Кофе", "Сахар", "Мука"].map((name, i) => ({
  ingredient_id: i + 1,
  name,
  total: 2000,
  reserved: 50,
  free: 1950,
  unit: i ? "g" : "ml",
}));
export function fixture(path: string, method: string): any {
  if (method !== "GET" || path.includes("format=csv"))
    throw Error("Для записи и экспорта запустите приложение с API Smart Cafe.");
  const [p, params] = path.split("?");
  const qs = new URLSearchParams(params),
    current = qs.get("date_to") === day(),
    span =
      1 +
      (Date.parse(qs.get("date_to")!) - Date.parse(qs.get("date_from")!)) /
        86400000;
  const data: Row = {
    "/employees/me": {
      sub: "1",
      preferred_username: "Анна Волкова",
      cafe_roles: ["manager", "admin"],
    },
    "/employees": [
      { subject: "1", username: "Анна Волкова", blocked: false },
      { subject: "2", username: "Иван Соколов", blocked: false },
    ],
    "/shifts/current": {
      id: 128,
      opened_at: new Date(Date.now() - 4 * 3600000),
    },
    "/kitchen/notifications": [{ order_id: 1047, table_number: 7, version: 1 }],
    "/kitchen/queue": orders[0].items.map((x, i) => ({
      ...x,
      order_id: 1048,
      item_id: i + 1,
      state: i ? "waiting" : "cooking",
      station: i ? "cook" : "barista",
    })),
    "/orders": [...orders].reverse(),
    "/menu/dishes": dishes,
    "/menu/ingredients": stock.map((x, i) => ({ ...x, id: i + 1 })),
    "/menu/tags": [{ id: 1, name: "bar" }],
    "/menu/categories": [
      { id: 1, name: "Кофе" },
      { id: 2, name: "Завтраки" },
    ],
    "/stock/availability": dishes.map((x) => ({ dish_id: x.id, portions: 12 })),
    "/stock": stock,
    "/reports/summary": [
      {
        revenue: (current ? 48600 : 42500) * span,
        completed: (current ? 72 : 68) * span,
        average_check: current ? 675 : 625,
      },
    ],
    "/reports/dishes": names.map((name, i) => ({
      name,
      portions: ([48, 36, 29, 24, 18][i] - (current ? 0 : 3)) * span,
    })),
    "/reports/daily": Array.from({ length: span }, (_, i) => ({
      day: day(i + 1 - span),
      revenue: [18500, 32800, 24900, 42500, 33800, 42500, 48600][
        (i + 35 - span) % 7
      ],
    })),
    "/insights/forecast": { dates: [day(1)], orders: [85], purchases: [] },
  };
  return p.startsWith("/insights/suggest")
    ? { upsell: [dishes[1]], alternatives: [] }
    : data[p] || [];
}
