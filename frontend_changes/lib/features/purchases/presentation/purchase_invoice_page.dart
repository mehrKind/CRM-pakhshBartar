import 'dart:async';
import 'dart:math';
import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';
import 'package:persian_datetime_picker/persian_datetime_picker.dart';
import '../../../app/theme/app_theme.dart';
import '../../../core/money.dart';
import '../../../core/widgets/crm_icon.dart';
import '../../../core/widgets/persian_pickers.dart';
import '../../../core/widgets/manager_bottom_bar.dart';
import '../../../core/widgets/manager_drawer.dart';
import '../../auth/data/datasources/auth_storage.dart';
import '../../dashboard/data/dashboard_api.dart';
import '../data/purchase_invoices_api.dart';
import 'purchases_page.dart';

const _blue = Color(0xFF1454F3);
const _fieldColor = Color(0xFFEBEFF6);
const _muted = Color(0xFF7C8194);
String _latin(String value) => value
    .replaceAllMapped(RegExp('[۰-۹٠-٩]'), (m) {
      final digit = '۰۱۲۳۴۵۶۷۸۹'.indexOf(m[0]!);
      return '${digit < 0 ? '٠١٢٣٤٥٦٧٨٩'.indexOf(m[0]!) : digit}';
    })
    .replaceAll('٫', '.')
    .replaceAll(RegExp('[,٬]'), '')
    .trim();
double _num(String value) => double.tryParse(_latin(value)) ?? 0;
String _money(num value) =>
    groupedNumber(value.toStringAsFixed(value % 1 == 0 ? 0 : 2));
double _roundMoney(double value) => double.parse(value.toStringAsFixed(2));
List<Map<String, dynamic>> _rows(dynamic value) => (value as List? ?? [])
    .map((r) => Map<String, dynamic>.from(r as Map))
    .toList();
String _reference() {
  final r = Random.secure();
  final bytes = List.generate(16, (_) => r.nextInt(256));
  bytes[6] = (bytes[6] & 15) | 64;
  bytes[8] = (bytes[8] & 63) | 128;
  final hex = bytes.map((b) => b.toRadixString(16).padLeft(2, '0')).join();
  return '${hex.substring(0, 8)}-${hex.substring(8, 12)}-${hex.substring(12, 16)}-${hex.substring(16, 20)}-${hex.substring(20)}';
}

class _Line {
  Map<String, dynamic>? product;
  int? orderItem;
  double? remaining;
  String? savedTotal;
  bool isGift = false;
  final quantity = TextEditingController(text: '1');
  final price = TextEditingController();
  double get total => _num(quantity.text) * _num(price.text);
  void dispose() {
    quantity.dispose();
    price.dispose();
  }
}

class PurchaseInvoicePage extends StatefulWidget {
  const PurchaseInvoicePage({
    super.key,
    this.api,
    this.invoiceId,
    this.initialTab = 0,
  });
  final PurchaseInvoicesApi? api;
  final int? invoiceId;
  final int initialTab;
  @override
  State<PurchaseInvoicePage> createState() => _PurchaseInvoicePageState();
}

class _PurchaseInvoicePageState extends State<PurchaseInvoicePage> {
  late final api = widget.api ?? PurchaseInvoicesApi();
  final scaffold = GlobalKey<ScaffoldState>();
  final discount = TextEditingController();
  final tax = TextEditingController();
  final search = TextEditingController();
  final lines = <_Line>[_Line()];
  Map<String, dynamic>? customer, source, saved;
  double? previousBalance;
  bool loadingBalance = false,
      saving = false,
      loadingList = false,
      more = false;
  late int tab = widget.initialTab;
  int page = 1, listGeneration = 0, customerGeneration = 0;
  bool loadingDetail = false;
  List<Map<String, dynamic>> invoices = [];
  String reference = _reference();
  String? error;
  Timer? debounce;
  DateTime date = DateTime.now().toUtc().add(
    const Duration(hours: 3, minutes: 30),
  );
  bool get returning => tab == 1;
  bool get viewing => widget.invoiceId != null;
  bool get locked => viewing || saving || saved != null;
  double get subtotal => lines.fold(0, (v, l) => v + _roundMoney(l.total));
  double get net => lines.fold(
    0,
    (v, l) =>
        v +
        _roundMoney(
          _num(l.quantity.text) *
              (_num(l.price.text) -
                  _roundMoney(_num(l.price.text) * _num(discount.text) / 100)),
        ),
  );
  double get discountAmount =>
      saved == null ? subtotal - net : _num('${saved!['discount_amount']}');
  double get total => net + _roundMoney(net * _num(tax.text) / 100);

  @override
  void initState() {
    super.initState();
    if (viewing) {
      loadDetail();
    } else if (tab == 2) {
      loadInvoices();
    }
  }

