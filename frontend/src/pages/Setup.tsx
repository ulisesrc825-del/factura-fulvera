import clsx from "clsx";
import { Building2, CheckCircle2, FileKey2 } from "lucide-react";
import { Navigate, useNavigate } from "react-router-dom";
import { CompanyForm, CsdForm } from "../components/CompanyForms";
import { Logo } from "../components/fiscal";
import { Card, Loading } from "../components/ui";
import { useAuth } from "../lib/auth";
import { useCompany } from "../lib/company";

/** Setup único: datos fiscales del emisor + CSD cifrado. Solo se repite al renovar el certificado. */
export default function Setup() {
  const { user, ready } = useAuth();
  const { data, isLoading } = useCompany(!!user);
  const nav = useNavigate();
  if (!ready || isLoading) return <Loading />;
  if (!user) return <Navigate to="/login" replace />;
  if (user.role !== "admin") return <Navigate to="/" replace />;
  const company = data?.company ?? null;
  const step = !company ? 1 : !company.csd.loaded ? 2 : 3;
  if (step === 3) return <Navigate to="/" replace />;

  const steps = [
    { n: 1, label: "Datos fiscales", icon: Building2 },
    { n: 2, label: "Sello digital (CSD)", icon: FileKey2 },
  ];
  return (
    <div className="min-h-screen bg-gradient-to-b from-brand-50 to-surface px-4 py-10">
      <div className="mx-auto max-w-3xl">
        <div className="mb-8 flex items-center justify-between">
          <Logo />
          <span className="text-sm text-slate-500">Configuración inicial</span>
        </div>
        <h1 className="text-3xl font-extrabold tracking-tight">Bienvenido. Configuremos tu emisor.</h1>
        <p className="mt-2 text-slate-600">Este paso se hace una sola vez. Después solo se repite cuando renueves tu certificado ante el SAT.</p>
        <ol className="my-8 flex gap-3">
          {steps.map((s) => (
            <li
              key={s.n}
              className={clsx(
                "flex flex-1 items-center gap-3 rounded-2xl border px-4 py-3 text-sm font-semibold",
                step === s.n ? "border-brand-200 bg-white text-brand-700 shadow-card" : step > s.n ? "border-success-100 bg-success-50 text-success-700" : "border-slate-200 text-slate-400",
              )}
            >
              {step > s.n ? <CheckCircle2 className="h-5 w-5" /> : <s.icon className="h-5 w-5" />}
              {s.n}. {s.label}
            </li>
          ))}
        </ol>
        <Card className="p-6">
          {step === 1 ? <CompanyForm company={company} /> : <CsdForm company={company} onSaved={() => nav("/")} />}
        </Card>
      </div>
    </div>
  );
}
