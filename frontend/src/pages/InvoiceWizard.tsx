import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { ArrowLeft, ArrowRight, CheckCircle2, ChevronDown, Loader2, PackagePlus, Plus, Send, ShieldCheck, Stamp, Trash2, UserSearch, XCircle } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { useFieldArray, useForm, type UseFormReturn } from "react-hook-form";
import { Link, useNavigate, useParams } from "react-router-dom";
import { z } from "zod";
import { Semaphore, type Preflight } from "../components/fiscal";
import { SharePanel } from "../components/SharePanel";
import { Alert, Button, Card, CardHeader, Field, Input, Loading, PageHeader, Select, Textarea, useToast } from "../components/ui";
import { api, ApiError, errMsg, newIdempotencyKey } from "../lib/api";
import { label, regimesFor, usosFor, useCatalogs, type Catalogs } from "../lib/catalogs";
import { useCompany } from "../lib/company";
import { folio, money } from "../lib/format";

const dec = (msg = "Número inválido") => z.string().trim().regex(/^\d+(\.\d{1,6})?$/, msg);
const optDec = z.string().trim().regex(/^(\d+(\.\d{1,6})?)?$/, "Número inválido").optional().nullable();

const itemSchema = z.object({
  product_id: z.number().nullable().optional(),
  sku: z.string().optional().nullable(),
  sat_product_code: z.string().regex(/^\d{8}$/, "8 dígitos"),
  sat_unit_code: z.string().min(1, "Requerida"),
  unit_name: z.string().optional().nullable(),
  description: z.string().trim().min(1, "Requerida"),
  quantity: dec().refine((v) => Number(v) > 0, "Mayor a 0"),
  unit_price: dec(),
  discount: optDec,
  tax_object: z.enum(["01", "02", "03", "04"]),
  iva_rate: z.string().optional().nullable(),
  ieps_rate: z.string().optional().nullable(),
  isr_withholding_rate: z.string().optional().nullable(),
  iva_withholding_rate: z.string().optional().nullable(),
});

const schema = z
  .object({
    cfdi_type: z.enum(["I", "E"]),
    customer_id: z.number().nullable().optional(),
    receiver_rfc: z.string().trim().toUpperCase().regex(/^([A-ZÑ&]{3,4})(\d{6})([A-Z\d]{2})([A\d])$/, "RFC con formato inválido"),
    receiver_name: z.string().trim().min(1, "Requerido"),
    receiver_zip: z.string().regex(/^\d{5}$/, "5 dígitos"),
    receiver_regime: z.string().min(3, "Selecciona el régimen"),
    cfdi_use: z.string().min(3, "Selecciona el uso"),
    receiver_email: z.string().email("Correo inválido").or(z.literal("")).optional().nullable(),
    payment_form: z.string().min(2),
    payment_method: z.enum(["PUE", "PPD"]),
    payment_conditions: z.string().optional().nullable(),
    related_type: z.string().optional().nullable(),
    related_uuid: z.string().optional().nullable(),
    gi_periodicity: z.string().optional(),
    gi_months: z.string().optional(),
    gi_year: z.string().optional(),
    notes: z.string().optional().nullable(),
    save_customer: z.boolean(),
    items: z.array(itemSchema).min(1, "Agrega al menos un concepto"),
  })
  .superRefine((v, ctx) => {
    if (v.payment_method === "PPD" && v.payment_form !== "99") ctx.addIssue({ code: "custom", path: ["payment_form"], message: "PPD requiere forma 99 (Por definir)" });
    if (v.payment_method === "PUE" && v.payment_form === "99") ctx.addIssue({ code: "custom", path: ["payment_form"], message: "PUE no admite 99" });
    if (v.cfdi_type === "E" && !/^[0-9a-fA-F-]{36}$/.test(v.related_uuid ?? "")) ctx.addIssue({ code: "custom", path: ["related_uuid"], message: "UUID de la factura origen" });
  });

type Values = z.infer<typeof schema>;
const emptyItem = (): Values["items"][number] => ({
  product_id: null, sku: "", sat_product_code: "", sat_unit_code: "E48", unit_name: "", description: "", quantity: "1", unit_price: "",
  discount: "", tax_object: "02", iva_rate: "0.160000", ieps_rate: "", isr_withholding_rate: "", iva_withholding_rate: "",
});

