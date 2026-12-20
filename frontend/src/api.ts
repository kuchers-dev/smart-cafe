import Keycloak from "keycloak-js";


export type Role =
  | "admin"
  | "manager"
  | "waiter"
  | "cook"
  | "barista"
  | "security";


export interface User {
  sub: string;
  preferred_username: string;
  cafe_roles: Role[];
}


export interface Employee {
  subject: string;
  username: string;
  blocked: boolean;
}


export interface Shift {
  id: number;
  employee_id: string;
  opened_at: string;
  closed_at: string | null;
}


export interface OrderItem {
  id: number;
  dish_id: number;
  name: string;
  price: string;
  quantity: number;
  comment: string;
  recipe: Record<string, unknown>[];
}


export type OrderStatus =
  | "draft"
  | "confirmed"
  | "cooking"
  | "ready"
  | "completed"
  | "cancelled";


export interface Order {
  id: number;
  shift_id: number;
  kind: "hall" | "takeaway";
  table_number: number | null;
  comment: string;
  status: OrderStatus;
  version: number;
  cancel_reason: string | null;
  created_at: string;
  total: string;
  items: OrderItem[];
}


export interface KitchenNotification {
  order_id: number;
  table_number: number | null;
  version: number;
}


export interface KitchenItem {
  order_id: number;
  version: number;
  item_id: number;
  name: string;
  quantity: number;
  comment: string;
  order_comment: string;
  station: "cook" | "barista";
  state: "waiting" | "cooking";
}


export interface StockItem {
  ingredient_id: number;
  name: string;
  unit: "g" | "ml" | "pcs";
  total: string;
  reserved: string;
  free: string;
}


export interface Availability {
  dish_id: number;
  name: string;
  portions: number;
  stopped: boolean;
  manual_reason: string | null;
  missing: string[];
}


export interface OrderLine {
  id?: number;
  dish_id: number;
  quantity: number;
  comment?: string;
}


export interface OrderDraft {
  kind: "hall" | "takeaway";
  table_number: number | null;
  comment: string;
  items: OrderLine[];
}


export interface ReportSummary {
  completed: number;
  revenue: string;
  average_check: string;
}


export type Row = Record<string, unknown>;


const API_BASE = "/api";


const keycloak = new Keycloak({
  url:
    import.meta.env.VITE_KEYCLOAK_URL ||
    "http://localhost:8080",

  realm: "smart-cafe",

  clientId: "smart-cafe-swagger",
});


export const roleNames: Record<Role, string> = {
  admin: "Администратор",
  manager: "Управляющий",
  waiter: "Официант",
  cook: "Повар",
  barista: "Бариста",
  security: "Специалист безопасности",
};


export const orderStatusNames: Record<OrderStatus, string> = {
  draft: "Черновик",
  confirmed: "Подтверждён",
  cooking: "Готовится",
  ready: "Готов",
  completed: "Завершён",
  cancelled: "Отменён",
};


const errorMessages: Record<string, string> = {
  "Employee blocked":
    "Учётная запись сотрудника заблокирована.",

  "Employee role required":
    "Пользователю не назначена роль сотрудника.",

  "Admin required":
    "Необходимы права администратора.",

  "Waiter or manager required":
    "Необходимы права официанта или управляющего.",

  "Open a shift first":
    "Сначала необходимо открыть смену.",

  "Shift already open":
    "Смена уже открыта.",

  "Not your current shift":
    "Выбрана чужая или неактуальная смена.",

  "Unfinished orders":
    "Перед закрытием смены завершите активные заказы.",

  "Order not found":
    "Заказ не найден.",

  "Refresh draft":
    "Черновик изменён. Обновите данные.",

  "Closed shift or stale version":
    "Смена закрыта или версия заказа устарела.",

  "Insufficient free stock":
    "Недостаточно свободных остатков на складе.",

  "Whole pieces required":
    "Количество должно быть целым числом.",

  "Invalid amount":
    "Некорректное количество.",

  "Invalid request":
    "Проверьте правильность заполнения полей.",

  "Cannot cancel":
    "Заказ невозможно отменить в текущем статусе.",

  "Cannot start":
    "Невозможно начать приготовление.",

  "Cannot finish":
    "Невозможно завершить приготовление.",

  "Cannot change own access":
    "Нельзя изменить собственный доступ.",

  "Idempotency key reused":
    "Ключ операции уже использован для другого запроса.",

  "Internal server error":
    "Внутренняя ошибка сервера.",

  "Too many requests":
    "Слишком много запросов. Повторите попытку позже.",
};


