"""Enforce financial privacy on all DRF JSON responses, including nested data."""
class FinancialPrivacyMiddleware:
    def __init__(self, get_response): self.get_response = get_response
    def __call__(self, request): return self.get_response(request)
    def process_template_response(self, request, response):
        user = getattr(request, 'user', None)
        if not user or not user.is_authenticated or user.role == 'MANAGER' or not hasattr(response, 'data') or response.status_code >= 400:
            return response
        purchase = request.path.startswith('/api/purchases/')
        def hidden(key):
            return any(term in key.lower() for term in ['profit','margin','cost','loss']) or key in {'unit_cost','cost_price','inventory_value','purchase_price','average_purchase_price_kg','unit_price' if purchase else '__never__'} or (purchase and key in {'has_image','total_amount','amount','expenses','calculations','image','base_price','average_price'})
        def clean(value):
            if isinstance(value, dict):
                return {k:clean(v) for k,v in value.items() if not hidden(str(k))}
            if isinstance(value, (list,tuple)): return [clean(v) for v in value]
            if isinstance(value, str) and any(term in value for term in ['سود خالص', 'حاشیه سود', 'قیمت خرید', 'زیان‌ده']): return ''
            return value
        response.data = clean(response.data)
        return response