function toPayload(v: Values) {
  const isGlobal = v.receiver_rfc === "XAXX010101000" && v.receiver_name.toUpperCase() === "PUBLICO EN GENERAL";
  const n = (x?: string | null) => (x ? x : null);
  return {
    cfdi_type: v.cfdi_type, customer_id: v.customer_id ?? null, receiver_rfc: v.receiver_rfc, receiver_name: v.receiver_name,
    receiver_zip: v.receiver_zip, receiver_regime: v.receiver_regime, cfdi_use: v.cfdi_use, receiver_email: v.receiver_email || null,
    payment_form: v.payment_form, payment_method: v.payment_method, currency: "MXN", payment_conditions: n(v.payment_conditions),
    related_type: v.cfdi_type === "E" ? v.related_type || "01" : v.related_uuid ? v.related_type : null,
    related_uuids: v.related_uuid ? [v.related_uuid.trim()] : [],
    global_info: isGlobal && v.gi_periodicity ? { periodicity: v.gi_periodicity, months: v.gi_months, year: Number(v.gi_year) } : null,
    notes: n(v.notes), save_customer: v.save_customer,
    items: v.items.map((i) => ({
      product_id: i.product_id ?? null, sku: n(i.sku), sat_product_code: i.sat_product_code, sat_unit_code: i.sat_unit_code,
      unit_name: n(i.unit_name), description: i.description, quantity: i.quantity, unit_price: i.unit_price || "0",
      discount: i.discount || "0", tax_object: i.tax_object,
      iva_rate: i.tax_object === "02" ? n(i.iva_rate) : null, ieps_rate: i.tax_object === "02" ? n(i.ieps_rate) : null,
      isr_withholding_rate: i.tax_object === "02" ? n(i.isr_withholding_rate) : null,
      iva_withholding_rate: i.tax_object === "02" ? n(i.iva_withholding_rate) : null,
    })),
  };
}

function fromInvoice(inv: any): Values {
  return {
    cfdi_type: inv.cfdi_type, customer_id: inv.customer_id, receiver_rfc: inv.receiver_rfc, receiver_name: inv.receiver_name,
    receiver_zip: inv.receiver_zip, receiver_regime: inv.receiver_regime, cfdi_use: inv.cfdi_use, receiver_email: inv.receiver_email ?? "",
    payment_form: inv.payment_form ?? "03", payment_method: inv.payment_method ?? "PUE", payment_conditions: inv.payment_conditions ?? "",
    related_type: inv.related_type ?? (inv.cfdi_type === "E" ? "01" : "04"), related_uuid: inv.related_uuids?.[0] ?? "",
    gi_periodicity: inv.global_info?.periodicity ?? "01", gi_months: inv.global_info?.months ?? "", gi_year: String(inv.global_info?.year ?? ""),
    notes: inv.notes ?? "", save_customer: false,
    items: inv.items.map((i: any) => ({
      product_id: i.product_id, sku: i.sku ?? "", sat_product_code: i.sat_product_code, sat_unit_code: i.sat_unit_code, unit_name: i.unit_name ?? "",
      description: i.description, quantity: i.quantity, unit_price: i.unit_price, discount: i.discount === "0" ? "" : i.discount,
      tax_object: i.tax_object, iva_rate: i.iva_rate ?? "", ieps_rate: i.ieps_rate ?? "", isr_withholding_rate: i.isr_withholding_rate ?? "",
      iva_withholding_rate: i.iva_withholding_rate ?? "",
    })),
  };
}

const STEPS = ["Captura", "Revisión fiscal", "Timbrado y entrega"];

