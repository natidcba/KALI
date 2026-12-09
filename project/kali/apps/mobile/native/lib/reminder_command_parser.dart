class KaliReminderDraft {
  const KaliReminderDraft({required this.title, required this.scheduledAt});
  final String title; final DateTime scheduledAt;
}
class KaliReminderCommandParser {
  static final _relative = RegExp(r'^remind me to (.+?) in (\d+)\s+(minute|minutes|min|hour|hours|hr|hrs)$', caseSensitive: false);
  static final _clock = RegExp(r'^remind me to (.+?) (?:today )?at (\d{1,2})(?::(\d{2}))?\s*(am|pm)$', caseSensitive: false);
  static final _tomorrow = RegExp(r'^remind me to (.+?) tomorrow at (\d{1,2})(?::(\d{2}))?\s*(am|pm)$', caseSensitive: false);
  static KaliReminderDraft? parse(String input, {DateTime? now}) {
    final current = now ?? DateTime.now(); final value = input.trim(); final rel = _relative.firstMatch(value);
    if (rel != null) { final n = int.tryParse(rel.group(2) ?? ''); if (n == null || n < 1 || n > 10080) return null;
      final unit = rel.group(3)!.toLowerCase(); return KaliReminderDraft(title: rel.group(1)!.trim(), scheduledAt: current.add(Duration(minutes: unit.startsWith('h') ? n * 60 : n))); }
    final tomorrow = _tomorrow.firstMatch(value); final m = tomorrow ?? _clock.firstMatch(value); if (m == null) return null;
    var h = int.tryParse(m.group(2) ?? ''); final min = int.tryParse(m.group(3) ?? '0'); final pm = m.group(4)!.toLowerCase() == 'pm';
    if (h == null || min == null || h < 1 || h > 12 || min < 0 || min > 59) return null;
    h = (h % 12) + (pm ? 12 : 0); var when = DateTime(current.year, current.month, current.day + (tomorrow == null ? 0 : 1), h, min);
    if (tomorrow == null && !when.isAfter(current)) when = when.add(const Duration(days: 1));
    return KaliReminderDraft(title: m.group(1)!.trim(), scheduledAt: when);
  }
}