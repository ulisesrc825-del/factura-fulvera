import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api, applySession, refreshSession, setSessionListener, type Session, type User } from "./api";

interface AuthCtx {
  user: User | null;
  ready: boolean;
  setSession: (s: Session | null) => void;
  logout: () => Promise<void>;
  can: (...roles: User["role"][]) => boolean;
}

const Ctx = createContext<AuthCtx>(null as unknown as AuthCtx);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [ready, setReady] = useState(false);
  const qc = useQueryClient();

  useEffect(() => {
    setSessionListener((s) => setUser(s?.user ?? null));
    refreshSession().finally(() => setReady(true));
  }, []);

  // Renovación proactiva del access token (vida corta: 15–30 min)
  useEffect(() => {
    if (!user) return;
    const id = setInterval(() => refreshSession(), 12 * 60 * 1000);
    return () => clearInterval(id);
  }, [user]);

  const value: AuthCtx = {
    user,
    ready,
    setSession: applySession,
    logout: async () => {
      await api("/auth/logout", { method: "POST" }).catch(() => {});
      applySession(null);
      qc.clear();
    },
    can: (...roles) => !!user && roles.includes(user.role),
  };
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export const useAuth = () => useContext(Ctx);

export const ROLE_LABEL: Record<User["role"], string> = {
  admin: "Administrador",
  operativo: "Operativo",
  contador: "Contador",
};
