import clsx from "clsx";
import { AlertTriangle, CheckCircle2, Clock, FileEdit, Loader2, ShieldCheck, Ban, XCircle } from "lucide-react";
import { Badge } from "./ui";

const STATUS: Record<string, { label: string; tone: "slate" | "green" | "amber" | "red" | "violet" | "cyan"; icon: any }> = {
  DRAFT: { label: "Borrador", tone: "slate", icon: FileEdit },
  VALIDATED: { label: "Validada", tone: "cyan", icon: ShieldCheck },
  STAMPING_PENDING: { label: "Timbrando", tone: "violet", icon: Loader2 },
  STAMPED: { label: "Timbrada", tone: "green", icon: CheckCircle2 },
  REJECTED: { label: "Rechazada", tone: "red", icon: XCircle },
  CANCEL_PENDING: { label: "Cancelando", tone: "amber", icon: Clock },
  CANCELLED: { label: "Cancelada", tone: "red", icon: Ban },
};

export function StatusBadge({ status }: { status: string }) {
  const s = STATUS[status] ?? { label: status, tone: "slate", icon: FileEdit };
  const I = s.icon;
  return (
    <Badge tone={s.tone}>
      <I className={clsx("h-3.5 w-3.5", status === "STAMPING_PENDING" && "animate-spin")} />
      {s.label}
    </Badge>
  );
}

export const STATUS_OPTIONS = Object.entries(STATUS).map(([value, v]) => ({ value, label: v.label }));

export interface PreflightIssue {
  level: "red" | "amber";
  code: string;
  message: string;
  field?: string | null;
}
export interface Preflight {
  status: "green" | "amber" | "red";
  issues: PreflightIssue[];
  totals: any;
}

/** Semáforo fiscal: Coral (bloqueante) · Ámbar (advertencia) · Esmeralda (listo). */
export function Semaphore({ result, compact }: { result: Preflight | null | undefined; compact?: boolean }) {
  if (!result) return null;
  const reds = result.issues.filter((i) => i.level === "red");
  const ambers = result.issues.filter((i) => i.level === "amber");
  const head = {
    red: { cls: "border-danger-100 bg-danger-50", title: "Errores bloqueantes del SAT", text: "Corrige lo marcado en coral para poder timbrar.", color: "text-danger-700" },
    amber: { cls: "border-warning-100 bg-warning-50", title: "Listo con advertencias", text: "Puedes timbrar confirmando manualmente las advertencias.", color: "text-warning-700" },
    green: { cls: "border-success-100 bg-success-50", title: "Validación exitosa", text: "El comprobante cumple las reglas CFDI 4.0 y está listo para timbrar.", color: "text-success-700" },
  }[result.status];
  return (
    <div className={clsx("rounded-2xl border p-4", head.cls)} role="status" aria-live="polite">
      <div className="flex items-start gap-4">
        <div className="flex shrink-0 flex-col gap-1.5 rounded-full bg-slate-900 p-1.5" aria-hidden>
          <span className={clsx("h-3.5 w-3.5 rounded-full", result.status === "red" ? "bg-danger-500 shadow-[0_0_10px_#F43F5E]" : "bg-slate-700")} />
          <span className={clsx("h-3.5 w-3.5 rounded-full", result.status === "amber" ? "bg-warning-500 shadow-[0_0_10px_#F59E0B]" : "bg-slate-700")} />
          <span className={clsx("h-3.5 w-3.5 rounded-full", result.status === "green" ? "bg-success-500 shadow-[0_0_10px_#10B981]" : "bg-slate-700")} />
        </div>
        <div className="min-w-0 flex-1">
          <p className={clsx("font-semibold", head.color)}>{head.title}</p>
          <p className="text-sm text-slate-600">{head.text}</p>
          {!compact && (reds.length > 0 || ambers.length > 0) && (
            <ul className="mt-3 space-y-1.5">
              {[...reds, ...ambers].map((i, n) => (
                <li key={n} className="flex items-start gap-2 text-sm">
                  {i.level === "red" ? (
                    <XCircle className="mt-0.5 h-4 w-4 shrink-0 text-danger-500" />
                  ) : (
                    <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-warning-500" />
                  )}
                  <span className="text-slate-700">
                    {i.message} <span className="font-mono text-[11px] text-slate-400">{i.code}</span>
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </div>
  );
}

export function Logo({ light, name = "Fulvera" }: { light?: boolean; name?: string }) {
  return (
    <div className="flex items-center gap-2.5">
      <svg viewBox="0 0 64 64" className="h-9 w-9 shrink-0" aria-hidden>
        <rect width="64" height="64" rx="16" fill={light ? "#fff" : "#6D28D9"} />
        <path d="M20 46V18h24v7H28v5h13v7H28v9z" fill={light ? "#6D28D9" : "#fff"} />
        <circle cx="46" cy="44" r="5" fill="#06B6D4" />
      </svg>
      <div className="leading-tight">
        <p className={clsx("text-base font-extrabold tracking-tight", light ? "text-white" : "text-slate-900")}>{name}</p>
        <p className={clsx("text-[11px] font-medium", light ? "text-brand-100" : "text-slate-500")}>Facturación CFDI 4.0</p>
      </div>
    </div>
  );
}
