"""Pydantic models for one extracted invoice."""
from datetime import date
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

# Strip text before the length check, so a blank "   " vendor or description fails like "".
STRIP = ConfigDict(str_strip_whitespace=True)

# Hard limits on what a model reply may contain. A hostile or garbled document must not be able to
# overflow Decimal arithmetic, bloat the CSV/SQLite output, or make the checks run for minutes.
MAX_DIGITS = 14  # up to 9,999,999,999.9999 with 4 decimals
DECIMAL_PLACES = 4
MAX_LINE_ITEMS = 500
Money = Annotated[Decimal, Field(ge=0, max_digits=MAX_DIGITS, decimal_places=DECIMAL_PLACES)]


class LineItem(BaseModel):
    model_config = STRIP

    description: str = Field(min_length=1, max_length=500)
    quantity: Decimal = Field(gt=0, max_digits=MAX_DIGITS, decimal_places=DECIMAL_PLACES)
    unit_price: Money
    amount: Money


class Invoice(BaseModel):
    model_config = STRIP

    vendor: str = Field(min_length=1, max_length=200)
    invoice_number: str = Field(min_length=1, max_length=100)
    invoice_date: date
    subtotal: Money
    tax: Money
    total: Money
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    line_items: list[LineItem] = Field(min_length=1, max_length=MAX_LINE_ITEMS)
    # model's own 0..1 self-rating; used to route weak rows to review
    confidence: float = Field(default=1.0, ge=0, le=1)
