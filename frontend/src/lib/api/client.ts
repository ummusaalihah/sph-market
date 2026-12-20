export interface ApiErrorBody {
  code: string;
  message: string;
  details?: unknown;
  request_id?: string;
}
export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public requestId?: string,
    public details?: unknown,
    public retryAfter?: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}
export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
}
export type ApiFetch = typeof fetch;

const SAFE_METHODS = new Set(["GET", "HEAD", "OPTIONS"]);

export class ApiClient {
  private accessToken: string | null = null;
  private refreshPromise: Promise<boolean> | null = null;
  private generation = 0;
  private unauthorizedHandler: (() => void) | null = null;

  constructor(private transport: ApiFetch = (input, init) => globalThis.fetch(input, init)) {}
  setUnauthorizedHandler(handler: (() => void) | null) {
    this.unauthorizedHandler = handler;
  }
  private markSession(active: boolean) {
    try {
      if (active) sessionStorage.setItem("sph-staff", "1");
      else sessionStorage.removeItem("sph-staff");
    } catch {
      /* Storage restricted */
    }
  }
  setToken(token: string | null) {
    this.generation++;
    this.accessToken = token;
    this.markSession(!!token);
  }
  clearToken() {
    this.setToken(null);
  }
  hasToken() {
    return this.accessToken !== null;
  }

  async login(identifier: string, password: string): Promise<TokenResponse> {
    const result = await this.request<TokenResponse>(
      "/auth/login",
      { method: "POST", body: JSON.stringify({ identifier, password }) },
      { auth: false },
    );
    this.setToken(result.access_token);
    return result;
  }

  async restore(): Promise<boolean> {
    return this.refresh();
  }

  private refresh(): Promise<boolean> {
    if (this.refreshPromise) return this.refreshPromise;
    const generation = this.generation;
    this.refreshPromise = (async () => {
      try {
        const rotate = () =>
          this.request<TokenResponse>("/auth/refresh", { method: "POST", keepalive: true }, { auth: false });
        const result =
          typeof navigator !== "undefined" && navigator.locks
            ? await navigator.locks.request("sph-session-refresh", rotate)
            : await rotate();
        if (this.generation !== generation) return false;
        this.accessToken = result.access_token;
        this.markSession(true);
        return true;
      } catch (error) {
        if (this.generation === generation && error instanceof ApiError && error.status === 401) {
          this.accessToken = null;
          this.markSession(false);
          this.unauthorizedHandler?.();
        }
        throw error;
      } finally {
        this.refreshPromise = null;
      }
    })();
    return this.refreshPromise;
  }

  async logout(): Promise<void> {
    this.clearToken();
    // Let any in-flight rotation finish so logout revokes the latest cookie.
    await this.refreshPromise?.catch(() => false);
    await this.request<void>("/auth/logout", { method: "POST" }, { auth: false });
  }

  async logoutAll(): Promise<void> {
    await this.request<void>("/auth/logout-all", { method: "POST" });
    this.clearToken();
  }

  async changePassword(current: string, replacement: string): Promise<void> {
    await this.request<void>(
      "/auth/change-password",
      { method: "POST", body: JSON.stringify({ current_password: current, new_password: replacement }) },
      { clearOnUnauthorized: false },
    );
    this.clearToken();
  }

  async request<T>(
    path: string,
    init: RequestInit = {},
    options: {
      auth?: boolean;
      clearOnUnauthorized?: boolean;
      retryOnAuthRefresh?: boolean;
      recoverMutation?: boolean;
    } = {},
  ): Promise<T> {
    const response = await this.requestRaw(path, init, options);
    if (response.status === 204) return undefined as T;
    return response.json() as Promise<T>;
  }

  async download(path: string): Promise<Blob> {
    const response = await this.requestRaw(path);
    return response.blob();
  }

  async requestRaw(
    path: string,
    init: RequestInit = {},
    options: {
      auth?: boolean;
      clearOnUnauthorized?: boolean;
      retryOnAuthRefresh?: boolean;
      recoverMutation?: boolean;
    } = {},
  ): Promise<Response> {
    const method = (init.method ?? "GET").toUpperCase();
    const auth = options.auth !== false;
    const call = async (): Promise<Response> => {
      const headers = new Headers(init.headers);
      if (init.body instanceof FormData) headers.delete("Content-Type");
      if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type"))
        headers.set("Content-Type", "application/json");
      if (auth && this.accessToken) headers.set("Authorization", `Bearer ${this.accessToken}`);
      return this.transport(`/api/v1${path}`, {
        ...init,
        method,
        headers,
        credentials: "same-origin",
        cache: "no-store",
      });
    };
    const generation = this.generation;
    const initialToken = this.accessToken;
    let response = await call();
    if (auth && response.status === 401 && this.generation !== generation) throw await this.toError(response);
    if (auth && response.status === 401 && options.recoverMutation && !SAFE_METHODS.has(method)) {
      const restored = initialToken !== this.accessToken ? this.hasToken() : await this.refresh();
      if (restored)
        throw new ApiError(
          401,
          "RETRY_REQUIRED",
          "Session restored. Review your changes and submit again.",
          response.headers.get("X-Request-ID") ?? undefined,
        );
      throw await this.toError(response);
    }
    let refreshRejected = false;
    if (
      auth &&
      response.status === 401 &&
      (SAFE_METHODS.has(method) || options.retryOnAuthRefresh === true)
    ) {
      try {
        if (initialToken !== this.accessToken) {
          if (this.accessToken) response = await call();
        } else if (await this.refresh()) response = await call();
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) refreshRejected = true;
        else throw error;
      }
    }
    if (
      auth &&
      generation === this.generation &&
      options.clearOnUnauthorized !== false &&
      response.status === 401 &&
      !SAFE_METHODS.has(method) &&
      !refreshRejected
    ) {
      this.clearToken();
      this.unauthorizedHandler?.();
    }
    if (!response.ok) throw await this.toError(response);
    return response;
  }

  private async toError(response: Response): Promise<ApiError> {
    const body = (await response.json().catch(() => null)) as { error?: ApiErrorBody } | null;
    const error = body?.error;
    return new ApiError(
      response.status,
      error?.code ?? "HTTP_ERROR",
      (response.status === 500 ? undefined : error?.message) ??
        (
          {
            400: "Check your request.",
            401: "Please sign in again.",
            403: "You do not have permission for this action.",
            404: "Record not found.",
            409: "Refresh this record and try again.",
            422: "Check the information you entered.",
            429: "Wait a moment and try again.",
            503: "Service temporarily unavailable. Please retry.",
          } as Record<number, string>
        )[response.status] ??
        "The request could not be completed. Please try again.",
      error?.request_id ?? response.headers.get("X-Request-ID") ?? undefined,
      response.status >= 500 ? undefined : error?.details,
      Number(response.headers.get("Retry-After")) || undefined,
    );
  }
}

export function fieldErrors(details: unknown): Record<string, string> {
  if (!details || typeof details !== "object") return {};
  if (Array.isArray(details))
    return Object.fromEntries(
      details.flatMap((item) => {
        if (!Array.isArray(item?.loc)) return [];
        const path = item.loc
          .filter(
            (part: unknown, index: number) => index || !["body", "query", "path"].includes(String(part)),
          )
          .join(".");
        return [[path, typeof item.message === "string" ? item.message : "Check this value."]];
      }),
    );
  return Object.fromEntries(Object.entries(details).filter(([, message]) => typeof message === "string"));
}
export const api = new ApiClient();
