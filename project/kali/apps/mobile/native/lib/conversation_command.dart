/// Recognizes only clear, explicit requests to start a fresh conversation.
class KaliConversationCommand {
  static bool isStartNew(String input) {
    final text = input
        .toLowerCase()
        .replaceAll(RegExp(r'[^a-z0-9 ]'), ' ')
        .replaceAll(RegExp(r'\s+'), ' ')
        .trim();
    return const {
      'new chat',
      'start a new chat',
      'start a new conversation',
      'new conversation',
      'begin a new conversation',
      'lets start a new chat',
      'let us start a new chat',
      'lets start a new conversation',
      'let us start a new conversation',
    }.contains(text);
  }
}
