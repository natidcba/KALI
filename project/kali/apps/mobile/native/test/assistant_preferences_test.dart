import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:kali_mobile/assistant_preferences.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() {
    SharedPreferences.setMockInitialValues({});
  });

  test('assistant identity defaults are stable', () async {
    expect(await KaliAssistantPreferences.name(), 'KALI');
    expect(await KaliAssistantPreferences.wakePhrase(), 'Hey KALI');
    expect(await KaliAssistantPreferences.greeting(), 'Hey Nati');
  });

  test('assistant identity settings persist locally', () async {
    await KaliAssistantPreferences.save(
      name: 'Nova',
      wakePhrase: 'Hello Nova',
      greeting: 'I am here',
    );

    expect(await KaliAssistantPreferences.name(), 'Nova');
    expect(await KaliAssistantPreferences.wakePhrase(), 'Hello Nova');
    expect(await KaliAssistantPreferences.greeting(), 'I am here');
  });
}
