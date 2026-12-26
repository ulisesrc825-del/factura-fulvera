import { useQuery } from "@tanstack/react-query";
import { api } from "./api";

export interface Company {
  rfc: string;
  legal_name: string;
  trade_name: string | null;
  tax_regime: string;
  tax_regime_label: string | null;
  zip_code: string;
  email: string | null;
  phone: string | null;
  address: string | null;
  series_income: string;
  series_egress: string;
  series_payment: string;
  next_folio_income: number;
  next_folio_egress: number;
  next_folio_payment: number;
  csd: { loaded: boolean; serial: string | null; valid_from: string | null; valid_to: string | null; uploaded_at: string | null };
}

export function useCompany(enabled = true) {
  return useQuery({
    queryKey: ["company"],
    queryFn: () => api<{ setup_required: boolean; company: Company | null }>("/company"),
    enabled,
    staleTime: 60_000,
  });
}
