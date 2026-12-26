import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Package, Pencil, Plus, Search } from "lucide-react";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { Alert, Badge, Button, Card, Empty, Field, Input, Loading, Modal, PageHeader, Select, useToast } from "../components/ui";
import { api, errMsg } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useCatalogs } from "../lib/catalogs";
import { money } from "../lib/format";

const schema = z.object({
  sku: z.string().trim().min(1, "Requerido"),
  description: z.string().trim().min(1, "Requerido"),
  sat_product_code: z.string().regex(/^\d{8}$/, "8 dígitos"),
  sat_unit_code: z.string().min(1),
  unit_name: z.string().optional(),
  unit_price: z.string().regex(/^\d+(\.\d{1,6})?$/, "Precio inválido"),
  tax_object: z.enum(["01", "02", "03", "04"]),
  iva_rate: z.string().optional(),
  ieps_rate: z.string().optional(),
  isr_withholding_rate: z.string().optional(),
  iva_withholding_rate: z.string().optional(),
});
type V = z.infer<typeof schema>;

const IVA_LABEL: Record<string, string> = { "0.160000": "IVA 16%", "0.080000": "IVA 8%", "0.000000": "IVA 0%", EXENTO: "Exento" };

export default function Products() {
  const { can } = useAuth();
  const [q, setQ] = useState("");
  const [edit, setEdit] = useState<any | null>(null);
  const { data, isLoading } = useQuery({ queryKey: ["products", q], queryFn: () => api<any[]>(`/products?q=${encodeURIComponent(q)}`) });
  return (
    <>
      <PageHeader title="Productos y servicios" subtitle="Catálogo con claves SAT e impuestos preconfigurados"
        actions={can("admin") && <Button icon={<Plus className="h-4 w-4" />} onClick={() => setEdit({})}>Nuevo producto</Button>} />
      <Card>
        <div className="border-b border-slate-100 p-4">
          <div className="relative max-w-md">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Buscar por SKU, descripción o clave SAT" className="pl-9" />
          </div>
        </div>
        {isLoading ? <Loading /> : !data?.length ? <Empty icon={<Package className="h-6 w-6" />} title="Sin productos" /> : (
          <div className="overflow-x-auto">
            <table className="table-clean">
              <thead><tr><th>SKU</th><th>Descripción</th><th>Clave SAT</th><th>Impuestos</th><th className="num">Precio</th><th /></tr></thead>
              <tbody>
                {data.map((p) => (
                  <tr key={p.id} className="hover:bg-slate-50">
                    <td className="font-mono text-xs">{p.sku}</td>
                    <td className="font-medium text-slate-800">{p.description}</td>
                    <td className="font-mono text-xs">{p.sat_product_code} · {p.sat_unit_code}</td>
                    <td className="space-x-1">
                      {p.tax_object !== "02" ? <Badge>Objeto {p.tax_object}</Badge> : <Badge tone="violet">{IVA_LABEL[p.iva_rate] ?? "Sin IVA"}</Badge>}
                      {p.ieps_rate && <Badge tone="amber">IEPS</Badge>}
                      {(p.isr_withholding_rate || p.iva_withholding_rate) && <Badge tone="cyan">Retenciones</Badge>}
                    </td>
                    <td className="num font-semibold">{money(p.unit_price)}</td>
                    <td className="num">{can("admin") && <Button size="sm" variant="ghost" onClick={() => setEdit(p)} aria-label="Editar"><Pencil className="h-4 w-4" /></Button>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      {edit && <ProductModal product={edit} onClose={() => setEdit(null)} />}
    </>
  );
}

function ProductModal({ product, onClose }: { product: any; onClose: () => void }) {
  const { data: cat } = useCatalogs();
  const qc = useQueryClient();
  const toast = useToast();
  const [error, setError] = useState<string | null>(null);
  const { register, handleSubmit, watch, formState } = useForm<V>({
    resolver: zodResolver(schema),
    defaultValues: {
      sku: product.sku ?? "", description: product.description ?? "", sat_product_code: product.sat_product_code ?? "", sat_unit_code: product.sat_unit_code ?? "H87",
      unit_name: product.unit_name ?? "", unit_price: product.unit_price ?? "", tax_object: product.tax_object ?? "02", iva_rate: product.iva_rate ?? "0.160000",
      ieps_rate: product.ieps_rate ?? "", isr_withholding_rate: product.isr_withholding_rate ?? "", iva_withholding_rate: product.iva_withholding_rate ?? "",
    },
  });
  const obj = watch("tax_object");
  const e = formState.errors;
  const submit = handleSubmit(async (v) => {
    const n = (x?: string) => x || null;
    const body = { ...v, unit_name: n(v.unit_name), iva_rate: n(v.iva_rate), ieps_rate: n(v.ieps_rate), isr_withholding_rate: n(v.isr_withholding_rate), iva_withholding_rate: n(v.iva_withholding_rate), is_active: true };
    try {
      if (product.id) await api(`/products/${product.id}`, { method: "PUT", body });
      else await api("/products", { body });
      qc.invalidateQueries({ queryKey: ["products"] });
      toast("success", "Producto guardado");
      onClose();
    } catch (err) { setError(errMsg(err)); }
  });
  return (
    <Modal open onClose={onClose} title={product.id ? "Editar producto" : "Nuevo producto"} size="lg"
      footer={<>
        {product.id && <Button variant="ghost" className="mr-auto text-danger-700" onClick={async () => { await api(`/products/${product.id}`, { method: "DELETE" }); qc.invalidateQueries({ queryKey: ["products"] }); onClose(); }}>Desactivar</Button>}
        <Button variant="secondary" onClick={onClose}>Cancelar</Button>
        <Button onClick={submit} loading={formState.isSubmitting}>Guardar</Button>
      </>}>
      <form onSubmit={submit} className="grid gap-4 sm:grid-cols-6">
        {error && <div className="sm:col-span-6"><Alert tone="danger">{error}</Alert></div>}
        <Field label="SKU" error={e.sku?.message} className="sm:col-span-2"><Input {...register("sku")} /></Field>
        <Field label="Descripción" error={e.description?.message} className="sm:col-span-4"><Input {...register("description")} /></Field>
        <Field label="Clave producto/servicio SAT" error={e.sat_product_code?.message} className="sm:col-span-2"><Input list="cps" {...register("sat_product_code")} className="font-mono" /></Field>
        <datalist id="cps">{cat?.claves_prod_serv.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}</datalist>
        <Field label="Clave unidad" className="sm:col-span-2">
          <Select {...register("sat_unit_code")}>{cat?.claves_unidad.map((u) => <option key={u.value} value={u.value}>{u.value} · {u.label}</option>)}</Select>
        </Field>
        <Field label="Precio unitario (sin IVA)" error={e.unit_price?.message} className="sm:col-span-2"><Input {...register("unit_price")} inputMode="decimal" className="text-right" /></Field>
        <Field label="Objeto de impuesto" className="sm:col-span-3">
          <Select {...register("tax_object")}>{cat?.objetos_impuesto.map((o) => <option key={o.value} value={o.value}>{o.value} · {o.label}</option>)}</Select>
        </Field>
        <Field label="IVA" className="sm:col-span-3">
          <Select {...register("iva_rate")} disabled={obj !== "02"}><option value="">Sin IVA</option>{cat?.tasas_iva.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}</Select>
        </Field>
        <Field label="IEPS" className="sm:col-span-2">
          <Select {...register("ieps_rate")} disabled={obj !== "02"}><option value="">—</option>{cat?.tasas_ieps.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}</Select>
        </Field>
        <Field label="Retención ISR" className="sm:col-span-2">
          <Select {...register("isr_withholding_rate")} disabled={obj !== "02"}><option value="">—</option>{cat?.tasas_ret_isr.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}</Select>
        </Field>
        <Field label="Retención IVA" className="sm:col-span-2">
          <Select {...register("iva_withholding_rate")} disabled={obj !== "02"}><option value="">—</option>{cat?.tasas_ret_iva.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}</Select>
        </Field>
      </form>
    </Modal>
  );
}