  Future<void> loadDetail() async {
    setState(() {
      loadingDetail = true;
      error = null;
    });
    try {
      final result = await api.invoiceDetail(widget.invoiceId!);
      if (!mounted) return;
      for (final l in lines) {
        l.dispose();
      }
      setState(() {
        saved = result;
        tab = result['kind'] == 'RETURN' ? 1 : 0;
        customer = {
          'id': result['customer'],
          'name': result['customer_display_name'] ?? result['customer_name'],
        };
        date = DateTime.parse('${result['date']}');
        discount.text = '${result['discount_percent']}';
        tax.text = '${result['tax_percent']}';
        previousBalance = result['previous_balance'] == null
            ? null
            : _num('${result['previous_balance']}');
        source = result['source'] == null
            ? null
            : {
                'id': result['source'],
                'number': result['source_number'] ?? '${result['source']}',
              };
        lines.clear();
        for (final item in _rows(result['items'])) {
          final line = _Line()
            ..product = {'id': item['product'], 'name': item['product_name']}
            ..savedTotal = item['line_total']?.toString()
            ..isGift = item['is_gift'] == true;
          line.quantity.text = _num(
            '${item['quantity']}',
          ).toString().replaceFirst(RegExp(r'\.0$'), '');
          line.price.text = _money(_num('${item['unit_price']}'));
          lines.add(line);
        }
      });
    } catch (e) {
      if (mounted) setState(() => error = _message(e));
    } finally {
      if (mounted) setState(() => loadingDetail = false);
    }
  }

  Future<void> openInvoice(Map<String, dynamic> row) async {
    debounce?.cancel();
    final target = await Navigator.push<int>(
      context,
      MaterialPageRoute(
        builder: (_) =>
            PurchaseInvoicePage(api: api, invoiceId: row['id'] as int),
      ),
    );
    if (!mounted || target == null || target == 2) return;
    reset(target: target);
  }

  void showList() {
    debounce?.cancel();
    if (viewing) {
      Navigator.pop(context, 2);
      return;
    }
    setState(() => tab = 2);
    loadInvoices();
  }

  @override
  void dispose() {
    debounce?.cancel();
    discount.dispose();
    tax.dispose();
    search.dispose();
    for (final l in lines) {
      l.dispose();
    }
    super.dispose();
  }

  void reset({int? target}) {
    customerGeneration++;
    for (final l in lines) {
      l.dispose();
    }
    setState(() {
      lines.clear();
      lines.add(_Line());
      customer = source = saved = null;
      previousBalance = null;
      loadingBalance = false;
      discount.clear();
      tax.clear();
      error = null;
      date = DateTime.now().toUtc().add(const Duration(hours: 3, minutes: 30));
      reference = _reference();
      if (target != null) tab = target;
    });
  }

