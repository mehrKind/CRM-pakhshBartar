from datetime import datetime
from decimal import Decimal
from reports.services import ReportContext, money
from reports.scoring import customer_score


class CustomerAnalytics:
    def __init__(self, params, customers):
        self.context = ReportContext(params)
        ctx = self.context
        active, self.churn = ctx.snapshot(ctx.as_of)
        lifetime = ctx.summarize(datetime.min.replace(tzinfo=ctx.tz), ctx.as_of)
        self.rows = {}
        for customer in customers:
            period = ctx.current["customers"].get(customer.id, {})
            history = lifetime["customers"].get(customer.id, {})
            self.rows[customer.id] = {
                "tier": ctx.tier(period.get("profit", 0)),
                "total_purchase": money(history.get("sales", Decimal(0))),
                "last_purchase_at": history["last_at"].isoformat() if history else None,
                "score_as_of": ctx.as_of.isoformat(),
                "display_score": customer_score(period.get("profit", 0), ctx.policy),
                "at_risk": customer.id in self.churn,
            }
        self.customers = customers

    def ids(self, category):
        if category == "ALL": return list(self.rows)
        if category in {"NEW", "ACTIVE", "INACTIVE"}: return [c.id for c in self.customers if c.status == category]
        if category == "VIP": return [key for key, row in self.rows.items() if row["tier"] == "VIP"]
        if category == "CHURN": return [key for key in self.rows if key in self.churn]
        return []
