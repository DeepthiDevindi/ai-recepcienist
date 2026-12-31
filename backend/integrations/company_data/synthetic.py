from backend.integrations.company_data import (
    Lookup,
    OrderRequest,
    Product,
    ProductNotFound,
    Search,
    Unauthorized,
    UnsupportedOperation,
)


class Synthetic:
    """Test only. No business data or network access."""

    item = Product(code="X", name="Synthetic sample")

    def search(self, request: Search):
        if request.tenant != "fixture":
            raise Unauthorized
        return [self.item] if request.query in self.item.name else []

    def product(self, request: Lookup):
        if request.tenant != "fixture":
            raise Unauthorized
        if request.code != self.item.code:
            raise ProductNotFound
        return self.item

    def order(self, request: OrderRequest):
        raise Unauthorized

    def price(self, request):
        raise UnsupportedOperation

    stock = service = price
