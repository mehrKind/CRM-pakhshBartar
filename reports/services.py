"""Report policy and accounting, with Decimal arithmetic throughout.

Confirmed invoices are the accounting source; no database writes occur here.
Periods are [start, end) in the policy timezone. Costs and discounts are snapshots.
"""
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from decimal import Decimal, ROUND_HALF_UP
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db.models import Count, Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from accounts.models import User
from activities.models import Activity
from customers.models import Customer
from sales.models import Lead, Order
from reports.calendar import jalali_month_start

ZERO = Decimal("0")
CENT = Decimal("0.01")


def money(value):
    return str(value.quantize(CENT, rounding=ROUND_HALF_UP))


def percent(current, previous):
    if not previous:
        return None
    return money((Decimal(current) - Decimal(previous)) / abs(Decimal(previous)) * 100)


class ReportContext:
    def __init__(self, params, marketer=None):
        self.params = params.dict() if hasattr(params, "dict") else dict(params)
        self.marketer_scope = marketer
        self.policy = settings.REPORT_POLICY
        self.tz = ZoneInfo(self.policy["timezone"])
        today = timezone.now().astimezone(self.tz).date()
        try:
            self.start = date.fromisoformat(params.get("start_date", jalali_month_start(today).isoformat()))
            self.end = date.fromisoformat(params.get("end_date", (today + timedelta(days=1)).isoformat()))
            self.page = int(params.get("page", "1"))
            self.page_size = int(params.get("page_size", "20"))
        except (ValueError, TypeError):
            raise ValidationError("تاریخ باید YYYY-MM-DD و شماره صفحه عدد صحیح باشد.")
        if not 1 <= (self.end - self.start).days <= 366 or self.start > today:
            raise ValidationError("بازه باید یک تا ۳۶۶ روز باشد و شروع در آینده نباشد.")
        if self.page < 1 or not 1 <= self.page_size <= 100:
            raise ValidationError("صفحه باید مثبت و اندازه صفحه بین ۱ تا ۱۰۰ باشد.")
        compare = params.get("compare_previous", "true").lower()
        if compare not in {"true", "false"}:
            raise ValidationError("compare_previous باید true یا false باشد.")
        self.compare = compare == "true"
        # Client supplies actual previous Jalali month boundaries (month lengths differ).
        try:
            self.prev_start = date.fromisoformat(params.get("previous_start_date", (self.start - (self.end - self.start)).isoformat()))
        except (TypeError, ValueError):
            raise ValidationError("previous_start_date معتبر نیست.")
        if not 1 <= (self.start - self.prev_start).days <= 366:
            raise ValidationError("بازه مقایسه معتبر نیست.")
        self.start_dt = self.at(self.start)
        self.end_dt = self.at(self.end)
        self.previous_dt = self.at(self.prev_start)
        self.as_of = min(self.end_dt, timezone.now())
        self.previous_end = min(self.start_dt, self.previous_dt + (self.as_of - self.start_dt))
        customer_query = Customer.objects.filter(created_at__lt=self.as_of)
        order_query = Order.objects.filter(status=Order.Status.CONFIRMED, occurred_at__lt=self.as_of)
        if marketer is not None:
            customer_query = customer_query.filter(assigned_marketer=marketer)
            order_query = order_query.filter(marketer=marketer)
        self.customers = list(customer_query.select_related('assigned_marketer'))
        self.orders = list(order_query.select_related('customer','marketer').prefetch_related('items'))
        self._financial_cache = {}
        self.current = self.summarize(self.start_dt, self.end_dt)
        self.previous = self.summarize(self.previous_dt, self.previous_end)

    def at(self, day):
        return datetime.combine(day, time.min, tzinfo=self.tz)

    def financials(self, order):
        if order.id in self._financial_cache:
            return self._financial_cache[order.id]
        lines = list(order.items.all())
        amounts = []
        for line in lines:
            qty = line.quantity - line.returned_quantity
            revenue = (qty * (line.unit_price - line.unit_discount)).quantize(CENT, rounding=ROUND_HALF_UP)
            cost = (qty * line.unit_cost).quantize(CENT, rounding=ROUND_HALF_UP)
            amounts.append((line, qty, revenue, cost))
        total_revenue = sum((row[2] for row in amounts), ZERO)
        allocated = ZERO
        values = []
        for index, (line, qty, revenue, cost) in enumerate(amounts):
            share = (order.operating_cost * (revenue / total_revenue if total_revenue else Decimal(1) / max(len(amounts), 1))).quantize(CENT, rounding=ROUND_HALF_UP)
            if index == len(amounts) - 1:
                share = order.operating_cost - allocated
            share = min(share, order.operating_cost - allocated)
            allocated += share
            values.append((line, qty, revenue, revenue - cost - share))
        result = total_revenue, sum((row[3] for row in values), ZERO), values
        self._financial_cache[order.id] = result
        return result
    def summarize(self, start, end):
        result = {"sales": ZERO, "profit": ZERO, "quantity": defaultdict(lambda: ZERO), "customers": {}, "marketers": {}, "products": {}, "series": defaultdict(lambda: ZERO), "order_count": 0}
        for order in self.orders:
            if not start <= order.occurred_at < end:
                continue
            lines = list(order.items.all())
            revenue, profit, line_values = self.financials(order)
            result["sales"] += revenue
            result["profit"] += profit
            result["order_count"] += 1
            day = order.occurred_at.astimezone(self.tz).date().isoformat()
            result["series"][day] += revenue
            for group, key in [("customers", order.customer_id), ("marketers", order.marketer_id)]:
                row = result[group].setdefault(key, {"id": key, "name": order.customer.store_name if group == "customers" else (order.marketer.get_full_name() or order.marketer.username), "sales": ZERO, "profit": ZERO, "orders": 0, "last_at": order.occurred_at, "last_product": ""})
                row["sales"] += revenue
                row["profit"] += profit
                row["orders"] += 1
                if order.occurred_at >= row["last_at"]:
                    row["last_at"] = order.occurred_at
                    row["last_product"] = "، ".join(x.product_name for x in lines)
            for line, qty, line_revenue, line_profit in line_values:
                result["quantity"][line.unit] += qty
                product = result["products"].setdefault(line.product_id, {"id": line.product_id, "name": line.product_name, "unit": line.unit, "quantity": ZERO, "sales": ZERO, "profit": ZERO})
                product["quantity"] += qty
                product["sales"] += line_revenue
                product["profit"] += line_profit
        return result

    def tier(self, profit):
        for label, minimum in self.policy["tiers"].items():
            if profit >= Decimal(minimum):
                return label
        return "D"

    def snapshot(self, end):
        last_purchase = {}
        for order in self.orders:
            if order.occurred_at >= end or not any(x.quantity > x.returned_quantity for x in order.items.all()):
                continue
            last_purchase[order.customer_id] = max(last_purchase.get(order.customer_id, order.occurred_at), order.occurred_at)
        active, churn = set(), set()
        for customer in self.customers:
            if customer.created_at >= end:
                continue
            last = last_purchase.get(customer.id)
            age = (end - (last or customer.created_at)).total_seconds() / 86400
            if last and age <= self.policy["active_days"]:
                active.add(customer.id)
            if age >= self.policy["churn_days"]:
                churn.add(customer.id)
        return active, churn

    def summary(self):
        active, churn = self.snapshot(self.as_of)
        prev_active, prev_churn = self.snapshot(self.previous_end)
        current = {"total_customers": len(self.customers), "active_customers": len(active), "churning_customers": len(churn), "profitable_customers": sum(x["profit"] > 0 for x in self.current["customers"].values()), "new_customers": sum(self.start_dt <= x.created_at < self.end_dt for x in self.customers), "sales": self.current["sales"], "profit": self.current["profit"], "quantity_kg": self.current["quantity"].get("kg", ZERO)}
        previous = {"total_customers": sum(x.created_at < self.previous_end for x in self.customers), "active_customers": len(prev_active), "churning_customers": len(prev_churn), "profitable_customers": sum(x["profit"] > 0 for x in self.previous["customers"].values()), "new_customers": sum(self.previous_dt <= x.created_at < self.previous_end for x in self.customers), "sales": self.previous["sales"], "profit": self.previous["profit"], "quantity_kg": self.previous["quantity"].get("kg", ZERO)}
        return {**{k: (str(v) if k == "quantity_kg" else money(v)) if isinstance(v, Decimal) else v for k, v in current.items()}, "quantity_by_unit": {unit: str(qty) for unit, qty in self.current["quantity"].items()}, "changes": {k: percent(v, previous[k]) if self.compare else None for k, v in current.items()}}

    def meta(self):
        return {"as_of": self.as_of.isoformat(), "previous_end": self.previous_end.isoformat(), "start_date": self.start.isoformat(), "end_date": self.end.isoformat(), "previous_start_date": self.prev_start.isoformat(), "compare_previous": self.compare, "currency": "rial", "timezone": self.policy["timezone"], "policy": self.policy, "has_sales": self.current["order_count"] > 0, "scope": "self" if self.marketer_scope is not None else "all"}

    def series(self, values):
        return [{"date": (self.start + timedelta(days=i)).isoformat(), "value": money(values.get((self.start + timedelta(days=i)).isoformat(), ZERO)) if self.at(self.start + timedelta(days=i)) < self.as_of else None} for i in range((self.end - self.start).days)]

    def customer_rows(self):
        from reports.scoring import customer_score
        rows = []
        for customer in self.customers:
            row = self.current["customers"].get(customer.id, {})
            old = self.previous["customers"].get(customer.id, {})
            sales, profit = row.get("sales", ZERO), row.get("profit", ZERO)
            # Keep zero-baseline growth null rather than inventing infinity/100%.
            rows.append({"id": customer.id, "name": customer.store_name, "sales": money(sales), "profit": money(profit), "margin": money(profit / sales * 100) if sales else None, "growth": percent(sales, old.get("sales", ZERO)), "tier": self.tier(profit), "score": customer_score(profit, self.policy), "last_purchase_at": row["last_at"].isoformat() if row else None, "last_product": row.get("last_product", ""), "orders": row.get("orders", 0), "marketer_id": customer.assigned_marketer_id})
        return rows

    def page_rows(self, rows, ordering, allowed):
        field = ordering.lstrip("-")
        if field not in allowed:
            raise ValidationError({"ordering": "ترتیب انتخاب‌شده معتبر نیست."})
        numeric = field not in {"name", "tier"}
        rows = sorted(rows, key=lambda x: x["id"])
        rows.sort(key=lambda x: Decimal(str(x.get(field) or 0)) if numeric else str(x.get(field) or ""), reverse=ordering.startswith("-"))
        offset = (self.page - 1) * self.page_size
        return {"count": len(rows), "page": self.page, "page_size": self.page_size, "results": rows[offset:offset + self.page_size]}

    def customers_report(self, params):
        rows = self.customer_rows()
        return {"meta": self.meta(), "summary": self.summary(), "growing": sorted([x for x in rows if x["growth"] is not None and Decimal(x["growth"]) > 0], key=lambda x: (-Decimal(x["growth"]), x["id"]))[:3], "declining": sorted([x for x in rows if x["growth"] is not None and Decimal(x["growth"]) < 0], key=lambda x: (Decimal(x["growth"]), x["id"]))[:3], "tiers": [{"label": tier, "count": sum(x["tier"] == tier for x in rows)} for tier in ["VIP", "A", "B", "C", "D"]], "customers": self.page_rows(rows, params.get("ordering", "-profit"), {"name", "sales", "profit", "tier"})}

    def marketers_report(self, params):
        active, _ = self.snapshot(self.as_of)
        totals = defaultdict(int)
        actives = defaultdict(int)
        for customer in self.customers:
            totals[customer.assigned_marketer_id] += 1
            actives[customer.assigned_marketer_id] += customer.id in active
        # A lead belongs to the cohort in which it was qualified, converted by period end.
        leads = defaultdict(lambda: [0, 0])
        lead_query = Lead.objects.filter(qualified_at__gte=self.start_dt, qualified_at__lt=self.as_of)
        if self.marketer_scope is not None: lead_query = lead_query.filter(marketer=self.marketer_scope)
        for lead in lead_query:
            leads[lead.marketer_id][0] += 1
            leads[lead.marketer_id][1] += lead.status == Lead.Status.WON and lead.converted_at < self.as_of
        activity_query = Activity.objects.filter(activity_type='FOLLOW_UP', occurred_at__gte=self.start_dt, occurred_at__lt=self.as_of)
        if self.marketer_scope is not None: activity_query = activity_query.filter(marketer=self.marketer_scope)
        followups = {r['marketer_id']:r['count'] for r in activity_query.values('marketer_id').annotate(count=Count('id'))}
        acquired = defaultdict(int)
        assignments = self.assignments
        for customer in self.customers:
            if self.start_dt <= customer.created_at < self.end_dt:
                # Earliest assignment history provides acquisition attribution; otherwise unknown.
                first = assignments.get(customer.id)
                if first is not None:
                    acquired[first] += 1
        historical_ids = {x.marketer_id for x in self.orders}
        users = User.objects.filter(role="MARKETER").filter(Q(is_active=True) | Q(id__in=historical_ids)).order_by("id")
        if self.marketer_scope is not None: users = users.filter(pk=self.marketer_scope.pk)
        rows = []
        for user in users:
            values = self.current["marketers"].get(user.id, {})
            lead_total, converted = leads[user.id]
            conversion = Decimal(converted) / lead_total * 100 if lead_total else None
            rows.append({"id": user.id, "name": user.get_full_name() or user.username, "sales": money(values.get("sales", ZERO)), "profit": money(values.get("profit", ZERO)), "orders": values.get("orders", 0), "total_customers": totals[user.id], "active_customers": actives[user.id], "acquired_customers": acquired[user.id], "followups": followups.get(user.id, 0), "conversion_rate": money(conversion) if conversion is not None else None, "score": None})
        from reports.scoring import marketer_scores
        scores = marketer_scores(self)
        for row in rows:
            row['score'] = scores.get(row['id'], '0.00')
        highlights = {}
        for key in ["acquired_customers", "profit", "sales", "followups", "conversion_rate", "orders"]:
            candidates = [r for r in rows if r[key] is not None and Decimal(str(r[key])) > 0]
            highlights[key] = max(candidates, key=lambda r: (Decimal(str(r[key])), -r["id"])) if candidates else None
        if self.marketer_scope is not None:
            highlights = {key: rows[0] if rows else None for key in highlights}
        series = []
        for row in sorted(rows, key=lambda x: (-Decimal(x["sales"]), x["id"]))[:5]:
            daily = defaultdict(lambda: ZERO)
            for order in self.orders:
                if order.marketer_id == row["id"] and self.start_dt <= order.occurred_at < self.end_dt:
                    daily[order.occurred_at.astimezone(self.tz).date().isoformat()] += self.financials(order)[0]
            series.append({"id": row["id"], "name": row["name"], "points": self.series(daily)})
        summary = self.summary()
        if self.marketer_scope is not None and rows:
            summary.update({key:rows[0][key] for key in ['conversion_rate','orders','followups','acquired_customers']})
        return {"meta": self.meta(), "summary": summary, "highlights": highlights, "sales_series": series, "comparison": rows, "marketers": self.page_rows(rows, params.get("ordering", "-score"), {"name", "score", "sales", "profit", "orders", "total_customers", "active_customers"})}

    @property
    def assignments(self):
        from customers.models import CustomerAssignmentHistory
        mapping = {}
        for row in CustomerAssignmentHistory.objects.filter(started_at__lt=self.end_dt, customer_id__in=[c.pk for c in self.customers]).order_by("started_at", "id").values("customer_id", "marketer_id"):
            mapping.setdefault(row["customer_id"], row["marketer_id"])
        return mapping

    def sales_report(self, params):
        rows = [x for x in self.customer_rows() if x["orders"]]
        products = [{**x, "sales": money(x["sales"]), "profit": money(x["profit"]), "quantity": str(x["quantity"])} for x in self.current["products"].values()]
        marketers = self.marketers_report(params)
        return {"meta": self.meta(), "summary": self.summary(), "series": self.series(self.current["series"]), "top_customers": sorted(rows, key=lambda x: (-Decimal(x["sales"]), x["id"]))[:3], "profitable_customers": sorted([x for x in rows if Decimal(x["profit"]) > 0], key=lambda x: (-Decimal(x["profit"]), x["id"]))[:3], "low_profit_customers": sorted(rows, key=lambda x: (Decimal(x["margin"]) if x["margin"] is not None else Decimal("Infinity"), x["id"]))[:3], "top_products": sorted(products, key=lambda x: (-Decimal(x["sales"]), x["id"]))[:3], "profitable_products": sorted(products, key=lambda x: (-Decimal(x["profit"]), x["id"]))[:3], "marketers": marketers["marketers"]}




