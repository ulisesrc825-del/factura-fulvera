import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, ArrowRight, FilePlus2, FileText, Landmark, QrCode, Receipt, Wallet } from "lucide-react";
import { Link } from "react-router-dom";
import { BarChart } from "../components/BarChart";
import { StatusBadge } from "../components/fiscal";
import { Alert, Button, Card, CardHeader, Empty, Loading, PageHeader, Stat } from "../components/ui";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useCompany } from "../lib/company";
import { dateTime, folio, money, periodLabel, TYPE_LABEL } from "../lib/format";

export default function Dashboard() {
  const { user, can } = useAuth();
  const company = useCompany();
  const { data, isLoading } = useQuery({ queryKey: ["overview"], queryFn: () => api<any>("/reports/overview"), refetchInterval: 30_000 });
  const greeting = new Date().getHours() < 12 ? "Buenos días" : new Date().getHours() < 19 ? "Buenas tardes" : "Buenas noches";

  return (
    <>
      <PageHeader
        title={`${greeting}, ${user?.full_name.split(" ")[0]}`}
        subtitle={company.data?.company ? `${company.data.company.legal_name} · RFC ${company.data.company.rfc}` : undefined}
        actions={
          can("admin", "operativo") && (
            <>
              <Link to="/autoservicio"><Button variant="secondary" icon={<QrCode className="h-4 w-4" />}>Ticket con QR</Button></Link>
              <Link to="/facturas/nueva"><Button icon={<FilePlus2 className="h-4 w-4" />}>Nueva factura</Button></Link>
            </>
          )
        }
      />
      {company.data?.setup_required && (
        <div className="mb-6">
          <Alert tone="warning" title="Configuración pendiente">El administrador debe completar los datos fiscales y cargar el CSD antes de timbrar.</Alert>
        </div>
      )}
      {data?.csd_days_left !== null && data?.csd_days_left !== undefined && data.csd_days_left < 30 && (
        <div className="mb-6">
          <Alert tone={data.csd_days_left < 0 ? "danger" : "warning"} title="Certificado de Sello Digital">
            {data.csd_days_left < 0 ? "Tu CSD está vencido. Renuévalo ante el SAT." : `Tu CSD vence en ${data.csd_days_left} días.`}
          </Alert>
        </div>
      )}
      {isLoading || !data ? (
        <Loading />
      ) : (
        <div className="space-y-6">
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <Stat label={`Facturado ${periodLabel(data.period)}`} value={money(data.month.ingresos.total)} hint={`${data.month.ingresos.count} facturas vigentes`} icon={<Receipt className="h-5 w-5" />} />
            <Stat label="IVA neto facturado" value={money(data.month.iva.neto_facturado)} hint={`Cobrado: ${money(data.month.iva.efectivamente_cobrado)}`} icon={<Landmark className="h-5 w-5" />} tone="cyan" />
            <Stat label="Por cobrar (PPD)" value={money(data.receivable_ppd)} hint={`Pagos del mes: ${money(data.month.pagos.amount)}`} icon={<Wallet className="h-5 w-5" />} tone="green" />
            <Stat
              label="Requieren atención"
              value={(data.status_counts.REJECTED ?? 0) + (data.status_counts.CANCEL_PENDING ?? 0) + (data.status_counts.DRAFT ?? 0)}
              hint={`${data.status_counts.REJECTED ?? 0} rechazadas · ${data.status_counts.DRAFT ?? 0} borradores`}
              icon={<AlertTriangle className="h-5 w-5" />}
              tone="amber"
            />
          </div>
          <div className="grid gap-6 xl:grid-cols-5">
            <Card className="xl:col-span-3">
              <CardHeader title="Facturación de los últimos 6 meses" subtitle="Total de facturas de ingreso vigentes, por mes de emisión" />
              <div className="p-5">
                <BarChart label="Facturación mensual" data={data.series.map((s: any) => ({ period: s.period, value: s.ingresos, hint: `${s.count} facturas · IVA ${money(s.iva)}` }))} />
              </div>
            </Card>
            <Card className="xl:col-span-2">
              <CardHeader title="Movimientos recientes" actions={<Link to="/facturas" className="text-sm font-semibold text-primary-700 hover:underline">Ver todo</Link>} />
              {data.recent.length === 0 ? (
                <Empty icon={<FileText className="h-6 w-6" />} title="Aún no hay comprobantes" text="Crea tu primera factura o genera un ticket con QR para que tu cliente se autofacture." />
              ) : (
                <ul className="divide-y divide-slate-100">
                  {data.recent.map((i: any) => (
                    <li key={i.id}>
                      <Link to={`/facturas/${i.id}`} className="flex items-center gap-3 px-5 py-3 transition hover:bg-slate-50">
                        <div className="min-w-0 flex-1">
                          <p className="truncate text-sm font-semibold text-slate-800">{i.receiver_name}</p>
                          <p className="text-xs text-slate-500">{folio(i)} · {TYPE_LABEL[i.cfdi_type]} · {dateTime(i.created_at)}</p>
                        </div>
                        <div className="text-right">
                          <p className="text-sm font-semibold tabular-nums">{i.cfdi_type === "P" ? "Pago" : money(i.total)}</p>
                          <StatusBadge status={i.status} />
                        </div>
                        <ArrowRight className="h-4 w-4 text-slate-300" />
                      </Link>
                    </li>
                  ))}
                </ul>
              )}
            </Card>
          </div>
        </div>
      )}
    </>
  );
}
