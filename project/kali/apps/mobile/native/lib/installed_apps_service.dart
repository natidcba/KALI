import 'package:flutter/services.dart';

class KaliInstalledApp {
  const KaliInstalledApp({required this.label, required this.packageName});

  final String label;
  final String packageName;

  factory KaliInstalledApp.fromMap(Map<dynamic, dynamic> map) {
    return KaliInstalledApp(
      label: map['label']?.toString() ?? 'Unknown app',
      packageName: map['packageName']?.toString() ?? '',
    );
  }
}

class KaliInstalledAppsService {
  static const MethodChannel _channel =
      MethodChannel('com.negusdigital.kali/installed_apps');

  Future<List<KaliInstalledApp>> listApps() async {
    final raw = await _channel.invokeMethod<List<dynamic>>('listLaunchableApps');
    return (raw ?? const <dynamic>[])
        .whereType<Map<dynamic, dynamic>>()
        .map(KaliInstalledApp.fromMap)
        .where((app) => app.packageName.isNotEmpty)
        .toList(growable: false);
  }

  Future<void> launch(KaliInstalledApp app) async {
    await _channel.invokeMethod<bool>(
      'launchApp',
      <String, Object>{'packageName': app.packageName},
    );
  }

  static String? appNameFromCommand(String input) {
    final normalizedInput = input.trim().replaceFirst(
      RegExp(r'^(?:hey|hi)\s+kali[,\s]+', caseSensitive: false),
      '',
    );
    final match = RegExp(
      r'^(?:please\s+)?(?:open|launch|start)\s+(.+?)(?:\s+(?:on|in)\s+my\s+phone)?$',
      caseSensitive: false,
    ).firstMatch(normalizedInput);
    final name = match?.group(1)?.trim();
    if (name == null || name.isEmpty) return null;
    return name;
  }

  static String normalize(String value) =>
      value.toLowerCase().replaceAll(RegExp(r'[^a-z0-9]'), '');
}
