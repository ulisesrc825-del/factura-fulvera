import { useQuery } from "@tanstack/react-query";
import { Ban, Download, FileCode2, FileText } from "lucide-react";
import { useState } from "react";
import { useParams } from "react-router-dom";
import { StatusBadge } from "../../components/fiscal";
import { Alert, Button, Card, Loading } from "../../components/ui";
import { api, errMsg } from "../../lib/api";
import { money } from "../../lib/format";
import { PublicShell } from "./PublicShell";

/** Portal del cliente: genera URLs firmadas nuevas (≤10 min) en cada descarga. */
export default function PublicInvoice() {
  const { token } = useParams();
  const { data, isLoading, error } = useQuery({
    queryKey: ["public-invoice", token],
    queryFn: () => api<any>(`/public/invoices/${token}`),
    refetchInterval: (q) => (q.state.data?.status === "STAMPING_PENDING" ? 2000 : false),
  });
  const [err, setErr] = useState<string | null>(null);
  const get = async (k: "pdf_url" | "xml_url") => {
    try { const r = await api<any>(`/public/invoices/${token}/links`, { method: "POST" }); window.location.href = r[k]; }
    catch (e) { setErr(errMsg(e)); }
  };
  return (
    <PublicShell>
      {isLoading ? <Loading /> : error || !data ? <Alert tone="danger">Comprobante no encontrado.</Alert> : (
        <Card className="overflow-hidden">
          <div className="bg-gradient-to-br from-brand-700 to-brand-900 p-6 text-white">
            <div className="flex items-start justify-between gap-3">
              <div>
                <p className="text-xs font-semibold uppercase tracking-wide text-brand-100">{data.issuer ?? "Comprobante fiscal"}</p>
                <p className="mt-2 text-3xl font-extrabold tabular-nums">{money(data.total)}</p>
                <p className="mt-1 text-sm text-brand-100">{data.series}-{data.folio} · {data.issued_at?.replace("T", " ")}</p>
              </div>
              <div className="rounded-full bg-white px-1 py-0.5"><StatusBadge status={data.status} /></div>
            </div>
          </div>
          <div className="space-y-5 p-6">
            {data.status === "CANCELLED" && <Alert tone="danger" title="Este CFDI fue cancelado"><Ban className="mr-1 inline h-4 w-4" />Ya no tiene efectos fiscales.</Alert>}
            <dl className="grid gap-3 text-sm sm:grid-cols-2">
              <div><dt className="text-slate-500">Receptor</dt><dd className="font-medium">{data.receiver_name}</dd><dd className="font-mono text-xs text-slate-500">{data.receiver_rfc}</dd></div>
              <div><dt className="text-slate-500">Folio fiscal (UUID)</dt><dd className="break-all font-mono text-xs">{data.uuid ?? "—"}</dd></div>
            </dl>
            {data.items?.length > 0 && (
              <ul className="divide-y divide-slate-100 rounded-xl border border-slate-100 text-sm">
                {data.items.map((i: any, n: number) => <li key={n} className="flex justify-between gap-3 px-4 py-2"><span>{i.quantity} × {i.description}</span><span className="tabular-nums">{money(i.amount)}</span></li>)}
              </ul>
            )}
            {err && <Alert tone="danger">{err}</Alert>}
            {data.uuid ? (
              <div className="grid gap-3 sm:grid-cols-2">
                <Button size="lg" onClick={() => get("pdf_url")} icon={<FileText className="h-5 w-5" />}>Descargar PDF</Button>
                <Button size="lg" variant="secondary" onClick={() => get("xml_url")} icon={<FileCode2 className="h-5 w-5" />}>Descargar XML</Button>
              </div>
            ) : <Alert tone="info">Tu comprobante se está procesando.</Alert>}
            {data.uuid && (
              <a className="flex items-center justify-center gap-2 text-sm font-semibold text-primary-700 hover:underline" target="_blank" rel="noreferrer"
                href={`https://verificacfdi.facturaelectronica.sat.gob.mx/`}>
                <Download className="h-4 w-4" /> Verificar en el portal del SAT
              </a>
            )}
          </div>
        </Card>
      )}
    </PublicShell>
  );
}
