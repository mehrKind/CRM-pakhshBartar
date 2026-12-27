import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:pakhshbartar/features/treasury/treasury_page.dart';

void main() {
  testWidgets('treasury has eight forms and menu on the right', (tester) async {
    tester.view.physicalSize = const Size(393, 1300);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    await tester.pumpWidget(const MaterialApp(home: TreasuryPage()));
    await tester.pumpAndSettle();
    expect(
      tester.getCenter(find.byTooltip('منو')).dx,
      greaterThan(tester.getCenter(find.byTooltip('اعلان‌ها')).dx),
    );
    for (final title in [
      'دریافت چک',
      'دریافت نقد',
      'دریافت پوز',
      'دریافت حواله',
      'پرداخت چک',
      'پرداخت نقد',
      'پرداخت پوز',
      'پرداخت حواله',
    ]) {
      await tester.ensureVisible(find.text(title));
      await tester.tap(find.text(title));
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('amount')), findsOneWidget);
      expect(find.byKey(const ValueKey('description')), findsOneWidget);
      expect(tester.takeException(), isNull, reason: title);
      await tester.ensureVisible(find.text('انصراف'));
      await tester.tap(find.text('انصراف'));
      await tester.pumpAndSettle();
    }
  });
}
