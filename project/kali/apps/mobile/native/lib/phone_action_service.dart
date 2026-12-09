import 'package:url_launcher/url_launcher.dart';

class KaliPhoneActionService {
  static final _openApp = RegExp(
    r'^(?:please\s+)?(?:open|launch|start)\s+(spotify|youtube music|youtube|whatsapp|telegram|chrome|google maps|maps)(?:\s+(?:on|in)\s+my\s+phone)?$',
    caseSensitive: false,
  );
  static final _search = RegExp(
    r'^(?:please\s+)?(?:search|ask|look up|google)\s+(.+?)\s+(?:on|using|with)\s+(google|chatgpt)(?:\s+or\s+(?:on\s+)?(?:google|chatgpt))?$',
    caseSensitive: false,
  );
  static final _directGoogle = RegExp(
    r'^(?:please\s+)?google\s+(?:for\s+)?(.+)$',
    caseSensitive: false,
  );

  static bool recognizes(String text) {
    final value = text.trim();
    return _openApp.hasMatch(value) || _search.hasMatch(value) || _directGoogle.hasMatch(value);
  }

  Future<String?> execute(String text) async {
    final value = text.trim();
    final app = _openApp.firstMatch(value);
    if (app != null) {
      final label = app.group(1)!.toLowerCase();
      final uri = switch (label) {
        'spotify' => Uri.parse('spotify://'),
        'youtube music' => Uri.parse('https://music.youtube.com/'),
        'youtube' => Uri.parse('https://www.youtube.com/'),
        'whatsapp' => Uri.parse('whatsapp://'),
        'telegram' => Uri.parse('tg://'),
        'chrome' => Uri.parse('googlechrome://'),
        'google maps' || 'maps' => Uri.parse('https://maps.google.com/'),
        _ => Uri.parse('https://www.youtube.com/'),
      };
      final opened = await launchUrl(uri, mode: LaunchMode.externalApplication);
      if (opened) return 'Opening $label.';
      return 'I could not open $label. Check that it is installed or available on your phone.';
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
