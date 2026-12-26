import { zodResolver } from "@hookform/resolvers/zod";
import { useQueryClient } from "@tanstack/react-query";
import { FileKey2, Lock, Upload } from "lucide-react";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { api, errMsg } from "../lib/api";
import { regimesFor, RFC_RE, useCatalogs } from "../lib/catalogs";
import type { Company } from "../lib/company";
import { dateOnly } from "../lib/format";
import { Alert, Badge, Button, Field, Input, Select, useToast } from "./ui";

const companySchema = z.object({
  rfc: z.string().trim().toUpperCase().regex(RFC_RE, "RFC con formato inválido"),
  legal_name: z.string().trim().min(2, "Requerido (tal cual aparece en tu Constancia de Situación Fiscal)"),
  trade_name: z.string().trim().optional(),
  tax_regime: z.string().min(3, "Selecciona el régimen"),
  zip_code: z.string().regex(/^\d{5}$/, "5 dígitos"),
  email: z.string().email("Correo inválido").or(z.literal("")).optional(),
  phone: z.string().optional(),
  address: z.string().optional(),
  series_income: z.string().regex(/^[A-Za-z0-9]{1,10}$/, "1-10 letras/números"),
  series_egress: z.string().regex(/^[A-Za-z0-9]{1,10}$/, "1-10 letras/números"),
  series_payment: z.string().regex(/^[A-Za-z0-9]{1,10}$/, "1-10 letras/números"),
});
type CompanyValues = z.infer<typeof companySchema>;

