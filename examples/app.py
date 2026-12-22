"""Sample billing service module for TinyDiff demos."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List


@dataclass
class InvoiceLine:
    sku: str
    qty: int
    unit_cents: int
    taxable: bool = True

    def subtotal_cents(self) -> int:
        if self.qty < 0:
            raise ValueError("Quantity cannot be negative")
        return self.qty * self.unit_cents


class BillingService:
    def __init__(self, tax_rate: float = 0.08, currency: str = "USD") -> None:
        self.tax_rate = tax_rate
        self.currency = currency
        self._coupons: Dict[str, float] = {}

    def register_coupon(self, code: str, percent_off: float) -> None:
        if not (0.0 < percent_off <= 100.0):
            raise ValueError("Coupon percent must be in (0, 100]")
        self._coupons[code.strip().upper()] = percent_off

    def calculate_discount(self, subtotal_cents: int, coupon_code: str | None) -> int:
        if not coupon_code:
            return 0
        pct = self._coupons.get(coupon_code.strip().upper(), 0.0)
        return round(subtotal_cents * (pct / 100.0))

    def calculate_tax(self, taxable_cents: int) -> int:
        if taxable_cents <= 0:
            return 0
        return round(taxable_cents * self.tax_rate)

    def summarize(self, lines: List[InvoiceLine], coupon_code: str | None = None) -> Dict[str, int | str]:
        subtotal = sum(line.subtotal_cents() for line in lines)
        taxable = sum(line.subtotal_cents() for line in lines if line.taxable)
        discount = self.calculate_discount(subtotal, coupon_code)
        tax = self.calculate_tax(max(0, taxable - discount))
        total = max(0, subtotal - discount + tax)
        return {
            "currency": self.currency,
            "subtotal_cents": subtotal,
            "discount_cents": discount,
            "tax_cents": tax,
            "total_cents": total,
        }
