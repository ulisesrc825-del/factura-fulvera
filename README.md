# Fulvera · Facturación CFDI 4.0 (single-tenant)

Sistema propio para emitir, timbrar, cancelar y conciliar CFDI 4.0 de **una sola empresa**: sin registro público, sin `business_id` y sin RLS. Está construido sobre el documento de [documentacion/](documentacion/).

| Capa | Tecnología |
|---|---|
| Frontend | React 18 + Vite + TypeScript, Tailwind (tokens Fulvera), React Hook Form + Zod, TanStack Query |
| Backend | FastAPI (Python 3.11+), Pydantic v2, motor fiscal con `decimal.Decimal` |
| Datos | PostgreSQL 15+ (`numeric(18,6)`), SQLAlchemy 2.0 async (asyncpg) y migraciones Alembic |
| Asíncrono | Celery + Redis (timbrado, cancelación, correo) con `Idempotency-Key` |
| Archivos | Bucket S3 privado (R2 / S3 / MinIO) con URLs firmadas de 10 min como máximo |
| Seguridad | Argon2id, JWT HS256 de 20 min con refresh en cookie httpOnly, TOTP obligatorio para admin, CSD cifrado con AES-256-GCM y audit log append-only encadenado con SHA-256 |

---

## 1. Arranque rápido (desarrollo en Windows)

Requisitos: Python 3.11+ y Node 18+. Para instalar todo en una máquina nueva (o pedírselo a una IA) ve a [requirements/](requirements/README.md).

```bat
iniciar.bat
```

El script crea el entorno, aplica las migraciones, carga los datos demo y abre `http://localhost:5173`. En desarrollo usa SQLite, la cola *inline*, el disco local y el **PAC sandbox**, así que no hace falta Docker.

**Usuarios demo**

| Rol | Correo | Contraseña |
|---|---|---|
| admin (con MFA) | admin@fulvera.mx | Fulvera2025! |
| operativo | operativo@fulvera.mx | Operativo2025! |
| contador | contador@fulvera.mx | Contador2025! |

Para el código TOTP del admin, agrega el secreto `JBSWY3DPEHPK3PXPFULVERA2DEMO2345` a tu app autenticadora, o ejecuta:

```bash
cd backend && .venv\Scripts\python -m app.cli totp admin@fulvera.mx
```

> El emisor demo (`EKU9003173C9`) usa un **CSD autofirmado de prueba**. Solo funciona con `PAC_PROVIDER=sandbox`.

### Escenarios para probar en el sandbox
- **Factura feliz:** cualquier receptor válido. Timbra en 1–2 s y genera el PDF con QR SAT y el XML.
- **Rechazo del PAC:** usa un nombre de receptor que contenga `RECHAZO`. El comprobante queda en `REJECTED` con el código `CFDI40145` y se puede corregir.
- **Semáforo rojo:** pon un RFC inválido o combina el régimen 612 con el uso D01 en una persona moral.
- **Cancelación:** pasa por `CANCEL_PENDING` y queda `CANCELLED` en unos segundos, con su acuse.
- **Autoservicio:** en *Autoservicio QR* crea un ticket y abre su enlace. También puedes entrar a `/autofactura` con el código y el total.

### Manual (sin `iniciar.bat`)
```bash
cd backend
python -m venv .venv && .venv\Scripts\pip install -r ../requirements/backend-dev.txt
.venv\Scripts\python -m app.cli init-db
.venv\Scripts\python -m app.cli seed-demo
.venv\Scripts\python -m uvicorn app.main:app --reload --port 8000

cd ../frontend && npm ci && npm run dev
```
Si existe `frontend/dist` (`npm run build`), el backend también sirve el sitio completo en `http://localhost:8000`.

---

## 2. Producción (Docker Compose)

```bash
cp .env.example .env          # rellena JWT_SECRET, MASTER_KEY_B64, POSTGRES_PASSWORD, S3_*, PAC_*, SMTP_*
docker compose up -d --build  # db, redis, minio, api, worker (Celery), web (Nginx)
docker compose exec api python -m app.cli create-admin admin@tuempresa.mx "Nombre del Admin"
```

1. Coloca un proxy con **TLS 1.3** (Caddy, Traefik o Cloudflare) delante del servicio `web`.
2. Entra como admin. El sistema te pide activar el MFA y luego te lleva al **Setup único**: datos fiscales y carga del CSD (`.cer`, `.key` y contraseña).
3. Carga el catálogo SAT de códigos postales para validar el CP contra el catálogo y no solo por formato:
   ```bash
   docker compose exec api python -m app.cli load-postal-codes /data/c_CodigoPostal.csv   # columnas: codigo,estado
   ```
4. En lugar de MinIO puedes usar Cloudflare R2 o AWS S3: cambia `S3_ENDPOINT_URL` y `S3_PUBLIC_ENDPOINT_URL`.

### PAC real
- `PAC_PROVIDER=sw` activa el adaptador REST de **SW Sapien** ([backend/app/pac/sw.py](backend/app/pac/sw.py)). Antes de producción **verifica sus rutas y formatos contra la documentación vigente del PAC** y prueba en su ambiente de pruebas.
- Para usar otro PAC, implementa la interfaz `PACClient` de [backend/app/pac/base.py](backend/app/pac/base.py) con `stamp`, `cancel` y `cancel_status`, y regístrala en `pac/__init__.py`.
- Webhook del PAC: `POST /api/webhooks/pac`, con firma `X-PAC-Signature` (HMAC-SHA256 del cuerpo con `PAC_WEBHOOK_SECRET`) y `X-PAC-Timestamp`.

