import { useQuery } from "@tanstack/react-query";
import { ArchiveRestore, CalendarRange, Download } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { StatusBadge } from "../components/fiscal";
import { Alert, Button, Card, CardHeader, Loading, PageHeader, Select, Stat, Toggle, useToast } from "../components/ui";
import { downloadAuthed, errMsg } from "../lib/api";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { money, MONTHS } from "../lib/format";

/** Nomenclatura operativa ↔ Anexo 20 SAT ("Vista Contador"). */
const L = {
  ingresos: ["Facturas emitidas", "CFDI TipoDeComprobante = I (Ingreso)"],
  egresos: ["Notas de crédito", "CFDI TipoDeComprobante = E (Egreso), TipoRelacion 01"],
  pagos: ["Pagos recibidos", "CFDI TipoDeComprobante = P · Complemento Pagos 2.0"],
  cancel: ["Cancelaciones del mes", "CFDI con EstatusCancelacion = Cancelado"],
  subtotal: ["Venta antes de impuestos", "SubTotal"],
  discount: ["Descuentos", "Descuento"],
  base_16: ["Venta con IVA 16%", "Traslado · Impuesto 002 · TasaOCuota 0.160000 · Base"],
  iva_16: ["IVA 16%", "Traslado · Impuesto 002 · TasaOCuota 0.160000 · Importe"],
  base_8: ["Venta con IVA 8% (frontera)", "Traslado · Impuesto 002 · TasaOCuota 0.080000 · Base"],
  iva_8: ["IVA 8%", "Traslado · Impuesto 002 · TasaOCuota 0.080000 · Importe"],
  base_0: ["Venta tasa 0%", "Traslado · Impuesto 002 · TasaOCuota 0.000000 · Base"],
  base_exento: ["Venta exenta", "Traslado · Impuesto 002 · TipoFactor Exento · Base"],
  ieps: ["IEPS cobrado", "Traslado · Impuesto 003 · Importe"],
  ret_isr: ["ISR que te retuvieron", "Retencion · Impuesto 001 · Importe"],
  ret_iva: ["IVA que te retuvieron", "Retencion · Impuesto 002 · Importe"],
  total: ["Total facturado", "Total"],
  iva_neto: ["IVA neto facturado (ventas − notas)", "Σ Traslado 002 (I) − Σ Traslado 002 (E)"],
  iva_cobrado: ["IVA efectivamente cobrado (flujo)", "Σ 002 de I/PUE + Σ TrasladoP 002 (Pagos20) − Σ 002 de E"],
  base_neta: ["Base gravable neta", "Σ Base 002 Tasa (I) − Σ Base 002 Tasa (E)"],
  ppd: ["Por cobrar de facturas a crédito", "Σ ImpSaldoInsoluto facturas MetodoPago PPD"],
  client: ["Cliente", "Receptor · Rfc / Nombre"],
  folio: ["Folio", "Serie · Folio · UUID"],
} as const;

const ROWS: (keyof typeof L)[] = ["subtotal", "discount", "base_16", "iva_16", "base_8", "iva_8", "base_0", "base_exento", "ieps", "ret_isr", "ret_iva", "total"];
const BKEY: Record<string, string> = { subtotal: "subtotal", discount: "discount", base_16: "base_16", iva_16: "iva_16", base_8: "base_8", iva_8: "iva_8", base_0: "base_0", base_exento: "base_exento", ieps: "ieps", ret_isr: "ret_isr", ret_iva: "ret_iva", total: "total" };