export class ApiError extends Error {
  status: number;

  details: unknown;

  constructor(
    status: number,
    message: string,
    details?: unknown,
  ) {
    super(message);

    this.name = "ApiError";
    this.status = status;
    this.details = details;
  }
}


let initialization: Promise<boolean> | null = null;


export async function login(): Promise<User> {
  if (!initialization) {
    initialization = keycloak.init({
      onLoad: "login-required",

      pkceMethod: "S256",

      checkLoginIframe: false,

      redirectUri: window.location.origin + "/",
    });
  }

  const authenticated = await initialization;

  if (!authenticated) {
    throw new Error(
      "Не удалось выполнить авторизацию.",
    );
  }

  return getCurrentUser();
}


export async function logout(): Promise<void> {
  if (keycloak.authenticated) {
    await keycloak.logout({
      redirectUri: window.location.origin + "/",
    });

    return;
  }

  window.location.reload();
}


async function getAccessToken(): Promise<string> {
  if (!keycloak.authenticated) {
    throw new ApiError(
      401,
      "Необходимо выполнить вход.",
    );
  }

  try {
    await keycloak.updateToken(40);
  } catch {
    throw new ApiError(
      401,
      "Сеанс завершён. Выполните вход повторно.",
    );
  }

  if (!keycloak.token) {
    throw new ApiError(
      401,
      "Токен авторизации отсутствует.",
    );
  }

  return keycloak.token;
}


function getErrorMessage(
  status: number,
  details: unknown,
): string {
  if (typeof details === "string") {
    return errorMessages[details] || details;
  }

  if (
    details &&
    typeof details === "object" &&
    "shortages" in details &&
    Array.isArray(details.shortages)
  ) {
    const shortages = details.shortages.map(
      (item: {
        ingredient: string;
        need: string;
        available: string;
      }) => {
        return (
          `${item.ingredient}: ` +
          `необходимо ${item.need}, ` +
          `доступно ${item.available}`
        );
      },
    );

    return (
      "Недостаточно ингредиентов. " +
      shortages.join(". ")
    );
  }

  switch (status) {
    case 400:
      return "Некорректный запрос.";

    case 401:
      return "Необходимо выполнить вход.";

    case 403:
      return "Недостаточно прав доступа.";

    case 404:
      return "Запрошенные данные не найдены.";

    case 409:
      return "Конфликт данных. Обновите страницу.";

    case 422:
      return "Ошибка проверки введённых данных.";

    case 429:
      return "Превышено количество запросов.";

    case 500:
      return "Внутренняя ошибка сервера.";

    case 502:
      return "Backend временно недоступен.";

    case 503:
      return "Сервис временно недоступен.";

    default:
      return `Ошибка HTTP ${status}`;
  }
}


