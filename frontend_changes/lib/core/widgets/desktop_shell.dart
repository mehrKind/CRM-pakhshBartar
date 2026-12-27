import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';
import '../../features/auth/data/datasources/auth_storage.dart';
import '../notifications/notification_status.dart';

bool desktopLayout(BuildContext context) =>
    !kIsWeb &&
    defaultTargetPlatform == TargetPlatform.windows &&
    MediaQuery.sizeOf(context).width >= 1100;

class DesktopShell extends StatelessWidget {
  const DesktopShell({
    super.key,
    required this.child,
    required this.path,
    required this.router,
  });
  final Widget child;
  final String path;
  final GoRouter router;
  @override
  Widget build(BuildContext context) {
    if (!desktopLayout(context) || !path.startsWith('/dashboard')) return child;
    final role = AuthStorage.currentRole ?? 'MANAGER';
    final entries = <(String, String, IconData)>[
      ('داشبورد', 'dashboard', Icons.dashboard_outlined),
      ('فعالیت‌ها', 'activities', Icons.description_outlined),
      ('مشتریان', 'customers', Icons.people_outline),
      ('گزارش‌ها', 'reports', Icons.bar_chart_rounded),
      ('بازاریاب‌ها', 'marketers', Icons.badge_outlined),
      ('فروش', 'sales', Icons.payments_outlined),
      ('خزانه‌داری', 'treasury', Icons.account_balance_wallet_outlined),
      ('خرید', 'purchases', Icons.shopping_cart_outlined),
      ('اعلان‌ها', 'notifications', Icons.notifications_outlined),
    ];
    bool allowed(String resource) =>
        resource == 'dashboard' ||
        role == 'MANAGER' ||
        (AuthStorage.access.isNotEmpty
            ? AuthStorage.can(resource)
            : ['customers', 'activities', 'reports'].contains(resource));
    return Row(
      textDirection: TextDirection.rtl,
      children: [
        SizedBox(
          width: 230,
          child: Material(
            color: Colors.white,
            child: SafeArea(
              child: Column(
                children: [
                  const Padding(
                    padding: EdgeInsets.symmetric(vertical: 28),
                    child: Column(
                      children: [
                        Icon(
                          Icons.hub_outlined,
                          size: 42,
                          color: Color(0xFF1558F0),
                        ),
                        SizedBox(height: 12),
                        Text(
                          'پخش برتر',
                          style: TextStyle(
                            fontSize: 21,
                            fontWeight: FontWeight.bold,
                          ),
                        ),
                        Text(
                          'مدیریت ارتباط با مشتریان',
                          style: TextStyle(
                            color: Color(0xFF536176),
                            fontSize: 11,
                          ),
                        ),
                      ],
                    ),
                  ),
                  if (role == 'MANAGER' ||
                      AuthStorage.can('activities', 'create') ||
                      (AuthStorage.access.isEmpty && role == 'MARKETER'))
                    Padding(
                      padding: const EdgeInsets.fromLTRB(16, 0, 16, 18),
                      child: FilledButton.icon(
                        onPressed: () => router.push('/activities?create=true'),
                        icon: const Icon(Icons.add),
                        label: const Text('ثبت فعالیت جدید'),
                      ),
                    ),
                  const Divider(height: 1),
                  Expanded(
                    child: ListView(
                      padding: const EdgeInsets.all(14),
                      children: [
                        for (final entry in entries)
                          if (allowed(entry.$2))
                            Padding(
                              padding: const EdgeInsets.only(bottom: 6),
                              child: ListTile(
                                selected: entry.$2 == 'dashboard'
                                    ? path == '/dashboard'
                                    : path.contains('/${entry.$2}'),
                                selectedTileColor: const Color(0xFFE7F0FF),
                                selectedColor: const Color(0xFF1558F0),
                                shape: RoundedRectangleBorder(
                                  borderRadius: BorderRadius.circular(14),
                                ),
                                leading: entry.$2 == 'notifications'
                                    ? NotificationDot(
                                        child: Icon(entry.$3, size: 22),
                                      )
                                    : Icon(entry.$3, size: 22),
                                title: Text(entry.$1),
                                onTap: () {
                                  if (entry.$2 == 'dashboard') {
                                    router.go('/dashboard');
                                  } else if (!path.contains('/${entry.$2}')) {
                                    router.push('/${entry.$2}');
                                  }
                                },
                              ),
                            ),
                      ],
                    ),
                  ),
                  const Divider(height: 1),
                  ListTile(
                    leading: const Icon(Icons.settings_outlined),
                    title: Text(
                      role == 'MANAGER' || AuthStorage.can('settings')
                          ? 'تنظیمات'
                          : 'حساب کاربری',
                    ),
                    onTap: () => router.push(
                      role == 'MANAGER' || AuthStorage.can('settings')
                          ? '/settings'
                          : '/account',
                    ),
                  ),
                  const SizedBox(height: 12),
                ],
              ),
            ),
          ),
        ),
        const VerticalDivider(width: 1, color: Color(0xFFE0E9F5)),
        Expanded(child: child),
      ],
    );
  }
}
