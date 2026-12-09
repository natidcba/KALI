import 'package:flutter_test/flutter_test.dart';
import 'package:kali_mobile/reminder_command_parser.dart';

void main() {
  group('KALI reminder command parser', () {
    final now = DateTime(2026, 12, 9, 18, 0);

    test('parses a reminder in minutes', () {
      final result = KaliReminderCommandParser.parse(
        'Remind me to study physics in 30 minutes',
        now: now,
      );
      expect(result?.title, 'study physics');
      expect(result?.scheduledAt, now.add(const Duration(minutes: 30)));
    });

    test('parses a reminder in hours', () {
      final result = KaliReminderCommandParser.parse(
        'remind me to call my friend in 2 hours',
        now: now,
      );
      expect(result?.scheduledAt, now.add(const Duration(hours: 2)));
    });

    test('parses a same-day clock time', () {
      final result = KaliReminderCommandParser.parse(
        'remind me to revise chemistry at 7:30 pm',
        now: now,
      );
      expect(result?.title, 'revise chemistry');
      expect(result?.scheduledAt, DateTime(2026, 12, 9, 19, 30));
    });

    test('moves an already-passed same-day time to tomorrow', () {
      final result = KaliReminderCommandParser.parse(
        'remind me to read at 5 pm',
        now: now,
      );
      expect(result?.scheduledAt, DateTime(2026, 12, 10, 17));
    });

    test('parses explicit tomorrow time', () {
      final result = KaliReminderCommandParser.parse(
        'remind me to attend class tomorrow at 8 am',
        now: now,
      );
      expect(result?.scheduledAt, DateTime(2026, 12, 10, 8));
    });

    test('does not misclassify unsupported or malformed requests', () {
      expect(KaliReminderCommandParser.parse('I need help with physics', now: now), isNull);
      expect(KaliReminderCommandParser.parse('remind me to study in 0 minutes', now: now), isNull);
      expect(KaliReminderCommandParser.parse('remind me to study at 15 pm', now: now), isNull);
    });
  });
}