  Future<void> selectCustomer() async {
    final input = TextEditingController(
      text: customer?['name']?.toString() ?? '',
    );
    final name = await showDialog<String>(
      context: context,
      builder: (context) => Directionality(
        textDirection: TextDirection.rtl,
        child: AlertDialog(
          title: const Text('تأمین‌کننده'),
          content: TextField(
            key: const ValueKey('supplier-name'),
            controller: input,
            autofocus: true,
            decoration: const InputDecoration(
              hintText: 'نام تأمین‌کننده را وارد کنید',
            ),
            onSubmitted: (v) {
              if (v.trim().isNotEmpty) Navigator.pop(context, v.trim());
            },
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(context),
              child: const Text('انصراف'),
            ),
            TextButton(
              onPressed: () {
                if (input.text.trim().isNotEmpty) {
                  Navigator.pop(context, input.text.trim());
                }
              },
              child: const Text('انتخاب'),
            ),
          ],
        ),
      ),
    );
    if (!mounted || name == null) return;
    final selected = <String, dynamic>{'id': name, 'name': name};
    if (!mounted) return;
    if (returning && customer?['id'] != selected['id']) {
      for (final l in lines) {
        l.dispose();
      }
      lines.clear();
      lines.add(_Line());
      source = null;
      discount.clear();
      tax.clear();
    }
    setState(() {
      customer = selected;
      previousBalance = null;
      loadingBalance = true;
      error = null;
    });
    final generation = ++customerGeneration;
    try {
      final value = await api.customerBalance(selected['id'].toString());
      if (mounted && generation == customerGeneration) {
        setState(() => previousBalance = _num(value));
      }
    } catch (e) {
      if (mounted && generation == customerGeneration) {
        setState(() => error = _message(e));
      }
    } finally {
      if (mounted && generation == customerGeneration) {
        setState(() => loadingBalance = false);
      }
    }
  }

  Future<void> selectSource() async {
    if (customer == null) {
      setState(() => error = 'ابتدا تأمین‌کننده را انتخاب کنید.');
      return;
    }
    final selected = await _pick(
      context,
      title: 'فاکتور خرید مبنا',
      load: (q, p) => api.invoices(
        search: q,
        customer: customer!['id'].toString(),
        kind: 'PURCHASE',
        page: p,
      ),
      label: (r) => '${r['number']} • ${r['date']}',
      eligible: (r) => r['returnable'] == true,
    );
    if (selected == null || !mounted) return;
    try {
      final fresh = await api.invoiceDetail(selected['id'] as int);
      if (!mounted) return;
      final available = _rows(
        fresh['items'],
      ).where((r) => _num('${r['remaining_quantity']}') > 0).toList();
      if (available.isEmpty) {
        setState(() => error = 'این فاکتور کالای قابل برگشت ندارد.');
        return;
      }
      for (final l in lines) {
        l.dispose();
      }
      setState(() {
        source = fresh;
        error = null;
        lines.clear();
        discount.text = '${fresh['discount_percent']}';
        tax.text = '${fresh['tax_percent']}';
        for (final r in available) {
          final l = _Line()
            ..product = {'id': r['product'], 'name': r['product_name']}
            ..orderItem = r['order_item'] as int
            ..remaining = _num('${r['remaining_quantity']}')
            ..isGift = r['is_gift'] == true;
          l.quantity.text = '${r['remaining_quantity']}';
          l.price.text = '${r['unit_price']}';
          lines.add(l);
        }
      });
    } catch (e) {
      if (mounted) setState(() => error = _message(e));
    }
  }

  Future<void> selectProduct(_Line line) async {
    final selected = await _pick(
      context,
      title: 'انتخاب محصول',
      load: (q, p) async {
        final result = await api.invoiceOptions(search: q);
        return {'results': result['products']};
      },
      label: (r) => '${r['name']}',
    );
    if (selected != null && mounted) {
      setState(() {
        line.product = selected;
        line.price.text = line.isGift ? '0' : '${selected['sale_price']}';
      });
    }
  }

  String _message(Object e) => e is DashboardException
      ? e.message
      : 'ارتباط با سرور برقرار نشد. دوباره تلاش کنید.';

  Future<void> loadInvoices({bool append = false}) async {
    final generation = ++listGeneration;
    final next = append ? page + 1 : 1;
    setState(() {
      loadingList = true;
      error = null;
    });
    try {
      final result = await api.invoices(search: search.text.trim(), page: next);
      if (mounted && generation == listGeneration) {
        setState(() {
          invoices = [
            ...(append ? invoices : <Map<String, dynamic>>[]),
            ..._rows(result['results']),
          ];
          more = result['next'] != null;
          page = next;
        });
      }
    } catch (e) {
      if (mounted && generation == listGeneration) {
        setState(() => error = _message(e));
      }
    } finally {
      if (mounted && generation == listGeneration) {
        setState(() => loadingList = false);
      }
    }
  }

  Future<void> save() async {
    if (locked) return;
    String? invalid;
    if (customer == null) {
      invalid = 'تأمین‌کننده را انتخاب کنید.';
    } else if (returning && source == null) {
      invalid = 'فاکتور خرید مبنا را انتخاب کنید.';
    } else if (lines.isEmpty) {
      invalid = 'حداقل یک محصول اضافه کنید.';
    } else if ([
          _num(discount.text),
          _num(tax.text),
        ].any((v) => !v.isFinite || v < 0 || v > 100) ||
        [
          discount.text,
          tax.text,
        ].any((v) => v.isNotEmpty && double.tryParse(_latin(v)) == null)) {
      invalid = 'تخفیف و مالیات باید بین صفر و صد باشند.';
    }
    for (final l in lines) {
      final q = double.tryParse(_latin(l.quantity.text)),
          p = double.tryParse(_latin(l.price.text));
      if (l.product == null ||
          q == null ||
          !q.isFinite ||
          q <= 0 ||
          p == null ||
          !p.isFinite ||
          p < 0) {
        invalid =
            'محصول، تعداد مثبت و قیمت معتبر را برای همه ردیف‌ها وارد کنید.';
        break;
      }
      if (returning && q > (l.remaining ?? 0)) {
        invalid = 'تعداد مرجوعی بیشتر از باقی‌مانده خرید است.';
        break;
      }
    }
    if (invalid != null) {
      setState(() => error = invalid);
      return;
    }
    setState(() {
      saving = true;
      error = null;
    });
    try {
      final result = await api.saveInvoice({
        'client_reference': reference,
        'kind': returning ? 'RETURN' : 'PURCHASE',
        'supplier': customer!['id'],
        if (source != null) 'source': source!['id'],
        'date': date.toIso8601String().substring(0, 10),
        'discount_percent': _latin(discount.text.isEmpty ? '0' : discount.text),
        'tax_percent': _latin(tax.text.isEmpty ? '0' : tax.text),
        'items': [
          for (final l in lines)
            {
              'product': l.product!['id'],
              'quantity': _latin(l.quantity.text),
              'unit_price': l.isGift ? '0' : _latin(l.price.text),
              'is_gift': l.isGift,
              if (l.orderItem != null) 'order_item': l.orderItem,
            },
        ],
      });
      if (mounted) {
        setState(() {
          saved = result;
          previousBalance = _num('${result['previous_balance']}');
        });
      }
    } catch (e) {
      if (mounted) setState(() => error = _message(e));
    } finally {
      if (mounted) setState(() => saving = false);
    }
  }

  InputDecoration decoration(String hint, {Color color = _fieldColor}) =>
      InputDecoration(
        hintText: hint,
        hintStyle: const TextStyle(color: _muted, fontSize: 10),
        filled: true,
        fillColor: color,
        isDense: true,
        contentPadding: const EdgeInsets.symmetric(horizontal: 14, vertical: 7),
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(13),
          borderSide: BorderSide.none,
        ),
        enabledBorder: OutlineInputBorder(
          borderRadius: BorderRadius.circular(13),
          borderSide: BorderSide.none,
        ),
      );

  Widget buttonField(String text, VoidCallback? onTap, IconData? icon) =>
      InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(13),
        child: Container(
          height: 32,
          padding: const EdgeInsets.symmetric(horizontal: 10),
          decoration: BoxDecoration(
            color: _fieldColor,
            borderRadius: BorderRadius.circular(13),
          ),
          child: Row(
            children: [
              Expanded(
                child: Text(
                  text,
                  style: const TextStyle(fontSize: 10, color: _muted),
                  overflow: TextOverflow.ellipsis,
                ),
              ),
              if (icon != null) Icon(icon, size: 22, color: _muted),
            ],
          ),
        ),
      );
  Widget labeled(String title, Widget child) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      Text(
        title,
        style: const TextStyle(fontWeight: FontWeight.bold, fontSize: 12),
      ),
      const SizedBox(height: 6),
      child,
    ],
  );

  Widget header() => Column(
    children: [
      Row(
        mainAxisAlignment: MainAxisAlignment.spaceBetween,
        textDirection: TextDirection.rtl,
        children: [
          IconButton(
            tooltip: 'منو',
            onPressed: () => scaffold.currentState?.openDrawer(),
            icon: const CrmIcon(Icons.menu),
          ),
          IconButton(
            tooltip: 'اعلان‌ها',
            onPressed: () => context.push('/notifications'),
            icon: const CrmIcon(Icons.notifications_none_rounded),
          ),
        ],
      ),
      const SizedBox(height: 12),
      Row(
        children: [
          Expanded(
            flex: 2,
            child: Container(
              height: 44,
              alignment: Alignment.center,
              decoration: BoxDecoration(
                color: _blue,
                borderRadius: BorderRadius.circular(15),
              ),
              child: const Text(
                'ثبت فاکتور خرید',
                style: TextStyle(
                  color: Colors.white,
                  fontWeight: FontWeight.bold,
                  fontSize: 15,
                ),
              ),
            ),
          ),
          const SizedBox(width: 8),
          Expanded(
            child: TextField(
              key: const ValueKey('invoice-search'),
              controller: search,
              readOnly: viewing,
              onSubmitted: (_) => showList(),
              onChanged: (_) {
                debounce?.cancel();
                debounce = Timer(const Duration(milliseconds: 350), () {
                  if (!mounted) return;
                  showList();
                });
              },
              decoration: decoration('شماره فاکتور').copyWith(
                contentPadding: const EdgeInsets.symmetric(
                  horizontal: 6,
                  vertical: 12,
                ),
                suffixIconConstraints: const BoxConstraints(
                  minWidth: 30,
                  minHeight: 40,
                ),
                suffixIcon: IconButton(
                  padding: EdgeInsets.zero,
                  constraints: const BoxConstraints(
                    minWidth: 30,
                    minHeight: 40,
                  ),
                  tooltip: 'جست‌وجوی فاکتور',
                  icon: const Icon(Icons.search, color: _muted, size: 20),
                  onPressed: showList,
                ),
              ),
            ),
          ),
        ],
      ),
      const SizedBox(height: 14),
      Row(
        children: [
          for (var i = 0; i < 3; i++) ...[
            if (i > 0) const SizedBox(width: 10),
            Expanded(
              child: SizedBox(
                height: 32,
                child: TextButton(
                  style: TextButton.styleFrom(
                    padding: const EdgeInsets.symmetric(horizontal: 2),
                    foregroundColor: tab == i ? Colors.white : _muted,
                    backgroundColor: tab == i ? _blue : _fieldColor,
                    shape: RoundedRectangleBorder(
                      borderRadius: BorderRadius.circular(14),
                    ),
                  ),
                  onPressed: saving
                      ? null
                      : () {
                          debounce?.cancel();
                          if (viewing) {
                            if (i != tab) Navigator.pop(context, i);
                            return;
                          }
                          if (i == tab) return;
                          if (i == 2) {
                            setState(() => tab = i);
                            loadInvoices();
                          } else {
                            reset(target: i);
                          }
                        },
                  child: Text(
                    ['فاکتور خرید', 'برگشت از خرید', 'جزئیات خرید'][i],
                    style: const TextStyle(fontSize: 11),
                  ),
                ),
              ),
            ),
          ],
        ],
      ),
    ],
  );

  Widget metadata() {
    final j = Jalali.fromDateTime(date);
    return Column(
      children: [
        const SizedBox(height: 14),
        Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Expanded(
              child: labeled(
                'تأمین‌کننده',
                buttonField(
                  customer?['name']?.toString() ??
                      'نام تأمین‌کننده را وارد کنید',
                  locked ? null : selectCustomer,
                  Icons.keyboard_arrow_down,
                ),
              ),
            ),
            const SizedBox(width: 10),
            Expanded(
              child: labeled(
                'تاریخ فاکتور',
                buttonField(
                  '${j.year}/${j.month.toString().padLeft(2, '0')}/${j.day.toString().padLeft(2, '0')}',
                  locked
                      ? null
                      : () async {
                          final picked = await showJalaliDatePicker(
                            context: context,
                            initialDate: j,
                            firstDate: Jalali(1380),
                            lastDate: Jalali.fromDateTime(
                              DateTime.now().toUtc().add(
                                const Duration(hours: 3, minutes: 30),
                              ),
                            ),
                          );
                          if (picked != null && mounted) {
                            setState(() => date = picked.toDateTime());
                          }
                        },
                  Icons.calendar_today_outlined,
                ),
              ),
            ),
          ],
        ),
        const SizedBox(height: 12),
        Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Expanded(
              child: labeled(
                'شماره فاکتور',
                buttonField(
                  saved?['number']?.toString() ?? 'به صورت خودکار وارد می‌شود',
                  null,
                  null,
                ),
              ),
            ),
            const SizedBox(width: 10),
            Expanded(
              child: labeled(
                'تخفیف کلی',
                Container(
                  decoration: BoxDecoration(
                    color: _fieldColor,
                    borderRadius: BorderRadius.circular(13),
                  ),
                  child: Row(
                    children: [
                      SizedBox(
                        width: 66,
                        child: TextField(
                          key: const ValueKey('invoice-discount'),
                          controller: discount,
                          readOnly: locked || returning,
                          keyboardType: const TextInputType.numberWithOptions(
                            decimal: true,
                          ),
                          onChanged: (_) => setState(() {}),
                          style: const TextStyle(fontSize: 12),
                          decoration: decoration(
                            'درصد',
                          ).copyWith(suffixText: viewing ? '٪' : null),
                        ),
                      ),
                      Container(height: 26, width: 1, color: Colors.black12),
                      Expanded(
                        child: Text(
                          '${_money(discountAmount)} ریال',
                          textAlign: TextAlign.center,
                          style: const TextStyle(color: _muted, fontSize: 11),
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            ),
          ],
        ),
        if (returning) ...[
          const SizedBox(height: 12),
          labeled(
            'فاکتور خرید مبنا',
            buttonField(
              source?['number']?.toString() ??
                  'فاکتور خرید تأمین‌کننده را انتخاب کنید',
              locked ? null : selectSource,
              Icons.keyboard_arrow_down,
            ),
          ),
        ],
      ],
    );
  }

  Widget lineTable(double width, {bool gifts = false}) => Column(
    children: [
      const SizedBox(height: 12),
      Container(
        color: Colors.white.withValues(alpha: .85),
        padding: const EdgeInsets.symmetric(vertical: 14, horizontal: 4),
        child: Row(
          children: [
            for (final entry in [
              (gifts ? 'محصول اشانتیون' : 'محصول', 3),
              ('تعداد', 1),
              ('قیمت واحد', 2),
              ('قیمت کل', 2),
              ('عملیات', 1),
            ])
              Expanded(
                flex: entry.$2,
                child: Text(
                  entry.$1,
                  textAlign: TextAlign.center,
                  style: const TextStyle(
                    fontSize: 11,
                    fontWeight: FontWeight.bold,
                  ),
                ),
              ),
          ],
        ),
      ),
      const SizedBox(height: 14),
      for (final l in lines.where((line) => line.isGift == gifts))
        Padding(
          padding: const EdgeInsets.only(bottom: 12),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Expanded(
                flex: 3,
                child: InkWell(
                  onTap: locked || returning ? null : () => selectProduct(l),
                  child: Container(
                    height: 36,
                    padding: const EdgeInsets.symmetric(horizontal: 8),
                    decoration: BoxDecoration(
                      color: Colors.white,
                      borderRadius: BorderRadius.circular(10),
                    ),
                    child: Row(
                      children: [
                        Expanded(
                          child: Text(
                            l.product?['name']?.toString() ?? 'انتخاب محصول',
                            style: const TextStyle(fontSize: 11),
                            overflow: TextOverflow.ellipsis,
                          ),
                        ),
                        if (!returning)
                          const Icon(Icons.keyboard_arrow_down, size: 18),
                      ],
                    ),
                  ),
                ),
              ),
              const SizedBox(width: 6),
              Expanded(
                child: viewing
                    ? detailCell(l.quantity.text)
                    : TextField(
                        key: ObjectKey(l.quantity),
                        controller: l.quantity,
                        readOnly: locked,
                        keyboardType: const TextInputType.numberWithOptions(
                          decimal: true,
                        ),
                        onChanged: (_) => setState(() {}),
                        textAlign: TextAlign.center,
                        style: const TextStyle(fontSize: 12),
                        decoration: decoration('', color: Colors.white)
                            .copyWith(
                              contentPadding: const EdgeInsets.symmetric(
                                vertical: 10,
                                horizontal: 3,
                              ),
                            ),
                      ),
              ),
              const SizedBox(width: 6),
              Expanded(
                flex: 2,
                child: viewing
                    ? detailCell(l.price.text)
                    : TextField(
                        key: ObjectKey(l.price),
                        controller: l.price,
                        readOnly: locked || returning || l.isGift,
                        keyboardType: const TextInputType.numberWithOptions(
                          decimal: true,
                        ),
                        onChanged: (_) => setState(() {}),
                        textAlign: TextAlign.center,
                        style: const TextStyle(fontSize: 11),
                        decoration: decoration('', color: Colors.white)
                            .copyWith(
                              contentPadding: const EdgeInsets.symmetric(
                                vertical: 10,
                                horizontal: 3,
                              ),
                            ),
                      ),
              ),
              const SizedBox(width: 6),
              Expanded(
                flex: 2,
                child: Container(
                  height: 36,
                  alignment: Alignment.center,
                  decoration: BoxDecoration(
                    color: Colors.white,
                    borderRadius: BorderRadius.circular(10),
                  ),
                  child: FittedBox(
                    fit: BoxFit.scaleDown,
                    child: Text(
                      _money(
                        l.savedTotal == null ? l.total : _num(l.savedTotal!),
                      ),
                      style: const TextStyle(fontSize: 11),
                    ),
                  ),
                ),
              ),
              Expanded(
                child: IconButton(
                  tooltip: 'حذف ردیف',
                  padding: EdgeInsets.zero,
                  constraints: const BoxConstraints(
                    minHeight: 44,
                    minWidth: 24,
                  ),
                  onPressed: locked
                      ? null
                      : () => setState(() {
                          lines.remove(l);
                          l.dispose();
                        }),
                  icon: const Icon(
                    Icons.delete_outline,
                    color: Color(0xFFFF3B30),
                    size: 21,
                  ),
                ),
              ),
            ],
          ),
        ),
      if (!returning && !locked)
        Align(
          alignment: Alignment.centerRight,
          child: TextButton.icon(
            style: TextButton.styleFrom(
              minimumSize: const Size(0, 32),
              tapTargetSize: MaterialTapTargetSize.shrinkWrap,
            ),
            onPressed: () => setState(
              () => lines.add(
                _Line()
                  ..isGift = gifts
                  ..price.text = gifts ? '0' : '',
              ),
            ),
            icon: const Icon(Icons.add, size: 18),
            label: Text(
              gifts ? 'افزودن اشانتیون' : 'افزودن محصول',
              style: const TextStyle(fontSize: 11),
            ),
          ),
        ),
      SizedBox(height: gifts ? 20 : 0),
    ],
  );

  Widget detailCell(String text) => Container(
    height: 36,
    padding: const EdgeInsets.symmetric(horizontal: 4),
    alignment: Alignment.center,
    decoration: BoxDecoration(
      color: Colors.white,
      borderRadius: BorderRadius.circular(10),
    ),
    child: FittedBox(
      fit: BoxFit.scaleDown,
      child: Text(text, style: const TextStyle(fontSize: 11)),
    ),
  );

  Widget totals() => Column(
    children: [
      Container(
        padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 8),
        decoration: BoxDecoration(
          color: Colors.white,
          borderRadius: BorderRadius.circular(12),
        ),
        child: Row(
          children: [
            const Text(
              'درصد مالیات:',
              style: TextStyle(fontSize: 13, fontWeight: FontWeight.bold),
            ),
            const SizedBox(width: 12),
            Expanded(
              child: TextField(
                key: const ValueKey('invoice-tax'),
                controller: tax,
                style: const TextStyle(fontSize: 12),
                readOnly: locked || returning,
                keyboardType: const TextInputType.numberWithOptions(
                  decimal: true,
                ),
                onChanged: (_) => setState(() {}),
                textAlign: TextAlign.center,
                decoration: const InputDecoration(
                  hintText: 'درصد مالیات را وارد کنید',
                  hintStyle: TextStyle(fontSize: 12, color: _muted),
                  border: InputBorder.none,
                  isDense: true,
                  contentPadding: EdgeInsets.symmetric(vertical: 6),
                ),
              ),
            ),
          ],
        ),
      ),
      const SizedBox(height: 14),
      Container(
        padding: const EdgeInsets.symmetric(horizontal: 20),
        decoration: BoxDecoration(
          color: Colors.white,
          borderRadius: BorderRadius.circular(12),
        ),
        child: Column(
          children: [
            summaryRow(
              'جمع کل:',
              '${_money(saved == null ? total : _num('${saved!['total']}'))} ریال',
            ),
            const Divider(height: 1, color: Color(0xFFD0D0D0)),
            summaryRow('تخفیف کل:', '${_money(discountAmount)} ریال'),
            const Divider(height: 1, color: Color(0xFFD0D0D0)),
            summaryRow(
              'بدهی از قبل:',
              loadingBalance
                  ? 'در حال دریافت…'
                  : previousBalance == null
                  ? '—'
                  : '${_money(previousBalance!)} ریال',
            ),
          ],
        ),
      ),
      const SizedBox(height: 22),
      if (viewing)
        Center(
          child: SizedBox(
            width: 128,
            height: 40,
            child: FilledButton(
              key: const ValueKey('close-invoice-detail'),
              onPressed: () => Navigator.pop(context),
              style: FilledButton.styleFrom(backgroundColor: _blue),
              child: const Text('بستن'),
            ),
          ),
        )
      else
        Row(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            SizedBox(
              width: 128,
              height: 40,
              child: FilledButton(
                onPressed: saving
                    ? null
                    : saved != null
                    ? () => reset()
                    : save,
                style: FilledButton.styleFrom(backgroundColor: _blue),
                child: Text(
                  saving
                      ? 'در حال ثبت…'
                      : saved != null
                      ? 'فاکتور جدید'
                      : 'ثبت',
                ),
              ),
            ),
            const SizedBox(width: 12),
            SizedBox(
              width: 128,
              height: 40,
              child: OutlinedButton(
                onPressed: saving ? null : () => reset(),
                style: OutlinedButton.styleFrom(
                  foregroundColor: _blue,
                  side: const BorderSide(color: _blue, width: 1.5),
                ),
                child: const Text('انصراف'),
              ),
            ),
          ],
        ),
      const SizedBox(height: 12),
      const Text(
        'تمام مبالغ به ریال است.',
        style: TextStyle(fontSize: 10, color: _muted),
      ),
    ],
  );
  Widget summaryRow(String title, String value) => Padding(
    padding: const EdgeInsets.symmetric(vertical: 16),
    child: Row(
      children: [
        Text(
          title,
          style: const TextStyle(fontSize: 14, fontWeight: FontWeight.bold),
        ),
        const SizedBox(width: 12),
        Expanded(
          child: Text(
            value,
            textAlign: TextAlign.left,
            style: const TextStyle(fontSize: 13),
          ),
        ),
      ],
    ),
  );

  Widget invoiceList() => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      const SizedBox(height: 30),
      if (loadingList) const LinearProgressIndicator(),
      if (!loadingList && error == null && invoices.isEmpty)
        const Padding(
          padding: EdgeInsets.all(32),
          child: Text('فاکتوری پیدا نشد.', textAlign: TextAlign.center),
        ),
      for (final row in invoices)
        Padding(
          padding: const EdgeInsets.only(bottom: 15),
          child: Container(
            decoration: BoxDecoration(
              borderRadius: BorderRadius.circular(12),
              boxShadow: const [
                BoxShadow(
                  color: Color(0x1984BFFF),
                  blurRadius: 8,
                  offset: Offset(0, 5),
                ),
              ],
            ),
            child: Material(
              color: const Color(0xFFFCFEFF),
              borderRadius: BorderRadius.circular(12),
              child: InkWell(
                key: ValueKey('invoice-card-${row['id']}'),
                borderRadius: BorderRadius.circular(12),
                onTap: () => openInvoice(row),
                child: Padding(
                  padding: const EdgeInsets.symmetric(
                    horizontal: 18,
                    vertical: 9,
                  ),
                  child: Row(
                    children: [
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              '${row['customer_display_name'] ?? row['customer_name']}',
                              style: const TextStyle(
                                fontSize: 13,
                                fontWeight: FontWeight.bold,
                                height: 1.3,
                              ),
                            ),
                            const SizedBox(height: 4),
                            Text(
                              row['kind'] == 'RETURN'
                                  ? 'ثبت برگشت از خرید'
                                  : 'ثبت فاکتور خرید',
                              style: const TextStyle(
                                fontSize: 12,
                                color: Color(0xFF536176),
                                height: 1.3,
                              ),
                            ),
                          ],
                        ),
                      ),
                      const SizedBox(width: 14),
                      const Icon(
                        Icons.chevron_left,
                        textDirection: TextDirection.ltr,
                        color: Color(0xFF087EFF),
                        size: 23,
                      ),
                    ],
                  ),
                ),
              ),
            ),
          ),
        ),
      if (more)
        TextButton(
          onPressed: loadingList ? null : () => loadInvoices(append: true),
          child: const Text('نمایش بیشتر'),
        ),
    ],
  );
  @override
  Widget build(BuildContext context) => Directionality(
    textDirection: TextDirection.rtl,
    child: Theme(
      data: CrmTheme.light,
      child: Scaffold(
        key: scaffold,
        extendBody: true,
        backgroundColor: const Color(0xFFEDF8FF),
        drawer: ManagerDrawer(
          currentPath: '/purchases',
          onLogout: () async {
            await AuthStorage.deleteToken();
            if (context.mounted) context.go('/login');
          },
        ),
        bottomNavigationBar: ManagerBottomBar(
          reports: false,
          homeSelected: false,
          onAdd: saving
              ? null
              : () {
                  if (viewing) {
                    Navigator.pop(context, 0);
                  } else {
                    reset(target: 0);
                  }
                },
        ),
        body: Container(
          decoration: const BoxDecoration(
            gradient: LinearGradient(
              begin: Alignment.topLeft,
              end: Alignment.bottomRight,
              colors: [Color(0xFFF1FAFF), Color(0xFFF3FAFF), Color(0xFFC5E8FF)],
            ),
          ),
          child: SafeArea(
            bottom: false,
            child: LayoutBuilder(
              builder: (context, constraints) => SingleChildScrollView(
                child: Center(
                  child: ConstrainedBox(
                    constraints: const BoxConstraints(maxWidth: 900),
                    child: Padding(
                      padding: const EdgeInsets.fromLTRB(26, 8, 26, 130),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          header(),
                          if (error != null)
                            Padding(
                              padding: const EdgeInsets.only(top: 12),
                              child: Material(
                                color: const Color(0xFFFFEEEE),
                                borderRadius: BorderRadius.circular(12),
                                child: Padding(
                                  padding: const EdgeInsets.all(12),
                                  child: Column(
                                    children: [
                                      Text(
                                        error!,
                                        style: const TextStyle(
                                          color: Colors.red,
                                          fontSize: 12,
                                        ),
                                      ),
                                      if (tab == 2 || viewing)
                                        TextButton(
                                          onPressed: () => viewing
                                              ? loadDetail()
                                              : loadInvoices(),
                                          child: const Text('تلاش مجدد'),
                                        ),
                                    ],
                                  ),
                                ),
                              ),
                            ),
                          if (saved != null && tab != 2 && !viewing)
                            Padding(
                              padding: const EdgeInsets.only(top: 12),
                              child: Text(
                                'فاکتور ${saved!['number']} با موفقیت ثبت شد.',
                                style: const TextStyle(
                                  color: Color(0xFF18794E),
                                  fontWeight: FontWeight.bold,
                                ),
                              ),
                            ),
                          if (loadingDetail)
                            const Padding(
                              padding: EdgeInsets.all(36),
                              child: Center(child: CircularProgressIndicator()),
                            )
                          else if (viewing && saved == null)
                            Center(
                              child: TextButton(
                                onPressed: () => Navigator.pop(context),
                                child: const Text('بستن'),
                              ),
                            )
                          else if (tab == 2)
                            invoiceList()
                          else ...[
                            metadata(),
                            lineTable(constraints.maxWidth),
                            if (!viewing || lines.any((l) => l.isGift))
                              lineTable(constraints.maxWidth, gifts: true),
                            totals(),
                          ],
                          if (!viewing) const SizedBox(height: 12),
                          if (!viewing)
                            TextButton.icon(
                              onPressed: saving
                                  ? null
                                  : () => Navigator.push(
                                      context,
                                      MaterialPageRoute(
                                        builder: (_) => PurchasesPage(),
                                      ),
                                    ),
                              icon: const Icon(Icons.bar_chart, size: 18),
                              label: const Text('مدیریت خرید و موجودی'),
                            ),
                        ],
                      ),
                    ),
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    ),
  );
}

Future<Map<String, dynamic>?> _pick(
  BuildContext context, {
  required String title,
  required Future<Map<String, dynamic>> Function(String, int) load,
  required String Function(Map<String, dynamic>) label,
  bool Function(Map<String, dynamic>)? eligible,
}) => showModalBottomSheet<Map<String, dynamic>>(
  context: context,
  isScrollControlled: true,
  backgroundColor: Colors.white,
  builder: (_) =>
      _Picker(title: title, load: load, label: label, eligible: eligible),
);

class _Picker extends StatefulWidget {
  const _Picker({
    required this.title,
    required this.load,
    required this.label,
    this.eligible,
  });
  final String title;
  final Future<Map<String, dynamic>> Function(String, int) load;
  final String Function(Map<String, dynamic>) label;
  final bool Function(Map<String, dynamic>)? eligible;
  @override
  State<_Picker> createState() => _PickerState();
}

class _PickerState extends State<_Picker> {
  final search = TextEditingController();
  List<Map<String, dynamic>> rows = [];
  bool busy = true, more = false;
  int generation = 0, page = 1;
  String? error;
  Timer? timer;
  @override
  void initState() {
    super.initState();
    load();
  }

  @override
  void dispose() {
    timer?.cancel();
    search.dispose();
    super.dispose();
  }

  Future<void> load({bool append = false}) async {
    final g = ++generation, next = append ? page + 1 : 1;
    setState(() {
      busy = true;
      error = null;
    });
    try {
      final result = await widget.load(search.text.trim(), next);
      if (mounted && g == generation) {
        setState(() {
          rows = [
            ...(append ? rows : <Map<String, dynamic>>[]),
            ..._rows(
              result['results'],
            ).where((r) => widget.eligible?.call(r) ?? true),
          ];
          more = result['next'] != null;
          page = next;
        });
      }
    } catch (e) {
      if (mounted && g == generation) {
        setState(
          () => error = e is DashboardException
              ? e.message
              : 'دریافت اطلاعات ناموفق بود.',
        );
      }
    } finally {
      if (mounted && g == generation) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => Directionality(
    textDirection: TextDirection.rtl,
    child: SafeArea(
      child: SizedBox(
        height: MediaQuery.sizeOf(context).height * .8,
        child: Padding(
          padding: EdgeInsets.fromLTRB(
            20,
            12,
            20,
            MediaQuery.viewInsetsOf(context).bottom,
          ),
          child: Column(
            children: [
              Row(
                children: [
                  Expanded(
                    child: Text(
                      widget.title,
                      style: const TextStyle(fontWeight: FontWeight.bold),
                    ),
                  ),
                  IconButton(
                    onPressed: () => Navigator.pop(context),
                    icon: const Icon(Icons.close),
                  ),
                ],
              ),
              TextField(
                controller: search,
                decoration: const InputDecoration(
                  hintText: 'جست‌وجو',
                  prefixIcon: Icon(Icons.search),
                ),
                onChanged: (_) {
                  timer?.cancel();
                  timer = Timer(
                    const Duration(milliseconds: 300),
                    () => load(),
                  );
                },
              ),
              if (busy) const LinearProgressIndicator(),
              if (error != null) ...[
                Text(error!),
                TextButton(onPressed: load, child: const Text('تلاش مجدد')),
              ],
              Expanded(
                child: ListView(
                  children: [
                    if (!busy && error == null && rows.isEmpty)
                      const Padding(
                        padding: EdgeInsets.all(24),
                        child: Text('موردی پیدا نشد.'),
                      ),
                    for (final row in rows)
                      ListTile(
                        title: Text(widget.label(row)),
                        onTap: () => Navigator.pop(context, row),
                      ),
                    if (more)
                      TextButton(
                        onPressed: busy ? null : () => load(append: true),
                        child: const Text('نمایش بیشتر'),
                      ),
                  ],
                ),
              ),
            ],
          ),
        ),
      ),
    ),
  );
}
