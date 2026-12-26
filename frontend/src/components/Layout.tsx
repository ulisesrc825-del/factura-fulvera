import clsx from "clsx";
import {
  BarChart3,
  FilePlus2,
  FileText,
  LayoutDashboard,
  LogOut,
  Menu,
  Package,
  QrCode,
  ScrollText,
  Settings,
  ShieldCheck,
  Users,
  UserSquare2,
  X,
} from "lucide-react";
import { useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { ROLE_LABEL, useAuth } from "../lib/auth";
import type { User } from "../lib/api";
import { Logo } from "./fiscal";

const NAV: { to: string; label: string; icon: any; roles: User["role"][] }[] = [
  { to: "/", label: "Inicio", icon: LayoutDashboard, roles: ["admin", "operativo", "contador"] },
  { to: "/facturas/nueva", label: "Nueva factura", icon: FilePlus2, roles: ["admin", "operativo"] },
  { to: "/facturas", label: "Comprobantes", icon: FileText, roles: ["admin", "operativo", "contador"] },
  { to: "/autoservicio", label: "Autoservicio QR", icon: QrCode, roles: ["admin", "operativo"] },
  { to: "/clientes", label: "Clientes", icon: UserSquare2, roles: ["admin", "operativo", "contador"] },
  { to: "/productos", label: "Productos", icon: Package, roles: ["admin", "operativo", "contador"] },
  { to: "/reportes", label: "Cierre mensual SAT", icon: BarChart3, roles: ["admin", "operativo", "contador"] },
  { to: "/auditoria", label: "Auditoría", icon: ScrollText, roles: ["admin"] },
  { to: "/usuarios", label: "Usuarios", icon: Users, roles: ["admin"] },
  { to: "/configuracion", label: "Configuración", icon: Settings, roles: ["admin", "operativo", "contador"] },
];

export default function Layout() {
  const { user, logout } = useAuth();
  const [open, setOpen] = useState(false);
  const nav = useNavigate();
  if (!user) return null;

  const links = NAV.filter((n) => n.roles.includes(user.role));
  const sidebar = (
    <div className="flex h-full flex-col bg-gradient-to-b from-brand-800 via-brand-700 to-brand-900 text-white">
      <div className="px-5 py-6">
        <Logo light />
      </div>
      <nav className="flex-1 space-y-1 overflow-y-auto px-3">
        {links.map((n) => (
          <NavLink
            key={n.to}
            to={n.to}
            end={n.to === "/" || n.to === "/facturas"}
            onClick={() => setOpen(false)}
            className={({ isActive }) =>
              clsx(
                "flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition",
                isActive ? "bg-white/15 text-white shadow-inner" : "text-brand-100 hover:bg-white/10 hover:text-white",
              )
            }
          >
            <n.icon className="h-[18px] w-[18px]" />
            {n.label}
          </NavLink>
        ))}
      </nav>
      <div className="m-3 rounded-2xl bg-white/10 p-3">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-full bg-primary-500 text-sm font-bold">
            {user.full_name.slice(0, 1).toUpperCase()}
          </div>
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-semibold">{user.full_name}</p>
            <p className="flex items-center gap-1 text-xs text-brand-100">
              {user.role === "admin" && <ShieldCheck className="h-3 w-3" />} {ROLE_LABEL[user.role]}
            </p>
          </div>
          <button
            onClick={async () => {
              await logout();
              nav("/login");
            }}
            className="rounded-lg p-2 text-brand-100 hover:bg-white/10 hover:text-white"
            title="Cerrar sesión"
            aria-label="Cerrar sesión"
          >
            <LogOut className="h-4 w-4" />
          </button>
        </div>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen lg:pl-64">
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-64 lg:block">{sidebar}</aside>
      {open && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-slate-900/50" onClick={() => setOpen(false)} />
          <div className="absolute inset-y-0 left-0 w-72 animate-fade-in">{sidebar}</div>
          <button className="absolute right-4 top-4 rounded-lg bg-white p-2" onClick={() => setOpen(false)} aria-label="Cerrar menú">
            <X className="h-5 w-5" />
          </button>
        </div>
      )}
      <header className="sticky top-0 z-20 flex items-center justify-between border-b border-slate-200 bg-white/90 px-4 py-3 backdrop-blur lg:hidden">
        <button onClick={() => setOpen(true)} className="rounded-lg p-2 hover:bg-slate-100" aria-label="Abrir menú">
          <Menu className="h-5 w-5" />
        </button>
        <Logo />
        <span className="w-9" />
      </header>
      <main className="mx-auto max-w-7xl px-4 py-6 sm:px-6 lg:px-8 lg:py-8">
        <Outlet />
      </main>
    </div>
  );
}
