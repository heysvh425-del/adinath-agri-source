"""Effective-dated GST reporting rules kept outside the billing transaction code."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal


@dataclass(frozen=True)
class GstReportingRules:
    effective_from: date
    b2cl_interstate_threshold: Decimal
    taxable_value_tolerance: Decimal = Decimal("1.00")
    tax_component_tolerance: Decimal = Decimal("1.00")
    document_date_tolerance_days: int = 0


RULE_HISTORY = (
    GstReportingRules(effective_from=date(2017, 7, 1), b2cl_interstate_threshold=Decimal("250000.00")),
    GstReportingRules(effective_from=date(2024, 8, 1), b2cl_interstate_threshold=Decimal("100000.00")),
)


def rules_for_period(period_start: date) -> GstReportingRules:
    """Return the most recent reporting rule set effective on the first day of a tax period."""
    candidates = [rule for rule in RULE_HISTORY if rule.effective_from <= period_start]
    return max(candidates or [RULE_HISTORY[0]], key=lambda rule: rule.effective_from)
