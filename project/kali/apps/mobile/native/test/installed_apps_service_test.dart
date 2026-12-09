import 'package:flutter_test/flutter_test.dart';
import 'package:kali_mobile/installed_apps_service.dart';

void main() {
  group('KALI installed app command parsing', () {
    test('extracts app name from a natural open command', () {
      expect(
        KaliInstalledAppsService.appNameFromCommand('Hey, open Spotify'),
        isNull,
      );
      expect(
        KaliInstalledAppsService.appNameFromCommand('open Spotify'),
        'Spotify',
      );
      expect(
        KaliInstalledAppsService.appNameFromCommand('Hey Kali, open Spotify'),
        'Spotify',
      );
      expect(
        KaliInstalledAppsService.appNameFromCommand('Hi Kali launch Telegram'),
        'Telegram',
      );
      expect(
        KaliInstalledAppsService.appNameFromCommand('Please launch YouTube Music on my phone'),
        'YouTube Music',
      );
      expect(
        KaliInstalledAppsService.appNameFromCommand('start Telegram'),
        'Telegram',
      );
    });

    test('normalizes app labels for matching', () {
      expect(KaliInstalledAppsService.normalize('YouTube Music'), 'youtubemusic');
      expect(KaliInstalledAppsService.normalize('Google Maps'), 'googlemaps');
      expect(KaliInstalledAppsService.normalize('com.example.my-app'), 'comexamplemyapp');
    });

    test('does not treat unrelated conversation as an app launch', () {
      expect(KaliInstalledAppsService.appNameFromCommand('Can you help me study?'), isNull);
      expect(KaliInstalledAppsService.appNameFromCommand('search for Spotify'), isNull);
    });
  });
}
