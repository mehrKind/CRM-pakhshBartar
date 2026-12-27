import 'dart:math';
import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';
import 'package:persian_datetime_picker/persian_datetime_picker.dart';
import '../../core/widgets/crm_icon.dart';
import '../../core/widgets/manager_drawer.dart';
import '../../core/widgets/manager_bottom_bar.dart';
import '../../core/widgets/persian_pickers.dart';
import '../auth/data/datasources/auth_storage.dart';
import '../purchases/data/purchases_api.dart';

class TreasuryApi extends PurchasesApi {
  @override
  String get base => super.base.replaceFirst('purchases/', 'treasury/');
  @override
  String get cachePrefix => 'treasury:';
}

const blue = Color(0xFF1454F3);
const methods = {
  'CHEQUE': 'چک',
  'CASH': 'نقد',
  'POS': 'پوز',
  'TRANSFER': 'حواله',
};
String digits(String s) => s
    .replaceAllMapped(RegExp('[۰-۹]'), (m) => '${'۰۱۲۳۴۵۶۷۸۹'.indexOf(m[0]!)}')
    .replaceAll(RegExp('[,٬]'), '');
String ref() {
  final r = Random.secure();
  final h = List.generate(32, (_) => r.nextInt(16).toRadixString(16)).join();
  return '${h.substring(0, 8)}-${h.substring(8, 12)}-4${h.substring(13, 16)}-a${h.substring(17, 20)}-${h.substring(20)}';
}

class TreasuryPage extends StatefulWidget {
  const TreasuryPage({super.key, this.api});
  final TreasuryApi? api;
  @override
  State<TreasuryPage> createState() => _TreasuryState();
}

class _TreasuryState extends State<TreasuryPage> {
  late final api = widget.api ?? TreasuryApi();
  final scaffold = GlobalKey<ScaffoldState>();
  final form = GlobalKey<FormState>();
  final fields = {
    for (final k in [
      'party_name',
      'amount',
      'reference_number',
      'sayad_id',
      'account_number',
      'bank_account',
      'description',
    ])
      k: TextEditingController(),
  };
  String? method, direction, error;
  String reference = ref();
  int? customer;
  bool saving = false;
  DateTime date = DateTime.now(), due = DateTime.now();
  @override
  void dispose() {
    for (final f in fields.values) {
      f.dispose();
    }
    super.dispose();
  }

  void reset() {
    setState(() {
      method = null;
      direction = null;
      error = null;
      customer = null;
      reference = ref();
      for (final f in fields.values) {
        f.clear();
      }
    });
  }

  Future<void> party() async {
    try {
      final result = await api.request('parties/', query: {'search': ''});
      if (!mounted) return;
      if (direction == 'IN') {
        final selected = await showDialog<Map>(
          context: context,
          builder: (c) => SimpleDialog(
            title: const Text('انتخاب مشتری'),
            children: [
              for (final p in result['customers'])
                SimpleDialogOption(
                  onPressed: () => Navigator.pop(c, p),
                  child: Text('${p['name']}'),
                ),
            ],
          ),
        );
        if (selected != null && mounted) {
          setState(() {
            customer = selected['id'] as int;
            fields['party_name']!.text = '${selected['name']}';
          });
        }
      } else {
        final selected = await showDialog<String>(
          context: context,
          builder: (c) => SimpleDialog(
            title: const Text('انتخاب تأمین‌کننده'),
            children: [
              for (final p in result['suppliers'])
                SimpleDialogOption(
                  onPressed: () => Navigator.pop(c, p),
                  child: Text('$p'),
                ),
            ],
          ),
        );
        if (selected != null && mounted) {
          setState(() => fields['party_name']!.text = selected);
        }
      }
    } catch (_) {
      if (mounted) setState(() => error = 'دریافت طرف حساب ناموفق بود.');
    }
  }

