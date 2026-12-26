import { zodResolver } from "@hookform/resolvers/zod";
import { KeyRound, Lock, ShieldCheck, Smartphone } from "lucide-react";
import { QRCodeSVG } from "qrcode.react";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Navigate, useLocation, useNavigate } from "react-router-dom";
import { z } from "zod";
import { Logo } from "../components/fiscal";
import { Alert, Button, Field, Input } from "../components/ui";
import { api, errMsg, type Session } from "../lib/api";
import { useAuth } from "../lib/auth";

const schema = z.object({
  email: z.string().email("Correo inválido"),
  password: z.string().min(1, "Requerido"),
});

type Step = { kind: "password" } | { kind: "mfa"; token: string } | { kind: "setup"; token: string; uri: string; secret: string };

export default function Login() {
  const { user, ready, setSession } = useAuth();
  const nav = useNavigate();
  const loc = useLocation() as { state?: { from?: string } };
  const [step, setStep] = useState<Step>({ kind: "password" });
  const [error, setError] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const { register, handleSubmit, formState } = useForm<z.infer<typeof schema>>({ resolver: zodResolver(schema) });

  if (ready && user) return <Navigate to={loc.state?.from ?? "/"} replace />;

  const finish = (s: Session) => {
    setSession(s);
    nav(loc.state?.from ?? "/", { replace: true });
  };

  const onPassword = handleSubmit(async (v) => {
    setError(null);
    setBusy(true);
    try {
      const r = await api<any>("/auth/token", { body: v });
      if (r.mfa_required) setStep({ kind: "mfa", token: r.mfa_token });
      else if (r.mfa_setup_required) setStep({ kind: "setup", token: r.mfa_token, uri: r.otpauth_uri, secret: r.secret });
      else finish(r);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setBusy(false);
    }
  });

  const onCode = async (e: React.FormEvent) => {
    e.preventDefault();
    if (step.kind === "password") return;
    setError(null);
    setBusy(true);
    try {
      const path = step.kind === "mfa" ? "/auth/mfa/verify" : "/auth/mfa/enroll";
      finish(await api<Session>(path, { body: { mfa_token: step.token, code } }));
    } catch (err) {
      setError(errMsg(err));
      setCode("");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="grid min-h-screen lg:grid-cols-[1.1fr_1fr]">
      <section className="relative hidden overflow-hidden bg-gradient-to-br from-brand-800 via-brand-700 to-brand-900 p-12 text-white lg:flex lg:flex-col lg:justify-between">
        <div className="absolute -right-24 -top-24 h-96 w-96 rounded-full bg-primary-500/20 blur-3xl" />
        <div className="absolute -bottom-32 -left-16 h-96 w-96 rounded-full bg-brand-500/30 blur-3xl" />
        <Logo light />
        <div className="relative max-w-lg">
          <h1 className="text-4xl font-extrabold leading-tight tracking-tight">Factura en segundos.<br />Cierra el mes en un clic.</h1>
          <p className="mt-4 text-lg text-brand-100">
            CFDI 4.0 con validación previa del SAT, timbrado seguro, autoservicio por QR para tus clientes y tu desglose mensual listo para el contador.
          </p>
          <ul className="mt-8 space-y-3 text-sm text-brand-50">
            {["Semáforo fiscal antes de timbrar", "CSD cifrado con AES-256-GCM", "Bitácora inmutable de cada operación"].map((t) => (
              <li key={t} className="flex items-center gap-3">
                <ShieldCheck className="h-5 w-5 text-primary-400" /> {t}
              </li>
            ))}
          </ul>
        </div>
        <p className="relative text-xs text-brand-200">Sistema interno · Acceso exclusivo para el equipo autorizado</p>
      </section>

      <section className="flex items-center justify-center px-6 py-12">
        <div className="w-full max-w-sm">
          <div className="mb-8 lg:hidden">
            <Logo />
          </div>
          {step.kind === "password" ? (
            <form onSubmit={onPassword} className="space-y-5" noValidate>
              <div>
                <h2 className="text-2xl font-bold tracking-tight">Inicia sesión</h2>
                <p className="mt-1 text-sm text-slate-500">Ingresa con tu cuenta del equipo.</p>
              </div>
              {error && <Alert tone="danger">{error}</Alert>}
              <Field label="Correo" error={formState.errors.email?.message}>
                <Input type="email" autoComplete="username" autoFocus placeholder="tu@empresa.mx" {...register("email")} invalid={!!formState.errors.email} />
              </Field>
              <Field label="Contraseña" error={formState.errors.password?.message}>
                <Input type="password" autoComplete="current-password" {...register("password")} invalid={!!formState.errors.password} />
              </Field>
              <Button type="submit" className="w-full" size="lg" loading={busy} icon={<Lock className="h-4 w-4" />}>
                Entrar
              </Button>
              <p className="text-center text-xs text-slate-500">
                ¿Eres cliente y quieres tu factura? <a href="/autofactura" className="font-semibold text-primary-700 hover:underline">Autofactúrate aquí</a>
              </p>
            </form>
          ) : (
            <form onSubmit={onCode} className="space-y-5">
              <div>
                <div className="mb-4 inline-flex rounded-2xl bg-brand-50 p-3 text-brand-700">
                  {step.kind === "mfa" ? <KeyRound className="h-6 w-6" /> : <Smartphone className="h-6 w-6" />}
                </div>
                <h2 className="text-2xl font-bold tracking-tight">{step.kind === "mfa" ? "Verificación en dos pasos" : "Activa tu verificación en dos pasos"}</h2>
                <p className="mt-1 text-sm text-slate-500">
                  {step.kind === "mfa"
                    ? "Escribe el código de 6 dígitos de tu app autenticadora."
                    : "Es obligatoria para administradores. Escanea el código con Google Authenticator, Microsoft Authenticator o 1Password."}
                </p>
              </div>
              {step.kind === "setup" && (
                <div className="flex flex-col items-center gap-3 rounded-2xl border border-slate-200 bg-white p-5">
                  <QRCodeSVG value={step.uri} size={180} fgColor="#4C1D95" />
                  <p className="text-center text-xs text-slate-500">
                    ¿No puedes escanear? Clave manual:
                    <br />
                    <span className="select-all font-mono text-sm font-semibold tracking-wider text-slate-800">{step.secret}</span>
                  </p>
                </div>
              )}
              {error && <Alert tone="danger">{error}</Alert>}
              <Input
                value={code}
                onChange={(e) => setCode(e.target.value.replace(/\D/g, "").slice(0, 6))}
                inputMode="numeric"
                autoComplete="one-time-code"
                autoFocus
                placeholder="000000"
                className="text-center font-mono text-2xl tracking-[0.5em]"
                aria-label="Código de verificación"
              />
              <Button type="submit" className="w-full" size="lg" loading={busy} disabled={code.length !== 6}>
                Verificar
              </Button>
              <button type="button" className="w-full text-sm text-slate-500 hover:text-slate-800" onClick={() => { setStep({ kind: "password" }); setError(null); }}>
                ← Volver
              </button>
            </form>
          )}
        </div>
      </section>
    </div>
  );
}
