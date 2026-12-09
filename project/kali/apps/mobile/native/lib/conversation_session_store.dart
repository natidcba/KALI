import 'package:shared_preferences/shared_preferences.dart';

/// Remembers only the active server conversation pointer on this phone.
/// Actual messages remain on the control plane and obey its history setting.
class KaliConversationSessionStore {
  static const _conversationKey = 'kali_active_conversation_v1';
  static const _serverKey = 'kali_active_conversation_server_v1';
  static const _deviceKey = 'kali_active_conversation_device_v1';

  static Future<String?> load({
    required String serverUrl,
    required String deviceId,
  }) async {
    final prefs = await SharedPreferences.getInstance();
    final sameProfile = prefs.getString(_serverKey) == serverUrl &&
        prefs.getString(_deviceKey) == deviceId;
    if (!sameProfile) {
      await clear();
      return null;
    }
    final id = prefs.getString(_conversationKey);
    return id != null && RegExp(r'^cv_[a-f0-9]{16}$').hasMatch(id) ? id : null;
  }

  static Future<void> save({
    required String serverUrl,
    required String deviceId,
    required String? conversationId,
  }) async {
    final prefs = await SharedPreferences.getInstance();
    if (conversationId == null || !RegExp(r'^cv_[a-f0-9]{16}$').hasMatch(conversationId)) {
      await clear();
      return;
    }
    await prefs.setString(_conversationKey, conversationId);
    await prefs.setString(_serverKey, serverUrl);
    await prefs.setString(_deviceKey, deviceId);
  }

  static Future<void> clear() async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.remove(_conversationKey);
    await prefs.remove(_serverKey);
    await prefs.remove(_deviceKey);
  }
}