export async function request<T>(
  path: string,
  method: string = "GET",
  body?: unknown,
  idempotencyKey?: string,
): Promise<T> {
  const token = await getAccessToken();

  const headers: Record<string, string> = {
    Authorization: `Bearer ${token}`,
  };

  if (idempotencyKey) {
    headers["Idempotency-Key"] = idempotencyKey;
  }

  if (body !== undefined) {
    headers["Content-Type"] =
      body instanceof File
        ? "application/octet-stream"
        : "application/json";
  }

  let response: Response;

  try {
    response = await fetch(
      `${API_BASE}${path}`,
      {
        method,

        headers,

        body:
          body instanceof File
            ? body
            : body === undefined
              ? undefined
              : JSON.stringify(body),

        redirect: "error",

        signal: AbortSignal.timeout(30000),
      },
    );
  } catch (error) {
    if (
      error instanceof DOMException &&
      error.name === "TimeoutError"
    ) {
      throw new ApiError(
        0,
        "Превышено время ожидания ответа сервера.",
      );
    }

    throw new ApiError(
      0,
      "Не удалось подключиться к серверу Smart Cafe.",
    );
  }

  if (!response.ok) {
    const data = await response
      .json()
      .catch(() => ({}));

    const details =
      data.error ?? data.detail ?? null;

    throw new ApiError(
      response.status,
      getErrorMessage(response.status, details),
      details,
    );
  }

  if (response.status === 204) {
    return undefined as T;
  }

  const contentType =
    response.headers.get("content-type") || "";

  if (contentType.includes("text/csv")) {
    return (await response.blob()) as T;
  }

  return (await response.json()) as T;
}


// Пользователи и сотрудники

export function getCurrentUser(): Promise<User> {
  return request<User>("/employees/me");
}


export function getEmployees(): Promise<Employee[]> {
  return request<Employee[]>("/employees");
}


export function changeEmployeeAccess(
  subject: string,
  blocked: boolean,
): Promise<Employee> {
  return request<Employee>(
    `/employees/${encodeURIComponent(subject)}`,
    "PATCH",
    { blocked },
  );
}


// Проверка ролей

export function hasRole(
  user: User,
  ...roles: Role[]
): boolean {
  return roles.some((role) =>
    user.cafe_roles.includes(role),
  );
}


// Смены

export async function getCurrentShift():
  Promise<Shift | null> {
  try {
    return await request<Shift>(
      "/shifts/current",
    );
  } catch (error) {
    if (
      error instanceof ApiError &&
      error.status === 409 &&
      error.details === "Open a shift first"
    ) {
      return null;
    }

    throw error;
  }
}


export function openShift(): Promise<Shift> {
  return request<Shift>(
    "/shifts",
    "POST",
  );
}


export function closeShift(
  shiftId: number,
): Promise<Shift> {
  return request<Shift>(
    `/shifts/${shiftId}/close`,
    "POST",
  );
}


// Заказы

export function getOrders(
  shiftId?: number,
): Promise<Order[]> {
  const query = shiftId
    ? `?shift_id=${shiftId}`
    : "";

  return request<Order[]>(
    `/orders${query}`,
  );
}


export function getOrder(
  orderId: number,
): Promise<Order> {
  return request<Order>(
    `/orders/${orderId}`,
  );
}


export function createOrder(
  data: OrderDraft,
): Promise<Order> {
  return request<Order>(
    "/orders",
    "POST",
    data,
  );
}


export function updateOrder(
  orderId: number,
  data: OrderDraft,
  version: number,
): Promise<Order> {
  return request<Order>(
    `/orders/${orderId}`,
    "PUT",
    {
      ...data,
      version,
    },
  );
}


export function duplicateOrder(
  orderId: number,
): Promise<Order> {
  return request<Order>(
    `/orders/${orderId}/duplicate`,
    "POST",
  );
}


export function confirmOrder(
  orderId: number,
  version: number,
  operationKey: string,
): Promise<Order> {
  return request<Order>(
    `/orders/${orderId}/confirm`,
    "POST",
    { version },
    operationKey,
  );
}


export function cancelOrder(
  orderId: number,
  version: number,
  reason: string,
  operationKey: string,
  itemId?: number,
): Promise<Order> {
  return request<Order>(
    `/orders/${orderId}/cancel`,
    "POST",
    {
      version,
      reason,
      item_id: itemId,
    },
    operationKey,
  );
}


// Меню

export type CatalogKind =
  | "dishes"
  | "categories"
  | "ingredients"
  | "tags";


export async function catalog<T>(
  kind: CatalogKind,
): Promise<T[]> {
  const result: T[] = [];

  const limit = 100;

  while (true) {
    const rows = await request<T[]>(
      `/menu/${kind}?limit=${limit}&offset=${result.length}`,
    );

    result.push(...rows);

    if (rows.length < limit) {
      return result;
    }
  }
}


