import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, Plus, Printer, QrCode, Trash2 } from "lucide-react";
import { QRCodeSVG } from "qrcode.react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { Alert, Badge, Button, Card, CardHeader, Empty, Field, Input, Loading, Modal, PageHeader, Select, useToast } from "../components/ui";
import { api, errMsg } from "../lib/api";
import { useCatalogs } from "../lib/catalogs";
import { useCompany } from "../lib/company";
import { dateOnly, dateTime, money } from "../lib/format";

const TONE: Record<string, any> = { OPEN: "cyan", INVOICED: "green", EXPIRED: "slate", VOID: "red" };
const LABEL: Record<string, string> = { OPEN: "Pendiente", INVOICED: "Facturado", EXPIRED: "Vencido", VOID: "Anulado" };

export default function SelfService() {
  const [creating, setCreating] = useState(false);
  const [show, setShow] = useState<any | null>(null);
  const { data, isLoading } = useQuery({ queryKey: ["tickets"], queryFn: () => api<any[]>("/selfservice/tickets"), refetchInterval: 15000 });
  return (
    <>
      <PageHeader
        title="Autoservicio con QR"
        subtitle="Genera un ticket facturable: tu cliente escanea el QR, captura sus datos fiscales y recibe su CFDI sin llamarte."
        actions={<Button icon={<Plus className="h-4 w-4" />} onClick={() => setCreating(true)}>Nuevo ticket</Button>}
      />
      <div className="mb-6 grid gap-4 md:grid-cols-3">
        {[
          ["1. Registra la venta", "Elige productos y cantidades; el sistema calcula el total."],
          ["2. Entrega el QR", "Imprímelo en el ticket o compártelo por WhatsApp."],
          ["3. El cliente se factura", "Valida RFC, régimen y CP con semáforo y recibe PDF + XML."],
        ].map(([t, d]) => (
          <Card key={t} className="p-5"><p className="font-semibold text-brand-700">{t}</p><p className="mt-1 text-sm text-slate-500">{d}</p></Card>
        ))}
      </div>
      <Card>
        <CardHeader title="Tickets recientes" actions={<a href="/autofactura" target="_blank" className="text-sm font-semibold text-primary-700 hover:underline">Abrir portal público</a>} />
        {isLoading ? <Loading /> : !data?.length ? (
          <Empty icon={<QrCode className="h-6 w-6" />} title="Aún no hay tickets" text="Crea tu primer ticket facturable." />
        ) : (
          <div className="overflow-x-auto">
            <table className="table-clean">
              <thead><tr><th>Código</th><th>Referencia</th><th>Creado</th><th>Vence</th><th>Estado</th><th className="num">Total</th><th /></tr></thead>
              <tbody>
                {data.map((t) => (
                  <tr key={t.id} className="hover:bg-slate-50">
                    <td className="font-mono font-semibold tracking-wider">{t.code}</td>
                    <td>{t.reference ?? "—"}</td>
                    <td className="text-slate-500">{dateTime(t.created_at)}</td>
                    <td className="text-slate-500">{dateOnly(t.expires_at)}</td>
                    <td><Badge tone={TONE[t.status]}>{LABEL[t.status]}</Badge></td>
                    <td className="num font-semibold">{money(t.total)}</td>
                    <td className="num whitespace-nowrap">
                      {t.invoice_id && <Link to={`/facturas/${t.invoice_id}`} className="mr-2 text-sm font-semibold text-primary-700 hover:underline">Ver CFDI</Link>}
                      <Button size="sm" variant="secondary" onClick={() => setShow(t)} icon={<QrCode className="h-4 w-4" />}>QR</Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      {creating && <TicketModal onClose={() => setCreating(false)} onCreated={(t) => { setCreating(false); setShow(t); }} />}
      {show && <TicketQR ticket={show} onClose={() => setShow(null)} />}
    </>
  );
}

function TicketModal({ onClose, onCreated }: { onClose: () => void; onCreated: (t: any) => void }) {
  const { data: cat } = useCatalogs();
  const { data: products } = useQuery({ queryKey: ["products", ""], queryFn: () => api<any[]>("/products") });
  const qc = useQueryClient();
  const [lines, setLines] = useState<{ product_id: string; quantity: string }[]>([{ product_id: "", quantity: "1" }]);
  const [reference, setReference] = useState("");
  const [form, setForm] = useState("01");
  const create = useMutation({
    mutationFn: () => api<any>("/selfservice/tickets", { body: { reference: reference || null, payment_form: form, items: lines.filter((l) => l.product_id).map((l) => ({ product_id: Number(l.product_id), quantity: l.quantity })) } }),
    onSuccess: (t) => { qc.invalidateQueries({ queryKey: ["tickets"] }); onCreated(t); },
  });
  return (
    <Modal open onClose={onClose} title="Nuevo ticket facturable" size="lg"
      footer={<><Button variant="secondary" onClick={onClose}>Cancelar</Button><Button loading={create.isPending} onClick={() => create.mutate()} disabled={!lines.some((l) => l.product_id)}>Generar QR</Button></>}>
      <div className="space-y-4">
        {create.error && <Alert tone="danger">{errMsg(create.error)}</Alert>}
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Referencia (no. de ticket / venta)"><Input value={reference} onChange={(e) => setReference(e.target.value)} placeholder="Opcional" /></Field>
          <Field label="Forma de pago">
            <Select value={form} onChange={(e) => setForm(e.target.value)}>{cat?.formas_pago.filter((f) => f.value !== "99").map((f) => <option key={f.value} value={f.value}>{f.value} · {f.label}</option>)}</Select>
          </Field>
        </div>
        {lines.map((l, i) => (
          <div key={i} className="flex items-end gap-2">
            <Field label={i === 0 ? "Producto" : ""} className="flex-1">
              <Select value={l.product_id} onChange={(e) => setLines(lines.map((x, j) => (j === i ? { ...x, product_id: e.target.value } : x)))}>
                <option value="">Selecciona…</option>
                {products?.map((p) => <option key={p.id} value={p.id}>{p.description} · {money(p.unit_price)}</option>)}
              </Select>
            </Field>
            <Field label={i === 0 ? "Cant." : ""} className="w-24">
              <Input value={l.quantity} onChange={(e) => setLines(lines.map((x, j) => (j === i ? { ...x, quantity: e.target.value } : x)))} inputMode="decimal" className="text-right" />
            </Field>
            <Button variant="ghost" onClick={() => setLines(lines.filter((_, j) => j !== i))} disabled={lines.length === 1} aria-label="Quitar"><Trash2 className="h-4 w-4" /></Button>
          </div>
        ))}
        <Button variant="secondary" size="sm" icon={<Plus className="h-4 w-4" />} onClick={() => setLines([...lines, { product_id: "", quantity: "1" }])}>Agregar producto</Button>
      </div>
    </Modal>
  );
}

function TicketQR({ ticket, onClose }: { ticket: any; onClose: () => void }) {
  const toast = useToast();
  const company = useCompany();
  const qc = useQueryClient();
  const name = company.data?.company?.trade_name ?? company.data?.company?.legal_name ?? "";
  const wa = `https://wa.me/?text=${encodeURIComponent(`Factura tu compra de ${money(ticket.total)} aquí: ${ticket.url}`)}`;
  const print = () => {
    const w = window.open("", "_blank", "width=380,height=600");
    if (!w) return;
    const svg = document.getElementById("ticket-qr")?.outerHTML ?? "";
    w.document.write(`<html><head><title>${ticket.code}</title><style>body{font-family:Inter,Arial;text-align:center;padding:16px}h2{margin:4px 0;color:#6D28D9}p{margin:4px 0;font-size:13px}.c{font-family:monospace;font-size:20px;letter-spacing:3px;font-weight:700}</style></head><body><h2>${name}</h2><p>¿Necesitas factura? Escanea el código</p>${svg}<p class="c">${ticket.code}</p><p>Total: ${money(ticket.total)}</p><p>${location.origin}/autofactura</p><p style="color:#64748B">Válido hasta ${dateOnly(ticket.expires_at)}</p><script>window.print();</script></body></html>`);
    w.document.close();
  };
  return (
    <Modal open onClose={onClose} title={`Ticket ${ticket.code}`}
      footer={<>
        {ticket.status === "OPEN" && <Button variant="ghost" className="mr-auto text-danger-700" onClick={async () => { await api(`/selfservice/tickets/${ticket.id}/void`, { method: "POST" }); qc.invalidateQueries({ queryKey: ["tickets"] }); onClose(); }}>Anular</Button>}
        <a href={wa} target="_blank" rel="noreferrer"><Button variant="secondary">WhatsApp</Button></a>
        <Button variant="secondary" icon={<Copy className="h-4 w-4" />} onClick={async () => { await navigator.clipboard.writeText(ticket.url); toast("success", "Enlace copiado"); }}>Copiar</Button>
        <Button icon={<Printer className="h-4 w-4" />} onClick={print}>Imprimir</Button>
      </>}>
      <div className="flex flex-col items-center text-center">
        <div className="rounded-2xl border border-slate-200 bg-white p-4">
          <QRCodeSVG id="ticket-qr" value={ticket.url} size={200} fgColor="#4C1D95" level="M" />
        </div>
        <p className="mt-4 font-mono text-2xl font-bold tracking-[0.25em]">{ticket.code}</p>
        <p className="text-lg font-semibold">{money(ticket.total)}</p>
        <p className="mt-2 text-sm text-slate-500">Sin QR, el cliente puede entrar a <b>{window.location.host}/autofactura</b> con el código y el total.</p>
      </div>
    </Modal>
  );
}
