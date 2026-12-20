"use client";

import { useRouter } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api, ApiError } from "@/lib/api/client";
import type { CurrentUser } from "./types";

type AuthState = {
  status: "loading" | "authenticated" | "anonymous" | "error";
  user: CurrentUser | null;
  error: string | null;
};
type AuthValue = AuthState & {
  login: (identifier: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  logoutAll: () => Promise<void>;
  changePassword: (current: string, replacement: string) => Promise<void>;
  retry: () => void;
};
const Context = createContext<AuthValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [state, setState] = useState<AuthState>({ status: "loading", user: null, error: null });
  const [attempt, setAttempt] = useState(0);
  const retry = useCallback(() => setAttempt((value) => value + 1), []);

  useEffect(() => {
    api.setUnauthorizedHandler(() => {
      queryClient.clear();
      setState({ status: "anonymous", user: null, error: null });
    });
    return () => api.setUnauthorizedHandler(null);
  }, [queryClient]);

  useEffect(() => {
    let active = true;
    async function load() {
      setState({ status: "loading", user: null, error: null });
      try {
        const restored = api.hasToken() || (await api.restore());
        if (!restored) {
          if (active) setState({ status: "anonymous", user: null, error: null });
          return;
        }
        const user = await api.request<CurrentUser>("/auth/me");
        if (active) setState({ status: "authenticated", user, error: null });
      } catch (error) {
        if (!active) return;
        if (error instanceof ApiError && error.status === 401)
          setState({ status: "anonymous", user: null, error: null });
        else
          setState({
            status: "error",
            user: null,
            error: error instanceof Error ? error.message : "Session could not be restored.",
          });
      }
    }
    void load();
    return () => {
      active = false;
    };
  }, [attempt]);

  async function login(identifier: string, password: string) {
    await api.login(identifier, password);
    try {
      const user = await api.request<CurrentUser>("/auth/me");
      setState({ status: "authenticated", user, error: null });
    } catch (error) {
      api.clearToken();
      throw error;
    }
  }

  async function logout() {
    queryClient.clear();
    setState({ status: "anonymous", user: null, error: null });
    router.replace("/login");
    await api.logout();
  }

  function clearSession() {
    api.clearToken();
    queryClient.clear();
    setState({ status: "anonymous", user: null, error: null });
    router.replace("/login");
  }

  async function logoutAll() {
    await api.logoutAll();
    clearSession();
  }

  async function changePassword(current: string, replacement: string) {
    await api.changePassword(current, replacement);
    clearSession();
  }

  return (
    <Context.Provider value={{ ...state, login, logout, logoutAll, changePassword, retry }}>
      {children}
    </Context.Provider>
  );
}

export function useAuth() {
  const context = useContext(Context);
  if (!context) throw new Error("useAuth must be inside AuthProvider");
  return context;
}