// Склад

export function getStock(): Promise<StockItem[]> {
  return request<StockItem[]>("/stock");
}


export function getAvailability():
  Promise<Availability[]> {
  return request<Availability[]>(
    "/stock/availability",
  );
}


// Кухня и бар

export function getKitchenQueue():
  Promise<KitchenItem[]> {
  return request<KitchenItem[]>(
    "/kitchen/queue",
  );
}


export function getKitchenNotifications():
  Promise<KitchenNotification[]> {
  return request<KitchenNotification[]>(
    "/kitchen/notifications",
  );
}


export function kitchenWork(
  orderId: number,
  itemId: number,
  version: number,
  action: "start" | "finish",
  operationKey: string,
): Promise<Row> {
  return request<Row>(
    `/kitchen/${orderId}/work`,
    "POST",
    {
      item_id: itemId,
      version,
      action,
    },
    operationKey,
  );
}


export function completeOrder(
  orderId: number,
  version: number,
  operationKey: string,
): Promise<Row> {
  return request<Row>(
    `/kitchen/${orderId}/complete`,
    "POST",
    { version },
    operationKey,
  );
}


// Отчёты

export type ReportKind =
  | "summary"
  | "daily"
  | "orders"
  | "dishes"
  | "categories"
  | "waiters"
  | "cancellations"
  | "ingredients"
  | "preparation";


export function report(
  kind: ReportKind,
  dateFrom: string,
  dateTo: string,
  format: "json" | "csv" = "json",
): string {
  const params = new URLSearchParams({
    date_from: dateFrom,
    date_to: dateTo,
    format,
  });

  return `/reports/${kind}?${params.toString()}`;
}


export function getReportSummary(
  dateFrom: string,
  dateTo: string,
): Promise<ReportSummary[]> {
  return request<ReportSummary[]>(
    report("summary", dateFrom, dateTo),
  );
}


export function downloadReport(
  kind: ReportKind,
  dateFrom: string,
  dateTo: string,
): Promise<Blob> {
  return request<Blob>(
    report(kind, dateFrom, dateTo, "csv"),
  );
}


// Вспомогательные функции

export function createOperationKey(): string {
  return crypto.randomUUID();
}


export function day(offset: number = 0): string {
  const date = new Date(
    Date.now() + offset * 86400000,
  );

  return new Intl.DateTimeFormat("sv-SE", {
    timeZone: "Europe/Moscow",
  }).format(date);
}


// WebSocket

export function live(
  onMessage: (
    notifications: KitchenNotification[],
  ) => void,
): () => void {
  let socket: WebSocket | null = null;

  let reconnectTimer: number | undefined;

  let closed = false;

  function scheduleReconnect(): void {
    if (closed) {
      return;
    }

    window.clearTimeout(reconnectTimer);

    reconnectTimer = window.setTimeout(
      () => {
        void connect();
      },
      5000,
    );
  }

  async function connect(): Promise<void> {
    try {
      const token = await getAccessToken();

      if (closed) {
        return;
      }

      const protocol =
        window.location.protocol === "https:"
          ? "wss:"
          : "ws:";

      const url =
        `${protocol}//${window.location.host}` +
        "/api/kitchen/live";

      const connection = new WebSocket(url);

      socket = connection;

      connection.onopen = () => {
        connection.send(token);
      };

      connection.onmessage = (event) => {
        if (closed) {
          return;
        }

        try {
          const data = JSON.parse(event.data);

          if (Array.isArray(data)) {
            onMessage(data);
          }
        } catch {
          console.warn(
            "Некорректное сообщение WebSocket.",
          );
        }
      };

      connection.onclose = () => {
        scheduleReconnect();
      };

      connection.onerror = () => {
        connection.close();
      };
    } catch (error) {
      if (
        error instanceof ApiError &&
        error.status === 401
      ) {
        return;
      }

      scheduleReconnect();
    }
  }

  void connect();

  return () => {
    closed = true;

    window.clearTimeout(reconnectTimer);

    socket?.close();

    socket = null;
  };
}