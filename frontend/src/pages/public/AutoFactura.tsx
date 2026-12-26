import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, Loader2, Receipt, Search, ShieldCheck, XCircle } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useForm } from "react-hook-form";
import { Link, useNavigate, useParams } from "react-router-dom";
import { z } from "zod";
import { Semaphore, type Preflight } from "../../components/fiscal";
import { Alert, Button, Card, Field, Input, Loading, Select } from "../../components/ui";
import { api, ApiError, errMsg, newIdempotencyKey } from "../../lib/api";
import { regimesFor, RFC_RE, usosFor, useCatalogs } from "../../lib/catalogs";
import { money } from "../../lib/format";
import { PublicShell } from "./PublicShell";

const schema = z.object({
  rfc: z.string().trim().toUpperCase().regex(RFC_RE, "Revisa tu RFC: 12 caracteres (empresa) o 13 (persona física)"),
  legal_name: z.string().trim().min(2, "Escribe tu nombre o razón social como aparece en tu Constancia de Situación Fiscal"),
  zip_code: z.string().regex(/^\d{5}$/, "Código postal de 5 dígitos de tu domicilio fiscal"),
  tax_regime: z.string().min(3, "Selecciona tu régimen fiscal"),
  cfdi_use: z.string().min(3, "Selecciona el uso que darás a la factura"),
  email: z.string().email("Correo inválido").or(z.literal("")),
});
type V = z.infer<typeof schema>;

export default function AutoFactura() {
  const { token } = useParams();
  return <PublicShell>{token ? <TicketFlow token={token} /> : <Lookup />}</PublicShell>;
}

function Lookup() {
  const nav = useNavigate();
  const [code, setCode] = useState("");
  const [total, setTotal] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  return (
    <Card className="p-6 sm:p-8">
      <div className="mb-6 text-center">
        <div className="mx-auto mb-4 inline-flex rounded-2xl bg-brand-50 p-4 text-brand-700"><Receipt className="h-8 w-8" /></div>
        <h1 className="text-2xl font-extrabold tracking-tight">Factura tu compra</h1>
        <p className="mt-1 text-slate-500">Escribe el código y el total impresos en tu ticket.</p>
      </div>
      <form className="space-y-4" onSubmit={async (e) => {
        e.preventDefault(); setErr(null); setBusy(true);
        try { const r = await api<any>("/public/tickets/lookup", { body: { code, total: total.replace(/[$,\s]/g, "") } }); nav(`/autofactura/${r.token}`); }
        catch (e2) { setErr(errMsg(e2)); } finally { setBusy(false); }
      }}>
        {err && <Alert tone="danger">{err}</Alert>}
        <Field label="Código del ticket"><Input value={code} onChange={(e) => setCode(e.target.value.toUpperCase())} className="text-center font-mono text-xl tracking-[0.3em]" placeholder="ABCD2345" maxLength={16} required /></Field>
        <Field label="Total pagado"><Input value={total} onChange={(e) => setTotal(e.target.value)} inputMode="decimal" placeholder="$0.00" className="text-center text-lg" required /></Field>
        <Button type="submit" size="lg" className="w-full" loading={busy} icon={<Search className="h-5 w-5" />}>Buscar mi ticket</Button>
      </form>
    </Card>
  );
}

