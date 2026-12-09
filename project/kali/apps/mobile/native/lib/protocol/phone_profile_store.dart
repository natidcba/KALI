import 'package:flutter_secure_storage/flutter_secure_storage.dart';

class KaliPhoneProfile {
  const KaliPhoneProfile({required this.serverUrl, required this.deviceId});
  final String serverUrl;
  final String deviceId;
}

/// Non-secret connection metadata. The signing seed remains in KaliDeviceKeyStore.
class KaliPhoneProfileStore {
  KaliPhoneProfileStore({FlutterSecureStorage? storage})
      : _storage = storage ?? const FlutterSecureStorage(
          aOptions: AndroidOptions(encryptedSharedPreferences: true),
        );

  static const _serverKey = 'kali.phone.server_url.v1';
  static const _deviceKey = 'kali.phone.device_id.v1';
  final FlutterSecureStorage _storage;

  Future<void> save(KaliPhoneProfile profile) async {
    await _storage.write(key: _serverKey, value: profile.serverUrl);
    await _storage.write(key: _deviceKey, value: profile.deviceId);
  }

  Future<KaliPhoneProfile?> load() async {
    final values = await Future.wait([
      _storage.read(key: _serverKey),
      _storage.read(key: _deviceKey),
    ]);
    final server = values[0];
    final device = values[1];
    if (server == null || device == null || server.isEmpty || device.isEmpty) {
      return null;
    }
    return KaliPhoneProfile(serverUrl: server, deviceId: device);
  }

  Future<void> clear() async {
    await _storage.delete(key: _serverKey);
    await _storage.delete(key: _deviceKey);
  }
}
