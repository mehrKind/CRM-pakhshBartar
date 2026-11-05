from collections import defaultdict
from datetime import timedelta
from decimal import Decimal
from django.utils import timezone
from django.conf import settings
from zoneinfo import ZoneInfo
from accounts.models import MarketerProfile
from activities.models import Activity
from reports.services import ReportContext

def staff_overview(user):
    today=timezone.now().astimezone(ZoneInfo(settings.REPORT_POLICY['timezone'])).date()
    start=today-timedelta(days=29)
    params={'start_date':start.isoformat(),'end_date':(today+timedelta(days=1)).isoformat()}
    ctx=ReportContext({},marketer=user if user.role=='MARKETER' else None)
    rows=ctx.customer_rows()
    summary=ctx.summary()
    last={}
    for order in ctx.orders:
        if any(line.quantity>line.returned_quantity for line in order.items.all()):
            last[order.customer_id]=max(last.get(order.customer_id,order.occurred_at),order.occurred_at)
    followups=[]
    for customer in ctx.customers:
        stamp=last.get(customer.pk)
        days=max(0,(ctx.as_of-(stamp or customer.created_at)).days)
        if days>=ctx.policy['active_days']:
            followups.append({'id':customer.pk,'name':customer.store_name,'days_since_purchase':days if stamp else None,'days_without_purchase':days,'risk':'HIGH' if days>=ctx.policy['churn_days'] else 'MEDIUM'})
    followups.sort(key=lambda row:(-row['days_without_purchase'],row['id']))
    by_id={c.pk:c for c in ctx.customers}
    best=sorted((r for r in rows if Decimal(r['profit']) > 0),key=lambda r:(-Decimal(r['profit']),r['id']))
    best=[{'id':r['id'],'name':r['name'],'tier':r['tier'],'score':r['score']} for r in best[:3]]
    best_marketer = None
    if user.role == 'MANAGER':
        report = ctx.marketers_report({})
        ranked = sorted((r for r in report['comparison'] if Decimal(r['score']) > 0), key=lambda r: (-Decimal(r['score']), r['id']))
        if ranked: best_marketer = ranked[0]
    activities=Activity.objects.filter(customer_id__in=by_id,occurred_at__gte=ctx.at(start),occurred_at__lt=ctx.as_of)
    if user.role=='MARKETER': activities=activities.filter(marketer=user)
    from system_settings.models import AccessPolicy
    access = AccessPolicy.objects.filter(user=user).first()
    if access and "activities" in access.matrix and not access.matrix["activities"].get("view", False):
        activities = activities.none()
    daily=defaultdict(int)
    for stamp in activities.values_list('occurred_at',flat=True):daily[stamp.astimezone(ctx.tz).date().isoformat()]+=1
    profile=MarketerProfile.objects.filter(user=user).first() if user.role=='MARKETER' else None
    return {'scope':'self' if user.role=='MARKETER' else 'all_customers','as_of':ctx.as_of.isoformat(),'stats':{key:summary[key] for key in ['total_customers','active_customers','churning_customers']},'vip_customers':sum(r['tier']=='VIP' for r in rows),'tiers':[{'label':tier,'count':sum(r['tier']==tier for r in rows)} for tier in ['VIP','A','B','C','D']], 'activity_series':[{'date':(start+timedelta(days=i)).isoformat(),'count':daily[(start+timedelta(days=i)).isoformat()]} for i in range(30)], 'followups':followups[:3],'followup_count':len(followups),'top_customers':best,'best_marketer':best_marketer,'score_period':{'start_date':ctx.start.isoformat(),'end_date':ctx.end.isoformat()},'profile_id':profile.pk if profile else None}
