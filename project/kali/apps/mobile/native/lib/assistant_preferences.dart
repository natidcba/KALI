import 'package:shared_preferences/shared_preferences.dart';

class KaliAssistantPreferences {
  static const _nameKey = 'assistant_name';
  static const _wakePhraseKey = 'assistant_wake_phrase';
  static const _greetingKey = 'assistant_greeting';

  static const defaultName = 'KALI';
  static const defaultWakePhrase = 'Hey KALI';
  static const defaultGreeting = 'Hey Nati';

  static Future<String> name() async =>
      (await SharedPreferences.getInstance()).getString(_nameKey) ?? defaultName;

  static Future<String> wakePhrase() async =>
      (await SharedPreferences.getInstance()).getString(_wakePhraseKey) ?? defaultWakePhrase;

  static Future<String> greeting() async =>
      (await SharedPreferences.getInstance()).getString(_greetingKey) ?? defaultGreeting;

  static Future<void> save({
    required String name,
    required String wakePhrase,
    required String greeting,
  }) async {
    final store = await SharedPreferences.getInstance();
    await store.setString(_nameKey, name.trim());
    await store.setString(_wakePhraseKey, wakePhrase.trim());
    await store.setString(_greetingKey, greeting.trim());
  }
}
