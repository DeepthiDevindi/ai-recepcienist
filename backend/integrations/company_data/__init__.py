"""Read-only operations. Trusted services supply identity and tenant."""

from decimal import Decimal
from typing import Annotated, Protocol

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Identifier = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)
]


class CompanyError(Exception):
    pass


class ProductNotFound(CompanyError):
    pass


class AmbiguousProduct(CompanyError):
    pass


class SourceUnavailable(CompanyError):
    pass


class Unauthorized(CompanyError):
    pass


class InvalidCompanyData(CompanyError):
    pass


class UnsupportedOperation(CompanyError):
    pass


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Search(Record):
    tenant: Identifier
    query: Identifier


class Lookup(Record):
    tenant: Identifier
    code: Identifier


class StockRequest(Lookup):
    branch: Identifier


class OrderRequest(Lookup):
    principal: Identifier


class Product(Record):
    code: Identifier
    name: Identifier


class Price(Record):
    amount: Decimal = Field(ge=0, allow_inf_nan=False)
    currency: str = Field(pattern="^[A-Z]{3}$")


class Stock(Record):
    available: bool = Field(strict=True)


class Service(Record):
    description: Identifier


class Order(Record):
    status: Identifier


class CompanyReader(Protocol):
    def search(self, request: Search) -> list[Product]: ...
    def product(self, request: Lookup) -> Product: ...
    def price(self, request: Lookup) -> Price: ...
    def stock(self, request: StockRequest) -> Stock: ...
    def service(self, request: Lookup) -> Service: ...
    def order(self, request: OrderRequest) -> Order: ...
