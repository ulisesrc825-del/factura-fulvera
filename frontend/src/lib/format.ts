const mxn = new Intl.NumberFormat("es-MX", { style: "currency", currency: "MXN" });
const compact = new Intl.NumberFormat("es-MX", { notation: "compact", maximumFractionDigits: 1 });

/** Los importes llegan como string decimal desde el backend: solo se formatean, no se recalculan. */
export const money = (v?: string | number | null) => (v === null || v === undefined || v === "" ? "—" : mxn.format(Number(v)));
export const moneyCompact = (v?: string | number | null) => (v ? `$${compact.format(Number(v))}` : "$0");

export const dateTime = (iso?: string | null) =>
  iso
    ? new Date(iso).toLocaleString("es-MX", { dateStyle: "medium", timeStyle: "short", timeZone: "America/Mexico_City" })
    : "—";
export const dateOnly = (iso?: string | null) =>
  iso ? new Date(iso).toLocaleDateString("es-MX", { dateStyle: "medium", timeZone: "America/Mexico_City" }) : "—";

export const folio = (inv: { series?: string | null; folio?: number | null; id?: number }) =>
  inv.folio ? `${inv.series ?? ""}-${inv.folio}` : `Borrador #${inv.id ?? ""}`;

export const TYPE_LABEL: Record<string, string> = { I: "Ingreso", E: "Nota de crédito", P: "Pago" };

export const MONTHS = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"];

export const periodLabel = (p: string) => {
  const [y, m] = p.split("-");
  return `${MONTHS[Number(m) - 1]?.slice(0, 3)} ${y.slice(2)}`;
};

/** Suma exacta en centavos (enteros) para previsualización en el cliente; el backend es la fuente de verdad. */
export function toCents(v: string | number | undefined | null): bigint {
  if (v === undefined || v === null || v === "") return 0n;
  const s = String(v).trim();
  const neg = s.startsWith("-");
  const [i, d = ""] = s.replace("-", "").split(".");
  const cents = BigInt(i || "0") * 100n + BigInt((d + "00").slice(0, 2) || "0");
  const third = Number((d + "000")[2] ?? "0");
  const rounded = third >= 5 ? cents + 1n : cents;
  return neg ? -rounded : rounded;
}
