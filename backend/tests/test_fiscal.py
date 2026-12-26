from decimal import Decimal

import pytest

from app.fiscal.calculator import compute_totals
from app.fiscal.numero_letras import importe_con_letra
from app.fiscal.rfc import has_capital_regime_suffix, validate_rfc
from app.fiscal.state_machine import TransitionError, can_transition, transition


def test_rfc():
    assert validate_rfc("EKU9003173C9") is None
    assert validate_rfc("MASO451221PM4") is None
    assert validate_rfc("XAXX010101000") is None
    assert validate_rfc("ABC991332XX1") is not None  # mes 13
    assert validate_rfc("12345") is not None


def test_regimen_capital():
    assert has_capital_regime_suffix("ACME SA DE CV")
    assert has_capital_regime_suffix("ACME, S.A. DE C.V.")
    assert not has_capital_regime_suffix("ACME INDUSTRIAL")


def test_calculo_iva_ieps_retenciones():
    t = compute_totals([
        {"quantity": "3", "unit_price": "22.00", "iva_rate": "0.160000", "ieps_rate": "0.080000"},
        {"quantity": "1", "unit_price": "1000", "discount": "100", "iva_rate": "0.160000",
         "isr_withholding_rate": "0.100000", "iva_withholding_rate": "0.106667"},
        {"quantity": "2", "unit_price": "320", "iva_rate": "EXENTO"},
    ])
    # concepto 1: 66.00, IEPS 5.28, IVA (66+5.28)*.16 = 11.40
    # concepto 2: base 900, IVA 144, ret ISR 90, ret IVA 96.00
    assert t.subtotal == Decimal("1706.00")
    assert t.discount == Decimal("100.00")
    assert t.total_transferred == Decimal("160.68")
    assert t.total_withheld == Decimal("186.00")
    assert t.total == Decimal("1580.68")
    assert any(x.factor == "Exento" and x.base == Decimal("640.00") for x in t.transfers)


def test_sin_float():
    with pytest.raises(TypeError):
        compute_totals([{"quantity": 1.5, "unit_price": "1"}])


def test_letras():
    assert importe_con_letra(Decimal("1580.68")) == "MIL QUINIENTOS OCHENTA PESOS 68/100 M.N."
    assert importe_con_letra(Decimal("21001.00")) == "VEINTIÚN MIL UN PESOS 00/100 M.N."
    assert importe_con_letra(Decimal("1000000")) == "UN MILLÓN DE PESOS 00/100 M.N."


def test_maquina_estados():
    class I:
        status = "DRAFT"

    i = I()
    transition(i, "VALIDATED")
    transition(i, "STAMPING_PENDING")
    transition(i, "STAMPED")
    assert not can_transition("STAMPED", "DRAFT")
    with pytest.raises(TransitionError):
        transition(i, "DRAFT")
    transition(i, "CANCEL_PENDING")
    transition(i, "CANCELLED")
    assert not can_transition("CANCELLED", "STAMPED")
