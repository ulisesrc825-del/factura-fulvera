import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { KeyRound, Plus, ShieldCheck, UserCog } from "lucide-react";
import { useState } from "react";
import { Navigate } from "react-router-dom";
import { Alert, Badge, Button, Card, Field, Input, Loading, Modal, PageHeader, Select, useToast } from "../components/ui";
import { api, errMsg } from "../lib/api";
import { ROLE_LABEL, useAuth } from "../lib/auth";
import { dateTime } from "../lib/format";

const ROLE_HELP = {
  admin: "Acceso total, parametrización fiscal, CSD, auditoría y usuarios. MFA obligatorio.",
  operativo: "Emite comprobantes, edita borradores, consulta catálogo y envía facturas.",
  contador: "Lectura general, conciliación, descarga de XML/PDF y paquetes mensuales.",
};

export default function Users() {
  const { can, user: me } = useAuth();
  const qc = useQueryClient();
  const toast = useToast();
  const [edit, setEdit] = useState<any | null>(null);
  const { data, isLoading } = useQuery({ queryKey: ["users"], queryFn: () => api<any[]>("/users"), enabled: can("admin") });
  const resetMfa = useMutation({
    mutationFn: (id: number) => api(`/users/${id}/reset-mfa`, { method: "POST" }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["users"] }); toast("success", "MFA reiniciado: se pedirá de nuevo al iniciar sesión"); },
  });
  if (!can("admin")) return <Navigate to="/" replace />;
  return (
    <>
      <PageHeader title="Usuarios del equipo" subtitle="Sin registro público: solo el administrador da de alta cuentas" actions={<Button icon={<Plus className="h-4 w-4" />} onClick={() => setEdit({})}>Nuevo usuario</Button>} />
      <div className="mb-6 grid gap-4 md:grid-cols-3">
        {(Object.keys(ROLE_HELP) as (keyof typeof ROLE_HELP)[]).map((r) => (
          <Card key={r} className="p-5"><p className="font-semibold text-brand-700">{ROLE_LABEL[r]}</p><p className="mt-1 text-sm text-slate-500">{ROLE_HELP[r]}</p></Card>
        ))}
      </div>
      <Card>
        {isLoading ? <Loading /> : (
          <div className="overflow-x-auto">
            <table className="table-clean">
              <thead><tr><th>Nombre</th><th>Rol</th><th>MFA</th><th>Último acceso</th><th>Estado</th><th /></tr></thead>
              <tbody>
                {data?.map((u) => (
                  <tr key={u.id}>
                    <td><p className="font-medium text-slate-800">{u.full_name}</p><p className="text-xs text-slate-500">{u.email}</p></td>
                    <td><Badge tone={u.role === "admin" ? "violet" : u.role === "contador" ? "cyan" : "slate"}>{ROLE_LABEL[u.role as "admin"]}</Badge></td>
                    <td>{u.totp_enabled ? <Badge tone="green"><ShieldCheck className="h-3 w-3" /> Activo</Badge> : <Badge>—</Badge>}</td>
                    <td className="text-slate-500">{dateTime(u.last_login_at)}</td>
                    <td>{u.is_active ? <Badge tone="green">Activo</Badge> : <Badge tone="red">Inactivo</Badge>}</td>
                    <td className="num whitespace-nowrap">
                      {u.totp_enabled && u.id !== me?.id && <Button size="sm" variant="ghost" onClick={() => resetMfa.mutate(u.id)} title="Reiniciar MFA"><KeyRound className="h-4 w-4" /></Button>}
                      <Button size="sm" variant="ghost" onClick={() => setEdit(u)} aria-label="Editar"><UserCog className="h-4 w-4" /></Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      {edit && <UserModal user={edit} onClose={() => setEdit(null)} />}
    </>
  );
}

function UserModal({ user, onClose }: { user: any; onClose: () => void }) {
  const qc = useQueryClient();
  const toast = useToast();
  const [v, setV] = useState({ email: user.email ?? "", full_name: user.full_name ?? "", role: user.role ?? "operativo", password: "", is_active: user.is_active ?? true });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true); setError(null);
    try {
      if (user.id) await api(`/users/${user.id}`, { method: "PATCH", body: { full_name: v.full_name, role: v.role, is_active: v.is_active, ...(v.password ? { password: v.password } : {}) } });
      else await api("/users", { body: { email: v.email, full_name: v.full_name, role: v.role, password: v.password } });
      qc.invalidateQueries({ queryKey: ["users"] });
      toast("success", "Usuario guardado");
      onClose();
    } catch (e) { setError(errMsg(e)); } finally { setBusy(false); }
  };
  return (
    <Modal open onClose={onClose} title={user.id ? "Editar usuario" : "Nuevo usuario"} footer={<><Button variant="secondary" onClick={onClose}>Cancelar</Button><Button loading={busy} onClick={save}>Guardar</Button></>}>
      <div className="space-y-4">
        {error && <Alert tone="danger">{error}</Alert>}
        <Field label="Correo"><Input type="email" value={v.email} disabled={!!user.id} onChange={(e) => setV({ ...v, email: e.target.value })} /></Field>
        <Field label="Nombre completo"><Input value={v.full_name} onChange={(e) => setV({ ...v, full_name: e.target.value })} /></Field>
        <Field label="Rol" hint={ROLE_HELP[v.role as keyof typeof ROLE_HELP]}>
          <Select value={v.role} onChange={(e) => setV({ ...v, role: e.target.value })}>
            <option value="operativo">Operativo</option><option value="contador">Contador</option><option value="admin">Administrador</option>
          </Select>
        </Field>
        <Field label={user.id ? "Nueva contraseña temporal (opcional)" : "Contraseña temporal"} hint="Mínimo 10 caracteres con letras y números. Se pedirá cambiarla.">
          <Input type="password" value={v.password} onChange={(e) => setV({ ...v, password: e.target.value })} autoComplete="new-password" />
        </Field>
        {user.id && (
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={v.is_active} onChange={(e) => setV({ ...v, is_active: e.target.checked })} className="h-4 w-4 rounded" /> Cuenta activa</label>
        )}
      </div>
    </Modal>
  );
}