export default function InvoiceWizard() {
  const { id: editId } = useParams();
  const nav = useNavigate();
  const qc = useQueryClient();
  const toast = useToast();
  const { data: cat } = useCatalogs();
  const company = useCompany();
  const [step, setStep] = useState(0);
  const [invoiceId, setInvoiceId] = useState<number | null>(editId ? Number(editId) : null);
  const [preflight, setPreflight] = useState<Preflight | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const now = new Date();
  const form = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: {
      cfdi_type: "I", customer_id: null, receiver_rfc: "", receiver_name: "", receiver_zip: "", receiver_regime: "", cfdi_use: "G03",
      receiver_email: "", payment_form: "03", payment_method: "PUE", payment_conditions: "", related_type: "01", related_uuid: "",
      gi_periodicity: "01", gi_months: String(now.getMonth() + 1).padStart(2, "0"), gi_year: String(now.getFullYear()),
      notes: "", save_customer: true, items: [emptyItem()],
    },
  });

  const existing = useQuery({ queryKey: ["invoice", editId], queryFn: () => api<any>(`/invoices/${editId}`), enabled: !!editId });
  useEffect(() => {
    if (existing.data) {
      if (!existing.data.editable) nav(`/facturas/${editId}`, { replace: true });
      else form.reset(fromInvoice(existing.data));
    }
  }, [existing.data]); // eslint-disable-line

  const save = async (v: Values) => {
    const body = toPayload(v);
    const inv = invoiceId ? await api<any>(`/invoices/${invoiceId}`, { method: "PUT", body }) : await api<any>("/invoices", { body });
    setInvoiceId(inv.id);
    return inv;
  };

  const review = form.handleSubmit(async (v) => {
    setError(null);
    setBusy(true);
    try {
      const inv = await save(v);
      const r = await api<any>(`/invoices/${inv.id}/validate`, { method: "POST" });
      setPreflight(r.preflight);
      qc.invalidateQueries({ queryKey: ["invoices"] });
      setStep(1);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setBusy(false);
    }
  });

  if (editId && existing.isLoading) return <Loading />;
  const csdMissing = company.data?.setup_required;

  return (
    <>
      <PageHeader
        title={editId ? `Editar ${existing.data ? folio(existing.data) : ""}` : "Nueva factura"}
        subtitle="Captura, valida contra reglas SAT y timbra en tres pasos"
        actions={<Link to="/facturas"><Button variant="ghost" icon={<ArrowLeft className="h-4 w-4" />}>Comprobantes</Button></Link>}
      />
      <ol className="mb-6 grid grid-cols-3 gap-2" aria-label="Pasos">
        {STEPS.map((s, i) => (
          <li key={s} className={clsx("rounded-xl border px-3 py-2.5 text-sm font-semibold transition", i === step ? "border-brand-200 bg-white text-brand-700 shadow-card" : i < step ? "border-success-100 bg-success-50 text-success-700" : "border-slate-200 text-slate-400")}>
            <span className="mr-2 inline-flex h-6 w-6 items-center justify-center rounded-full bg-current/10 text-xs">{i < step ? "✓" : i + 1}</span>
            <span className="hidden sm:inline">{s}</span>
          </li>
        ))}
      </ol>
      {csdMissing && <div className="mb-4"><Alert tone="warning" title="Falta configurar el emisor">Podrás capturar y validar, pero no timbrar hasta que el administrador cargue el CSD.</Alert></div>}
      {error && <div className="mb-4"><Alert tone="danger">{error}</Alert></div>}

      {step === 0 && <CaptureStep form={form} cat={cat} onNext={review} busy={busy} />}
      {step === 1 && invoiceId && (
        <ReviewStep invoiceId={invoiceId} preflight={preflight} onBack={() => setStep(0)} onNext={() => setStep(2)} onRevalidate={setPreflight} />
      )}
      {step === 2 && invoiceId && <StampStep invoiceId={invoiceId} preflight={preflight} onBack={() => setStep(1)} onDone={() => toast("success", "¡Factura timbrada!")} />}
    </>
  );
}

