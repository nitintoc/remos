// Calls to the Rem Foundry API. The browser sends the session cookie itself;
// it is HttpOnly, so scripts never see it.

export type FieldError = { field: string; code: string };

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    public fields: FieldError[] = [],
  ) {
    super(code);
  }
}

export async function api<T>(path: string, init: { method?: string; body?: unknown } = {}): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`/api${path}`, {
      method: init.method ?? "GET",
      credentials: "same-origin",
      headers: init.body === undefined ? undefined : { "Content-Type": "application/json" },
      body: init.body === undefined ? undefined : JSON.stringify(init.body),
      cache: "no-store",
    });
  } catch {
    throw new ApiError(0, "network");
  }
  if (res.status === 204) return undefined as T;
  const data: unknown = await res.json().catch(() => null);
  if (!res.ok) {
    const err = (data as { error?: { code?: string; fields?: FieldError[] } } | null)?.error;
    // No error body from a 5xx means the API itself is not answering (the proxy replied).
    const fallback = res.status >= 500 ? "network" : "unknown";
    throw new ApiError(res.status, err?.code ?? fallback, err?.fields ?? []);
  }
  return data as T;
}

export type Me = {
  user: { id: string; name: string; role: "owner" | "estimator" | "purchasing" | "member" };
  shop: { id: string; name: string };
  shop_details?: { name: string; work_description: string; biggest_time_loss: string; machine_count: number };
};
