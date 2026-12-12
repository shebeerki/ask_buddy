import { useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, setUnauthorizedHandler, tokenStore } from "../lib/api";
import type { Me, TokenResponse } from "../lib/types";

export interface SignupBody {
  email: string;
  password: string;
  full_name: string | null;
  role: "student" | "teacher";
  school_id: string;
  class_ids: string[];
}

interface AuthState {
  user: Me | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<void>;
  signup: (body: SignupBody) => Promise<void>;
  acceptToken: (token: string) => Promise<void>;
  /** Re-read the account (status, school, classes), e.g. after an approval. */
  refresh: () => Promise<void>;
  logout: () => void;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [user, setUser] = useState<Me | null>(null);
  const [loading, setLoading] = useState(() => tokenStore.get() !== null);

  const logout = useCallback(() => {
    tokenStore.clear();
    setUser(null);
    queryClient.clear(); // never show one user's data to the next
  }, [queryClient]);

  useEffect(() => {
    setUnauthorizedHandler(logout);
    return () => setUnauthorizedHandler(null);
  }, [logout]);

  // Restore the session from a stored token.
  useEffect(() => {
    if (!tokenStore.get()) return;
    api<Me>("/api/v1/auth/me")
      .then(setUser)
      .catch(() => tokenStore.clear())
      .finally(() => setLoading(false));
  }, []);

  const finish = useCallback(async (response: TokenResponse) => {
    tokenStore.set(response.access_token);
    setUser(await api<Me>("/api/v1/auth/me")); // with school and classes
  }, []);

  const value = useMemo<AuthState>(
    () => ({
      user,
      loading,
      logout,
      login: async (email, password) =>
        finish(await api<TokenResponse>("/api/v1/auth/login", { method: "POST", body: JSON.stringify({ email, password }) })),
      signup: async (body) =>
        finish(await api<TokenResponse>("/api/v1/auth/signup", { method: "POST", body: JSON.stringify(body) })),
      acceptToken: async (token) => {
        tokenStore.set(token);
        setUser(await api<Me>("/api/v1/auth/me"));
      },
      refresh: async () => setUser(await api<Me>("/api/v1/auth/me")),
    }),
    [user, loading, logout, finish],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