/* ------------------------------------------------------------------ Paso 1 */
function CaptureStep({ form, cat, onNext, busy }: { form: UseFormReturn<Values>; cat?: Catalogs; onNext: () => void; busy: boolean }) {
  const { register, watch, setValue, formState, control } = form;
  const { fields, append, remove } = useFieldArray({ control, name: "items" });
  const e = formState.errors;
  const [rfc, regime, method, type, name] = watch(["receiver_rfc", "receiver_regime", "payment_method", "cfdi_type", "receiver_name"]);
  const items = watch("items");
  const isGlobal = rfc?.toUpperCase() === "XAXX010101000" && name?.toUpperCase() === "PUBLICO EN GENERAL";

  useEffect(() => {
    if (method === "PPD") setValue("payment_form", "99");
    else if (form.getValues("payment_form") === "99") setValue("payment_form", "03");
  }, [method]); // eslint-disable-line

  // Totales calculados por el motor Decimal del backend (fuente única de verdad)
  const [totals, setTotals] = useState<any>(null);
  const [calc, setCalc] = useState(false);
  const itemsKey = JSON.stringify(items);
  useEffect(() => {
    const valid = items.every((i) => /^\d+(\.\d+)?$/.test(i.quantity) && /^\d+(\.\d+)?$/.test(i.unit_price || "0"));
    if (!valid) return;
    setCalc(true);
    const t = setTimeout(async () => {
      try {
        const v = form.getValues();
        const r = await api<any>("/invoices/preflight", { body: { ...toPayload({ ...v, receiver_rfc: v.receiver_rfc || "XAXX010101000", receiver_name: v.receiver_name || "X", receiver_zip: v.receiver_zip || "00000", receiver_regime: v.receiver_regime || "616", cfdi_use: v.cfdi_use || "S01" }), save_customer: false } });
        setTotals(r.totals);
      } catch {
        /* silencioso: la validación formal se hace al revisar */
      } finally {
        setCalc(false);
      }
    }, 450);
    return () => clearTimeout(t);
  }, [itemsKey]); // eslint-disable-line

  const products = useQuery({ queryKey: ["products", ""], queryFn: () => api<any[]>("/products") });
  const addProduct = (pid: string) => {
    const p = products.data?.find((x) => String(x.id) === pid);
    if (!p) return;
    const first = form.getValues("items")[0];
    const item = {
      product_id: p.id, sku: p.sku, sat_product_code: p.sat_product_code, sat_unit_code: p.sat_unit_code, unit_name: p.unit_name ?? "",
      description: p.description, quantity: "1", unit_price: p.unit_price, discount: "", tax_object: p.tax_object, iva_rate: p.iva_rate ?? "",
      ieps_rate: p.ieps_rate ?? "", isr_withholding_rate: p.isr_withholding_rate ?? "", iva_withholding_rate: p.iva_withholding_rate ?? "",
    };
    if (fields.length === 1 && !first.description && !first.unit_price) form.setValue("items.0", item);
    else append(item);
  };

  return (
    <form onSubmit={(ev) => { ev.preventDefault(); onNext(); }} className="grid gap-6 xl:grid-cols-3" noValidate>
      <div className="space-y-6 xl:col-span-2">
        <Card>
          <CardHeader title="Receptor" subtitle="Datos tal cual aparecen en la Constancia de Situación Fiscal del cliente" icon={<UserSearch className="h-5 w-5" />} />
          <div className="space-y-4 p-5">
            <CustomerPicker onPick={(c) => {
              setValue("customer_id", c.id);
              setValue("receiver_rfc", c.rfc, { shouldValidate: true });
              setValue("receiver_name", c.legal_name, { shouldValidate: true });
              setValue("receiver_zip", c.zip_code, { shouldValidate: true });
              setValue("receiver_regime", c.tax_regime, { shouldValidate: true });
              setValue("cfdi_use", c.cfdi_use, { shouldValidate: true });
              setValue("receiver_email", c.email ?? "");
            }} />
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="RFC" error={e.receiver_rfc?.message}>
                <Input {...register("receiver_rfc")} className="font-mono uppercase" invalid={!!e.receiver_rfc} placeholder="XAXX010101000" />
              </Field>
              <Field label="Código postal fiscal" error={e.receiver_zip?.message}>
                <Input {...register("receiver_zip")} inputMode="numeric" maxLength={5} invalid={!!e.receiver_zip} />
              </Field>
              <Field label="Nombre o razón social (sin S.A. DE C.V.)" error={e.receiver_name?.message} className="sm:col-span-2">
                <Input {...register("receiver_name")} className="uppercase" invalid={!!e.receiver_name} />
              </Field>
              <Field label="Régimen fiscal" error={e.receiver_regime?.message}>
                <Select {...register("receiver_regime")} invalid={!!e.receiver_regime}>
                  <option value="">Selecciona…</option>
                  {regimesFor(cat, rfc).map((r) => <option key={r.value} value={r.value}>{r.value} · {r.label}</option>)}
                </Select>
              </Field>
              <Field label="Uso del CFDI" error={e.cfdi_use?.message}>
                <Select {...register("cfdi_use")} invalid={!!e.cfdi_use}>
                  <option value="">Selecciona…</option>
                  {usosFor(cat, regime, rfc).map((u) => <option key={u.value} value={u.value}>{u.value} · {u.label}</option>)}
                </Select>
              </Field>
              <Field label="Correo para enviar la factura" error={e.receiver_email?.message}>
                <Input type="email" {...register("receiver_email")} placeholder="opcional" />
              </Field>
              <label className="flex items-center gap-2 self-end pb-3 text-sm text-slate-600">
                <input type="checkbox" {...register("save_customer")} className="h-4 w-4 rounded border-slate-300 text-brand-700 focus:ring-primary-500" />
                Guardar / actualizar en mis clientes
              </label>
            </div>
            {isGlobal && (
              <div className="grid gap-4 rounded-xl border border-brand-100 bg-brand-50/50 p-4 sm:grid-cols-3">
                <p className="text-sm font-semibold text-brand-700 sm:col-span-3">Factura global · Información global (obligatoria)</p>
                <Field label="Periodicidad">
                  <Select {...register("gi_periodicity")}>{cat?.periodicidad.map((p) => <option key={p.value} value={p.value}>{p.label}</option>)}</Select>
                </Field>
                <Field label="Mes">
                  <Select {...register("gi_months")}>{cat?.meses.map((p) => <option key={p.value} value={p.value}>{p.label}</option>)}</Select>
                </Field>
                <Field label="Año"><Input {...register("gi_year")} inputMode="numeric" /></Field>
              </div>
            )}
          </div>
        </Card>

        <Card>
          <CardHeader
            title="Conceptos"
            subtitle="Productos o servicios vendidos"
            icon={<PackagePlus className="h-5 w-5" />}
            actions={
              <>
                <Select value="" onChange={(ev) => addProduct(ev.target.value)} className="w-56" aria-label="Agregar del catálogo">
                  <option value="">+ Agregar del catálogo…</option>
                  {products.data?.map((p) => <option key={p.id} value={p.id}>{p.sku} · {p.description}</option>)}
                </Select>
                <Button type="button" variant="secondary" size="sm" icon={<Plus className="h-4 w-4" />} onClick={() => append(emptyItem())}>Manual</Button>
              </>
            }
          />
          <div className="divide-y divide-slate-100">
            {fields.map((f, idx) => (
              <ItemRow key={f.id} idx={idx} form={form} cat={cat} onRemove={fields.length > 1 ? () => remove(idx) : undefined} amount={totals?.items?.[idx]?.amount} />
            ))}
          </div>
          {e.items?.message && <p className="px-5 pb-4 text-sm text-danger-700">{e.items.message}</p>}
        </Card>
      </div>

      <div className="space-y-6">
        <Card>
          <CardHeader title="Comprobante y pago" />
          <div className="space-y-4 p-5">
            <Field label="Tipo de comprobante">
              <Select {...register("cfdi_type")}>
                <option value="I">I · Ingreso (factura)</option>
                <option value="E">E · Egreso (nota de crédito)</option>
              </Select>
            </Field>
            {type === "E" && (
              <>
                <Field label="Tipo de relación">
                  <Select {...register("related_type")}>{cat?.tipos_relacion.slice(0, 3).map((t) => <option key={t.value} value={t.value}>{t.value} · {t.label}</option>)}</Select>
                </Field>
                <Field label="UUID de la factura origen" error={e.related_uuid?.message}>
                  <Input {...register("related_uuid")} className="font-mono text-xs uppercase" />
                </Field>
              </>
            )}
            <Field label="Método de pago">
              <Select {...register("payment_method")}>
                <option value="PUE">PUE · Pago en una sola exhibición</option>
                <option value="PPD">PPD · Parcialidades o diferido</option>
              </Select>
            </Field>
            <Field label="Forma de pago" error={e.payment_form?.message}>
              <Select {...register("payment_form")} disabled={method === "PPD"} invalid={!!e.payment_form}>
                {cat?.formas_pago.map((f) => <option key={f.value} value={f.value}>{f.value} · {f.label}</option>)}
              </Select>
            </Field>
            <Field label="Condiciones de pago"><Input {...register("payment_conditions")} placeholder="Ej. Contado, 30 días" /></Field>
            <Field label="Notas internas"><Textarea rows={2} {...register("notes")} /></Field>
          </div>
        </Card>
        <TotalsCard totals={totals} loading={calc} />
        <Button type="submit" size="lg" className="w-full" loading={busy} icon={<ShieldCheck className="h-5 w-5" />}>
          Guardar y validar
        </Button>
      </div>
    </form>
  );
}

