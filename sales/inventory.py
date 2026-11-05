from collections import defaultdict
from decimal import Decimal
from rest_framework.exceptions import ValidationError
from .models import Product


def apply_order(order, reverse=False):
    """Called inside the order transaction. Old lines without movements aren't refunded."""
    lines = list(order.items.select_for_update().all())
    products = {p.pk:p for p in Product.objects.select_for_update().filter(pk__in=[i.product_id for i in lines]).order_by('id')}
    required = defaultdict(lambda: Decimal(0))
    selected = []
    for line in lines:
        if line.inventory_applied != reverse: continue
        product = products[line.product_id]
        if product.stock_quantity is None:
            if reverse: raise ValidationError({"stock":"برای برگشت موجودی، ابتدا موجودی فعلی محصول را ثبت کنید."})
            continue
        required[line.product_id] += line.quantity-line.returned_quantity
        selected.append(line)
    for pk, qty in required.items():
        p = products[pk]
        if not reverse and p.stock_quantity < qty:
            raise ValidationError({'items':f'موجودی {p.name} کافی نیست.'})
        p.stock_quantity += qty if reverse else -qty
        p.save(update_fields=['stock_quantity'])
    for line in selected:
        line.inventory_applied = not reverse
        line.save(update_fields=['inventory_applied'])
