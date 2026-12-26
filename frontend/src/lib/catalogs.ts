import { useQuery } from "@tanstack/react-query";
import { api } from "./api";

export interface Opt {
  value: string;
  label: string;
}
export interface Catalogs {
  regimenes: (Opt & { fisica: boolean; moral: boolean })[];
  usos_cfdi: (Opt & { fisica: boolean; moral: boolean; regimenes: string[] })[];
  formas_pago: Opt[];
  metodos_pago: Opt[];
  objetos_impuesto: Opt[];
  tasas_iva: Opt[];
  tasas_ieps: Opt[];
  tasas_ret_isr: Opt[];
  tasas_ret_iva: Opt[];
  tipos_relacion: Opt[];
  motivos_cancelacion: Opt[];
  claves_unidad: Opt[];
  claves_prod_serv: Opt[];
  monedas: Opt[];
  periodicidad: Opt[];
  meses: Opt[];
}

export function useCatalogs() {
  return useQuery({ queryKey: ["catalogs"], queryFn: () => api<Catalogs>("/catalogs"), staleTime: Infinity });
}

export const label = (opts: Opt[] | undefined, v?: string | null) =>
  v ? `${v} · ${opts?.find((o) => o.value === v)?.label ?? ""}` : "—";

/** Usos de CFDI compatibles con el régimen y tipo de persona (según longitud del RFC). */
export function usosFor(cat: Catalogs | undefined, regime?: string, rfc?: string) {
  if (!cat) return [];
  const len = (rfc ?? "").trim().length;
  return cat.usos_cfdi.filter(
    (u) =>
      (!regime || u.regimenes.includes(regime)) &&
      (len === 12 ? u.moral : len === 13 && !["XAXX010101000", "XEXX010101000"].includes(rfc!.toUpperCase()) ? u.fisica : true),
  );
}

export function regimesFor(cat: Catalogs | undefined, rfc?: string) {
  if (!cat) return [];
  const len = (rfc ?? "").trim().length;
  return cat.regimenes.filter((r) => (len === 12 ? r.moral : len === 13 ? r.fisica : true));
}

export const RFC_RE = /^([A-ZÑ&]{3,4})(\d{2})(\d{2})(\d{2})([A-Z\d]{2})([A\d])$/;
