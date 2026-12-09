import 'package:flutter_test/flutter_test.dart';
import 'package:kali_mobile/phone_action_service.dart';

void main() {
  group('KALI phone command recognition', () {
    test('recognizes app launch requests', () {
      expect(KaliPhoneActionService.recognizes('Open Spotify'), isTrue);
      expect(KaliPhoneActionService.recognizes('Open Spotify on my phone'), isTrue);
      expect(KaliPhoneActionService.recognizes('please launch YouTube'), isTrue);
      expect(KaliPhoneActionService.recognizes('start YouTube Music'), isTrue);
    });

    test('recognizes Google and ChatGPT searches', () {
      expect(KaliPhoneActionService.recognizes('Search what is a hippopotamus on Google'), isTrue);
      expect(KaliPhoneActionService.recognizes('Ask what is a hippopotamus on ChatGPT'), isTrue);
      expect(KaliPhoneActionService.recognizes('Search what is a hippopotamus on ChatGPT or Google'), isTrue);
      expect(KaliPhoneActionService.recognizes('Google for the weather forecast'), isTrue);
    });

    test('does not classify ordinary conversation as a phone action', () {
      expect(KaliPhoneActionService.recognizes('Can you explain what a hippopotamus is?'), isFalse);
      expect(KaliPhoneActionService.recognizes('I need advice about studying'), isFalse);
    });
  });
}
