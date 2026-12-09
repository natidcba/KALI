import 'package:flutter_test/flutter_test.dart';
import 'package:kali_mobile/conversation_command.dart';

void main() {
  test('recognizes explicit fresh conversation requests', () {
    expect(KaliConversationCommand.isStartNew('New chat'), isTrue);
    expect(KaliConversationCommand.isStartNew('Hey KALI, start a new conversation!'), isTrue);
    expect(KaliConversationCommand.isStartNew('Let us start a new chat.'), isTrue);
  });

  test('does not mistake ordinary discussion for a new conversation command', () {
    expect(KaliConversationCommand.isStartNew('Can we discuss a new idea?'), isFalse);
    expect(KaliConversationCommand.isStartNew('I need help starting my business'), isFalse);
    expect(KaliConversationCommand.isStartNew('Continue our previous conversation'), isFalse);
  });
}
