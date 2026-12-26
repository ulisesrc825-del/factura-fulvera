import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, FilePlus2, FileText, Search } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { STATUS_OPTIONS, StatusBadge } from "../components/fiscal";
import { Badge, Button, Card, Empty, Input, Loading, PageHeader, Select } from "../components/ui";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { dateTime, folio, money, TYPE_LABEL } from "../lib/format";

export default function Invoices() {
  const { can } = useAuth();
  const nav = useNavigate();
  const [sp, setSp] = useSearchParams();
  const [q, setQ] = useState(sp.get("q") ?? "");
  const status = sp.get("status") ?? "";
  const type = sp.get("type") ?? "";
  const page = Number(sp.get("page") ?? 1);

  useEffect(() => {
    const t = setTimeout(() => {
      const n = new URLSearchParams(sp);
      q ? n.set("q", q) : n.delete("q");
      n.delete("page");
      if (n.toString() !== sp.toString()) setSp(n, { replace: true });
    }, 300);
    return () => clearTimeout(t);
  }, [q]); // eslint-disable-line

  const params = new URLSearchParams({ page: String(page), page_size: "20" });
  if (status) params.set("status", status);
  if (type) params.set("cfdi_type", type);
  if (sp.get("q")) params.set("q", sp.get("q")!);
  const { data, isLoading, isFetching } = useQuery({
    queryKey: ["invoices", params.toString()],
    queryFn: () => api<any>(`/invoices?${params}`),
    placeholderData: keepPreviousData,
    refetchInterval: (qq) => (qq.state.data?.items?.some((i: any) => ["STAMPING_PENDING", "CANCEL_PENDING"].includes(i.status)) ? 3000 : false),
  });

  const setParam = (k: string, v: string) => {
    const n = new URLSearchParams(sp);
    v ? n.set(k, v) : n.delete(k);
    if (k !== "page") n.delete("page");
    setSp(n);
  };
  const pages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;

  return (
    <>
      <PageHeader
        title="Comprobantes"
        subtitle="Facturas, notas de crédito y recibos de pago"
        actions={can("admin", "operativo") && <Link to="/facturas/nueva"><Button icon={<FilePlus2 className="h-4 w-4" />}>Nueva factura</Button></Link>}
      />
      <Card>
        <div className="flex flex-wrap items-center gap-3 border-b border-slate-100 p-4">
          <div className="relative min-w-[220px] flex-1">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Buscar por RFC, nombre, folio o UUID" className="pl-9" />
          </div>
          <Select value={status} onChange={(e) => setParam("status", e.target.value)} className="w-auto">
            <option value="">Todos los estados</option>
            {STATUS_OPTIONS.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
          </Select>
          <Select value={type} onChange={(e) => setParam("type", e.target.value)} className="w-auto">
            <option value="">Todos los tipos</option>
            <option value="I">Ingreso</option>
            <option value="E">Nota de crédito</option>
            <option value="P">Pago</option>
          </Select>
        </div>
        {isLoading ? (
          <Loading />
        ) : !data?.items.length ? (
          <Empty icon={<FileText className="h-6 w-6" />} title="Sin resultados" text="Ajusta los filtros o crea un nuevo comprobante." />
        ) : (
          <div className="overflow-x-auto">
            <table className="table-clean">
              <thead>
                <tr>
                  <th>Folio</th>
                  <th>Receptor</th>
                  <th>Tipo</th>
                  <th>Creado</th>
                  <th>Estado</th>
                  <th className="num">Total</th>
                </tr>
              </thead>
              <tbody className={isFetching ? "opacity-70" : ""}>
                {data.items.map((i: any) => (
                  <tr key={i.id} onClick={() => nav(`/facturas/${i.id}`)} className="cursor-pointer hover:bg-brand-50/40">
                    <td>
                      <Link to={`/facturas/${i.id}`} className="font-semibold text-slate-900 hover:text-primary-700" onClick={(e) => e.stopPropagation()}>
                        {folio(i)}
                      </Link>
                      {i.uuid && <p className="max-w-[160px] truncate font-mono text-[11px] text-slate-400">{i.uuid}</p>}
                    </td>
                    <td>
                      <p className="max-w-[260px] truncate font-medium text-slate-800">{i.receiver_name}</p>
                      <p className="font-mono text-xs text-slate-500">{i.receiver_rfc}</p>
                    </td>
                    <td>
                      <span className="text-slate-600">{TYPE_LABEL[i.cfdi_type]}</span>
                      {i.origin === "autoservicio" && <Badge tone="cyan" className="ml-2">QR</Badge>}
                      {i.payment_method === "PPD" && <Badge tone="violet" className="ml-2">PPD</Badge>}
                    </td>
                    <td className="whitespace-nowrap text-slate-500">{dateTime(i.created_at)}</td>
                    <td><StatusBadge status={i.status} /></td>
                    <td className="num font-semibold">
                      {i.cfdi_type === "P" ? "—" : money(i.total)}
                      {i.balance && Number(i.balance) > 0 && i.status === "STAMPED" && <p className="text-xs font-normal text-warning-700">Saldo {money(i.balance)}</p>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {data && data.total > 0 && (
          <div className="flex items-center justify-between border-t border-slate-100 px-4 py-3 text-sm text-slate-500">
            <span>{data.total} comprobantes</span>
            <div className="flex items-center gap-2">
              <Button variant="secondary" size="sm" disabled={page <= 1} onClick={() => setParam("page", String(page - 1))} aria-label="Anterior"><ChevronLeft className="h-4 w-4" /></Button>
              <span>Página {page} de {pages}</span>
              <Button variant="secondary" size="sm" disabled={page >= pages} onClick={() => setParam("page", String(page + 1))} aria-label="Siguiente"><ChevronRight className="h-4 w-4" /></Button>
            </div>
          </div>
        )}
      </Card>
    </>
  );
}
