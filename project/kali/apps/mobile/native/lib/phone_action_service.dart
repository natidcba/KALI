import 'package:url_launcher/url_launcher.dart';

class KaliPhoneActionService {
  static final _openApp = RegExp(r'^(?:please\s+)?(?:open|launch|start)\s+(spotify|youtube music|youtube)$', caseSensitive: false);
  static final _googleSearch = RegExp(
    r'^(?:please\s+)?(?:search|look up|google)\s+(?:for\s+)?(.+?)\s+(?:on|using|with)\s+google$',
    caseSensitive: false,
  );
    r'^(?:please\s+)?(?:search|ask|look up)\s+(.+?)\s+(?:on|using|with)\s+chatgpt$',
    r'^(?:please\\s+)?(?:search|ask|look up)\\s+(.+?)\\s+(?:on|using|with)\\s+chatgpt$',
    caseSensitive: false,
  );

  static bool recognizes(String text) {
    final value = text.trim();
    return _openApp.hasMatch(value) || _googleSearch.hasMatch(value) || _chatGptSearch.hasMatch(value);
  }

  Future<String?> execute(String text) async {
    final value = text.trim();
    final app = _openApp.firstMatch(value);
    if (app != null) {
      final label = app.group(1)!.toLowerCase();
      final uri = switch (label) {
        'spotify' => Uri.parse('spotify://'),
        'youtube music' => Uri.parse('https://music.youtube.com/'),
        _ => Uri.parse('https://www.youtube.com/'),
      };
      final opened = await launchUrl(uri, mode: LaunchMode.externalApplication);
      if (opened) return 'Opening $label.';
      return 'I could not open $label. Check that it is installed or available on your phone.';
    }

    final google = _googleSearch.firstMatch(value);
    if (google != null) {
      final query = google.group(1)!.trim();
      final uri = Uri.https('www.google.com', '/search', {'q': query});
      final opened = await launchUrl(uri, mode: LaunchMode.externalApplication);
      return opened ? 'Searching Google for $query.' : 'I could not open Google search.';
    }

    final chatGpt = _chatGptSearch.firstMatch(value);
    if (chatGpt != null) {
      final query = chatGpt.group(1)!.trim();
      final uri = Uri.https('chatgpt.com', '/', {'q': query});
      final opened = await launchUrl(uri, mode: LaunchMode.externalApplication);
      return opened ? 'Opening ChatGPT with your question: $query.' : 'I could not open ChatGPT.';
    }
    return null;
  }
}