function TicketFlow({ token }: { token: string }) {
  const { data: cat } = useCatalogs();
  const ticket = useQuery({ queryKey: ["ticket", token], queryFn: () => api<any>(`/public/tickets/${token}`), retry: false });
  const [publicToken, setPublicToken] = useState<string | null>(null);
  const [preflight, setPreflight] = useState<Preflight | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const keyRef = useRef(newIdempotencyKey());

  const inv = ticket.data?.invoice;
  const pt = publicToken ?? inv?.public_token;
  const status = useQuery({
    queryKey: ["public-invoice", pt],
    queryFn: () => api<any>(`/public/invoices/${pt}`),
    enabled: !!pt && (!!publicToken || ["STAMPING_PENDING", "STAMPED"].includes(inv?.status)),
    refetchInterval: (q) => (q.state.data?.status === "STAMPING_PENDING" || (!q.state.data && publicToken) ? 1500 : false),
  });

  const form = useForm<V>({ resolver: zodResolver(schema), defaultValues: { rfc: "", legal_name: "", zip_code: "", tax_regime: "", cfdi_use: "", email: "" } });
  useEffect(() => {
    const r = inv?.receiver;
    if (r && inv.status === "REJECTED") form.reset({ rfc: r.rfc, legal_name: r.legal_name, zip_code: r.zip_code, tax_regime: r.tax_regime, cfdi_use: r.cfdi_use, email: r.email ?? "" });
  }, [inv?.status]); // eslint-disable-line
  const [rfc, regime] = form.watch(["rfc", "tax_regime"]);
  const e = form.formState.errors;

  if (ticket.isLoading) return <Loading />;
  if (ticket.error) return <Alert tone="danger" title="Ticket no encontrado">Revisa el enlace o <Link to="/autofactura" className="font-semibold underline">búscalo con tu código</Link>.</Alert>;
  const t = ticket.data;
  const st = status.data?.status ?? (publicToken ? "STAMPING_PENDING" : inv?.status);

  if (st === "STAMPED" || st === "CANCELLED") {
    return (
      <Card className="overflow-hidden">
        <div className="bg-gradient-to-br from-success-500 to-success-700 p-8 text-center text-white">
          <CheckCircle2 className="mx-auto h-14 w-14" />
          <h1 className="mt-3 text-2xl font-extrabold">¡Tu factura está lista!</h1>
          <p className="mt-1 text-success-50">{money(t.total)}</p>
        </div>
        <div className="p-6 text-center">
          <p className="text-sm text-slate-600">También la enviamos a tu correo si lo proporcionaste.</p>
          <Link to={`/c/${pt}`}><Button size="lg" className="mt-5 w-full">Ver y descargar PDF / XML</Button></Link>
        </div>
      </Card>
    );
  }
  if (st === "STAMPING_PENDING") {
    return (
      <Card className="p-10 text-center">
        <Loader2 className="mx-auto h-12 w-12 animate-spin text-brand-700" />
        <h1 className="mt-4 text-xl font-bold">Generando tu factura…</h1>
        <p className="mt-1 text-sm text-slate-500">La estamos certificando ante el SAT. Solo toma unos segundos.</p>
      </Card>
    );
  }
  if (t.status === "VOID" || t.status === "EXPIRED") {
    return <Alert tone="danger" title={t.status === "VOID" ? "Ticket anulado" : "Plazo vencido"}>Este ticket ya no se puede facturar. Contacta al comercio.</Alert>;
  }

  const check = form.handleSubmit(async (v) => {
    setError(null); setBusy(true);
    try { setPreflight(await api<Preflight>(`/public/tickets/${token}/preflight`, { body: { ...v, email: v.email || null } })); }
    catch (err) { setError(errMsg(err)); } finally { setBusy(false); }
  });
  const submit = form.handleSubmit(async (v) => {
    setError(null); setBusy(true);
    try {
      const r = await api<any>(`/public/tickets/${token}/invoice?confirm_warnings=true`, { body: { ...v, email: v.email || null }, headers: { "Idempotency-Key": keyRef.current } });
      setPublicToken(r.public_token);
    } catch (err) {
      keyRef.current = newIdempotencyKey();
      if (err instanceof ApiError && err.detail?.preflight) setPreflight(err.detail.preflight);
      setError(errMsg(err));
    } finally { setBusy(false); }
  });

  return (
    <div className="space-y-6">
      <Card className="p-6">
        <div className="flex items-start justify-between gap-4">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">Ticket {t.code}{t.reference ? ` · ${t.reference}` : ""}</p>
            <p className="mt-1 text-3xl font-extrabold tracking-tight">{money(t.total)}</p>
            <p className="text-sm text-slate-500">{t.payment_form_label}</p>
          </div>
          <Receipt className="h-8 w-8 text-brand-300" />
        </div>
        <ul className="mt-4 divide-y divide-slate-100 text-sm">
          {t.items.map((i: any, n: number) => (
            <li key={n} className="flex justify-between gap-3 py-2"><span className="text-slate-700">{i.quantity} × {i.description}</span><span className="tabular-nums text-slate-500">{money(i.amount)}</span></li>
          ))}
        </ul>
      </Card>

      {inv?.status === "REJECTED" && <Alert tone="danger" title="No pudimos certificar tu factura">{inv.pac_error_message} Corrige tus datos y vuelve a intentarlo.</Alert>}

      <Card className="p-6">
        <h2 className="text-lg font-bold">Tus datos fiscales</h2>
        <p className="mb-5 text-sm text-slate-500">Cópialos de tu Constancia de Situación Fiscal. No necesitas crear cuenta.</p>
        <form className="grid gap-4 sm:grid-cols-2" onSubmit={(ev) => { ev.preventDefault(); preflight && preflight.status !== "red" ? submit() : check(); }}>
          <Field label="RFC" error={e.rfc?.message}><Input {...form.register("rfc", { onChange: () => setPreflight(null) })} className="font-mono uppercase" autoCapitalize="characters" invalid={!!e.rfc} /></Field>
          <Field label="Código postal fiscal" error={e.zip_code?.message}><Input {...form.register("zip_code", { onChange: () => setPreflight(null) })} inputMode="numeric" maxLength={5} invalid={!!e.zip_code} /></Field>
          <Field label="Nombre o razón social (sin S.A. de C.V.)" error={e.legal_name?.message} className="sm:col-span-2"><Input {...form.register("legal_name", { onChange: () => setPreflight(null) })} className="uppercase" invalid={!!e.legal_name} /></Field>
          <Field label="Régimen fiscal" error={e.tax_regime?.message} className="sm:col-span-2">
            <Select {...form.register("tax_regime", { onChange: () => setPreflight(null) })} invalid={!!e.tax_regime}>
              <option value="">Selecciona…</option>
              {regimesFor(cat, rfc).filter((r) => r.value !== "616").map((r) => <option key={r.value} value={r.value}>{r.value} · {r.label}</option>)}
            </Select>
          </Field>
          <Field label="Uso de la factura" error={e.cfdi_use?.message} className="sm:col-span-2">
            <Select {...form.register("cfdi_use", { onChange: () => setPreflight(null) })} invalid={!!e.cfdi_use}>
              <option value="">Selecciona…</option>
              {usosFor(cat, regime, rfc).filter((u) => !["CP01", "CN01"].includes(u.value)).map((u) => <option key={u.value} value={u.value}>{u.value} · {u.label}</option>)}
            </Select>
          </Field>
          <Field label="Correo para recibirla" error={e.email?.message} className="sm:col-span-2"><Input type="email" {...form.register("email")} placeholder="opcional" /></Field>
          {preflight && <div className="sm:col-span-2"><Semaphore result={preflight} /></div>}
          {error && !preflight && <div className="sm:col-span-2"><Alert tone="danger">{error}</Alert></div>}
          <div className="sm:col-span-2">
            {preflight && preflight.status !== "red" ? (
              <Button type="submit" size="lg" variant="brand" className="w-full" loading={busy} icon={<CheckCircle2 className="h-5 w-5" />}>Generar mi factura</Button>
            ) : (
              <Button type="submit" size="lg" className="w-full" loading={busy} icon={preflight?.status === "red" ? <XCircle className="h-5 w-5" /> : <ShieldCheck className="h-5 w-5" />}>
                {preflight?.status === "red" ? "Revisar de nuevo" : "Validar mis datos"}
              </Button>
            )}
          </div>
        </form>
      </Card>
    </div>
  );
}
