"""Read-only daily accounting projection. Receipts and invoiced sales are distinct."""
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from decimal import Decimal, ROUND_HALF_UP
from zoneinfo import ZoneInfo
from django.conf import settings
from django.utils import timezone
from rest_framework import serializers
from sales.models import Order, OrderItem, Product
from system_settings.models import AccountingReceipt
from .calendar import nowruz

DIGITS = str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩','01234567890123456789')
ZERO = Decimal(0)

def money(value): return str(Decimal(value).quantize(Decimal('0.01'),rounding=ROUND_HALF_UP))
def quantity(value): return str(Decimal(value).quantize(Decimal('0.001'),rounding=ROUND_HALF_UP))

def jalali_parts(day):
    year = day.year - 621
    first = nowruz(year)
    if day < first: year -= 1; first = nowruz(year)
    offset = (day-first).days
    month, day_number = (offset//31+1,offset%31+1) if offset < 186 else ((offset-186)//30+7,(offset-186)%30+1)
    return year,month,day_number

def jalali_string(day):
    try: return '%04d-%02d-%02d' % jalali_parts(day)
    except ValueError: return None

class DailyQuery(serializers.Serializer):
    date = serializers.CharField(required=False,max_length=10)
    calendar = serializers.ChoiceField(choices=['auto','jalali','gregorian'], default='auto')
    method = serializers.ChoiceField(choices=AccountingReceipt.Method.choices, required=False)
    page = serializers.IntegerField(default=1,min_value=1,max_value=100000)
    page_size = serializers.IntegerField(default=100,min_value=1,max_value=500)
    def validate(self, attrs):
        tz = ZoneInfo(settings.REPORT_POLICY['timezone'])
        raw = attrs.get('date')
        today = timezone.now().astimezone(tz).date()
        if not raw: day = today
        else:
            raw = raw.translate(DIGITS).replace('/','-')
            try:
                year,month,number = map(int,raw.split('-'))
                calendar = attrs['calendar']
                if calendar == 'jalali' or (calendar == 'auto' and year < 1700):
                    if not 1000 <= year < 3177 or not 1 <= month <= 12: raise ValueError
                    first = nowruz(year)
                    max_day = 31 if month<=6 else 30 if month<=11 else (nowruz(year+1)-first).days-336
                    if not 1 <= number <= max_day: raise ValueError
                    day = first+timedelta(days=(month-1)*31 if month<=6 else 186+(month-7)*30)+timedelta(days=number-1)
                else: day = date(year,month,number)
                if not 1622 <= day.year < 3798: raise ValueError
            except (ValueError, TypeError, OverflowError):
                raise serializers.ValidationError({'date':'تاریخ شمسی یا میلادی معتبر با قالب YYYY-MM-DD وارد کنید.'})
        attrs['day'] = day
        attrs['tz'] = tz
        return attrs

def day_bounds(query):
    return datetime.combine(query['day'],time.min,tzinfo=query['tz']), datetime.combine(query['day']+timedelta(days=1),time.min,tzinfo=query['tz'])

def meta(query):
    return {'schema_version':1,'date':query['day'].isoformat(),'jalali_date':jalali_string(query['day']),'weekday':['دوشنبه','سه‌شنبه','چهارشنبه','پنجشنبه','جمعه','شنبه','یکشنبه'][query['day'].weekday()], 'timezone':str(query['tz']),'currency':'IRR','amount_unit':'rial','generated_at':timezone.now().isoformat(),'is_partial':query['day'] >= timezone.now().astimezone(query['tz']).date()}

def receipt_rows(query):
    start,end = day_bounds(query)
    rows = AccountingReceipt.objects.filter(received_at__gte=start,received_at__lt=end,is_void=False).order_by('received_at','id')
    if query.get('method'): rows = rows.filter(method=query['method'])
    return rows

def receipt_data(row):
    return {'id':row.pk,'method':row.method,'payer_name':row.payer_name,'customer_id':row.customer_id,'invoice_id':row.order_id,'amount':money(row.amount),'bank':row.bank or None,'bank_name':row.bank_label or None,'reference_number':row.reference_number or None,'received_at':row.received_at.isoformat(),'due_date':row.due_date.isoformat() if row.due_date else None,'due_date_jalali':jalali_string(row.due_date) if row.due_date else None}

def invoice_rows(query):
    start,end = day_bounds(query)
    return Order.objects.filter(status=Order.Status.CONFIRMED,occurred_at__gte=start,occurred_at__lt=end).select_related('customer').order_by('occurred_at','id')

def sales_projection(orders):
    by_order = defaultdict(list)
    products = {}
    sales = ZERO
    cream = ZERO
    non_kg_cream = False
    lines = OrderItem.objects.filter(order_id__in=[o.pk for o in orders]).values('order_id','product_id','product_name','unit','quantity','returned_quantity','unit_price','unit_discount','product__include_in_daily_cream_report')
    for line in lines:
        net = line['quantity']-line['returned_quantity']
        amount = (net*(line['unit_price']-line['unit_discount'])).quantize(Decimal('0.01'),rounding=ROUND_HALF_UP)
        sales += amount
        is_cream = line['product__include_in_daily_cream_report']
        is_kg = line['unit'].strip().lower() in {'kg','کیلو','کیلوگرم'}
        if is_cream and is_kg: cream += net
        if is_cream and not is_kg and net>0: non_kg_cream = True
        item = {'product_id':line['product_id'],'product_name':line['product_name'],'unit':line['unit'],'quantity':quantity(net),'unit_sale_price':money(line['unit_price']),'unit_discount':money(line['unit_discount']),'net_sales_amount':money(amount),'is_cream':is_cream}
        by_order[line['order_id']].append(item)
        if net <= 0: continue
        key = (line['product_id'],line['product_name'],line['unit'])
        row = products.setdefault(key,{'product_id':line['product_id'],'product_name':line['product_name'],'unit':line['unit'],'is_cream':is_cream,'quantity':ZERO,'net_sales_amount':ZERO})
        row['quantity'] += net
        row['net_sales_amount'] += amount
    configured = Product.objects.filter(include_in_daily_cream_report=True).exists()
    totals = [{'product_id':r['product_id'],'product_name':r['product_name'],'unit':r['unit'],'is_cream':r['is_cream'],'quantity':quantity(r['quantity']),'net_sales_amount':money(r['net_sales_amount'])} for r in sorted(products.values(),key=lambda r:(r['product_name'],r['product_id'],r['unit']))]
    invoices = [{'id':o.pk,'number':o.number,'customer_id':o.customer_id,'customer_name':o.customer.store_name,'occurred_at':o.occurred_at.isoformat(),'net_sales_amount':money(sum((Decimal(i['net_sales_amount']) for i in by_order[o.pk]),ZERO)),'items':by_order[o.pk]} for o in orders]
    return {'issued_invoice_count':len(orders),'net_sales_amount':money(sales),'cream_tracking_configured':configured,'cream_kg_complete':configured and not non_kg_cream,'cream_sales_kg':quantity(cream) if configured else None,'cream_breakdown':[r for r in totals if r['is_cream'] and r['unit'].strip().lower() in {'kg','کیلو','کیلوگرم'}], 'product_breakdown':totals,'invoices':invoices}

def daily_report(query):
    # The comprehensive report never applies receipt-only filters.
    all_query = {k:v for k,v in query.items() if k != 'method'}
    rows = list(receipt_rows(all_query))
    groups = {method:[] for method in AccountingReceipt.Method.values}
    banks = {bank:{'bank':bank,'bank_name':label,'amount':ZERO,'receipt_count':0} for bank,label in AccountingReceipt.Bank.choices}
    for row in rows:
        groups[row.method].append(receipt_data(row))
        if row.method == 'POS':
            bank_key = row.bank if row.bank in banks else 'OTHER'
            banks[bank_key]['amount'] += row.amount
            banks[bank_key]['receipt_count'] += 1
    sales = sales_projection(list(invoice_rows(query)))
    return {'meta':meta(query),'receipts':{'pos':groups['POS'],'cheques':groups['CHEQUE'],'cash':groups['CASH']},'pos_by_bank':[{**r,'amount':money(r['amount'])} for r in banks.values()], 'summary':{'pos_amount':money(sum((r.amount for r in rows if r.method=='POS'),ZERO)),'cheque_amount':money(sum((r.amount for r in rows if r.method=='CHEQUE'),ZERO)),'cash_amount':money(sum((r.amount for r in rows if r.method=='CASH'),ZERO)),'receipt_count':len(rows),'issued_invoice_count':sales['issued_invoice_count'],'net_sales_amount':sales['net_sales_amount'],'cream_sales_kg':sales['cream_sales_kg']},'cream_tracking_configured':sales['cream_tracking_configured'],'cream_kg_complete':sales['cream_kg_complete'],'cream_breakdown':sales['cream_breakdown'],'product_breakdown':sales['product_breakdown']}
