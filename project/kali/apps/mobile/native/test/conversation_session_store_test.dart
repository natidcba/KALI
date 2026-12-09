import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:kali_mobile/conversation_session_store.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() => SharedPreferences.setMockInitialValues({}));

  test('stores and restores the active conversation for the same phone profile', () async {
    await KaliConversationSessionStore.save(
      serverUrl: 'https://kali.example',
      deviceId: 'ph_123',
      conversationId: 'cv_0123456789abcdef',
    );
    expect(await KaliConversationSessionStore.load(
      serverUrl: 'https://kali.example',
      deviceId: 'ph_123',
    ), 'cv_0123456789abcdef');
  });

  test('does not reuse a conversation after the server or phone profile changes', () async {
    await KaliConversationSessionStore.save(
      serverUrl: 'https://old.example',
      deviceId: 'ph_old',
      conversationId: 'cv_0123456789abcdef',
    );
    expect(await KaliConversationSessionStore.load(
      serverUrl: 'https://new.example',
      deviceId: 'ph_old',
    ), isNull);
    expect(await KaliConversationSessionStore.load(
      serverUrl: 'https://old.example',
      deviceId: 'ph_old',
    ), isNull);
  });

  test('clears the saved pointer when server history is disabled', () async {
    await KaliConversationSessionStore.save(
      serverUrl: 'https://kali.example',
      deviceId: 'ph_123',
      conversationId: 'cv_0123456789abcdef',
    );
    await KaliConversationSessionStore.save(
      serverUrl: 'https://kali.example',
      deviceId: 'ph_123',
      conversationId: null,
    );
    expect(await KaliConversationSessionStore.load(
      serverUrl: 'https://kali.example',
      deviceId: 'ph_123',
    ), isNull);
  });

  test('rejects malformed conversation identifiers', () async {
    await KaliConversationSessionStore.save(
      serverUrl: 'https://kali.example',
      deviceId: 'ph_123',
      conversationId: 'not-a-conversation-id',
    );
    expect(await KaliConversationSessionStore.load(
      serverUrl: 'https://kali.example',
      deviceId: 'ph_123',
    ), isNull);
  });
}
