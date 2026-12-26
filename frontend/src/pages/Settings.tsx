import { Building2, FileKey2, UserCircle2 } from "lucide-react";
import { useState } from "react";
import { CompanyForm, CsdForm } from "../components/CompanyForms";
import { Alert, Button, Card, CardHeader, Field, Input, Loading, PageHeader, Tabs, useToast } from "../components/ui";
import { api, errMsg, type Session } from "../lib/api";
import { ROLE_LABEL, useAuth } from "../lib/auth";
import { useCompany } from "../lib/company";

export default function Settings() {
  const { can, user } = useAuth();
  const { data, isLoading } = useCompany();
  const [tab, setTab] = useState<"empresa" | "csd" | "cuenta">(can("admin") ? "empresa" : "cuenta");
  if (isLoading) return <Loading />;
  return (
    <>
      <PageHeader title="Configuración" subtitle="Perfil fiscal único del emisor, certificado y tu cuenta" />
      {user?.must_change_password && <div className="mb-4"><Alert tone="warning" title="Cambia tu contraseña temporal">Por seguridad, define una contraseña propia.</Alert></div>}
      <div className="mb-6">
        <Tabs value={tab} onChange={setTab} items={[
          { value: "empresa", label: <span className="flex items-center gap-2"><Building2 className="h-4 w-4" /> Empresa</span> },
          ...(can("admin") ? [{ value: "csd" as const, label: <span className="flex items-center gap-2"><FileKey2 className="h-4 w-4" /> Certificado CSD</span> }] : []),
          { value: "cuenta", label: <span className="flex items-center gap-2"><UserCircle2 className="h-4 w-4" /> Mi cuenta</span> },
        ]} />
      </div>
      <Card className="max-w-3xl">
        {tab === "empresa" && (
          <>
            <CardHeader title="Datos fiscales del emisor" subtitle={can("admin") ? "Cada cambio queda registrado en auditoría" : "Solo lectura"} />
            <div className="p-5"><CompanyForm company={data?.company ?? null} readOnly={!can("admin")} /></div>
          </>
        )}
        {tab === "csd" && (
          <>
            <CardHeader title="Certificado de Sello Digital" subtitle="Renovación anual ante el SAT" />
            <div className="p-5"><CsdForm company={data?.company ?? null} /></div>
          </>
        )}
        {tab === "cuenta" && <Account />}
      </Card>
    </>
  );
}

function Account() {
  const { user, setSession } = useAuth();
  const toast = useToast();
  const [cur, setCur] = useState("");
  const [pw, setPw] = useState("");
  const [pw2, setPw2] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  return (
    <>
      <CardHeader title={user?.full_name} subtitle={`${user?.email} · ${user ? ROLE_LABEL[user.role] : ""} · MFA ${user?.totp_enabled ? "activo" : "no activo"}`} />
      <form className="grid max-w-md gap-4 p-5" onSubmit={async (e) => {
        e.preventDefault();
        if (pw !== pw2) return setErr("Las contraseñas no coinciden");
        setBusy(true); setErr(null);
        try {
          setSession(await api<Session>("/auth/change-password", { body: { current_password: cur, new_password: pw } }));
          setCur(""); setPw(""); setPw2("");
          toast("success", "Contraseña actualizada. Se cerraron tus otras sesiones.");
        } catch (e2) { setErr(errMsg(e2)); } finally { setBusy(false); }
      }}>
        {err && <Alert tone="danger">{err}</Alert>}
        <Field label="Contraseña actual"><Input type="password" value={cur} onChange={(e) => setCur(e.target.value)} autoComplete="current-password" /></Field>
        <Field label="Nueva contraseña" hint="Mínimo 10 caracteres, con letras y números"><Input type="password" value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="new-password" /></Field>
        <Field label="Confirmar nueva contraseña"><Input type="password" value={pw2} onChange={(e) => setPw2(e.target.value)} autoComplete="new-password" /></Field>
        <div><Button type="submit" loading={busy}>Cambiar contraseña</Button></div>
      </form>
    </>
  );
}
