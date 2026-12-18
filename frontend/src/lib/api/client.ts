export interface ApiErrorBody { code: string; message: string; details?: unknown; request_id?: string }
export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string, public requestId?: string, public details?: unknown) { super(message); this.name = "ApiError"; }
}
export interface TokenResponse { access_token: string; token_type: string; expires_in: number }
export type ApiFetch = typeof fetch;

const SAFE_METHODS = new Set(["GET", "HEAD", "OPTIONS"]);

export class ApiClient {
  private accessToken: string | null = null;
  private refreshPromise: Promise<boolean> | null = null;
  private generation = 0;
  private unauthorizedHandler: (() => void) | null = null;

  constructor(private transport: ApiFetch = (input, init) => globalThis.fetch(input, init)) {}
  setUnauthorizedHandler(handler: (() => void) | null) { this.unauthorizedHandler = handler; }
  setToken(token: string | null) { this.generation++; this.accessToken = token; }
  clearToken() { this.setToken(null); }
  hasToken() { return this.accessToken !== null; }

  async login(identifier: string, password: string): Promise<TokenResponse> {
    const result = await this.request<TokenResponse>("/auth/login", { method: "POST", body: JSON.stringify({ identifier, password }) }, { auth: false });
    this.setToken(result.access_token);
    return result;
  }

  async restore(): Promise<boolean> { return this.refresh(); }

  private refresh(): Promise<boolean> {
    if (this.refreshPromise) return this.refreshPromise;
    const generation = this.generation;
    this.refreshPromise = (async () => {
      try {
        const result = await this.request<TokenResponse>("/auth/refresh", { method: "POST" }, { auth: false });
        if (this.generation !== generation) return false;
        this.accessToken = result.access_token;
        return true;
      } catch (error) {
        if (this.generation === generation && error instanceof ApiError && error.status === 401) {
          this.accessToken = null;
          this.unauthorizedHandler?.();
        }
        throw error;
      } finally { this.refreshPromise = null; }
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
    await this.request<void>("/auth/change-password", { method: "POST", body: JSON.stringify({ current_password: current, new_password: replacement }) }, { clearOnUnauthorized: false });
    this.clearToken();
  }

  async request<T>(path: string, init: RequestInit = {}, options: { auth?: boolean; clearOnUnauthorized?: boolean } = {}): Promise<T> {
    const response = await this.requestRaw(path, init, options);
    if (response.status === 204) return undefined as T;
    return response.json() as Promise<T>;
  }

  async download(path: string): Promise<Blob> {
    const response = await this.requestRaw(path);
    return response.blob();
  }

  private async requestRaw(path: string, init: RequestInit = {}, options: { auth?: boolean; clearOnUnauthorized?: boolean } = {}): Promise<Response> {
    const method = (init.method ?? "GET").toUpperCase();
    const auth = options.auth !== false;
    const call = async (): Promise<Response> => {
      const headers = new Headers(init.headers);
      if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
      if (auth && this.accessToken) headers.set("Authorization", `Bearer ${this.accessToken}`);
      return this.transport(`/api/v1${path}`, { ...init, method, headers, credentials: "same-origin", cache: "no-store" });
    };
    const initialToken = this.accessToken;
    let response = await call();
    if (auth && response.status === 401 && SAFE_METHODS.has(method)) {
      try {
        if (initialToken !== this.accessToken || await this.refresh()) response = await call();
      } catch (error) {
        if (!(error instanceof ApiError && error.status === 401)) throw error;
      }
    }
    if (auth && options.clearOnUnauthorized !== false && response.status === 401 && !SAFE_METHODS.has(method)) {
      this.clearToken();
      this.unauthorizedHandler?.();
    }
    if (!response.ok) throw await this.toError(response);
    return response;
  }

  private async toError(response: Response): Promise<ApiError> {
    const body = await response.json().catch(() => null) as { error?: ApiErrorBody } | null;
    const error = body?.error;
    return new ApiError(response.status, error?.code ?? "HTTP_ERROR", error?.message ?? `Request failed (${response.status})`, error?.request_id ?? response.headers.get("X-Request-ID") ?? undefined, error?.details);
  }
}

export const api = new ApiClient();
