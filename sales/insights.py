"""Read-only sales views. Confirmed order snapshots and net returns drive totals."""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal
from django.conf import settings
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from reports.services import ReportContext, money, percent, ZERO
from .models import Product


def insights(params):
    ctx = ReportContext(params)
    section = params.get("section", "overview")
    if section not in {"overview", "regions", "products", "marketers", "forecast", "margins", "alerts"}:
        raise ValidationError({"section": "بخش فروش معتبر نیست."})
    selected = [o for o in ctx.orders if ctx.start_dt <= o.occurred_at < ctx.end_dt]
    region_filter = params.get("region", "").strip()
    if region_filter:
        selected = [o for o in selected if (o.region or "تعیین‌نشده") == region_filter]
    search = params.get("search", "").strip().casefold()
    def paged(rows):
        offset = (ctx.page-1)*ctx.page_size
        return {"count": len(rows), "page": ctx.page, "has_next": offset+ctx.page_size<len(rows), "results": rows[offset:offset+ctx.page_size]}
    if section=="regions" and search:
        selected = [o for o in selected if search in (o.region or "تعیین‌نشده").casefold()]
    regions, products, marketers, customers = {}, {}, {}, {}
    series = defaultdict(lambda: {"sales": ZERO, "profit": ZERO, "orders": 0})
    for o in selected:
        sales, profit, lines = ctx.financials(o)
        day = o.occurred_at.astimezone(ctx.tz).date().isoformat()
        series[day]["sales"] += sales; series[day]["profit"] += profit; series[day]["orders"] += 1
        for groups, key, name in [(regions, o.region or "تعیین‌نشده", o.region or "تعیین‌نشده"), (marketers, o.marketer_id, o.marketer.get_full_name() or o.marketer.username), (customers, o.customer_id, o.customer.store_name)]:
            r = groups.setdefault(key, {"id": key, "name": name, "sales": ZERO, "profit": ZERO, "orders": 0, "customers": set()})
            r["sales"] += sales; r["profit"] += profit; r["orders"] += 1; r["customers"].add(o.customer_id)
        for line, qty, revenue, net_profit in lines:
            r = products.setdefault(line.product_id, {"id": line.product_id, "name": line.product_name, "unit": line.unit, "sales": ZERO, "profit": ZERO, "quantity": ZERO})
            r["sales"] += revenue; r["profit"] += net_profit; r["quantity"] += qty
    def serialize(rows):
        result = []
        for row in rows.values():
            value = {k: money(v) if isinstance(v, Decimal) else len(v) if isinstance(v, set) else v for k,v in row.items()}
            value["margin"] = money(row["profit"]/row["sales"]*100) if row["sales"] else None
            result.append(value)
        return sorted(result, key=lambda r: (-Decimal(r["sales"]), str(r["id"])))
    region_rows, product_rows, marketer_rows = serialize(regions), serialize(products), serialize(marketers)
    from accounts.models import MarketerProfile
    profiles = dict(MarketerProfile.objects.filter(user_id__in=[r["id"] for r in marketer_rows]).values_list("user_id", "id"))
    for row in marketer_rows: row["profile_id"] = profiles.get(row["id"])
    points = []
    for i in range((ctx.end-ctx.start).days):
        day = ctx.start+timedelta(days=i)
        values = series[day.isoformat()]
        points.append({"date": day.isoformat(), **{k: (money(v) if isinstance(v, Decimal) else v) if ctx.at(day)<ctx.as_of else None for k,v in values.items()}})
    summary = {**ctx.summary(), "orders": ctx.current["order_count"], "order_change": percent(ctx.current["order_count"], ctx.previous["order_count"]) if ctx.compare else None}
    result = {"meta": {**ctx.meta(), "generated_at": timezone.now().isoformat()}, "summary": summary, "series": points}
    if section == "overview":
        result["forecast_available"] = bool(ctx.orders)
    elif section in {"regions", "products", "marketers", "margins"}:
        rows = region_rows if section=="regions" else marketer_rows if section=="marketers" else product_rows
        if search: rows = [r for r in rows if search in r["name"].casefold()]
        if section=="margins": rows = sorted(rows, key=lambda r: -Decimal(r["profit"]))
        result["table"] = paged(rows)
        result["comparison"] = region_rows if section=="regions" else product_rows if section in {"products", "margins"} else marketer_rows
        if section=="regions":
            rows = [{**r, "region": r["name"]} for r in region_rows]
            result["regions"] = rows
            latest = {}
            for o in selected:
                if o.customer_id not in latest or o.occurred_at > latest[o.customer_id].occurred_at: latest[o.customer_id] = o
            details = []
            for row in serialize(customers):
                o = latest[row["id"]]
                details.append({**row,"tier":ctx.tier(Decimal(row["profit"])),"last_purchase_at":o.occurred_at.isoformat(),"last_product":"، ".join(i.product_name for i in o.items.all())})
            result["customers"] = paged(details)
    elif section == "forecast":
        policy = getattr(settings, "SALES_FORECAST_POLICY", {"lookback_days":30,"horizon_days":30,"safety_percent":"10"})
        now = timezone.now()
        demand = defaultdict(lambda: ZERO)
        from .models import Order
        # Independent of the viewed period: stock is current, so forecast is as of now.
        recent = Order.objects.filter(status="CONFIRMED", occurred_at__gte=now-timedelta(days=policy["lookback_days"]), occurred_at__lt=now).prefetch_related("items")
        for order in recent:
            for line in order.items.all(): demand[(line.product_id,line.unit)] += line.quantity-line.returned_quantity
        rows = []
        for p in Product.objects.filter(is_active=True).order_by("name","id"):
            qty = demand[(p.pk,p.unit)]*Decimal(policy["horizon_days"])/Decimal(policy["lookback_days"])*(1+Decimal(policy["safety_percent"])/100)
            rows.append({"id":p.pk,"name":p.name,"unit":p.unit,"stock":str(p.stock_quantity) if p.stock_quantity is not None else None,"predicted_quantity":str(qty.quantize(Decimal("0.001"))),"required_supply":str(max(qty-p.stock_quantity,ZERO).quantize(Decimal("0.001"))) if p.stock_quantity is not None else None})
        result["table"] = paged(rows)
        result["forecast"] = {"as_of":now.isoformat(),"policy":policy,"has_history":recent.exists(),"missing_stock":sum(r["stock"] is None for r in rows)}
    else:
        alerts = []
        for r in product_rows:
            if Decimal(r["profit"])<0: alerts.append({"key":f"product_loss_{r['id']}","title":f"فروش زیان‌ده: {r['name']}","detail":f"سود خالص {r['profit']} تومان", "severity":"danger"})
        change = summary["changes"]["sales"]
        if change is not None and Decimal(change)<-20: alerts.append({"key":"sales_decline","title":"کاهش فروش بیش از ۲۰٪", "detail":f"تغییر نسبت به دوره قبل: {change}٪", "severity":"warning"})
        if any(not o.region for o in selected): alerts.append({"key":"unknown_region","title":"منطقه برخی سفارش‌ها مشخص نیست", "detail":"برای سفارش‌های جدید، منطقه مشتری را ثبت کنید.", "severity":"info"})
        from .models import SalesNotice
        overrides = {n.key:n for n in SalesNotice.objects.filter(key__in=[a['key'] for a in alerts])}
        visible = []
        for a in alerts:
            override=overrides.get(a['key'])
            if override and override.hidden: continue
            if override:
                a['title']=override.title or a['title']
                a['detail']=override.detail or a['detail']
            a['date']=ctx.as_of.isoformat()
            visible.append(a)
        result["alerts"] = visible
    return result
