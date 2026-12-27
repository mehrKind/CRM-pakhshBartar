import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:pakhshbartar/features/purchases/data/purchase_invoices_api.dart';
import 'package:pakhshbartar/features/purchases/presentation/purchase_invoice_page.dart';
import 'package:pakhshbartar/features/dashboard/data/dashboard_api.dart';
import 'customers_and_forms_test.dart' show fonts, capture;

class InvoiceApi extends PurchaseInvoicesApi {
  Map<String, dynamic>? submitted;
  int detailCalls = 0, listCount = 1;
  bool failDetail = false;
  final sale = <String, dynamic>{
    'id': 7,
    'number': 'S-000007',
    'kind': 'PURCHASE',
    'customer': 'خریدگاه گلستان',
    'customer_name': 'خریدگاه گلستان',
    'date': '2026-12-01',
    'discount_percent': '10',
    'tax_percent': '9',
    'discount_amount': '20',
    'tax_amount': '16.2',
    'total': '196.2',
    'previous_balance': '400',
    'returnable': true,
    'items': [
      {
        'product': 2,
        'product_name': 'خامه ۱۰ کیلویی',
        'order_item': 3,
        'quantity': '2',
        'remaining_quantity': '2',
        'unit_price': '100',
      },
    ],
  };
  @override
  Future<Map<String, dynamic>> invoiceOptions({String search = ''}) async => {
    'customers': [
      {'id': 1, 'name': 'خریدگاه گلستان'},
    ],
    'products': [
      {'id': 2, 'name': 'خامه ۱۰ کیلویی', 'sale_price': '100'},
    ],
  };
  @override
  Future<String> customerBalance(String id) async => '400';
  @override
  Future<Map<String, dynamic>> invoices({
    String search = '',
    String? customer,
    String? kind,
    int page = 1,
  }) async => {
    'results': [
      for (var i = 0; i < listCount; i++)
        {
          ...sale,
          'id': 7 + i,
          'kind': i == 2 || i == 6 ? 'RETURN' : 'PURCHASE',
        },
    ],
    'next': null,
  };
  @override
  Future<Map<String, dynamic>> invoiceDetail(int id) async {
    detailCalls++;
    if (failDetail) {
      failDetail = false;
      throw const DashboardException('دریافت جزئیات ناموفق بود.');
    }
    return sale;
  }

  @override
  Future<Map<String, dynamic>> saveInvoice(Map<String, dynamic> body) async {
    submitted = body;
    return {
      ...sale,
      'number': body['kind'] == 'RETURN' ? 'R-000008' : sale['number'],
      'previous_balance': '400',
    };
  }
}

