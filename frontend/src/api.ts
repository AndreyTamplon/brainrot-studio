export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

export const isTransientError = (error: unknown) =>
  error instanceof TypeError ||
  (error instanceof ApiError && error.status >= 500);

let owner = "";
export function bindAuthor(id: string) {
  owner = id;
}

export async function api<T>(path: string, options?: RequestInit): Promise<T> {
  const headers = new Headers(options?.headers);
  if (owner && path !== "/me") headers.set("X-Studio-User", owner);
  const response = await fetch("/api" + path, { ...options, headers });
  if (
    response.status === 401 &&
    path !== "/me" &&
    typeof window !== "undefined"
  )
    window.dispatchEvent(new Event("studio-expired"));
  const data = await response.json().catch(() => null);
  if (!response.ok || data === null) {
    throw new ApiError(
      typeof data?.detail === "string"
        ? data.detail
        : response.status >= 500
          ? "Студия временно недоступна"
          : "Проверьте параметры запроса",
      response.status,
    );
  }
  return data;
}

export async function post<T>(path: string, body: unknown = {}): Promise<T> {
  const session = owner;
  const creating = path === "/jobs" || path.endsWith("/revisions");
  const options: RequestInit = {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...(creating ? { "Idempotency-Key": crypto.randomUUID() } : {}),
    },
    body: JSON.stringify(body),
  };
  try {
    return await api<T>(path, options);
  } catch (error) {
    // A lost response may hide a successful submission; preserve the logical request ID.
    if (creating && session === owner && isTransientError(error))
      return api<T>(path, options);
    throw error;
  }
}
