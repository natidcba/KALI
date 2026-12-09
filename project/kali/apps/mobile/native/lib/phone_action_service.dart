import 'package:url_launcher/url_launcher.dart';
import 'package:flutter/services.dart';

import 'installed_apps_service.dart';

class KaliPhoneActionService {
  static final _search = RegExp(
    r'^(?:please\\s+)?(?:search|ask|look up|google)\\s+(.+?)\\s+(?:on|using|with)\\s+(google|chatgpt)(?:\\s+or\\s+(?:on\\s+)?(?:google|chatgpt))?$',
    caseSensitive: false,
  );
  static final _directGoogle = RegExp(
    r'^(?:please\\s+)?google\\s+(?:for\\s+)?(.+)$',
    caseSensitive: false,
  );

  static bool recognizes(String text) {
    final value = text.trim();
    return KaliInstalledAppsService.appNameFromCommand(value) != null ||
        _search.hasMatch(value) || _directGoogle.hasMatch(value);
  }

  Future<String?> execute(String text) async {
    final value = text.trim();
    final requestedApp = KaliInstalledAppsService.appNameFromCommand(value);
    if (requestedApp != null) {
      try {
        final apps = await KaliInstalledAppsService().listApps();
        final normalized = KaliInstalledAppsService.normalize(requestedApp);
        final exact = apps.where((app) =>
            KaliInstalledAppsService.normalize(app.label) == normalized ||
            KaliInstalledAppsService.normalize(app.packageName.split('.').last) == normalized
        ).toList(growable: false);
        final partial = exact.isEmpty
            ? apps.where((app) =>
                KaliInstalledAppsService.normalize(app.label).contains(normalized)
            ).toList(growable: false)
            : exact;
        if (partial.length == 1) {
          await KaliInstalledAppsService().launch(partial.single);
          return 'Opening ${partial.single.label}.';
        }
        if (partial.length > 1) {
          return 'I found several apps matching "$requestedApp". Open Phone apps and choose the exact app.';
        }
        return 'I could not find a launchable app named "$requestedApp". Open Phone apps to see the available apps.';
      } on MissingPluginException {
        return 'Phone app discovery is not available in this build yet.';
      } on PlatformException catch (error) {
        return error.message ?? 'Android could not open that app.';
      }
    }

    final search = _search.firstMatch(value);
    final directGoogle = _directGoogle.firstMatch(value);
    if (search != null || directGoogle != null) {
      final query = (search?.group(1) ?? directGoogle?.group(1) ?? '').trim();
      final provider = (search?.group(2) ?? 'google').toLowerCase();
      final uri = provider == 'chatgpt'
          ? Uri.https('chatgpt.com', '/', {'q': query})
          : Uri.https('www.google.com', '/search', {'q': query});
      final opened = await launchUrl(uri, mode: LaunchMode.externalApplication);
      if (!opened) return 'I could not open the $provider search.';
      return provider == 'chatgpt'
          ? 'Opening ChatGPT with your question: $query.'
          : 'Searching Google for $query.';
    }
    return null;
  }
}
