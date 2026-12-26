import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Ban, Copy, FilePen, FileMinus2, Fingerprint, History, Loader2, RefreshCw, Replace, Send, ShieldCheck, Trash2, Wallet } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Semaphore, StatusBadge } from "../components/fiscal";
import { SharePanel } from "../components/SharePanel";
import { Alert, Button, Card, CardHeader, Field, Input, Loading, Modal, PageHeader, Select, useToast } from "../components/ui";
import { api, errMsg } from "../lib/api";
import { useAuth } from "../lib/auth";
import { label, useCatalogs } from "../lib/catalogs";
import { dateTime, folio, money, TYPE_LABEL } from "../lib/format";
import { TotalsCard, useStamp } from "./InvoiceWizard";

const ACTION_LABEL: Record<string, string> = {
  INVOICE_CREATED: "Borrador creado", INVOICE_UPDATED: "Borrador editado", VALIDATE: "Preflight fiscal", STAMP_REQUEST: "Enviado a timbrar",
  STAMP: "Timbrado por el PAC", STAMP_REJECTED: "Rechazado por el PAC", CANCEL: "Cancelación", CANCEL_REJECTED: "Cancelación rechazada",
  EMAIL_SENT: "Correo enviado", EMAIL_FAILED: "Correo fallido", DOWNLOAD_LINK: "Descarga", PUBLIC_DOWNLOAD: "Descarga del cliente",
  INVOICE_SUBSTITUTE: "Creado como sustitución", INVOICE_CREDIT: "Nota de crédito creada", INVOICE_DUPLICATE: "Duplicado",
  PAYMENT_DRAFT: "Complemento de pago creado", SELF_SERVICE_SUBMIT: "Enviado por el cliente (autoservicio)", PAC_WEBHOOK: "Notificación del PAC",
};