Future<void> customer(WidgetTester tester) async {
  await tester.tap(find.text('نام تأمین‌کننده را وارد کنید'));
  await tester.pumpAndSettle();
  await tester.enterText(
    find.byKey(const ValueKey('supplier-name')),
    'خریدگاه گلستان',
  );
  await tester.tap(find.text('انتخاب'));
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('gift rows submit zero price and are separately labelled', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(393, 1800);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final api = InvoiceApi();
    await tester.pumpWidget(MaterialApp(home: PurchaseInvoicePage(api: api)));
    await tester.pumpAndSettle();
    await customer(tester);
    await tester.tap(find.text('انتخاب محصول').first);
    await tester.pumpAndSettle();
    await tester.tap(find.text('خامه ۱۰ کیلویی').last);
    await tester.pumpAndSettle();
    await tester.tap(find.text('افزودن اشانتیون'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('انتخاب محصول').last);
    await tester.pumpAndSettle();
    await tester.tap(find.text('خامه ۱۰ کیلویی').last);
    await tester.pumpAndSettle();
    expect(find.text('محصول اشانتیون'), findsOneWidget);
    await tester.ensureVisible(find.text('ثبت'));
    await tester.tap(find.text('ثبت'));
    await tester.pumpAndSettle();
    expect(api.submitted?['items'][1]['is_gift'], true);
    expect(api.submitted?['items'][1]['unit_price'], '0');
    expect(tester.takeException(), isNull);
  });
  testWidgets(
    'invoice list and full details match layouts at phone and desktop widths',
    (tester) async {
      await fonts();
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetDevicePixelRatio);
      addTearDown(tester.view.resetPhysicalSize);
      final api = InvoiceApi()..listCount = 8;
      api.sale.addAll({
        'customer_display_name': 'شکری / شیرینی سرای بنفشه',
        'discount_percent': '0',
        'discount_amount': '0',
        'tax_percent': '0',
        'total': '1000000000',
        'previous_balance': '350000000',
      });
      (api.sale['items'] as List).first.addAll({
        'quantity': '10',
        'unit_price': '100000000',
        'line_total': '1000000000',
      });
      for (final width in [320.0, 393.0, 1000.0]) {
        tester.view.physicalSize = Size(width, 900);
        final key = GlobalKey();
        await tester.pumpWidget(
          MaterialApp(
            home: RepaintBoundary(
              key: key,
              child: PurchaseInvoicePage(
                key: ValueKey('$width:list'),
                api: api,
                initialTab: 2,
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();
        expect(find.text('ثبت برگشت از خرید'), findsNWidgets(2));
        expect(tester.takeException(), isNull, reason: 'list $width');
        if (width == 393) {
          await tester.runAsync(() async {
            for (final asset in [
              'ham-menu.png',
              'Notification.png',
              'Home.png',
              'Setting.png',
              'Document.png',
            ]) {
              await precacheImage(
                AssetImage('assets/images/$asset'),
                tester.element(find.byType(PurchaseInvoicePage)),
              );
            }
          });
          await tester.pumpAndSettle();
          await capture(tester, key, 'purchase_invoice_list');
        }
        await tester.pumpWidget(const SizedBox());
        final detailKey = GlobalKey();
        await tester.pumpWidget(
          MaterialApp(
            home: RepaintBoundary(
              key: detailKey,
              child: PurchaseInvoicePage(
                key: ValueKey('$width:detail'),
                api: api,
                invoiceId: 7,
              ),
            ),
          ),
        );
        await tester.pumpAndSettle();
        expect(find.text('S-000007'), findsOneWidget);
        expect(find.text('شکری / شیرینی سرای بنفشه'), findsOneWidget);
        expect(find.text('350,000,000 ریال'), findsOneWidget);
        expect(find.text('ثبت'), findsNothing);
        expect(find.text('انصراف'), findsNothing);
        for (final field in tester.widgetList<TextField>(
          find.byType(TextField),
        )) {
          expect(field.readOnly, isTrue);
        }
        expect(tester.takeException(), isNull, reason: 'detail $width');
        if (width == 393) {
          await capture(tester, detailKey, 'purchase_invoice_detail');
        }
        await tester.pumpWidget(const SizedBox());
      }
      expect(api.submitted, isNull);
    },
  );

  testWidgets(
    'opening a card fetches details, retries failures and closes back to list',
    (tester) async {
      tester.view.physicalSize = const Size(393, 900);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      final api = InvoiceApi()..failDetail = true;
      await tester.pumpWidget(
        MaterialApp(home: PurchaseInvoicePage(api: api, initialTab: 2)),
      );
      await tester.pumpAndSettle();
      await tester.tap(find.byKey(const ValueKey('invoice-card-7')));
      await tester.pumpAndSettle();
      expect(find.text('دریافت جزئیات ناموفق بود.'), findsOneWidget);
      expect(find.text('ثبت'), findsNothing);
      await tester.tap(find.text('تلاش مجدد'));
      await tester.pumpAndSettle();
      expect(api.detailCalls, 2);
      expect(find.text('S-000007'), findsOneWidget);
      expect(find.text('196.20 ریال'), findsOneWidget);
      await tester.ensureVisible(
        find.byKey(const ValueKey('close-invoice-detail')),
      );
      await tester.tap(find.byKey(const ValueKey('close-invoice-detail')));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('invoice-card-7')), findsOneWidget);
      expect(api.submitted, isNull);
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets('return details show source invoice and remain read only', (
    tester,
  ) async {
    final api = InvoiceApi();
    api.sale.addAll({
      'kind': 'RETURN',
      'number': 'R-000008',
      'source': 7,
      'source_number': 'S-000007',
    });
    await tester.pumpWidget(
      MaterialApp(home: PurchaseInvoicePage(api: api, invoiceId: 8)),
    );
    await tester.pumpAndSettle();
    expect(find.text('R-000008'), findsOneWidget);
    expect(find.text('S-000007'), findsOneWidget);
    expect(find.text('فاکتور خرید مبنا'), findsOneWidget);
    expect(find.text('ثبت'), findsNothing);
    expect(find.text('فاکتور R-000008 با موفقیت ثبت شد.'), findsNothing);
    expect(api.submitted, isNull);
    expect(tester.takeException(), isNull);
  });

  testWidgets('sale and return layouts fit phones and desktop', (tester) async {
    await fonts();
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetDevicePixelRatio);
    addTearDown(tester.view.resetPhysicalSize);
    for (final width in [320.0, 393.0, 1000.0]) {
      tester.view.physicalSize = Size(width, 900);
      final key = GlobalKey();
      await tester.pumpWidget(
        MaterialApp(
          home: RepaintBoundary(
            key: key,
            child: PurchaseInvoicePage(key: ValueKey(width), api: InvoiceApi()),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull, reason: 'sale $width');
      if (width == 393) {
        await tester.runAsync(() async {
          for (final asset in [
            'ham-menu.png',
            'Notification.png',
            'Home.png',
            'Setting.png',
            'Document.png',
          ]) {
            await precacheImage(
              AssetImage('assets/images/$asset'),
              tester.element(find.byType(PurchaseInvoicePage)),
            );
          }
        });
        await tester.pumpAndSettle();
        await capture(tester, key, 'purchase_invoice_sale');
      }
      await tester.tap(find.text('برگشت از خرید'));
      await tester.pumpAndSettle();
      expect(find.text('فاکتور خرید مبنا'), findsOneWidget);
      expect(tester.takeException(), isNull, reason: 'return $width');
      if (width == 393) await capture(tester, key, 'purchase_invoice_return');
      await tester.pumpWidget(const SizedBox());
    }
  });

  testWidgets(
    'sale selects real customer and product and submits normalized input',
    (tester) async {
      tester.view.physicalSize = const Size(393, 1800);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetDevicePixelRatio);
      addTearDown(tester.view.resetPhysicalSize);
      final api = InvoiceApi();
      await tester.pumpWidget(MaterialApp(home: PurchaseInvoicePage(api: api)));
      await tester.pumpAndSettle();
      await customer(tester);
      await tester.tap(find.text('انتخاب محصول'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('خامه ۱۰ کیلویی').last);
      await tester.pumpAndSettle();
      await tester.enterText(
        find.byKey(const ValueKey('invoice-discount')),
        '۱۰',
      );
      await tester.enterText(find.byKey(const ValueKey('invoice-tax')), '۹');
      tester.testTextInput.hide();
      await tester.pumpAndSettle();
      await tester.ensureVisible(find.text('ثبت'));
      await tester.tap(find.text('ثبت'));
      await tester.pumpAndSettle();
      expect(api.submitted?['kind'], 'PURCHASE');
      expect(api.submitted?['supplier'], 'خریدگاه گلستان');
      expect(api.submitted?['discount_percent'], '10');
      expect(api.submitted?['items'][0]['product'], 2);
      expect(find.text('فاکتور S-000007 با موفقیت ثبت شد.'), findsOneWidget);
      expect(find.text('فاکتور جدید'), findsOneWidget);
      expect(tester.takeException(), isNull);
    },
  );

  testWidgets(
    'return loads original lines and prices and invoice list searches',
    (tester) async {
      tester.view.physicalSize = const Size(393, 1800);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetDevicePixelRatio);
      addTearDown(tester.view.resetPhysicalSize);
      final api = InvoiceApi();
      await tester.pumpWidget(MaterialApp(home: PurchaseInvoicePage(api: api)));
      await tester.pumpAndSettle();
      await tester.tap(find.text('برگشت از خرید'));
      await tester.pumpAndSettle();
      await customer(tester);
      await tester.tap(find.text('فاکتور خرید تأمین‌کننده را انتخاب کنید'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('S-000007 • 2026-12-01'));
      await tester.pumpAndSettle();
      expect(find.text('خامه ۱۰ کیلویی'), findsOneWidget);
      await tester.ensureVisible(find.text('ثبت'));
      await tester.tap(find.text('ثبت'));
      await tester.pumpAndSettle();
      expect(api.submitted?['kind'], 'RETURN');
      expect(api.submitted?['source'], 7);
      expect(api.submitted?['items'][0]['order_item'], 3);
      await tester.ensureVisible(find.text('جزئیات خرید'));
      await tester.tap(find.text('جزئیات خرید'));
      await tester.pumpAndSettle();
      expect(find.text('خریدگاه گلستان'), findsOneWidget);
      expect(find.text('ثبت فاکتور خرید'), findsNWidgets(2));
      expect(tester.takeException(), isNull);
    },
  );
}