export function CompanyForm({ company, onSaved, readOnly }: { company: Company | null; onSaved?: () => void; readOnly?: boolean }) {
  const { data: cat } = useCatalogs();
  const qc = useQueryClient();
  const toast = useToast();
  const [error, setError] = useState<string | null>(null);
  const { register, handleSubmit, watch, formState } = useForm<CompanyValues>({
    resolver: zodResolver(companySchema),
    defaultValues: {
      rfc: company?.rfc ?? "",
      legal_name: company?.legal_name ?? "",
      trade_name: company?.trade_name ?? "",
      tax_regime: company?.tax_regime ?? "",
      zip_code: company?.zip_code ?? "",
      email: company?.email ?? "",
      phone: company?.phone ?? "",
      address: company?.address ?? "",
      series_income: company?.series_income ?? "F",
      series_egress: company?.series_egress ?? "NC",
      series_payment: company?.series_payment ?? "P",
    },
  });
  const rfc = watch("rfc");
  const e = formState.errors;

  const submit = handleSubmit(async (v) => {
    setError(null);
    try {
      await api("/company", { method: "PUT", body: { ...v, email: v.email || null, trade_name: v.trade_name || null } });
      await qc.invalidateQueries({ queryKey: ["company"] });
      toast("success", "Datos fiscales guardados");
      onSaved?.();
    } catch (err) {
      setError(errMsg(err));
    }
  });

  return (
    <form onSubmit={submit} className="space-y-5">
      {error && <Alert tone="danger">{error}</Alert>}
      <fieldset disabled={readOnly} className="grid gap-4 sm:grid-cols-2">
        <Field label="RFC emisor" error={e.rfc?.message}>
          <Input {...register("rfc")} className="uppercase" invalid={!!e.rfc} placeholder="ABC010101AB1" />
        </Field>
        <Field label="Código postal (lugar de expedición)" error={e.zip_code?.message}>
          <Input {...register("zip_code")} inputMode="numeric" maxLength={5} invalid={!!e.zip_code} />
        </Field>
        <Field label="Razón social / Nombre (sin régimen societario)" error={e.legal_name?.message} className="sm:col-span-2">
          <Input {...register("legal_name")} className="uppercase" invalid={!!e.legal_name} />
        </Field>
        <Field label="Régimen fiscal" error={e.tax_regime?.message} className="sm:col-span-2">
          <Select {...register("tax_regime")} invalid={!!e.tax_regime}>
            <option value="">Selecciona…</option>
            {regimesFor(cat, rfc).map((r) => (
              <option key={r.value} value={r.value}>
                {r.value} · {r.label}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Nombre comercial">
          <Input {...register("trade_name")} placeholder="Fulvera" />
        </Field>
        <Field label="Correo de facturación" error={e.email?.message}>
          <Input type="email" {...register("email")} />
        </Field>
        <Field label="Teléfono">
          <Input {...register("phone")} />
        </Field>
        <Field label="Domicilio (opcional, aparece en el PDF)">
          <Input {...register("address")} />
        </Field>
        <div className="grid grid-cols-3 gap-3 sm:col-span-2">
          <Field label="Serie ingresos" error={e.series_income?.message}>
            <Input {...register("series_income")} className="uppercase" />
          </Field>
          <Field label="Serie notas crédito" error={e.series_egress?.message}>
            <Input {...register("series_egress")} className="uppercase" />
          </Field>
          <Field label="Serie pagos" error={e.series_payment?.message}>
            <Input {...register("series_payment")} className="uppercase" />
          </Field>
        </div>
      </fieldset>
      {!readOnly && (
        <div className="flex justify-end">
          <Button type="submit" loading={formState.isSubmitting}>
            Guardar datos fiscales
          </Button>
        </div>
      )}
    </form>
  );
}

export function CsdForm({ company, onSaved }: { company: Company | null; onSaved?: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [cer, setCer] = useState<File | null>(null);
  const [key, setKey] = useState<File | null>(null);
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [warnings, setWarnings] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);

  const submit = async (ev: React.FormEvent) => {
    ev.preventDefault();
    if (!cer || !key || !password) return setError("Selecciona el .cer, el .key y escribe la contraseña de la llave.");
    setError(null);
    setBusy(true);
    try {
      const fd = new FormData();
      fd.append("cer", cer);
      fd.append("key", key);
      fd.append("password", password);
      const r = await api<{ warnings: string[] }>("/company/csd", { body: fd });
      setWarnings(r.warnings ?? []);
      setPassword("");
      await qc.invalidateQueries({ queryKey: ["company"] });
      toast("success", "CSD cargado y cifrado correctamente");
      onSaved?.();
    } catch (err) {
      setError(errMsg(err));
    } finally {
      setBusy(false);
    }
  };

  const csd = company?.csd;
  return (
    <form onSubmit={submit} className="space-y-5">
      {csd?.loaded && (
        <div className="flex flex-wrap items-center gap-3 rounded-xl border border-success-100 bg-success-50 p-4 text-sm">
          <FileKey2 className="h-5 w-5 text-success-700" />
          <span className="font-semibold text-success-700">CSD activo</span>
          <span className="text-slate-600">No. certificado <span className="font-mono">{csd.serial}</span></span>
          <Badge tone="green">Vigente hasta {dateOnly(csd.valid_to)}</Badge>
        </div>
      )}
      <Alert tone="info" title="Solo tu Certificado de Sello Digital (CSD)">
        No subas tu e.firma (FIEL): este sistema nunca la necesita. Los archivos se cifran con AES-256-GCM y solo se descifran en memoria al
        momento de sellar.
      </Alert>
      {error && <Alert tone="danger">{error}</Alert>}
      {warnings.map((w) => (
        <Alert key={w} tone="warning">{w}</Alert>
      ))}
      <div className="grid gap-4 sm:grid-cols-2">
        <FilePick label="Certificado (.cer)" accept=".cer" file={cer} onChange={setCer} />
        <FilePick label="Llave privada (.key)" accept=".key" file={key} onChange={setKey} />
      </div>
      <Field label="Contraseña de la llave privada">
        <Input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="off" />
      </Field>
      <div className="flex justify-end">
        <Button type="submit" loading={busy} icon={<Lock className="h-4 w-4" />}>
          {csd?.loaded ? "Renovar CSD" : "Cargar y cifrar CSD"}
        </Button>
      </div>
    </form>
  );
}

function FilePick({ label, accept, file, onChange }: { label: string; accept: string; file: File | null; onChange: (f: File | null) => void }) {
  return (
    <label className="flex cursor-pointer flex-col items-center justify-center gap-2 rounded-2xl border-2 border-dashed border-slate-200 bg-slate-50/60 px-4 py-6 text-center transition hover:border-primary-500 hover:bg-primary-50/40">
      <Upload className="h-6 w-6 text-primary-600" />
      <span className="text-sm font-semibold text-slate-700">{label}</span>
      <span className="max-w-full truncate text-xs text-slate-500">{file ? file.name : "Haz clic para seleccionar"}</span>
      <input type="file" accept={accept} className="sr-only" onChange={(e) => onChange(e.target.files?.[0] ?? null)} />
    </label>
  );
}

