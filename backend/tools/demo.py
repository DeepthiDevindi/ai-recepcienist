"""Fictional data only. No database or network access."""

from decimal import Decimal

from pydantic import Field

from backend.integrations.company_data import (
    Lookup,
    Price,
    Product,
    ProductNotFound,
    Record,
    Search,
    Stock,
    StockRequest,
    Unauthorized,
    UnsupportedOperation,
)
from backend.integrations.company_data.synthetic import Synthetic


class DemoProduct(Product):
    unit: str
    amount: Decimal = Field(gt=0)
    count: int = Field(ge=0)
    aliases: tuple[str, ...]


class Inventory(Stock):
    count: int = Field(ge=0)


class Company(Record):
    name: str = "ABC Hardware and Services"
    weekdays: tuple[int, int] = (8, 18)
    sunday: tuple[int, int] = (9, 13)


class Hardware(Synthetic):
    company = Company()
    items = (
        DemoProduct(
            code="C50",
            name="Cement 50 kg",
            aliases=("cement", "cement bag", "50 kg cement", "bag of cement"),
            amount=2350,
            count=245,
            unit="bag",
        ),
        DemoProduct(
            code="P20",
            name="PVC pressure pipe 20 mm",
            aliases=(
                "pipe",
                "pvc",
                "pvc pipe",
                "pvc pressure pipe",
                "pressure pipe",
                "20 mm pvc pipe",
            ),
            amount=780,
            count=85,
            unit="length",
        ),
        DemoProduct(
            code="I4",
            name="Interior paint 4 litres",
            aliases=("paint", "interior paint", "4 litre interior paint"),
            amount=4500,
            count=30,
            unit="unit",
        ),
    )

    def search(self, request: Search) -> list[DemoProduct]:
        if request.tenant != "demo":
            raise Unauthorized
        query = request.query.casefold()
        return [
            p
            for p in self.items
            if query in (*p.aliases, p.code.lower(), p.name.lower(), "all")
        ]

    def product(self, request: Lookup) -> DemoProduct:
        if request.tenant != "demo":
            raise Unauthorized
        for item in self.items:
            if item.code == request.code:
                return item
        raise ProductNotFound

    def price(self, request: Lookup):
        return Price(amount=self.product(request).amount, currency="LKR")

    def stock(self, request: StockRequest):
        if request.branch != "demo":
            raise UnsupportedOperation
        n = self.product(request).count
        return Inventory(count=n, available=n > 0)

    def total(self, request: Lookup, quantity: int):
        if type(quantity) is not int or not 1 <= quantity <= 9999:
            raise ValueError
        price = self.price(request)
        return Price(amount=price.amount * quantity, currency=price.currency)
