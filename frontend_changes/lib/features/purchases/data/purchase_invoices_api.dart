import 'dart:async';
import 'dart:convert';
import 'package:http/http.dart' as http;
import '../../../core/network/API_instractor.dart';
import '../../../core/network/session_cache.dart';
import '../../auth/data/datasources/auth_storage.dart';
import '../../dashboard/data/dashboard_api.dart';

class PurchaseInvoicesApi {
  Future<Map<String, dynamic>> invoiceOptions({String search = ''}) async =>
      Map<String, dynamic>.from(
        await _request(
          'purchases/invoices/options_data/',
          query: {'search': search},
        ),
      );
  Future<Map<String, dynamic>> invoices({
    String search = '',
    String? customer,
    String? kind,
    int page = 1,
  }) async => Map<String, dynamic>.from(
    await _request(
      'purchases/invoices/',
      query: {
        'search': search,
        'page': '$page',
        if (customer != null) 'customer': customer,
        if (kind != null) 'kind': kind,
      },
    ),
  );
  Future<Map<String, dynamic>> invoiceDetail(int id) async =>
      Map<String, dynamic>.from(await _request('purchases/invoices/$id/'));
  Future<String> customerBalance(String id) async => (await _request(
    'purchases/invoices/customer_balance/',
    query: {'customer': id},
  ))['balance'].toString();
  Future<Map<String, dynamic>> saveInvoice(Map<String, dynamic> body) async {
    final result = Map<String, dynamic>.from(
      await _request('purchases/invoices/', body: body, method: 'POST'),
    );
    invalidate();
    SessionCache.clear('customers:');
    SessionCache.clear('reports:');
    SessionCache.clear('purchases:');
    SessionCache.clear('marketers:');
    return result;
  }

  void invalidate() {
    SessionCache.clear('purchases:');
    SessionCache.clear('sales:');
  }

  Future<dynamic> _request(
    String path, {
    Map<String, String>? query,
    Map<String, dynamic>? body,
    String? method,
  }) async {
    final token = await AuthStorage.getToken();
    if (token == null) {
      throw const DashboardException('لطفاً دوباره وارد شوید.', expired: true);
    }
    try {
      final uri = Uri.parse(
        '${ApiInstructor.baseUrl}/$path',
      ).replace(queryParameters: query);
      final headers = {
        'Authorization': 'Bearer $token',
        'Content-Type': 'application/json',
      };
      final request = http.Request(
        method ?? (body == null ? 'GET' : 'PATCH'),
        uri,
      )..headers.addAll(headers);
      if (body != null) request.body = jsonEncode(body);
      final response = await http.Response.fromStream(
        await request.send(),
      ).timeout(const Duration(seconds: 25));
      if (response.statusCode == 401) {
        throw const DashboardException(
          'نشست شما منقضی شده است.',
          expired: true,
        );
      }
      if (response.statusCode == 403) {
        throw const DashboardException('این بخش مخصوص مدیر است.');
      }
      if (response.statusCode == 204) return null;
      final data = jsonDecode(utf8.decode(response.bodyBytes));
      if (response.statusCode >= 400) {
        throw DashboardException(
          data is Map
              ? data.entries.map((e) => '${e.key}: ${e.value}').join('\n')
              : data.toString(),
        );
      }
      return data;
    } on TimeoutException {
      throw const DashboardException('زمان دریافت خرید تمام شد.');
    } on http.ClientException {
      throw const DashboardException('اتصال به سرور برقرار نشد.');
    } on FormatException {
      throw const DashboardException('پاسخ خرید معتبر نیست.');
    }
  }
}