export default function InvoiceDetail() {
  const { id } = useParams();
  const nav = useNavigate();
  const qc = useQueryClient();
  const toast = useToast();
  const { can } = useAuth();
  const { data: cat } = useCatalogs();
  const [modal, setModal] = useState<null | "stamp" | "cancel" | "payment">(null);

  const { data: inv, isLoading } = useQuery({
    queryKey: ["invoice", id],
    queryFn: () => api<any>(`/invoices/${id}`),
    refetchInterval: (q) => (["STAMPING_PENDING", "CANCEL_PENDING"].includes(q.state.data?.status) ? 2000 : false),
  });
  const events = useQuery({ queryKey: ["invoice-events", id, inv?.status], queryFn: () => api<any[]>(`/invoices/${id}/events`), enabled: !!inv });
  const payments = useQuery({ queryKey: ["invoice-payments", id, inv?.status], queryFn: () => api<any[]>(`/invoices/${id}/payments`), enabled: inv?.payment_method === "PPD" });

  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["invoice", id] });
    qc.invalidateQueries({ queryKey: ["invoices"] });
    qc.invalidateQueries({ queryKey: ["overview"] });
  };
  const act = useMutation({
    mutationFn: ({ path, method = "POST" }: { path: string; method?: string }) => api<any>(`/invoices/${id}${path}`, { method }),
    onError: (e) => toast("danger", errMsg(e)),
  });
  const derive = async (path: string) => {
    const r = await act.mutateAsync({ path });
    toast("success", "Borrador creado");
    nav(`/facturas/${r.id}/editar`);
  };

  if (isLoading || !inv) return <Loading />;
  const editable = inv.editable && inv.cfdi_type !== "P";
  const emitter = can("admin", "operativo");

  return (
    <>
      <PageHeader
        title={`${TYPE_LABEL[inv.cfdi_type]} ${folio(inv)}`}
        subtitle={<span className="inline-flex flex-wrap items-center gap-2"><StatusBadge status={inv.status} /> {inv.receiver_name} · <span className="font-mono">{inv.receiver_rfc}</span></span>}
        actions={<Link to="/facturas"><Button variant="ghost" icon={<ArrowLeft className="h-4 w-4" />}>Comprobantes</Button></Link>}
      />

      <div className="grid gap-6 xl:grid-cols-3">
        <div className="space-y-6 xl:col-span-2">
          {inv.status === "REJECTED" && (
            <Alert tone="danger" title={`Rechazado por el PAC · ${inv.pac_error_code}`}>{inv.pac_error_message} Corrige el borrador y vuelve a validar: no se pierde información.</Alert>
          )}
          {inv.status === "STAMPING_PENDING" && (
            <Alert tone="info" title="Timbrando…">{inv.pac_error_message ?? "El worker está sellando y enviando al PAC."}</Alert>
          )}
          {inv.status === "CANCEL_PENDING" && <Alert tone="warning" title="Cancelación en proceso ante el SAT">{inv.cancel_message}</Alert>}
          {inv.status === "CANCELLED" && (
            <Alert tone="danger" title="CFDI cancelado">
              Motivo {label(cat?.motivos_cancelacion, inv.cancel_reason)} · {dateTime(inv.cancelled_at)}
              {inv.cancel_substitute_uuid && <> · Sustituido por <span className="font-mono">{inv.cancel_substitute_uuid}</span></>}
            </Alert>
          )}
          {inv.status === "STAMPED" && inv.cancel_message && <Alert tone="warning">{inv.cancel_message}</Alert>}
          {editable && inv.preflight && <Semaphore result={inv.preflight} />}

          <Card>
            <CardHeader title="Datos fiscales" icon={<Fingerprint className="h-5 w-5" />} />
            <dl className="grid gap-x-6 gap-y-4 p-5 text-sm sm:grid-cols-2">
              <Item k="Folio fiscal (UUID)" v={<span className="break-all font-mono text-xs">{inv.uuid ?? "Se asigna al timbrar"}</span>} />
              <Item k="Fecha de emisión" v={inv.snapshot?.cfdi?.fecha ?? "—"} />
              <Item k="Régimen receptor" v={label(cat?.regimenes, inv.receiver_regime)} />
              <Item k="Uso CFDI" v={label(cat?.usos_cfdi, inv.cfdi_use)} />
              <Item k="CP fiscal receptor" v={inv.receiver_zip} />
              {inv.cfdi_type !== "P" && <Item k="Método / forma de pago" v={`${inv.payment_method} · ${label(cat?.formas_pago, inv.payment_form)}`} />}
              {inv.related_uuids?.length > 0 && <Item k={`Relacionado (${label(cat?.tipos_relacion, inv.related_type)})`} v={<span className="break-all font-mono text-xs">{inv.related_uuids.join(", ")}</span>} />}
              {inv.notes && <Item k="Notas" v={inv.notes} />}
              <Item k="Origen" v={inv.origin === "autoservicio" ? "Autoservicio del cliente (QR)" : "Panel interno"} />
            </dl>
          </Card>

          {inv.cfdi_type === "P" && inv.payment_data && (
            <Card>
              <CardHeader title="Complemento de pago 2.0" icon={<Wallet className="h-5 w-5" />} />
              <div className="p-5 text-sm">
                <p>Pago de <b>{money(inv.payment_data.amount)}</b> el {inv.payment_data.payment_date.replace("T", " ")} · {label(cat?.formas_pago, inv.payment_data.payment_form)}</p>
                {inv.payment_data.documents.map((d: any) => (
                  <p key={d.uuid} className="mt-2 text-slate-600">Parcialidad {d.installment} de <span className="font-mono text-xs">{d.uuid}</span> · saldo anterior {money(d.previous_balance)} → insoluto {money(String(Number(d.previous_balance) - Number(d.amount_paid)))}</p>
                ))}
              </div>
            </Card>
          )}

          {inv.items.length > 0 && (
            <Card>
              <CardHeader title="Conceptos" />
              <div className="overflow-x-auto">
                <table className="table-clean">
                  <thead><tr><th>Descripción</th><th>Clave · Unidad</th><th className="num">Cantidad</th><th className="num">P. unitario</th><th className="num">Importe</th></tr></thead>
                  <tbody>
                    {inv.items.map((i: any) => (
                      <tr key={i.id}>
                        <td className="max-w-xs">{i.description}{Number(i.discount) > 0 && <p className="text-xs text-slate-500">Descuento {money(i.discount)}</p>}</td>
                        <td className="font-mono text-xs">{i.sat_product_code} · {i.sat_unit_code}</td>
                        <td className="num">{i.quantity}</td>
                        <td className="num">{money(i.unit_price)}</td>
                        <td className="num font-semibold">{money(i.amount)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Card>
          )}

          {inv.payment_method === "PPD" && inv.status !== "DRAFT" && (
            <Card>
              <CardHeader
                title="Pagos recibidos"
                subtitle={`Saldo insoluto: ${money(inv.balance)}`}
                icon={<Wallet className="h-5 w-5" />}
                actions={emitter && inv.status === "STAMPED" && Number(inv.balance) > 0 && <Button size="sm" onClick={() => setModal("payment")}>Registrar pago</Button>}
              />
              {payments.data?.length ? (
                <table className="table-clean">
                  <thead><tr><th>Parcialidad</th><th>Fecha</th><th>Estado</th><th className="num">Pagado</th><th className="num">Insoluto</th></tr></thead>
                  <tbody>
                    {payments.data.map((p) => (
                      <tr key={p.payment_invoice_id} className="cursor-pointer hover:bg-slate-50" onClick={() => nav(`/facturas/${p.payment_invoice_id}`)}>
                        <td>#{p.installment}</td><td>{p.payment_date?.slice(0, 10)}</td><td><StatusBadge status={p.status} /></td>
                        <td className="num">{money(p.amount_paid)}</td><td className="num">{money(p.remaining_balance)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : <p className="px-5 py-4 text-sm text-slate-500">Sin pagos registrados.</p>}
            </Card>
          )}

          <Card>
            <CardHeader title="Historial inmutable" subtitle="Eventos del audit log con hash SHA-256" icon={<History className="h-5 w-5" />} />
            <ol className="space-y-0 p-5">
              {events.data?.map((ev, n) => (
                <li key={ev.id} className="relative flex gap-4 pb-5 last:pb-0">
                  {n < (events.data?.length ?? 0) - 1 && <span className="absolute left-[7px] top-4 h-full w-px bg-slate-200" />}
                  <span className="relative mt-1 h-3.5 w-3.5 shrink-0 rounded-full border-2 border-white bg-brand-500 ring-2 ring-brand-100" />
                  <div className="min-w-0 text-sm">
                    <p className="font-medium text-slate-800">{ACTION_LABEL[ev.action] ?? ev.action}{ev.payload?.phase === "confirmed" && " confirmada"}</p>
                    <p className="text-xs text-slate-500">{dateTime(ev.ts)} · {ev.user_email ?? "sistema"} · <span className="font-mono" title={ev.payload_hash}>{ev.payload_hash.slice(0, 12)}…</span></p>
                    {ev.payload?.message && <p className="text-xs text-danger-700">{ev.payload.message}</p>}
                  </div>
                </li>
              ))}
            </ol>
          </Card>
        </div>

        <div className="space-y-4">
          {inv.cfdi_type !== "P" && <TotalsCard totals={inv.snapshot?.totales ? snapToTotals(inv.snapshot.totales) : inv.preflight?.totals ?? { total: inv.total, subtotal: inv.subtotal, discount: inv.discount, transfers: [], withholdings: [] }} />}

          {emitter && editable && (
            <Card className="space-y-2 p-4">
              <Button className="w-full" variant="secondary" icon={<FilePen className="h-4 w-4" />} onClick={() => nav(`/facturas/${id}/editar`)}>Editar</Button>
              <Button className="w-full" variant="secondary" icon={<ShieldCheck className="h-4 w-4" />} loading={act.isPending}
                onClick={async () => { const r = await act.mutateAsync({ path: "/validate" }); toast(r.preflight.status === "red" ? "danger" : "success", r.preflight.status === "red" ? "Hay errores bloqueantes" : "Validado"); refresh(); }}>
                Validar (preflight)
              </Button>
              <Button className="w-full" variant="brand" icon={<Send className="h-4 w-4" />} disabled={inv.status !== "VALIDATED"} onClick={() => setModal("stamp")}>Timbrar</Button>
              {inv.folio === null && (
                <Button className="w-full" variant="ghost" icon={<Trash2 className="h-4 w-4" />}
                  onClick={async () => { if (confirm("¿Eliminar este borrador?")) { await act.mutateAsync({ path: "", method: "DELETE" }); nav("/facturas"); } }}>
                  Eliminar borrador
                </Button>
              )}
            </Card>
          )}
          {inv.cfdi_type === "P" && emitter && editable && (
            <Card className="space-y-2 p-4">
              <Button className="w-full" variant="secondary" onClick={async () => { await act.mutateAsync({ path: "/validate" }); refresh(); }}>Validar</Button>
              <Button className="w-full" variant="brand" disabled={inv.status !== "VALIDATED"} onClick={() => setModal("stamp")}>Timbrar recibo de pago</Button>
            </Card>
          )}

          {inv.uuid && (
            <Card>
              <CardHeader title="Entregar al cliente" />
              <div className="p-4"><SharePanel invoice={inv} /></div>
            </Card>
          )}

          {inv.status === "STAMPED" && (
            <Card className="space-y-2 p-4">
              {emitter && inv.cfdi_type !== "P" && (
                <>
                  <Button className="w-full" variant="secondary" icon={<Replace className="h-4 w-4" />} onClick={() => derive("/substitute")}>Sustituir (corregir con relación 04)</Button>
                  {inv.cfdi_type === "I" && <Button className="w-full" variant="secondary" icon={<FileMinus2 className="h-4 w-4" />} onClick={() => derive("/credit-note")}>Emitir nota de crédito</Button>}
                  <Button className="w-full" variant="secondary" icon={<Copy className="h-4 w-4" />} onClick={() => derive("/duplicate")}>Duplicar</Button>
                </>
              )}
              {can("admin") && <Button className="w-full" variant="danger" icon={<Ban className="h-4 w-4" />} onClick={() => setModal("cancel")}>Cancelar ante el SAT</Button>}
            </Card>
          )}
          {inv.status === "CANCEL_PENDING" && can("admin") && (
            <Button className="w-full" variant="secondary" icon={<RefreshCw className="h-4 w-4" />} onClick={async () => { await act.mutateAsync({ path: "/cancel/check" }); toast("info", "Consultando estatus…"); }}>
              Consultar estatus de cancelación
            </Button>
          )}
        </div>
      </div>

      <StampModal open={modal === "stamp"} onClose={() => { setModal(null); refresh(); }} inv={inv} />
      <CancelModal open={modal === "cancel"} onClose={() => { setModal(null); refresh(); }} inv={inv} />
      <PaymentModal open={modal === "payment"} onClose={() => setModal(null)} inv={inv} onCreated={(pid) => nav(`/facturas/${pid}`)} />
    </>
  );
}

function snapToTotals(t: any) {
  return { total: t.total, subtotal: t.subtotal, discount: t.descuento, transfers: t.traslados, withholdings: t.retenciones };
}

function Item({ k, v }: { k: string; v: React.ReactNode }) {
  return (
    <div>
      <dt className="text-xs font-semibold uppercase tracking-wide text-slate-500">{k}</dt>
      <dd className="mt-0.5 text-slate-800">{v}</dd>
    </div>
  );
}

function StampModal({ open, onClose, inv }: { open: boolean; onClose: () => void; inv: any }) {
  const stamp = useStamp(inv.id);
  const [confirmW, setConfirmW] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const amber = inv.preflight?.status === "amber";
  return (
    <Modal open={open} onClose={onClose} title="Timbrar comprobante"
      footer={<>
        <Button variant="secondary" onClick={onClose}>Cancelar</Button>
        <Button variant="brand" loading={busy} disabled={amber && !confirmW} icon={<Send className="h-4 w-4" />}
          onClick={async () => { setBusy(true); setError(null); try { await stamp(confirmW); onClose(); } catch (e) { setError(errMsg(e)); } finally { setBusy(false); } }}>
          Timbrar {inv.cfdi_type !== "P" && money(inv.total)}
        </Button>
      </>}>
      <div className="space-y-4">
        {amber && <Semaphore result={inv.preflight} />}
        {amber && (
          <label className="flex items-start gap-3 text-sm">
            <input type="checkbox" checked={confirmW} onChange={(e) => setConfirmW(e.target.checked)} className="mt-0.5 h-4 w-4 rounded" />
            Confirmo manualmente las advertencias.
          </label>
        )}
        {!amber && <p className="text-sm text-slate-600">El comprobante pasó el preflight en verde. Se enviará al PAC con una llave de idempotencia para evitar duplicados.</p>}
        {error && <Alert tone="danger">{error}</Alert>}
      </div>
    </Modal>
  );
}

function CancelModal({ open, onClose, inv }: { open: boolean; onClose: () => void; inv: any }) {
  const { data: cat } = useCatalogs();
  const [reason, setReason] = useState("02");
  const [sub, setSub] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  return (
    <Modal open={open} onClose={onClose} title="Cancelar CFDI ante el SAT"
      footer={<>
        <Button variant="secondary" onClick={onClose}>Volver</Button>
        <Button variant="danger" loading={busy} icon={<Ban className="h-4 w-4" />}
          onClick={async () => {
            setBusy(true); setError(null);
            try { await api(`/invoices/${inv.id}/cancel`, { body: { reason, substitute_uuid: reason === "01" ? sub : null } }); onClose(); }
            catch (e) { setError(errMsg(e)); } finally { setBusy(false); }
          }}>
          Solicitar cancelación
        </Button>
      </>}>
      <div className="space-y-4">
        <Alert tone="warning">La cancelación es irreversible. Si el receptor debe aceptarla, el CFDI quedará en "Cancelando" hasta su respuesta.</Alert>
        <Field label="Motivo SAT">
          <Select value={reason} onChange={(e) => setReason(e.target.value)}>
            {cat?.motivos_cancelacion.map((m) => <option key={m.value} value={m.value}>{m.value} · {m.label}</option>)}
          </Select>
        </Field>
        {reason === "01" && (
          <Field label="UUID del CFDI que lo sustituye" hint="Primero usa 'Sustituir' para emitir el nuevo CFDI con relación 04, después cancela este.">
            <Input value={sub} onChange={(e) => setSub(e.target.value)} className="font-mono text-xs uppercase" />
          </Field>
        )}
        {error && <Alert tone="danger">{error}</Alert>}
      </div>
    </Modal>
  );
}

function PaymentModal({ open, onClose, inv, onCreated }: { open: boolean; onClose: () => void; inv: any; onCreated: (id: number) => void }) {
  const { data: cat } = useCatalogs();
  const today = new Date().toISOString().slice(0, 10);
  const [date, setDate] = useState(today);
  const [form, setForm] = useState("03");
  const [amount, setAmount] = useState(inv.balance ?? "");
  const [op, setOp] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  return (
    <Modal open={open} onClose={onClose} title="Registrar pago (complemento 2.0)"
      footer={<>
        <Button variant="secondary" onClick={onClose}>Cancelar</Button>
        <Button loading={busy} icon={busy ? <Loader2 className="h-4 w-4" /> : <Wallet className="h-4 w-4" />}
          onClick={async () => {
            setBusy(true); setError(null);
            try {
              const r = await api<any>(`/invoices/${inv.id}/payments`, { body: { payment_date: `${date}T12:00:00`, payment_form: form, amount, operation_number: op || null } });
              await api(`/invoices/${r.id}/validate`, { method: "POST" });
              onCreated(r.id);
            } catch (e) { setError(errMsg(e)); } finally { setBusy(false); }
          }}>
          Crear recibo de pago
        </Button>
      </>}>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Fecha de pago"><Input type="date" value={date} max={today} onChange={(e) => setDate(e.target.value)} /></Field>
        <Field label="Monto" hint={`Saldo insoluto: ${money(inv.balance)}`}><Input value={amount} onChange={(e) => setAmount(e.target.value)} inputMode="decimal" className="text-right" /></Field>
        <Field label="Forma de pago">
          <Select value={form} onChange={(e) => setForm(e.target.value)}>
            {cat?.formas_pago.filter((f) => f.value !== "99").map((f) => <option key={f.value} value={f.value}>{f.value} · {f.label}</option>)}
          </Select>
        </Field>
        <Field label="No. de operación"><Input value={op} onChange={(e) => setOp(e.target.value)} placeholder="opcional" /></Field>
        {error && <div className="sm:col-span-2"><Alert tone="danger">{error}</Alert></div>}
      </div>
    </Modal>
  );
}
