import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import React, { lazy, Suspense } from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router-dom";
import Layout from "./components/Layout";
import { Loading, ToastProvider } from "./components/ui";
import { ApiError } from "./lib/api";
import { AuthProvider, useAuth } from "./lib/auth";
import { useCompany } from "./lib/company";
import "./index.css";

const Login = lazy(() => import("./pages/Login"));
const Setup = lazy(() => import("./pages/Setup"));
const Dashboard = lazy(() => import("./pages/Dashboard"));
const Invoices = lazy(() => import("./pages/Invoices"));
const InvoiceWizard = lazy(() => import("./pages/InvoiceWizard"));
const InvoiceDetail = lazy(() => import("./pages/InvoiceDetail"));
const Customers = lazy(() => import("./pages/Customers"));
const Products = lazy(() => import("./pages/Products"));
const SelfService = lazy(() => import("./pages/SelfService"));
const Reports = lazy(() => import("./pages/Reports"));
const Audit = lazy(() => import("./pages/Audit"));
const Users = lazy(() => import("./pages/Users"));
const Settings = lazy(() => import("./pages/Settings"));
const AutoFactura = lazy(() => import("./pages/public/AutoFactura"));
const PublicInvoice = lazy(() => import("./pages/public/PublicInvoice"));

const qc = new QueryClient({
  defaultOptions: {
    queries: {
      retry: (n, e) => !(e instanceof ApiError && [401, 403, 404].includes(e.status)) && n < 2,
      refetchOnWindowFocus: false,
    },
  },
});

function Protected() {
  const { user, ready } = useAuth();
  const loc = useLocation();
  const company = useCompany(!!user);
  if (!ready) return <Loading label="Iniciando sesión segura…" />;
  if (!user) return <Navigate to="/login" state={{ from: loc.pathname }} replace />;
  if (company.data?.setup_required && user.role === "admin" && loc.pathname !== "/setup") return <Navigate to="/setup" replace />;
  return <Layout />;
}

function App() {
  return (
    <Suspense fallback={<Loading />}>
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route path="/autofactura" element={<AutoFactura />} />
        <Route path="/autofactura/:token" element={<AutoFactura />} />
        <Route path="/c/:token" element={<PublicInvoice />} />
        <Route path="/setup" element={<Setup />} />
        <Route element={<Protected />}>
          <Route index element={<Dashboard />} />
          <Route path="facturas" element={<Invoices />} />
          <Route path="facturas/nueva" element={<InvoiceWizard />} />
          <Route path="facturas/:id" element={<InvoiceDetail />} />
          <Route path="facturas/:id/editar" element={<InvoiceWizard />} />
          <Route path="autoservicio" element={<SelfService />} />
          <Route path="clientes" element={<Customers />} />
          <Route path="productos" element={<Products />} />
          <Route path="reportes" element={<Reports />} />
          <Route path="auditoria" element={<Audit />} />
          <Route path="usuarios" element={<Users />} />
          <Route path="configuracion" element={<Settings />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Suspense>
  );
}

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <QueryClientProvider client={qc}>
      <BrowserRouter>
        <ToastProvider>
          <AuthProvider>
            <App />
          </AuthProvider>
        </ToastProvider>
      </BrowserRouter>
    </QueryClientProvider>
  </React.StrictMode>,
);
