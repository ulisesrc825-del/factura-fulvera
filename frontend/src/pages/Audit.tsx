import { useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, ShieldAlert, ShieldCheck } from "lucide-react";
import { useState } from "react";
import { Navigate } from "react-router-dom";
import { Badge, Button, Card, Loading, PageHeader, Select } from "../components/ui";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { dateTime } from "../lib/format";

const ACTIONS = ["STAMP", "STAMP_REQUEST", "STAMP_REJECTED", "CANCEL", "DOWNLOAD_MONTHLY_PACKAGE", "UPDATE_CSD", "LOGIN", "LOGIN_FAILED", "VALIDATE", "INVOICE_CREATED", "USER_CREATED", "USER_UPDATED", "COMPANY_UPDATED", "PUBLIC_DOWNLOAD", "SELF_SERVICE_SUBMIT"];
const TONE: Record<string, any> = { STAMP: "green", CANCEL: "red", STAMP_REJECTED: "red", LOGIN_FAILED: "amber", UPDATE_CSD: "violet", DOWNLOAD_MONTHLY_PACKAGE: "cyan" };

export default function Audit() {
  const { can } = useAuth();
  const [action, setAction] = useState("");
  const [page, setPage] = useState(1);
  const verify = useQuery({ queryKey: ["audit-verify"], queryFn: () => api<any>("/audit/verify"), enabled: can("admin") });
  const { data, isLoading } = useQuery({ queryKey: ["audit", action, page], queryFn: () => api<any>(`/audit?page=${page}&page_size=50${action ? `&action=${action}` : ""}`), enabled: can("admin") });
  if (!can("admin")) return <Navigate to="/" replace />;
  const pages = data ? Math.max(1, Math.ceil(data.total / 50)) : 1;
  return (
    <>
      <PageHeader title="Auditoría inmutable" subtitle="Bitácora append-only: cada evento guarda el SHA-256 de su contenido y se encadena con el anterior" />
      {verify.data && (
        <Card className={`mb-6 flex items-center gap-4 p-5 ${verify.data.ok ? "border-success-100" : "border-danger-100"}`}>
          {verify.data.ok ? <ShieldCheck className="h-8 w-8 text-success-500" /> : <ShieldAlert className="h-8 w-8 text-danger-500" />}
          <div>
            <p className="font-semibold">{verify.data.ok ? "Cadena de integridad verificada" : `Integridad comprometida en el evento #${verify.data.broken_at}`}</p>
            <p className="text-sm text-slate-500">{verify.data.checked} eventos verificados con SHA-256 encadenado</p>
          </div>
        </Card>
      )}
      <Card>
        <div className="border-b border-slate-100 p-4">
          <Select value={action} onChange={(e) => { setAction(e.target.value); setPage(1); }} className="w-auto">
            <option value="">Todas las acciones</option>
            {ACTIONS.map((a) => <option key={a}>{a}</option>)}
          </Select>
        </div>
        {isLoading ? <Loading /> : (
          <div className="overflow-x-auto">
            <table className="table-clean">
              <thead><tr><th>#</th><th>Fecha (UTC ISO 8601)</th><th>Acción</th><th>Usuario · IP</th><th>Entidad</th><th>SHA-256 payload</th></tr></thead>
              <tbody>
                {data?.items.map((r: any) => (
                  <tr key={r.id}>
                    <td className="text-slate-400">{r.id}</td>
                    <td className="whitespace-nowrap font-mono text-xs" title={dateTime(r.ts)}>{r.ts}</td>
                    <td><Badge tone={TONE[r.action] ?? "slate"}>{r.action}</Badge></td>
                    <td className="text-xs">{r.user_email ?? "sistema / público"}<p className="text-slate-400">{r.ip ?? ""}</p></td>
                    <td className="text-xs">{r.entity_type} {r.entity_id}</td>
                    <td className="font-mono text-[11px] text-slate-500" title={JSON.stringify(r.payload, null, 2)}>{r.payload_hash.slice(0, 20)}…</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <div className="flex items-center justify-end gap-2 border-t border-slate-100 px-4 py-3 text-sm text-slate-500">
          <Button variant="secondary" size="sm" disabled={page <= 1} onClick={() => setPage(page - 1)} aria-label="Anterior"><ChevronLeft className="h-4 w-4" /></Button>
          Página {page} de {pages}
          <Button variant="secondary" size="sm" disabled={page >= pages} onClick={() => setPage(page + 1)} aria-label="Siguiente"><ChevronRight className="h-4 w-4" /></Button>
        </div>
      </Card>
    </>
  );
}
