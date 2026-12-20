import Keycloak from "keycloak-js";
export type Row = Record<string, any>;
export interface User {
  sub: string;
  preferred_username: string;
  cafe_roles: string[];
}
export const demo = import.meta.env.MODE === "demo";
let kc: Keycloak;
export async function login(): Promise<User> {
  if (!demo) {
    kc = new Keycloak({
      url: import.meta.env.VITE_KEYCLOAK_URL || "http://localhost:8080",
      realm: "smart-cafe",
      clientId: "smart-cafe-swagger",
    });
    await kc.init({
      onLoad: "login-required",
      pkceMethod: "S256",
      checkLoginIframe: false,
      redirectUri: location.origin + "/",
    });
  }
  return request("/employees/me");
}
export function logout() {
  if (demo || !kc?.authenticated) location.reload();
  else void kc.logout({ redirectUri: location.origin + "/" });
}
async function token() {
  try {
    await kc.updateToken(40);
    return kc.token!;
  } catch {
    throw Error("Сеанс завершён. Войдите снова.");
  }
}
const messages: Record<string, string> = {
  "Unfinished orders": "Сначала завершите активные заказы",
  "Employee blocked": "Доступ заблокирован",
  "Closed shift or stale version":
    "Смена закрыта или заказ изменён. Обновите данные.",
  "Refresh draft": "Обновите черновик",
  "Insufficient free stock": "Недостаточно свободного остатка",
  "Invalid request": "Проверьте заполненные поля",
  "Whole pieces required": "Введите целое число штук",
};
export async function request(
  path: string,
  method = "GET",
  body?: unknown,
  key?: string,
): Promise<any> {
  if (demo) return (await import("./demo")).fixture(path, method);
  const headers: Record<string, string> = {
    Authorization: "Bearer " + (await token()),
  };
  if (key) headers["Idempotency-Key"] = key;
  if (body !== undefined)
    headers["Content-Type"] =
      body instanceof File ? "application/octet-stream" : "application/json";
  const res = await fetch("/api" + path, {
    method,
    headers,
    body: body instanceof File ? body : JSON.stringify(body),
    redirect: "error",
    signal: AbortSignal.timeout(30000),
  });
  if (!res.ok) {
    const problem = (await res.json().catch(() => ({}))).error;
    if (
      path === "/shifts/current" &&
      res.status === 409 &&
      problem === "Open a shift first"
    )
      return null;
    const shortage = problem?.shortages
      ?.map(
        (r: Row) =>
          r.ingredient + " — нужно " + r.need + ", доступно " + r.available,
      )
      .join(" • ");
    throw Error(
      shortage ||
        messages[problem] ||
        (res.status === 401
          ? "Войдите снова"
          : typeof problem === "string"
            ? problem
            : "Ошибка HTTP " + res.status),
    );
  }
  if (path.includes("format=csv")) return res.blob();
  return res.status === 204 ? null : res.json();
}
export async function catalog(kind: string) {
  const result: Row[] = [];
  for (;;) {
    const rows = await request(
      "/menu/" + kind + "?limit=100&offset=" + result.length,
    );
    result.push(...rows);
    if (rows.length < 100) return result;
  }
}
export function live(update: (rows: Row[]) => void) {
  let closed = false,
    socket: WebSocket | undefined,
    timer: number;
  async function open() {
    try {
      const jwt = await token();
      if (closed) return;
      const ws = (socket = new WebSocket(
        (location.protocol === "https:" ? "wss://" : "ws://") +
          location.host +
          "/api/kitchen/live",
      ));
      ws.onopen = () => ws.send(jwt);
      ws.onmessage = (e) => {
        if (!closed) update(JSON.parse(e.data));
      };
      ws.onclose = () => {
        if (!closed) timer = window.setTimeout(open, 5000);
      };
    } catch {
      if (!closed) timer = window.setTimeout(open, 15000);
    }
  }
  if (!demo) void open();
  return () => {
    closed = true;
    clearTimeout(timer);
    socket?.close();
  };
}
export const day = (offset = 0) =>
  new Intl.DateTimeFormat("sv-SE", { timeZone: "Europe/Moscow" }).format(
    Date.now() + offset * 86400000,
  );
export const report = (kind: string, from: string, to: string) =>
  "/reports/" + kind + "?date_from=" + from + "&date_to=" + to;
