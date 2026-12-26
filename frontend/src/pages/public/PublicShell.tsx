import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { Logo } from "../../components/fiscal";
import { api } from "../../lib/api";

export function usePublicCompany() {
  return useQuery({ queryKey: ["public-company"], queryFn: () => api<any>("/public/company"), staleTime: Infinity });
}

export function PublicShell({ children }: { children: ReactNode }) {
  const { data } = usePublicCompany();
  return (
    <div className="min-h-screen bg-gradient-to-b from-brand-50 via-surface to-surface">
      <header className="border-b border-brand-100/60 bg-white/70 backdrop-blur">
        <div className="mx-auto flex max-w-2xl items-center justify-between px-4 py-4">
          <Logo name={data?.name ?? "Fulvera"} />
          {data?.rfc && <span className="hidden font-mono text-xs text-slate-500 sm:block">RFC {data.rfc}</span>}
        </div>
      </header>
      <main className="mx-auto max-w-2xl px-4 py-8">{children}</main>
      <footer className="pb-8 text-center text-xs text-slate-400">
        {data?.legal_name && <p>{data.legal_name}</p>}
        <p>Comprobantes Fiscales Digitales por Internet · CFDI 4.0</p>
      </footer>
    </div>
  );
}
