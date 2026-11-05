from datetime import timedelta
from django.utils import timezone
from django.test import TestCase
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken
from accounts.models import User, MarketerProfile
from customers.models import Customer
from sales.models import Product, Order, OrderItem
from system_settings.models import AccessPolicy

class StaffScopeTests(TestCase):
    def setUp(self):
        self.manager=User.objects.create_user(username="manager",role="MANAGER")
        self.secretary=User.objects.create_user(username="secretary",role="SECRETARY")
        self.own=User.objects.create_user(username="own",role="MARKETER")
        self.other=User.objects.create_user(username="PRIVATE_MARKETER",role="MARKETER")
        self.profile=MarketerProfile.objects.create(user=self.own)
        MarketerProfile.objects.create(user=self.other)
        self.product=Product.objects.create(name="Cream",sku="cream",sale_price=100,cost_price=40)
        for user,name,price in [(self.own,"Own store",100),(self.other,"PRIVATE_STORE",900)]:
            customer=Customer.objects.create(store_name=name,manager_name="Owner",phone_number="123",assigned_marketer=user,created_by=self.manager)
            Customer.objects.filter(pk=customer.pk).update(created_at=timezone.now()-timedelta(days=100))
            order=Order.objects.create(number=name,customer=customer,marketer=user,created_by=self.manager,status="CONFIRMED",occurred_at=timezone.now()-timedelta(days=1))
            OrderItem.objects.create(order=order,product=self.product,product_name="Cream",unit="kg",quantity=2,unit_price=price,unit_cost=40)
        self.client=APIClient()
    def login(self,user):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {RefreshToken.for_user(user).access_token}")
    def test_personal_reports_cannot_select_another_marketer(self):
        self.login(self.own)
        for kind in ["sales","customers","marketers"]:
            response=self.client.get(f"/api/reports/{kind}/",{"marketer_id":self.other.pk})
            self.assertEqual(response.status_code,200,response.data)
            self.assertEqual(response.data["meta"]["scope"],"self")
            self.assertNotIn("PRIVATE_STORE",str(response.data))
            self.assertNotIn("PRIVATE_MARKETER",str(response.data))
            self.assertEqual(response.data["summary"]["sales"],"200.00")
    def test_dashboard_and_me_scope(self):
        for user,count,scope in [(self.own,1,"self"),(self.secretary,2,"all_customers")]:
            self.login(user)
            response=self.client.get("/api/accounts/dashboard/")
            self.assertEqual(response.status_code,200,response.data)
            overview=response.data["overview"]
            self.assertEqual(overview["stats"]["total_customers"],count)
            self.assertEqual(overview["scope"],scope)
            self.assertEqual(len(overview["activity_series"]),30)
            if user==self.own:
                self.assertNotIn("PRIVATE_STORE",str(overview))
                self.assertEqual(overview["profile_id"],self.profile.pk)
            account=self.client.get("/api/accounts/me/",{"user_id":self.other.pk})
            self.assertEqual(account.data["id"],user.pk)
            self.assertNotIn("password",account.data)
    def test_permissions_are_enforced(self):
        self.login(self.secretary)
        for kind in ["sales", "customers", "marketers"]:
            response=self.client.get(f"/api/reports/{kind}/")
            self.assertEqual(response.status_code,200,response.data)
            self.assertEqual(response.data["summary"]["sales"],"2000.00")
            self.assertEqual(response.data["meta"]["scope"],"all")
        AccessPolicy.objects.create(user=self.secretary,matrix={"reports":{"view":False}})
        self.assertEqual(self.client.get("/api/reports/sales/").status_code,403)
        AccessPolicy.objects.create(user=self.own,matrix={"reports":{"view":False},"customers":{"view":False}})
        self.login(self.own)
        self.assertEqual(self.client.get("/api/reports/sales/").status_code,403)
        self.assertEqual(self.client.get("/api/accounts/dashboard/").status_code,403)

    def test_scores_match_reports_profiles_and_dashboard(self):
        from accounts.serializers import MarketerSerializer
        from customers.serializers import CustomerSerializer
        from reports.services import ReportContext
        ctx=ReportContext({})
        global_rows={r['id']:r for r in ctx.marketers_report({})['comparison']}
        own_rows=ReportContext({},marketer=self.own).marketers_report({})['comparison']
        self.assertEqual(own_rows[0]['score'],global_rows[self.own.id]['score'])
        self.assertLess(float(own_rows[0]['score']),100)
        self.assertEqual(MarketerSerializer(self.profile).data['performance_score'],global_rows[self.own.id]['score'])
        self.login(self.manager)
        dashboard=self.client.get('/api/accounts/dashboard/').data['overview']
        self.assertEqual(dashboard['best_marketer']['id'],self.other.id)
        customer=Customer.objects.get(assigned_marketer=self.other)
        report_row=next(r for r in ctx.customer_rows() if r['id']==customer.id)
        profile=CustomerSerializer(customer).data
        self.assertEqual(profile['display_score'],report_row['score'])
        self.assertEqual(profile['performance_score'],report_row['score'])
        self.assertEqual(dashboard['top_customers'][0]['score'],report_row['score'])
        self.assertEqual(dashboard['top_customers'][0]['id'],customer.id)
