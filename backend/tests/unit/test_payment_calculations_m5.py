from decimal import Decimal

import pytest

from app.modules.payments.service import (
    amount_to_kobo,
    outstanding_balance,
    required_initial_payment,
    validate_payment_amount,
)


def test_kobo_conversion_is_exact_and_rejects_fractional_kobo():
    assert amount_to_kobo(Decimal("10.01")) == 1001
    with pytest.raises(ValueError):
        amount_to_kobo(Decimal("10.001"))


def test_initial_payment_uses_upward_kobo_rounding():
    assert required_initial_payment(Decimal("10.01"), Decimal("50.00")) == Decimal("5.01")
    assert required_initial_payment(Decimal("10.01"), Decimal("100.00")) == Decimal("10.01")


def test_stock_requires_full_payment_and_preorder_allows_later_installments():
    with pytest.raises(ValueError):
        validate_payment_amount(
            purchase_type="in_stock", total=Decimal("100.00"),
            credited=Decimal(0), proposed=Decimal("50.00"),
            deposit_percentage=Decimal(100),
        )
    assert validate_payment_amount(
        purchase_type="preorder", total=Decimal("100.00"),
        credited=Decimal(0), proposed=Decimal("50.00"),
        deposit_percentage=Decimal(50),
    ) == Decimal("50.00")
    assert validate_payment_amount(
        purchase_type="preorder", total=Decimal("100.00"),
        credited=Decimal("50.00"), proposed=Decimal("1.00"),
        deposit_percentage=Decimal(50),
    ) == Decimal("1.00")
    with pytest.raises(ValueError):
        validate_payment_amount(
            purchase_type="preorder", total=Decimal("100.00"),
            credited=Decimal("50.00"), proposed=Decimal("50.01"),
            deposit_percentage=Decimal(50),
        )
    assert outstanding_balance(Decimal("100.00"), Decimal("50.00")) == Decimal("50.00")
