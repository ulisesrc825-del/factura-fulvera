"""Triggers de integridad a nivel motor relacional.

- audit_log: append-only (bloquea UPDATE / DELETE / TRUNCATE).
- invoices: los CFDI en STAMPED / CANCEL_PENDING / CANCELLED no pueden alterar datos fiscales
  ni eliminarse. Solo se permiten transiciones de estado y campos de cancelación/saldo.
- invoice_items: bloqueados si el comprobante padre ya fue timbrado.
"""
from __future__ import annotations

from sqlalchemy import text

LOCKED = "('STAMPED','CANCEL_PENDING','CANCELLED')"
FISCAL_COLS = [
    "cfdi_type", "series", "folio", "receiver_rfc", "receiver_name", "receiver_zip", "receiver_regime",
    "cfdi_use", "payment_form", "payment_method", "currency", "subtotal", "discount", "total_transferred",
    "total_withheld", "total", "uuid", "issued_at", "stamped_at", "xml_key", "snapshot", "related_uuids",
    "related_type", "payment_data",
]

PG = [
    """
    CREATE OR REPLACE FUNCTION fv_audit_log_append_only() RETURNS trigger AS $$
    BEGIN
      RAISE EXCEPTION 'audit_log es append-only: % no permitido', TG_OP;
    END; $$ LANGUAGE plpgsql;
    """,
    "DROP TRIGGER IF EXISTS trg_audit_log_no_mutation ON audit_log;",
    """CREATE TRIGGER trg_audit_log_no_mutation BEFORE UPDATE OR DELETE ON audit_log
       FOR EACH ROW EXECUTE FUNCTION fv_audit_log_append_only();""",
    "DROP TRIGGER IF EXISTS trg_audit_log_no_truncate ON audit_log;",
    """CREATE TRIGGER trg_audit_log_no_truncate BEFORE TRUNCATE ON audit_log
       FOR EACH STATEMENT EXECUTE FUNCTION fv_audit_log_append_only();""",
    f"""
    CREATE OR REPLACE FUNCTION fv_invoices_immutable() RETURNS trigger AS $$
    BEGIN
      IF TG_OP = 'DELETE' THEN
        IF OLD.status IN {LOCKED} THEN
          RAISE EXCEPTION 'CFDI % timbrado: no puede eliminarse', OLD.uuid;
        END IF;
        RETURN OLD;
      END IF;
      IF OLD.status IN {LOCKED} AND (
        {" OR ".join(f"NEW.{c} IS DISTINCT FROM OLD.{c}" for c in FISCAL_COLS)}
      ) THEN
        RAISE EXCEPTION 'CFDI % es inmutable: emite un nuevo comprobante relacionado', OLD.uuid;
      END IF;
      RETURN NEW;
    END; $$ LANGUAGE plpgsql;
    """,
    "DROP TRIGGER IF EXISTS trg_invoices_immutable ON invoices;",
    """CREATE TRIGGER trg_invoices_immutable BEFORE UPDATE OR DELETE ON invoices
       FOR EACH ROW EXECUTE FUNCTION fv_invoices_immutable();""",
    f"""
    CREATE OR REPLACE FUNCTION fv_items_immutable() RETURNS trigger AS $$
    DECLARE st text;
    BEGIN
      SELECT status INTO st FROM invoices WHERE id = COALESCE(NEW.invoice_id, OLD.invoice_id);
      IF st IN {LOCKED} THEN
        RAISE EXCEPTION 'Conceptos de un CFDI timbrado son inmutables';
      END IF;
      IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
      RETURN NEW;
    END; $$ LANGUAGE plpgsql;
    """,
    "DROP TRIGGER IF EXISTS trg_items_immutable ON invoice_items;",
    """CREATE TRIGGER trg_items_immutable BEFORE INSERT OR UPDATE OR DELETE ON invoice_items
       FOR EACH ROW EXECUTE FUNCTION fv_items_immutable();""",
]

_sqlite_changed = " OR ".join(f"NEW.{c} IS NOT OLD.{c}" for c in FISCAL_COLS)
SQLITE = [
    "DROP TRIGGER IF EXISTS trg_audit_log_no_update;",
    """CREATE TRIGGER trg_audit_log_no_update BEFORE UPDATE ON audit_log
       BEGIN SELECT RAISE(ABORT, 'audit_log es append-only'); END;""",
    "DROP TRIGGER IF EXISTS trg_audit_log_no_delete;",
    """CREATE TRIGGER trg_audit_log_no_delete BEFORE DELETE ON audit_log
       BEGIN SELECT RAISE(ABORT, 'audit_log es append-only'); END;""",
    "DROP TRIGGER IF EXISTS trg_invoices_immutable_upd;",
    f"""CREATE TRIGGER trg_invoices_immutable_upd BEFORE UPDATE ON invoices
       WHEN OLD.status IN {LOCKED} AND ({_sqlite_changed})
       BEGIN SELECT RAISE(ABORT, 'CFDI timbrado es inmutable'); END;""",
    "DROP TRIGGER IF EXISTS trg_invoices_immutable_del;",
    f"""CREATE TRIGGER trg_invoices_immutable_del BEFORE DELETE ON invoices
       WHEN OLD.status IN {LOCKED}
       BEGIN SELECT RAISE(ABORT, 'CFDI timbrado no puede eliminarse'); END;""",
    "DROP TRIGGER IF EXISTS trg_items_immutable_ins;",
    f"""CREATE TRIGGER trg_items_immutable_ins BEFORE INSERT ON invoice_items
       WHEN (SELECT status FROM invoices WHERE id = NEW.invoice_id) IN {LOCKED}
       BEGIN SELECT RAISE(ABORT, 'Conceptos de CFDI timbrado son inmutables'); END;""",
    "DROP TRIGGER IF EXISTS trg_items_immutable_upd;",
    f"""CREATE TRIGGER trg_items_immutable_upd BEFORE UPDATE ON invoice_items
       WHEN (SELECT status FROM invoices WHERE id = OLD.invoice_id) IN {LOCKED}
       BEGIN SELECT RAISE(ABORT, 'Conceptos de CFDI timbrado son inmutables'); END;""",
    "DROP TRIGGER IF EXISTS trg_items_immutable_del;",
    f"""CREATE TRIGGER trg_items_immutable_del BEFORE DELETE ON invoice_items
       WHEN (SELECT status FROM invoices WHERE id = OLD.invoice_id) IN {LOCKED}
       BEGIN SELECT RAISE(ABORT, 'Conceptos de CFDI timbrado son inmutables'); END;""",
]


def install_triggers(sync_conn) -> None:
    stmts = PG if sync_conn.dialect.name == "postgresql" else SQLITE
    for s in stmts:
        sync_conn.execute(text(s))


def drop_triggers(sync_conn) -> None:
    if sync_conn.dialect.name == "postgresql":
        for t, tbl in (
            ("trg_audit_log_no_mutation", "audit_log"),
            ("trg_audit_log_no_truncate", "audit_log"),
            ("trg_invoices_immutable", "invoices"),
            ("trg_items_immutable", "invoice_items"),
        ):
            sync_conn.execute(text(f"DROP TRIGGER IF EXISTS {t} ON {tbl}"))
        for fn in ("fv_audit_log_append_only", "fv_invoices_immutable", "fv_items_immutable"):
            sync_conn.execute(text(f"DROP FUNCTION IF EXISTS {fn}()"))