function ItemRow({ idx, form, cat, onRemove, amount }: { idx: number; form: UseFormReturn<Values>; cat?: Catalogs; onRemove?: () => void; amount?: string }) {
  const { register, watch, formState } = form;
  const e = formState.errors.items?.[idx];
  const [adv, setAdv] = useState(false);
  const obj = watch(`items.${idx}.tax_object`);
  return (
    <div className="space-y-3 p-5">
      <div className="flex items-start gap-3">
        <span className="mt-2.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-brand-50 text-xs font-bold text-brand-700">{idx + 1}</span>
        <div className="grid flex-1 gap-3 sm:grid-cols-12">
          <Field label="Descripción" error={e?.description?.message} className="sm:col-span-12">
            <Input {...register(`items.${idx}.description`)} invalid={!!e?.description} />
          </Field>
          <Field label="Clave SAT" error={e?.sat_product_code?.message} className="sm:col-span-3">
            <Input list="claves-prod" {...register(`items.${idx}.sat_product_code`)} className="font-mono" invalid={!!e?.sat_product_code} />
          </Field>
          <Field label="Unidad" error={e?.sat_unit_code?.message} className="sm:col-span-3">
            <Select {...register(`items.${idx}.sat_unit_code`)}>{cat?.claves_unidad.map((u) => <option key={u.value} value={u.value}>{u.value} · {u.label}</option>)}</Select>
          </Field>
          <Field label="Cantidad" error={e?.quantity?.message} className="sm:col-span-2">
            <Input {...register(`items.${idx}.quantity`)} inputMode="decimal" className="text-right" invalid={!!e?.quantity} />
          </Field>
          <Field label="Precio unitario" error={e?.unit_price?.message} className="sm:col-span-2">
            <Input {...register(`items.${idx}.unit_price`)} inputMode="decimal" className="text-right" placeholder="0.00" invalid={!!e?.unit_price} />
          </Field>
          <Field label="IVA" className="sm:col-span-2">
            <Select {...register(`items.${idx}.iva_rate`)} disabled={obj !== "02"}>
              <option value="">Sin IVA</option>
              {cat?.tasas_iva.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
            </Select>
          </Field>
        </div>
      </div>
      <div className="flex items-center justify-between pl-9">
        <button type="button" onClick={() => setAdv(!adv)} className="inline-flex items-center gap-1 text-xs font-semibold text-primary-700 hover:underline">
          <ChevronDown className={clsx("h-3.5 w-3.5 transition", adv && "rotate-180")} /> Descuento, IEPS, retenciones y objeto de impuesto
        </button>
        <div className="flex items-center gap-3">
          <span className="text-sm font-semibold tabular-nums text-slate-700">{amount ? money(amount) : ""}</span>
          {onRemove && <button type="button" onClick={onRemove} className="rounded-lg p-1.5 text-slate-400 hover:bg-danger-50 hover:text-danger-500" aria-label="Quitar concepto"><Trash2 className="h-4 w-4" /></button>}
        </div>
      </div>
      {adv && (
        <div className="grid gap-3 rounded-xl bg-slate-50 p-3 pl-9 sm:grid-cols-5">
          <Field label="Descuento $" error={e?.discount?.message}><Input {...register(`items.${idx}.discount`)} inputMode="decimal" placeholder="0.00" /></Field>
          <Field label="Objeto imp.">
            <Select {...register(`items.${idx}.tax_object`)}>{cat?.objetos_impuesto.map((o) => <option key={o.value} value={o.value}>{o.value} · {o.label}</option>)}</Select>
          </Field>
          <Field label="IEPS">
            <Select {...register(`items.${idx}.ieps_rate`)} disabled={obj !== "02"}><option value="">—</option>{cat?.tasas_ieps.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}</Select>
          </Field>
          <Field label="Ret. ISR">
            <Select {...register(`items.${idx}.isr_withholding_rate`)} disabled={obj !== "02"}><option value="">—</option>{cat?.tasas_ret_isr.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}</Select>
          </Field>
          <Field label="Ret. IVA">
            <Select {...register(`items.${idx}.iva_withholding_rate`)} disabled={obj !== "02"}><option value="">—</option>{cat?.tasas_ret_iva.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}</Select>
          </Field>
        </div>
      )}
      {idx === 0 && (
        <datalist id="claves-prod">{cat?.claves_prod_serv.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}</datalist>
      )}
    </div>
  );
}

const TAX = { "001": "ISR", "002": "IVA", "003": "IEPS" } as Record<string, string>;
export function TotalsCard({ totals, loading }: { totals: any; loading?: boolean }) {
  return (
    <Card className="overflow-hidden">
      <div className="bg-gradient-to-br from-brand-700 to-brand-900 px-5 py-4 text-white">
        <p className="text-xs font-semibold uppercase tracking-wide text-brand-100">Total del comprobante</p>
        <p className="mt-1 flex items-center gap-2 text-3xl font-extrabold tabular-nums">
          {totals ? money(totals.total) : "$0.00"} {loading && <Loader2 className="h-5 w-5 animate-spin text-brand-200" />}
        </p>
      </div>
      {totals && (
        <dl className="space-y-2 p-5 text-sm">
          <Row k="Subtotal" v={money(totals.subtotal)} />
          {Number(totals.discount) > 0 && <Row k="Descuento" v={`−${money(totals.discount)}`} />}
          {totals.transfers.map((t: any, i: number) => (
            <Row key={i} k={`${TAX[t.tax]} ${t.factor === "Exento" ? "exento" : `${Number(t.rate) * 100}%`}`} v={t.amount ? money(t.amount) : `Base ${money(t.base)}`} />
          ))}
          {totals.withholdings.map((t: any, i: number) => <Row key={i} k={`${TAX[t.tax]} retenido`} v={`−${money(t.amount)}`} />)}
          <p className="pt-2 text-[11px] text-slate-400">Calculado con aritmética decimal exacta en el servidor.</p>
        </dl>
      )}
    </Card>
  );
}

function Row({ k, v }: { k: string; v: string }) {
  return (
    <div className="flex justify-between gap-3">
      <dt className="text-slate-500">{k}</dt>
      <dd className="font-medium tabular-nums text-slate-800">{v}</dd>
    </div>
  );
}

function CustomerPicker({ onPick }: { onPick: (c: any) => void }) {
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(false);
  const { data } = useQuery({ queryKey: ["customers", q], queryFn: () => api<any[]>(`/customers?q=${encodeURIComponent(q)}`), enabled: open });
  return (
    <div className="relative">
      <Input value={q} onChange={(e) => { setQ(e.target.value); setOpen(true); }} onFocus={() => setOpen(true)} onBlur={() => setTimeout(() => setOpen(false), 150)} placeholder="Buscar cliente guardado por RFC o nombre…" />
      {open && data && data.length > 0 && (
        <ul className="absolute z-20 mt-1 max-h-64 w-full overflow-auto rounded-xl border border-slate-200 bg-white py-1 shadow-pop">
          {data.slice(0, 20).map((c) => (
            <li key={c.id}>
              <button type="button" onMouseDown={() => { onPick(c); setQ(""); setOpen(false); }} className="flex w-full items-center justify-between gap-3 px-4 py-2 text-left text-sm hover:bg-brand-50">
                <span className="truncate font-medium">{c.legal_name}</span>
                <span className="font-mono text-xs text-slate-500">{c.rfc}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/* ------------------------------------------------------------------ Paso 2 */
function ReviewStep({ invoiceId, preflight, onBack, onNext, onRevalidate }: { invoiceId: number; preflight: Preflight | null; onBack: () => void; onNext: () => void; onRevalidate: (p: Preflight) => void }) {
  const { data: inv } = useQuery({ queryKey: ["invoice", String(invoiceId)], queryFn: () => api<any>(`/invoices/${invoiceId}`) });
  const { data: cat } = useCatalogs();
  const [busy, setBusy] = useState(false);
  if (!inv) return <Loading />;
  const pf = preflight ?? inv.preflight;
  return (
    <div className="grid gap-6 xl:grid-cols-3">
      <div className="space-y-6 xl:col-span-2">
        <Semaphore result={pf} />
        <Card>
          <CardHeader title="Resumen" subtitle={`${inv.receiver_name} · ${inv.receiver_rfc}`} />
          <div className="grid gap-4 p-5 text-sm sm:grid-cols-2">
            <Info k="Régimen receptor" v={label(cat?.regimenes, inv.receiver_regime)} />
            <Info k="Uso CFDI" v={label(cat?.usos_cfdi, inv.cfdi_use)} />
            <Info k="CP fiscal" v={inv.receiver_zip} />
            <Info k="Pago" v={`${inv.payment_method} · ${label(cat?.formas_pago, inv.payment_form)}`} />
          </div>
          <div className="overflow-x-auto border-t border-slate-100">
            <table className="table-clean">
              <thead><tr><th>Concepto</th><th>Clave</th><th className="num">Cant.</th><th className="num">P. unitario</th><th className="num">Importe</th></tr></thead>
              <tbody>
                {inv.items.map((i: any) => (
                  <tr key={i.id}><td>{i.description}</td><td className="font-mono text-xs">{i.sat_product_code} · {i.sat_unit_code}</td><td className="num">{i.quantity}</td><td className="num">{money(i.unit_price)}</td><td className="num font-semibold">{money(i.amount)}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      </div>
      <div className="space-y-4">
        <TotalsCard totals={pf?.totals} />
        <Button variant="secondary" className="w-full" icon={<ArrowLeft className="h-4 w-4" />} onClick={onBack}>Corregir captura</Button>
        <Button variant="secondary" className="w-full" loading={busy} onClick={async () => { setBusy(true); try { onRevalidate((await api<any>(`/invoices/${invoiceId}/validate`, { method: "POST" })).preflight); } finally { setBusy(false); } }}>
          Revalidar
        </Button>
        <Button className="w-full" size="lg" disabled={pf?.status === "red"} onClick={onNext} icon={<ArrowRight className="h-5 w-5" />}>Continuar a timbrado</Button>
      </div>
    </div>
  );
}

function Info({ k, v }: { k: string; v: string }) {
  return (
    <div>
      <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">{k}</p>
      <p className="mt-0.5 text-slate-800">{v}</p>
    </div>
  );
}

/* ------------------------------------------------------------------ Paso 3 */
export function useStamp(invoiceId: number) {
  const keyRef = useRef<string>(newIdempotencyKey()); // una llave por intención de timbrado
  const qc = useQueryClient();
  return async (confirm: boolean) => {
    try {
      await api(`/invoices/${invoiceId}/stamp`, { body: { confirm_warnings: confirm }, headers: { "Idempotency-Key": keyRef.current } });
    } catch (e) {
      if (e instanceof ApiError && e.status !== 428) keyRef.current = newIdempotencyKey();
      throw e;
    } finally {
      qc.invalidateQueries({ queryKey: ["invoice", String(invoiceId)] });
      qc.invalidateQueries({ queryKey: ["invoices"] });
    }
  };
}

function StampStep({ invoiceId, preflight, onBack, onDone }: { invoiceId: number; preflight: Preflight | null; onBack: () => void; onDone: () => void }) {
  const nav = useNavigate();
  const [confirm, setConfirm] = useState(false);
  const [started, setStarted] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const stamp = useStamp(invoiceId);
  const { data: inv } = useQuery({
    queryKey: ["invoice", String(invoiceId)],
    queryFn: () => api<any>(`/invoices/${invoiceId}`),
    refetchInterval: (q) => (q.state.data?.status === "STAMPING_PENDING" ? 1200 : false),
  });
  const amber = (preflight ?? inv?.preflight)?.status === "amber";
  const prev = useRef<string | undefined>();
  useEffect(() => {
    if (prev.current === "STAMPING_PENDING" && inv?.status === "STAMPED") onDone();
    prev.current = inv?.status;
  }, [inv?.status]); // eslint-disable-line

  const status = inv?.status;
  const mood = useMemo(() => {
    if (status === "STAMPED") return "done";
    if (status === "REJECTED") return "rejected";
    if (status === "STAMPING_PENDING" || started) return "working";
    return "idle";
  }, [status, started]);

  if (!inv) return <Loading />;
  return (
    <div className="mx-auto max-w-2xl">
      <Card className="overflow-hidden">
        {mood === "idle" && (
          <div className="p-8 text-center">
            <div className="mx-auto mb-4 inline-flex rounded-2xl bg-brand-50 p-4 text-brand-700"><Stamp className="h-8 w-8" /></div>
            <h2 className="text-xl font-bold">Listo para timbrar {money(inv.total)}</h2>
            <p className="mt-1 text-sm text-slate-500">Se enviará al PAC de forma segura. Si hay un problema de red, reintentar no generará una factura duplicada.</p>
            {amber && (
              <label className="mx-auto mt-6 flex max-w-md items-start gap-3 rounded-xl border border-warning-100 bg-warning-50 p-4 text-left text-sm">
                <input type="checkbox" checked={confirm} onChange={(e) => setConfirm(e.target.checked)} className="mt-0.5 h-4 w-4 rounded border-slate-300 text-warning-500" />
                <span>Revisé las advertencias en ámbar y confirmo que los datos son correctos.</span>
              </label>
            )}
            {error && <div className="mt-4 text-left"><Alert tone="danger">{error}</Alert></div>}
            <div className="mt-6 flex justify-center gap-3">
              <Button variant="secondary" onClick={onBack}>Atrás</Button>
              <Button size="lg" variant="brand" disabled={amber && !confirm} icon={<Send className="h-5 w-5" />}
                onClick={async () => {
                  setError(null);
                  setStarted(true);
                  try { await stamp(confirm); } catch (e) { setStarted(false); setError(errMsg(e)); }
                }}>
                Timbrar ahora
              </Button>
            </div>
          </div>
        )}
        {mood === "working" && (
          <div className="p-10 text-center">
            <Loader2 className="mx-auto h-12 w-12 animate-spin text-brand-700" />
            <h2 className="mt-4 text-xl font-bold">Timbrando con el PAC…</h2>
            <p className="mt-1 text-sm text-slate-500">Sellando con tu CSD y certificando ante el SAT. Normalmente toma unos segundos.</p>
          </div>
        )}
        {mood === "rejected" && (
          <div className="p-8">
            <div className="text-center">
              <XCircle className="mx-auto h-12 w-12 text-danger-500" />
              <h2 className="mt-3 text-xl font-bold">El PAC rechazó el comprobante</h2>
            </div>
            <div className="mt-4"><Alert tone="danger" title={`Código ${inv.pac_error_code}`}>{inv.pac_error_message}</Alert></div>
            <div className="mt-6 flex justify-center gap-3">
              <Button onClick={() => nav(`/facturas/${invoiceId}/editar`)}>Corregir y revalidar</Button>
            </div>
          </div>
        )}
        {mood === "done" && (
          <>
            <div className="bg-gradient-to-br from-success-500 to-success-700 p-8 text-center text-white">
              <CheckCircle2 className="mx-auto h-14 w-14" />
              <h2 className="mt-3 text-2xl font-extrabold">¡Factura timbrada!</h2>
              <p className="mt-1 text-success-50">{folio(inv)} · {money(inv.total)}</p>
              <p className="mt-2 font-mono text-xs text-success-50">UUID {inv.uuid}</p>
            </div>
            <div className="p-6">
              <SharePanel invoice={inv} />
              <div className="mt-6 flex flex-wrap justify-center gap-3 border-t border-slate-100 pt-5">
                <Button variant="secondary" onClick={() => nav(`/facturas/${invoiceId}`)}>Ver detalle</Button>
                <Button onClick={() => window.location.assign("/facturas/nueva")} icon={<Plus className="h-4 w-4" />}>Nueva factura</Button>
              </div>
            </div>
          </>
        )}
      </Card>
    </div>
  );
}
