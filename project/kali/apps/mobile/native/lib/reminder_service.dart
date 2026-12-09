import 'dart:convert';
import 'package:flutter_local_notifications/flutter_local_notifications.dart';
import 'package:flutter_timezone/flutter_timezone.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:timezone/data/latest_all.dart' as tzdata;
import 'package:timezone/timezone.dart' as tz;
class KaliReminder {
  const KaliReminder({required this.id, required this.title, required this.scheduledAt, this.completed = false});
  final int id; final String title; final DateTime scheduledAt; final bool completed;
  Map<String, Object?> toJson() => {'id': id, 'title': title, 'scheduledAt': scheduledAt.toIso8601String(), 'completed': completed};
  factory KaliReminder.fromJson(Map<String, dynamic> j) => KaliReminder(id: j['id'] as int, title: j['title'] as String, scheduledAt: DateTime.parse(j['scheduledAt'] as String), completed: j['completed'] as bool? ?? false);
  KaliReminder copyWith({bool? completed}) => KaliReminder(id: id, title: title, scheduledAt: scheduledAt, completed: completed ?? this.completed);
}
class KaliReminderService {
  KaliReminderService._(); static final instance = KaliReminderService._();
  static const _key = 'kali_local_reminders_v1';
  final _plugin = FlutterLocalNotificationsPlugin(); bool _ready = false; Future<void>? _initializing;
  Future<void> initialize() async {
    if (_ready) return; if (_initializing != null) return _initializing!;
    _initializing = _initialize(); try { await _initializing; } finally { _initializing = null; }
  }
  Future<void> _initialize() async {
    tzdata.initializeTimeZones();
    try { final zone = await FlutterTimezone.getLocalTimezone(); tz.setLocalLocation(tz.getLocation(zone)); } catch (_) {}
    await _plugin.initialize(const InitializationSettings(android: AndroidInitializationSettings('@mipmap/ic_launcher')));
    final android = _plugin.resolvePlatformSpecificImplementation<AndroidFlutterLocalNotificationsPlugin>();
    await android?.requestNotificationsPermission(); _ready = true;
  }
  Future<List<KaliReminder>> list() async {
    final raw = (await SharedPreferences.getInstance()).getString(_key); if (raw == null) return [];
    try { final decoded = jsonDecode(raw) as List; final items = decoded.map((e) => KaliReminder.fromJson(Map<String, dynamic>.from(e as Map))).toList(); items.sort((a,b) => a.scheduledAt.compareTo(b.scheduledAt)); return items; } catch (_) { return []; }
  }
  Future<KaliReminder> add(String title, DateTime when) async {
    await initialize(); final clean = title.trim();
    if (clean.isEmpty) throw ArgumentError('Reminder title cannot be empty.');
    if (!when.isAfter(DateTime.now())) throw ArgumentError('Choose a future time.');
    final items = await list(); var id = DateTime.now().millisecondsSinceEpoch.remainder(2147483647);
    while (items.any((e) => e.id == id)) { id = (id + 1).remainder(2147483647); }
    final item = KaliReminder(id: id, title: clean, scheduledAt: when); items.add(item); await _save(items);
    await _plugin.zonedSchedule(id, 'KALI reminder', clean, tz.TZDateTime.from(when, tz.local),
      const NotificationDetails(android: AndroidNotificationDetails('kali_reminders', 'KALI reminders', channelDescription: 'Reminders created by your KALI assistant.', importance: Importance.high, priority: Priority.high)),
      androidScheduleMode: AndroidScheduleMode.inexactAllowWhileIdle);
    return item;
  }
  Future<void> complete(int id) async {
    await initialize(); final items = await list(); final i = items.indexWhere((e) => e.id == id); if (i < 0) return;
    items[i] = items[i].copyWith(completed: true); await _plugin.cancel(id); await _save(items);
  }
  Future<void> delete(int id) async { await initialize(); final items = await list(); items.removeWhere((e) => e.id == id); await _plugin.cancel(id); await _save(items); }
  Future<void> _save(List<KaliReminder> items) async {
    await (await SharedPreferences.getInstance()).setString(
      _key,
      jsonEncode(items.map((e) => e.toJson()).toList()),
    );
  }
}