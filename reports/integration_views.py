from django.utils import timezone
from rest_framework.views import APIView
from rest_framework.permissions import IsAuthenticated
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from .integration_auth import AccountingTokenAuthentication, AccountingTokenThrottle
from .accounting import DailyQuery, daily_report, receipt_rows, receipt_data, invoice_rows, sales_projection, meta

class AccountingReadView(APIView):
    authentication_classes = [AccountingTokenAuthentication]
    permission_classes = [IsAuthenticated]
    throttle_classes = [AccountingTokenThrottle]
    renderer_classes = [JSONRenderer]
    http_method_names = ['get','head','options']
    def query(self, request):
        query = DailyQuery(data=request.query_params)
        query.is_valid(raise_exception=True)
        return query.validated_data
    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request,response,*args,**kwargs)
        response['Cache-Control'] = 'no-store'
        return response

class AccountingHealthView(AccountingReadView):
    def get(self,request): return Response({'status':'ok','token_name':request.auth.name,'scope':'daily-accounting:read','server_time':timezone.now().isoformat()})

class DailyAccountingReportView(AccountingReadView):
    def get(self,request): return Response(daily_report(self.query(request)))

class AccountingReceiptsView(AccountingReadView):
    def get(self,request):
        query=self.query(request);rows=receipt_rows(query)
        start=(query['page']-1)*query['page_size']
        return Response({'meta':meta(query),'count':rows.count(),'page':query['page'],'page_size':query['page_size'],'results':[receipt_data(row) for row in rows[start:start+query['page_size']]]})

class AccountingInvoicesView(AccountingReadView):
    def get(self,request):
        query=self.query(request);rows=invoice_rows(query)
        start=(query['page']-1)*query['page_size']
        return Response({'meta':meta(query),'count':rows.count(),'page':query['page'],'page_size':query['page_size'],'results':sales_projection(list(rows[start:start+query['page_size']]))['invoices']})
