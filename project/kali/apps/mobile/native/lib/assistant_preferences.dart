import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:shared_preferences/shared_preferences.dart';

class KaliAssistantPreferences {
  static const _nameKey = 'assistant_name';
  static const _wakePhraseKey = 'assistant_wake_phrase';
  static const _greetingKey = 'assistant_greeting';
  static const _groqKeyName = 'groq_api_key';

  static const _secureStorage = FlutterSecureStorage();

  static const defaultName = 'KALI';
  static const defaultWakePhrase = 'Hey KALI';
  static const defaultGreeting = 'Hey Nati';

  static Future<String> name() async =>
      (await SharedPreferences.getInstance()).getString(_nameKey) ?? defaultName;

  static Future<String> wakePhrase() async =>
      (await SharedPreferences.getInstance()).getString(_wakePhraseKey) ?? defaultWakePhrase;

  static Future<String> greeting() async =>
      (await SharedPreferences.getInstance()).getString(_greetingKey) ?? defaultGreeting;

  /// Store the Groq credential in Android encrypted secure storage, not ordinary preferences.
  static Future<void> saveGroqApiKey(String apiKey) async {
    final value = apiKey.trim();
    if (value.isEmpty) {
      await _secureStorage.delete(key: _groqKeyName);
    } else {
      await _secureStorage.write(key: _groqKeyName, value: value);
    }
  }

  static Future<bool> hasGroqApiKey() async =>
      (await _secureStorage.read(key: _groqKeyName))?.isNotEmpty ?? false;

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
