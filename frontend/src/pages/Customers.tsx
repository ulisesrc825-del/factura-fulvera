import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Pencil, Plus, Search, UserSquare2 } from "lucide-react";
import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { Alert, Button, Card, Empty, Field, Input, Loading, Modal, PageHeader, Select, useToast } from "../components/ui";
import { api, errMsg } from "../lib/api";
import { useAuth } from "../lib/auth";
import { label, regimesFor, RFC_RE, usosFor, useCatalogs } from "../lib/catalogs";

const schema = z.object({
  rfc: z.string().trim().toUpperCase().regex(RFC_RE, "RFC inválido").or(z.literal("XAXX010101000")),
  legal_name: z.string().trim().min(1, "Requerido"),
  zip_code: z.string().regex(/^\d{5}$/, "5 dígitos"),
  tax_regime: z.string().min(3, "Requerido"),
  cfdi_use: z.string().min(3, "Requerido"),
  email: z.string().email("Correo inválido").or(z.literal("")).optional(),
  phone: z.string().optional(),
  notes: z.string().optional(),
});
type V = z.infer<typeof schema>;

export default function Customers() {
  const { can } = useAuth();
  const { data: cat } = useCatalogs();
  const [q, setQ] = useState("");
  const [edit, setEdit] = useState<any | null>(null);
  const { data, isLoading } = useQuery({ queryKey: ["customers", q], queryFn: () => api<any[]>(`/customers?q=${encodeURIComponent(q)}`) });

  return (
    <>
      <PageHeader title="Clientes" subtitle="Receptores frecuentes con sus datos fiscales CFDI 4.0"
        actions={can("admin", "operativo") && <Button icon={<Plus className="h-4 w-4" />} onClick={() => setEdit({})}>Nuevo cliente</Button>} />
      <Card>
        <div className="border-b border-slate-100 p-4">
          <div className="relative max-w-md">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Buscar por RFC, nombre o correo" className="pl-9" />
          </div>
        </div>
        {isLoading ? <Loading /> : !data?.length ? (
          <Empty icon={<UserSquare2 className="h-6 w-6" />} title="Sin clientes" text="Se guardan automáticamente al facturar o desde aquí." />
        ) : (
          <div className="overflow-x-auto">
            <table className="table-clean">
              <thead><tr><th>Nombre / Razón social</th><th>RFC</th><th>CP</th><th>Régimen</th><th>Uso</th><th>Correo</th><th /></tr></thead>
              <tbody>
                {data.map((c) => (
                  <tr key={c.id} className="hover:bg-slate-50">
                    <td className="font-medium text-slate-800">{c.legal_name}</td>
                    <td className="font-mono text-xs">{c.rfc}</td>
                    <td>{c.zip_code}</td>
                    <td className="max-w-[220px] truncate text-xs" title={label(cat?.regimenes, c.tax_regime)}>{label(cat?.regimenes, c.tax_regime)}</td>
                    <td className="text-xs">{c.cfdi_use}</td>
                    <td className="text-xs text-slate-500">{c.email ?? "—"}</td>
                    <td className="num">{can("admin", "operativo") && <Button size="sm" variant="ghost" onClick={() => setEdit(c)} aria-label="Editar"><Pencil className="h-4 w-4" /></Button>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      {edit && <CustomerModal customer={edit} onClose={() => setEdit(null)} />}
    </>
  );
}

function CustomerModal({ customer, onClose }: { customer: any; onClose: () => void }) {
  const { data: cat } = useCatalogs();
  const qc = useQueryClient();
  const toast = useToast();
  const [error, setError] = useState<string | null>(null);
  const { register, handleSubmit, watch, formState, setValue } = useForm<V>({
    resolver: zodResolver(schema),
    defaultValues: { rfc: customer.rfc ?? "", legal_name: customer.legal_name ?? "", zip_code: customer.zip_code ?? "", tax_regime: customer.tax_regime ?? "",
      cfdi_use: customer.cfdi_use ?? "G03", email: customer.email ?? "", phone: customer.phone ?? "", notes: customer.notes ?? "" },
  });
  const [rfc, regime] = watch(["rfc", "tax_regime"]);
  const usos = usosFor(cat, regime, rfc);
  useEffect(() => {
    if (usos.length && !usos.some((u) => u.value === watch("cfdi_use"))) setValue("cfdi_use", usos[0].value);
  }, [regime]); // eslint-disable-line
  const e = formState.errors;
  const submit = handleSubmit(async (v) => {
    try {
      const body = { ...v, email: v.email || null };
      if (customer.id) await api(`/customers/${customer.id}`, { method: "PUT", body });
      else await api("/customers", { body });
      qc.invalidateQueries({ queryKey: ["customers"] });
      toast("success", "Cliente guardado");
      onClose();
    } catch (err) { setError(errMsg(err)); }
  });
  return (
    <Modal open onClose={onClose} title={customer.id ? "Editar cliente" : "Nuevo cliente"} size="lg"
      footer={<>
        {customer.id && <Button variant="ghost" className="mr-auto text-danger-700" onClick={async () => { await api(`/customers/${customer.id}`, { method: "DELETE" }); qc.invalidateQueries({ queryKey: ["customers"] }); onClose(); }}>Desactivar</Button>}
        <Button variant="secondary" onClick={onClose}>Cancelar</Button>
        <Button onClick={submit} loading={formState.isSubmitting}>Guardar</Button>
      </>}>
      <form onSubmit={submit} className="grid gap-4 sm:grid-cols-2">
        {error && <div className="sm:col-span-2"><Alert tone="danger">{error}</Alert></div>}
        <Field label="RFC" error={e.rfc?.message}><Input {...register("rfc")} className="font-mono uppercase" invalid={!!e.rfc} /></Field>
        <Field label="Código postal fiscal" error={e.zip_code?.message}><Input {...register("zip_code")} maxLength={5} invalid={!!e.zip_code} /></Field>
        <Field label="Nombre o razón social (sin régimen societario)" error={e.legal_name?.message} className="sm:col-span-2"><Input {...register("legal_name")} className="uppercase" /></Field>
        <Field label="Régimen fiscal" error={e.tax_regime?.message}>
          <Select {...register("tax_regime")}><option value="">Selecciona…</option>{regimesFor(cat, rfc).map((r) => <option key={r.value} value={r.value}>{r.value} · {r.label}</option>)}</Select>
        </Field>
        <Field label="Uso CFDI habitual" error={e.cfdi_use?.message}>
          <Select {...register("cfdi_use")}>{usos.map((u) => <option key={u.value} value={u.value}>{u.value} · {u.label}</option>)}</Select>
        </Field>
        <Field label="Correo" error={e.email?.message}><Input type="email" {...register("email")} /></Field>
        <Field label="Teléfono / WhatsApp"><Input {...register("phone")} /></Field>
        <Field label="Notas" className="sm:col-span-2"><Input {...register("notes")} /></Field>
      </form>
    </Modal>
  );
}
