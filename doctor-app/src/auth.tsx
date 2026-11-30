import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, setAuth } from "./api";
import type { Clinic, LoggedInDoctor } from "./types";

const TOKEN_KEY = "voice-clinic.token";

function readToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

function writeToken(token: string | null) {
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token);
    else localStorage.removeItem(TOKEN_KEY);
  } catch {
    // storage blocked: the login lasts for this tab only
  }
}

interface AuthState {
  doctor: LoggedInDoctor | null;
  token: string | null;
  ready: boolean;
  login: (email: string, password: string) => Promise<LoggedInDoctor>;
  logout: () => Promise<void>;
  loginOpen: boolean;
  openLogin: () => void;
  closeLogin: () => void;
  clinic: Clinic | null;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [token, setToken] = useState<string | null>(readToken);
  const [doctor, setDoctor] = useState<LoggedInDoctor | null>(null);
  const [ready, setReady] = useState(false);
  const [loginOpen, setLoginOpen] = useState(false);
  const [clinic, setClinic] = useState<Clinic | null>(null);

  const clear = useCallback(() => {
    writeToken(null);
    setAuth(null);
    setToken(null);
    setDoctor(null);
  }, []);

  // Restore a saved login once; drop it if the server no longer accepts it.
  useEffect(() => {
    setAuth(token, clear);
    api.clinic().then(setClinic).catch(() => setClinic(null));
    if (!token) {
      setReady(true);
      return;
    }
    api
      .me()
      .then(setDoctor)
      .catch(clear)
      .finally(() => setReady(true));
  }, []); // runs once on mount

  const login = useCallback(async (email: string, password: string) => {
    const res = await api.login(email, password);
    writeToken(res.token);
    setAuth(res.token, clear);
    setToken(res.token);
    setDoctor(res.doctor);
    setLoginOpen(false);
    return res.doctor;
  }, [clear]);

  const logout = useCallback(async () => {
    try {
      await api.logout();
    } finally {
      clear();
    }
  }, [clear]);

  const value = useMemo(
    () => ({
      doctor, token, ready, login, logout, loginOpen, clinic,
      openLogin: () => setLoginOpen(true),
      closeLogin: () => setLoginOpen(false),
    }),
    [doctor, token, ready, login, logout, loginOpen, clinic],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth outside AuthProvider");
  return ctx;
}
