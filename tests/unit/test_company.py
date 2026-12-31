import pytest
from pydantic import ValidationError

from backend.integrations.company_data import (
    CompanyReader,
    Lookup,
    OrderRequest,
    Price,
    ProductNotFound,
    Search,
    Unauthorized,
    UnsupportedOperation,
)
from backend.integrations.company_data.synthetic import Synthetic


def test_synthetic():
    reader: CompanyReader = Synthetic()
    key = Lookup(tenant="fixture", code="X")
    assert reader.search(Search(tenant="fixture", query="sample")) == [
        reader.product(key)
    ]
    with pytest.raises(ProductNotFound):
        reader.product(Lookup(tenant="fixture", code="Z"))
    with pytest.raises(Unauthorized):
        reader.product(Lookup(tenant="other", code="X"))
    with pytest.raises(Unauthorized):
        reader.order(OrderRequest(**key.model_dump(), principal="unknown"))
    with pytest.raises(UnsupportedOperation):
        reader.price(key)
    with pytest.raises(ValidationError):
        Price(amount="-1", currency="LKR")
    with pytest.raises(ValidationError):
        Lookup(tenant="fixture", code="X", sql="anything")
