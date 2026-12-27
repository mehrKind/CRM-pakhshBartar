import '../../features/auth/data/datasources/auth_storage.dart';
import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';
import 'crm_icon.dart';

class ManagerDrawer extends StatefulWidget {
  const ManagerDrawer({
    super.key,
    required this.currentPath,
    required this.onLogout,
    this.role,
  });
  final String? role;
  final String currentPath;
  final Future<void> Function() onLogout;

  @override
  State<ManagerDrawer> createState() => _ManagerDrawerState();
}

class _ManagerDrawerState extends State<ManagerDrawer> {
  bool _loggingOut = false;
  static const _ink = Color(0xFF536174);
  static const _entries = <({String title, IconData icon, String? path})>[
    (title: 'داشبورد', icon: Icons.home_outlined, path: '/dashboard'),
    (title: 'فعالیت‌ها', icon: Icons.description_outlined, path: '/activities'),
    (title: 'گزارش‌ها', icon: Icons.bar_chart_rounded, path: '/reports'),
    (title: 'مشتریان', icon: Icons.people_outline, path: '/customers'),
    (title: 'بازاریاب‌ها', icon: Icons.person_outline, path: '/marketers'),
    (title: 'فروش', icon: Icons.payments_outlined, path: '/sales'),
    (
      title: 'خزانه‌داری',
      icon: Icons.account_balance_wallet_outlined,
      path: '/treasury',
    ),
    (title: 'خرید', icon: Icons.shopping_cart_outlined, path: '/purchases'),
    (
      title: 'اعلان‌ها',
      icon: Icons.notifications_none_rounded,
      path: '/notifications',
    ),
    (title: 'تنظیمات', icon: Icons.settings_outlined, path: '/settings'),
  ];

  void _open(String title, String? path) {
    final messenger = ScaffoldMessenger.of(context);
    final router = path == null ? null : GoRouter.of(context);
    Navigator.of(context).pop();
    if (path != null) {
      if (path != widget.currentPath) {
        if (path == '/dashboard') {
          router!.go(path);
        } else {
          router!.push(path);
        }
      }
    } else {
      messenger.showSnackBar(
        SnackBar(content: Text('صفحهٔ $title هنوز آماده نیست.')),
      );
    }
  }

  Future<void> _logout() async {
    if (_loggingOut) return;
    setState(() => _loggingOut = true);
    try {
      await widget.onLogout();
    } catch (_) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(
            content: Text('خروج از حساب انجام نشد. دوباره تلاش کنید.'),
          ),
        );
      }
    } finally {
      if (mounted) setState(() => _loggingOut = false);
    }
  }

  String get role => widget.role ?? AuthStorage.currentRole ?? 'MANAGER';
  List<({String title, IconData icon, String? path})> get entries => [
    for (final e in _entries)
      if (role == 'MANAGER' ||
          AuthStorage.can((e.path ?? '').replaceAll('/', '')) ||
          e.path == '/dashboard' ||
          e.path == '/settings' ||
          (AuthStorage.access.isEmpty &&
              {
                '/dashboard',
                '/activities',
                '/customers',
                '/reports',
                '/settings',
              }.contains(e.path)))
        (
          title:
              e.path == '/settings' &&
                  role != 'MANAGER' &&
                  !AuthStorage.can('settings')
              ? 'حساب کاربری'
              : e.title,
          icon: e.icon,
          path:
              e.path == '/settings' &&
                  role != 'MANAGER' &&
                  !AuthStorage.can('settings')
              ? '/account'
              : e.path,
        ),
  ];
  @override
  Widget build(BuildContext context) => Directionality(
    textDirection: TextDirection.rtl,
    child: Drawer(
      width: (MediaQuery.sizeOf(context).width * .86)
          .clamp(240, 330)
          .toDouble(),
      elevation: 0,
      shape: const RoundedRectangleBorder(),
      backgroundColor: const Color(0xFFF5F9FF),
      child: SafeArea(
        bottom: false,
        child: Column(
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(20, 23, 12, 25),
              child: Row(
                children: [
                  IconButton(
                    tooltip: 'بستن منو',
                    onPressed: () => Navigator.of(context).pop(),
                    icon: const Icon(Icons.close, size: 24, color: _ink),
                  ),
                  const SizedBox(width: 5),
                  const Expanded(
                    child: Text(
                      'سامانه مدیریت فروش و بازاریابی پخش برتر',
                      textAlign: TextAlign.center,
                      style: TextStyle(
                        fontFamily: 'peyda',
                        fontSize: 10,
                        color: _ink,
                        height: 1.6,
                      ),
                    ),
                  ),
                  const SizedBox(width: 12),
                  Image.asset(
                    'assets/images/logo/logo.png',
                    width: 45,
                    height: 45,
                    fit: BoxFit.contain,
                  ),
                ],
              ),
            ),
            Expanded(
              child: ListView.separated(
                padding: const EdgeInsets.symmetric(horizontal: 23),
                itemCount: entries.length,
                separatorBuilder: (_, index) => const Divider(
                  height: 1,
                  thickness: .7,
                  color: Color(0xFFBDD9F9),
                ),
                itemBuilder: (context, index) {
                  final item = entries[index];
                  return InkWell(
                    onTap: () => _open(item.title, item.path),
                    child: Padding(
                      padding: const EdgeInsets.symmetric(
                        vertical: 15,
                        horizontal: 6,
                      ),
                      child: Row(
                        children: [
                          CrmIcon(item.icon, size: 24, color: _ink),
                          const SizedBox(width: 14),
                          Expanded(
                            child: Text(
                              item.title,
                              style: TextStyle(
                                fontFamily: 'peyda',
                                fontSize: 12,
                                color: _ink,
                                fontWeight: item.path == widget.currentPath
                                    ? FontWeight.bold
                                    : FontWeight.w500,
                              ),
                            ),
                          ),
                        ],
                      ),
                    ),
                  );
                },
              ),
            ),
            ColoredBox(
              color: const Color(0xFFEBF1F9),
              child: SafeArea(
                top: false,
                child: SizedBox(
                  width: double.infinity,
                  child: TextButton(
                    style: TextButton.styleFrom(
                      foregroundColor: _ink,
                      padding: const EdgeInsets.symmetric(
                        horizontal: 30,
                        vertical: 24,
                      ),
                      shape: const RoundedRectangleBorder(),
                    ),
                    onPressed: _loggingOut ? null : _logout,
                    child: Row(
                      mainAxisAlignment: MainAxisAlignment.start,
                      children: [
                        if (_loggingOut)
                          const SizedBox(
                            width: 25,
                            height: 25,
                            child: CircularProgressIndicator(strokeWidth: 2),
                          )
                        else
                          const CrmIcon(Icons.logout, size: 25, color: _ink),
                        const SizedBox(width: 14),
                        const Flexible(
                          child: Text(
                            'خروج از حساب کاربری',
                            style: TextStyle(fontFamily: 'peyda', fontSize: 12),
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
              ),
            ),
          ],
        ),
      ),
    ),
  );
}
