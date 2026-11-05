"""Shared deterministic period scores. No database score mutation or ML."""
from decimal import Decimal
from accounts.models import User

def customer_score(profit, policy):
    target = Decimal(policy['tiers']['VIP'])
    return str(min(Decimal(100), max(Decimal(0), Decimal(str(profit))) / target * 100).quantize(Decimal('0.01')))

def marketer_scores(ctx):
    if ctx.marketer_scope is not None:
        from reports.services import ReportContext
        ctx = ReportContext(ctx.params)
    active, _ = ctx.snapshot(ctx.as_of)
    counts = {}
    for customer in ctx.customers:
        if customer.id in active:
            counts[customer.assigned_marketer_id] = counts.get(customer.assigned_marketer_id, 0) + 1
    ids = set(User.objects.filter(role='MARKETER', is_active=True).values_list('id', flat=True)) | set(ctx.current['marketers'])
    values = {pk: {**ctx.current['marketers'].get(pk, {}), 'active_customers': counts.get(pk, 0)} for pk in ids}
    maxima = {key: max((max(Decimal(str(row.get(key, 0))), Decimal(0)) for row in values.values()), default=Decimal(0)) for key in ctx.policy['score_weights']}
    return {pk: str(sum((max(Decimal(str(row.get(key, 0))), Decimal(0)) / maxima[key] * weight if maxima[key] else Decimal(0) for key, weight in ctx.policy['score_weights'].items()), Decimal(0)).quantize(Decimal('0.01'))) for pk, row in values.items()}

def current_scores():
    from reports.services import ReportContext
    ctx = ReportContext({})
    return {'customers': {row['id']: row['score'] for row in ctx.customer_rows()}, 'marketers': marketer_scores(ctx), 'as_of': ctx.as_of.isoformat()}