---

## 3. Flujo operativo

```
Setup único (company_profile + CSD cifrado)
   ├─ Panel interno ─────────┐
   └─ Autoservicio QR/enlace ┴─> DRAFT ─> Preflight (semáforo) ─> VALIDATED
          VALIDATED ─(Idempotency-Key)─> STAMPING_PENDING ─> Worker: descifra CSD en memoria, sella y envía al PAC
                 ├─> STAMPED: XML+PDF en bucket privado, snapshot congelado, audit_log, correo/WhatsApp/URL firmada
                 └─> REJECTED: código y mensaje literal del PAC; se corrige el borrador sin perder datos
          STAMPED ─(motivo 01–04)─> CANCEL_PENDING ─> CANCELLED (acuse)
Tablero mensual SAT: IVA trasladado vs notas de crédito, pagos PPD, cancelaciones, "Vista Contador" y ZIP (XML + CSV)
```

**Semáforo:** Coral `#F43F5E` bloquea. Ámbar `#F59E0B` advierte y pide confirmación manual. Verde `#10B981` indica que el comprobante está listo.

El preflight revisa:
- sintaxis y fecha del RFC, RFC genérico y factura global;
- régimen contra tipo de persona, y uso CFDI contra régimen;
- CP del receptor;
- relación PUE/PPD con la forma 99;
- claves SAT, objeto de impuesto y tasas;
- descuentos;
- montos elevados y efectivo mayor a $2,000;
- vigencia del CSD;
- relaciones de nota de crédito.

**Inmutabilidad:** los triggers de base de datos impiden modificar los campos fiscales y los conceptos de los CFDI `STAMPED`, `CANCEL_PENDING` o `CANCELLED`, y bloquean `UPDATE`/`DELETE` en `audit_log`. Para corregir hay tres caminos: **Sustituir** (relación 04 y luego cancelar con motivo 01), **Nota de crédito** (relación 01) o **Duplicar**.

**Funciones adicionales al documento:**
- complemento de pagos 2.0 para facturas PPD, con saldo insoluto y parcialidades;
- factura global a público en general;
- regeneración del PDF con la marca "CANCELADO";
- encadenamiento por hash del audit log, con verificación desde la UI;
- bloqueo por intentos fallidos de inicio de sesión;
- limitador de solicitudes en los endpoints públicos;
- portal del cliente `/c/{token}`, que genera URLs firmadas nuevas en cada descarga.

### Roles
| | admin | operativo | contador |
|---|:-:|:-:|:-:|
| Emitir, editar y timbrar | ✔ | ✔ | — |
| Cancelar ante el SAT | ✔ | — | — |
| Productos (alta/edición) | ✔ | solo lectura | solo lectura |
| Reportes y ZIP mensual | ✔ | ver | ✔ |
| CSD, perfil fiscal, usuarios, auditoría | ✔ | — | — |

---

## 4. Estructura

```
backend/
  app/fiscal/      calculator (Decimal), preflight, cfdi_xml (cadena original + sello), pdf, catálogos, state_machine
  app/pac/         base (interfaz), sandbox (simulador que verifica el sello), sw (SW Sapien)
  app/services/    invoices (flujo), reports (cierre SAT), audit, storage, notify, queue
  app/api/         routers REST (auth, admin, catálogos, facturas, autoservicio/público, operación)
  app/worker.py    Celery
  alembic/         migración inicial + triggers de integridad
  tests/           unitarias + flujo de extremo a extremo
frontend/src/
  pages/           Login, Setup, Dashboard, Invoices, InvoiceWizard (3 pasos), InvoiceDetail, Customers, Products,
                   SelfService, Reports, Audit, Users, Settings, public/AutoFactura, public/PublicInvoice
  components/      UI kit, semáforo, layout, gráficas, panel de entrega
```

## 5. Pruebas
```bash
cd backend && .venv\Scripts\python -m pytest -q
```
La prueba de extremo a extremo cubre:
- login con MFA;
- RBAC;
- preflight rojo, ámbar y verde;
- timbrado idempotente con verificación criptográfica del sello;
- rechazo del PAC;
- triggers de inmutabilidad;
- PPD con complemento de pago;
- nota de crédito y cancelación con acuse;
- autoservicio;
- reporte mensual y ZIP;
- verificación de la cadena de auditoría.

## 6. Pendientes antes de facturar en producción
- Probar el adaptador del PAC elegido en su sandbox con el **CSD de pruebas oficial del SAT** y después con tu CSD real.
- Ejecutar la migración y la suite contra PostgreSQL. Los triggers PL/pgSQL están en la migración, pero en desarrollo se validó con SQLite.
- Cargar el catálogo completo `c_CodigoPostal`. El catálogo `c_ClaveProdServ` acepta cualquier clave de 8 dígitos y advierte en ámbar si no está en la lista sugerida.
- Dar de alta tu proveedor de correo (SMTP) y tu dominio con TLS.