export default function Reports() {
  const now = new Date();
  const { can } = useAuth();
  const toast = useToast();
  const [y, setY] = useState(now.getFullYear());
  const [m, setM] = useState(now.getMonth() + 1);
  const [acct, setAcct] = useState(false);
  const [dl, setDl] = useState(false);
  const t = (k: keyof typeof L) => L[k][acct ? 1 : 0];
  const { data, isLoading } = useQuery({ queryKey: ["monthly", y, m], queryFn: () => api<any>(`/reports/monthly?year=${y}&month=${m}`) });
  const years = Array.from({ length: 5 }, (_, i) => now.getFullYear() - i);

  return (
    <>
      <PageHeader
        title="Cierre y desglose mensual SAT"
        subtitle="Conciliación de base gravable e IVA trasladado frente a notas de crédito, cancelaciones y complementos de pago"
        actions={
          <>
            <Select value={m} onChange={(e) => setM(Number(e.target.value))} className="w-36" aria-label="Mes">{MONTHS.map((n, i) => <option key={n} value={i + 1}>{n}</option>)}</Select>
            <Select value={y} onChange={(e) => setY(Number(e.target.value))} className="w-28" aria-label="Año">{years.map((v) => <option key={v}>{v}</option>)}</Select>
            {can("admin", "contador") && (
              <Button loading={dl} icon={<Download className="h-4 w-4" />} onClick={async () => {
                setDl(true);
                try { await downloadAuthed(`/reports/monthly/package?year=${y}&month=${m}`, `CFDI_${y}-${String(m).padStart(2, "0")}.zip`); toast("success", "Paquete ZIP descargado (XML + CSV)"); }
                catch (e) { toast("danger", errMsg(e)); } finally { setDl(false); }
              }}>
                Exportar ZIP
              </Button>
            )}
          </>
        }
      />
      <div className="mb-6 flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-brand-100 bg-brand-50/60 px-5 py-3">
        <p className="flex items-center gap-2 text-sm text-brand-800"><CalendarRange className="h-4 w-4" /> Periodo {MONTHS[m - 1]} {y} · comprobantes por fecha de emisión</p>
        <Toggle checked={acct} onChange={setAcct} label="Vista Contador (Anexo 20)" />
      </div>
      {isLoading || !data ? <Loading /> : (
        <div className="space-y-6">
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <Stat label={t("iva_neto")} value={money(data.iva.neto_facturado)} hint={`${acct ? "Trasladado I" : "Ventas"} ${money(data.iva.trasladado_ingresos)} · ${acct ? "E" : "Notas"} ${money(data.iva.trasladado_egresos)}`} tone="violet" />
            <Stat label={t("iva_cobrado")} value={money(data.iva.efectivamente_cobrado)} hint="Base para el pago definitivo de IVA" tone="cyan" />
            <Stat label={t("base_neta")} value={money(data.base_gravable_neta)} hint={`${t("ret_isr")}: ${money(data.isr_retenido)}`} tone="green" />
            <Stat label={t("ppd")} value={money(data.ppd_saldo_pendiente)} hint={`${data.cancelaciones.count} cancelaciones · ${money(data.cancelaciones.total)}`} tone="amber" />
          </div>

          <Card>
            <CardHeader title={acct ? "Desglose por nodo del CFDI" : "Desglose del mes"} subtitle={acct ? "Importes agrupados por Impuesto, TipoFactor y TasaOCuota" : "Solo comprobantes vigentes"} />
            <div className="overflow-x-auto">
              <table className="table-clean">
                <thead>
                  <tr>
                    <th>{acct ? "Concepto (Anexo 20)" : "Concepto"}</th>
                    <th className="num">{t("ingresos")} ({data.ingresos.count})</th>
                    <th className="num">{t("egresos")} ({data.egresos.count})</th>
                    <th className="num">Neto</th>
                  </tr>
                </thead>
                <tbody>
                  {ROWS.map((k) => {
                    const a = Number(data.ingresos[BKEY[k]]), b = Number(data.egresos[BKEY[k]]);
                    if (!a && !b && !["subtotal", "total", "iva_16"].includes(k)) return null;
                    return (
                      <tr key={k} className={k === "total" ? "bg-slate-50 font-semibold" : ""}>
                        <td className={acct ? "font-mono text-xs" : ""}>{t(k)}</td>
                        <td className="num">{money(a)}</td>
                        <td className="num">{money(b)}</td>
                        <td className="num font-semibold">{money((a - b).toFixed(2))}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </Card>

          <div className="grid gap-6 lg:grid-cols-2">
            <Card>
              <CardHeader title={t("pagos")} subtitle={`${data.pagos.count} recibos · ${money(data.pagos.amount)}`} />
              <dl className="grid grid-cols-2 gap-4 p-5 text-sm">
                <div><dt className="text-slate-500">{acct ? "TotalTrasladosBaseIVA16" : "Base IVA 16% cobrada"}</dt><dd className="font-semibold">{money(data.pagos.base_16)}</dd></div>
                <div><dt className="text-slate-500">{acct ? "TotalTrasladosImpuestoIVA16" : "IVA 16% cobrado"}</dt><dd className="font-semibold">{money(data.pagos.iva_16)}</dd></div>
                <div><dt className="text-slate-500">{acct ? "TotalTrasladosBaseIVA0" : "Base tasa 0% cobrada"}</dt><dd className="font-semibold">{money(data.pagos.base_0)}</dd></div>
                <div><dt className="text-slate-500">{acct ? "TotalTrasladosBaseIVAExento" : "Exento cobrado"}</dt><dd className="font-semibold">{money(data.pagos.base_exento)}</dd></div>
              </dl>
            </Card>
            <Card>
              <CardHeader title={t("cancel")} subtitle={`${data.cancelaciones.count} comprobantes · ${money(data.cancelaciones.total)}`} icon={<ArchiveRestore className="h-5 w-5" />} />
              {data.cancelled_rows.length ? (
                <ul className="divide-y divide-slate-100 text-sm">
                  {data.cancelled_rows.map((r: any) => (
                    <li key={r.id} className="flex justify-between px-5 py-2.5"><Link className="hover:text-primary-700" to={`/facturas/${r.id}`}>{r.series}-{r.folio} · {r.receiver_name}</Link><span className="tabular-nums">{money(r.total)}</span></li>
                  ))}
                </ul>
              ) : <p className="px-5 py-4 text-sm text-slate-500">Sin cancelaciones en el periodo.</p>}
            </Card>
          </div>

          <Card>
            <CardHeader title="Comprobantes del periodo" subtitle="Incluidos en el ZIP con su XML original" />
            {data.rows.length === 0 ? <div className="p-5"><Alert tone="info">No hay comprobantes timbrados en este periodo.</Alert></div> : (
              <div className="overflow-x-auto">
                <table className="table-clean">
                  <thead><tr><th>{acct ? "TipoDeComprobante" : "Tipo"}</th><th>{t("folio")}</th><th>{t("client")}</th><th>{acct ? "Fecha" : "Emitida"}</th><th>Estado</th><th className="num">{acct ? "Traslado 002" : "IVA"}</th><th className="num">Total</th></tr></thead>
                  <tbody>
                    {data.rows.map((r: any) => (
                      <tr key={r.id} className="hover:bg-slate-50">
                        <td>{acct ? r.type : { I: "Factura", E: "Nota crédito", P: "Pago" }[r.type as "I"]}</td>
                        <td><Link to={`/facturas/${r.id}`} className="font-medium hover:text-primary-700">{r.series}-{r.folio}</Link>{acct && <p className="font-mono text-[10px] text-slate-400">{r.uuid}</p>}</td>
                        <td><p className="max-w-[220px] truncate">{r.receiver_name}</p><p className="font-mono text-xs text-slate-500">{r.receiver_rfc}</p></td>
                        <td className="whitespace-nowrap text-slate-500">{r.issued_at}</td>
                        <td><StatusBadge status={r.status} /></td>
                        <td className="num">{money((Number(r.iva_16) + Number(r.iva_8)).toFixed(2))}</td>
                        <td className="num font-semibold">{money(r.total)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </div>
      )}
    </>
  );
}
