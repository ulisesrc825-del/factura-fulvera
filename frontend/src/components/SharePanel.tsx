import { useMutation } from "@tanstack/react-query";
import { Copy, Download, FileCode2, Mail, MessageCircle } from "lucide-react";
import { useState } from "react";
import { api, errMsg } from "../lib/api";
import { money } from "../lib/format";
import { Button, Input, useToast } from "./ui";

/** Entrega del CFDI: descarga con URL firmada (≤10 min), correo, WhatsApp o enlace al portal. */
export function SharePanel({ invoice }: { invoice: any }) {
  const toast = useToast();
  const [email, setEmail] = useState(invoice.receiver_email ?? "");
  const portal = `${window.location.origin}/c/${invoice.public_token}`;

  const open = async (kind: "xml_url" | "pdf_url" | "ack_url") => {
    try {
      const links = await api<any>(`/invoices/${invoice.id}/files`);
      window.location.href = links[kind];
    } catch (e) {
      toast("danger", errMsg(e));
    }
  };
  const send = useMutation({
    mutationFn: () => api(`/invoices/${invoice.id}/send-email`, { body: { to: email } }),
    onSuccess: () => toast("success", `Enviando a ${email}`),
    onError: (e) => toast("danger", errMsg(e)),
  });
  const wa = `https://wa.me/?text=${encodeURIComponent(
    `Hola, aquí está tu factura ${invoice.series ?? ""}${invoice.folio ?? ""} por ${money(invoice.total)}.\nDescárgala (PDF y XML): ${portal}`,
  )}`;

  return (
    <div className="space-y-4">
      <div className="grid gap-2 sm:grid-cols-2">
        <Button variant="secondary" icon={<Download className="h-4 w-4" />} onClick={() => open("pdf_url")}>Descargar PDF</Button>
        <Button variant="secondary" icon={<FileCode2 className="h-4 w-4" />} onClick={() => open("xml_url")}>Descargar XML</Button>
        {invoice.has_cancel_ack && (
          <Button variant="secondary" icon={<FileCode2 className="h-4 w-4" />} onClick={() => open("ack_url")} className="sm:col-span-2">Acuse de cancelación</Button>
        )}
      </div>
      <form
        className="flex gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          send.mutate();
        }}
      >
        <Input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="correo@cliente.com" aria-label="Correo del cliente" />
        <Button type="submit" loading={send.isPending} icon={<Mail className="h-4 w-4" />}>Enviar</Button>
      </form>
      <div className="grid gap-2 sm:grid-cols-2">
        <a href={wa} target="_blank" rel="noreferrer">
          <Button variant="secondary" className="w-full" icon={<MessageCircle className="h-4 w-4 text-success-700" />}>WhatsApp</Button>
        </a>
        <Button
          variant="secondary"
          icon={<Copy className="h-4 w-4" />}
          onClick={async () => {
            await navigator.clipboard.writeText(portal);
            toast("success", "Enlace del portal copiado");
          }}
        >
          Copiar enlace
        </Button>
      </div>
      <p className="text-xs text-slate-500">Las descargas usan URLs firmadas que expiran en 10 minutos. El enlace del portal genera nuevas cada vez.</p>
    </div>
  );
}