  Future<void> save() async {
    if (saving || !form.currentState!.validate()) return;
    if (direction == 'IN' && customer == null) {
      setState(() => error = 'مشتری را انتخاب کنید.');
      return;
    }
    setState(() {
      saving = true;
      error = null;
    });
    try {
      await api.request(
        '',
        method: 'POST',
        body: {
          'client_reference': reference,
          'direction': direction,
          'method': method,
          'party_name': fields['party_name']!.text.trim(),
          if (customer != null) 'customer': customer,
          'amount': digits(fields['amount']!.text),
          'date': date.toIso8601String().substring(0, 10),
          if (method == 'CHEQUE')
            'due_date': due.toIso8601String().substring(0, 10),
          for (final k in [
            'reference_number',
            'sayad_id',
            'account_number',
            'bank_account',
            'description',
          ])
            k: digits(fields[k]!.text.trim()),
        },
      );
      if (mounted) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(const SnackBar(content: Text('با موفقیت ثبت شد.')));
        reset();
      }
    } catch (_) {
      if (mounted) {
        setState(
          () =>
              error = 'ثبت انجام نشد؛ اطلاعات و ارتباط با سرور را بررسی کنید.',
        );
      }
    } finally {
      if (mounted) setState(() => saving = false);
    }
  }

  Widget field(
    String key,
    String label, {
    bool required = true,
    bool number = false,
    int lines = 1,
  }) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      Text(
        label,
        style: const TextStyle(fontWeight: FontWeight.bold, fontSize: 12),
      ),
      const SizedBox(height: 8),
      TextFormField(
        key: ValueKey(key),
        controller: fields[key],
        enabled: !saving,
        readOnly: key == 'party_name' && direction == 'IN',
        onTap: key == 'party_name' ? party : null,
        maxLines: lines,
        keyboardType: number ? TextInputType.number : TextInputType.text,
        decoration: InputDecoration(
          filled: true,
          fillColor: Colors.white,
          border: OutlineInputBorder(
            borderRadius: BorderRadius.circular(12),
            borderSide: BorderSide.none,
          ),
          suffixIcon: key == 'party_name'
              ? const Icon(Icons.keyboard_arrow_down)
              : null,
        ),
        validator: (v) {
          if (required && (v == null || v.trim().isEmpty)) {
            return 'این قسمت را کامل کنید';
          }
          if (key == 'amount' && ((num.tryParse(digits(v ?? '')) ?? 0) <= 0)) {
            return 'مبلغ مثبت وارد کنید';
          }
          if (key == 'sayad_id' &&
              !RegExp(r'^\d{16}$').hasMatch(digits(v ?? ''))) {
            return 'شناسه صیادی ۱۶ رقمی وارد کنید';
          }
          return null;
        },
      ),
    ],
  );
  Widget dateField(bool maturity) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      Text(
        maturity
            ? 'تاریخ سررسید چک'
            : method == 'CHEQUE'
            ? (direction == 'IN' ? 'تاریخ دریافت چک' : 'تاریخ پرداخت چک')
            : 'تاریخ',
        style: const TextStyle(fontSize: 12, fontWeight: FontWeight.bold),
      ),
      const SizedBox(height: 8),
      FilledButton.icon(
        style: FilledButton.styleFrom(
          backgroundColor: Colors.white,
          foregroundColor: Colors.grey,
          minimumSize: const Size(0, 48),
        ),
        onPressed: saving
            ? null
            : () async {
                final d = await showJalaliDatePicker(
                  context: context,
                  initialDate: Jalali.fromDateTime(maturity ? due : date),
                  lastDate: maturity ? Jalali(1450, 12, 29) : Jalali.now(),
                );
                if (d != null && mounted) {
                  setState(() {
                    if (maturity) {
                      due = d.toDateTime();
                    } else {
                      date = d.toDateTime();
                    }
                  });
                }
              },
        icon: const Icon(Icons.calendar_today_outlined, size: 20),
        label: Text(
          Jalali.fromDateTime(maturity ? due : date).formatCompactDate(),
          style: const TextStyle(fontSize: 11),
        ),
      ),
    ],
  );
  Widget pair(Widget a, Widget b) => Row(
    crossAxisAlignment: CrossAxisAlignment.start,
    children: [
      Expanded(child: a),
      const SizedBox(width: 10),
      Expanded(child: b),
    ],
  );
  Widget menu(String dir, String title) => Container(
    margin: const EdgeInsets.only(bottom: 24),
    padding: const EdgeInsets.all(24),
    decoration: BoxDecoration(
      color: blue,
      borderRadius: BorderRadius.circular(12),
    ),
    child: Column(
      children: [
        Text(
          title,
          style: const TextStyle(
            color: Colors.white,
            fontWeight: FontWeight.bold,
          ),
        ),
        const SizedBox(height: 22),
        for (final m in methods.entries)
          Padding(
            padding: const EdgeInsets.only(bottom: 10),
            child: Material(
              color: Colors.white,
              borderRadius: BorderRadius.circular(12),
              child: ListTile(
                title: Text(
                  '${dir == 'IN' ? 'دریافت' : 'پرداخت'} ${m.value}',
                  style: const TextStyle(
                    fontSize: 13,
                    fontWeight: FontWeight.bold,
                  ),
                ),
                trailing: const Icon(
                  Icons.chevron_left,
                  textDirection: TextDirection.ltr,
                  color: blue,
                ),
                onTap: () => setState(() {
                  direction = dir;
                  method = m.key;
                  error = null;
                }),
              ),
            ),
          ),
      ],
    ),
  );
  @override
  Widget build(BuildContext context) => Directionality(
    textDirection: TextDirection.rtl,
    child: PopScope(
      canPop: method == null && !saving,
      onPopInvokedWithResult: (didPop, _) {
        if (!didPop && !saving) reset();
      },
      child: Scaffold(
        key: scaffold,
        extendBody: true,
        drawer: ManagerDrawer(
          currentPath: '/treasury',
          onLogout: () async {
            await AuthStorage.deleteToken();
            if (context.mounted) context.go('/login');
          },
        ),
        bottomNavigationBar: ManagerBottomBar(
          reports: false,
          homeSelected: false,
          onAdd: saving ? null : reset,
        ),
        body: Container(
          decoration: const BoxDecoration(
            gradient: LinearGradient(
              begin: Alignment.topLeft,
              end: Alignment.bottomRight,
              colors: [Color(0xFFF2FAFF), Color(0xFFF1FAFF), Color(0xFFC5E8FF)],
            ),
          ),
          child: SafeArea(
            bottom: false,
            child: SingleChildScrollView(
              child: Center(
                child: ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 700),
                  child: Padding(
                    padding: const EdgeInsets.fromLTRB(26, 8, 26, 130),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        Row(
                          textDirection: TextDirection.rtl,
                          mainAxisAlignment: MainAxisAlignment.spaceBetween,
                          children: [
                            IconButton(
                              tooltip: 'منو',
                              onPressed: () =>
                                  scaffold.currentState?.openDrawer(),
                              icon: const CrmIcon(Icons.menu),
                            ),
                            IconButton(
                              tooltip: 'اعلان‌ها',
                              onPressed: () => context.push('/notifications'),
                              icon: const CrmIcon(
                                Icons.notifications_none_rounded,
                              ),
                            ),
                          ],
                        ),
                        const SizedBox(height: 36),
                        if (method == null) ...[
                          menu('IN', 'دریافتی‌ها'),
                          menu('OUT', 'پرداختی‌ها'),
                        ] else ...[
                          Text(
                            '${direction == 'IN' ? 'دریافت' : 'پرداخت'} ${methods[method]}',
                            textAlign: TextAlign.center,
                            style: const TextStyle(
                              fontWeight: FontWeight.bold,
                              fontSize: 16,
                            ),
                          ),
                          const SizedBox(height: 24),
                          Form(
                            key: form,
                            child: Column(
                              children: [
                                pair(
                                  field(
                                    'party_name',
                                    direction == 'IN' ? 'مشتری' : 'طرف حساب',
                                  ),
                                  method == 'CASH'
                                      ? dateField(false)
                                      : field(
                                          'amount',
                                          'مبلغ (ریال)',
                                          number: true,
                                        ),
                                ),
                                const SizedBox(height: 20),
                                if (method == 'CASH')
                                  field('amount', 'مبلغ (ریال)', number: true)
                                else if (method == 'CHEQUE')
                                  pair(dateField(false), dateField(true))
                                else
                                  pair(
                                    dateField(false),
                                    field(
                                      'reference_number',
                                      method == 'POS'
                                          ? 'شماره پوز'
                                          : 'شماره حواله',
                                    ),
                                  ),
                                if (method == 'CHEQUE') ...[
                                  const SizedBox(height: 20),
                                  field(
                                    'sayad_id',
                                    'شناسه صیادی',
                                    number: true,
                                  ),
                                  const SizedBox(height: 20),
                                  field('account_number', 'شماره حساب'),
                                ],
                                if (method != 'CASH') ...[
                                  const SizedBox(height: 20),
                                  field('bank_account', 'انتخاب حساب بانکی'),
                                ],
                                const SizedBox(height: 20),
                                field(
                                  'description',
                                  'توضیحات',
                                  required: false,
                                  lines: method == 'CASH' ? 6 : 4,
                                ),
                                const SizedBox(height: 36),
                                if (error != null)
                                  Text(
                                    error!,
                                    style: const TextStyle(color: Colors.red),
                                  ),
                                Row(
                                  mainAxisAlignment: MainAxisAlignment.center,
                                  children: [
                                    SizedBox(
                                      width: 125,
                                      child: FilledButton(
                                        onPressed: saving ? null : save,
                                        style: FilledButton.styleFrom(
                                          backgroundColor: blue,
                                        ),
                                        child: Text(
                                          saving ? 'در حال ثبت…' : 'ثبت',
                                        ),
                                      ),
                                    ),
                                    const SizedBox(width: 12),
                                    SizedBox(
                                      width: 125,
                                      child: OutlinedButton(
                                        onPressed: saving ? null : reset,
                                        child: const Text('انصراف'),
                                      ),
                                    ),
                                  ],
                                ),
                                const Text(
                                  'مبالغ به ریال است.',
                                  style: TextStyle(
                                    fontSize: 10,
                                    color: Colors.grey,
                                  ),
                                ),
                              ],
                            ),
                          ),
                        ],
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
  );
}
