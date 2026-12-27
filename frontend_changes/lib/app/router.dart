import '../features/treasury/treasury_page.dart';
import '../features/account/account_page.dart';
import '../features/settings/settings_page.dart';
import '../features/notifications/notifications_page.dart';
import '../features/purchases/presentation/purchase_invoice_page.dart';
import '../features/sales/presentation/invoice_page.dart';
import '../features/marketers/presentation/marketers_page.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';

import '../features/auth/presentation/splash_page.dart';
import '../features/auth/presentation/login_page.dart';
import '../features/dashboard/presentation/pages/dashboard_page.dart';
import '../features/auth/presentation/forgetpassword_page.dart';
import '../features/reports/presentation/sales_reports_page.dart';
import '../features/activities/presentation/activities_page.dart';
import '../features/customers/presentation/customers_page.dart';

final appNavigatorKey = GlobalKey<NavigatorState>();

final appRouterProvider = Provider<GoRouter>((ref) {
  return GoRouter(
    navigatorKey: appNavigatorKey,
    initialLocation: '/splash',
    routes: [
      GoRoute(path: '/splash', builder: (context, state) => const SplashPage()),
      GoRoute(path: '/login', builder: (context, state) => const LoginPage()),
      for (final section in [
        'treasury',
        'purchases',
        'sales',
        'marketers',
        'customers',
        'activities',
        'reports',
        'notifications',
        'settings',
        'account',
      ])
        GoRoute(
          path: '/$section',
          redirect: (context, state) =>
              '/dashboard/$section${state.uri.hasQuery ? '?${state.uri.query}' : ''}',
        ),
      GoRoute(
        path: '/dashboard',
        builder: (context, state) => const DashboardPage(),
        routes: [
          GoRoute(
            path: 'treasury',
            builder: (context, state) => const TreasuryPage(),
          ),
          GoRoute(
            path: 'account',
            builder: (context, state) => const AccountPage(),
          ),
          GoRoute(
            path: 'settings',
            builder: (context, state) => const SettingsPage(),
          ),
          GoRoute(
            path: 'purchases',
            builder: (context, state) => const PurchaseInvoicePage(),
          ),
          GoRoute(
            path: 'sales',
            builder: (context, state) => const InvoicePage(),
          ),
          GoRoute(
            path: 'marketers',
            builder: (context, state) => const MarketersPage(),
          ),
          GoRoute(
            path: 'customers',
            builder: (context, state) => const CustomersPage(),
          ),
          GoRoute(
            path: 'activities',
            builder: (context, state) => ActivitiesPage(
              createOnOpen: state.uri.queryParameters['create'] == 'true',
            ),
          ),
          GoRoute(
            path: 'reports',
            builder: (context, state) => const SalesReportsPage(),
          ),
          GoRoute(
            path: 'notifications',
            builder: (context, state) => const NotificationsPage(),
          ),
        ],
      ),
      GoRoute(
        path: '/forgot-password',
        pageBuilder: (context, state) => CustomTransitionPage(
          key: state.pageKey,
          transitionDuration: const Duration(milliseconds: 350),
          child: const ForgetpasswordPage(),
          transitionsBuilder: (context, animation, secondaryAnimation, child) {
            final offset = Tween(
              begin: const Offset(-1, 0),
              end: Offset.zero,
            ).chain(CurveTween(curve: Curves.easeOutCubic));
            return SlideTransition(
              position: animation.drive(offset),
              child: child,
            );
          },
        ),
      ),
    ],
  );
});
