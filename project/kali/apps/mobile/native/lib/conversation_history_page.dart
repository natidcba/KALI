import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'protocol/api_client.dart';

const _historyGold = Color(0xFFD6AE55);
const _historyBg = Color(0xFF090A0D);
const _historySurface = Color(0xFF15171C);

/// Browses only the signed-in phone's saved server conversations.
class KaliConversationHistoryPage extends StatefulWidget {
  const KaliConversationHistoryPage({
    super.key,
    required this.api,
    this.activeConversationId,
  });

  final KaliApiClient api;
  final String? activeConversationId;

  @override
  State<KaliConversationHistoryPage> createState() =>
      _KaliConversationHistoryPageState();
}

class _KaliConversationHistoryPageState
    extends State<KaliConversationHistoryPage> {
  List<Map<String, dynamic>> _conversations = [];
  List<Map<String, dynamic>> _messages = [];
  Map<String, dynamic>? _selected;
  bool _loading = true;
  bool _working = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _loadConversations();
  }

  Future<void> _loadConversations() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final result = await widget.api.conversations();
      result.throwIfError();
      final raw = result.body['conversations'];
      if (raw is! List) {
        throw const FormatException('Invalid conversation history response.');
      }
      if (!mounted) return;
      setState(() {
        _conversations = raw
            .whereType<Map>()
            .map((item) => Map<String, dynamic>.from(item))
            .toList(growable: false);
        _loading = false;
      });
    } catch (_) {
      if (mounted) setState(() {
        _loading = false;
        _error = 'Could not load saved conversations. Check your connection.';
      });
    }
  }

  Future<void> _openConversation(Map<String, dynamic> conversation) async {
    final id = conversation['id']?.toString();
    if (id == null || id.isEmpty || _working) return;
    setState(() {
      _working = true;
      _error = null;
    });
    try {
      final result = await widget.api.conversationMessages(id, limit: 500);
      result.throwIfError();
      final raw = result.body['messages'];
      if (raw is! List) {
        throw const FormatException('Invalid conversation messages response.');
      }
      if (!mounted) return;
      setState(() {
        _selected = conversation;
        _messages = raw
            .whereType<Map>()
            .map((item) => Map<String, dynamic>.from(item))
            .toList(growable: false);
        _working = false;
      });
    } catch (_) {
      if (mounted) setState(() {
        _working = false;
        _error = 'Could not open that conversation.';
      });
    }
  }

  Future<bool> _confirm(String title, String message) async {
    return await showDialog<bool>(
          context: context,
          builder: (context) => AlertDialog(
            backgroundColor: _historySurface,
            title: Text(title),
            content: Text(message),
            actions: [
              TextButton(
                onPressed: () => Navigator.pop(context, false),
                child: const Text('Cancel'),
              ),
              FilledButton(
                style: FilledButton.styleFrom(
                  backgroundColor: _historyGold,
                  foregroundColor: Colors.black,
                ),
                onPressed: () => Navigator.pop(context, true),
                child: const Text('Delete'),
              ),
            ],
          ),
        ) ??
        false;
  }

  Future<void> _renameConversation(Map<String, dynamic> conversation) async {
    final id = conversation['id']?.toString();
    if (id == null || id.isEmpty || _working) return;
    final controller = TextEditingController(
      text: conversation['title']?.toString() ?? 'Conversation',
    );
    final title = await showDialog<String>(
      context: context,
      builder: (context) => AlertDialog(
        backgroundColor: _historySurface,
        title: const Text('Rename conversation'),
        content: TextField(
          controller: controller,
          autofocus: true,
          maxLength: 80,
          textCapitalization: TextCapitalization.sentences,
          decoration: const InputDecoration(
            hintText: 'Conversation title',
            counterStyle: TextStyle(color: Colors.white54),
          ),
          onSubmitted: (value) => Navigator.pop(context, value.trim()),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('Cancel'),
          ),
          FilledButton(
            style: FilledButton.styleFrom(
              backgroundColor: _historyGold,
              foregroundColor: Colors.black,
            ),
            onPressed: () => Navigator.pop(context, controller.text.trim()),
            child: const Text('Save'),
          ),
        ],
      ),
    );
    controller.dispose();
    final cleanTitle = title?.trim() ?? '';
    if (cleanTitle.isEmpty || cleanTitle.length > 80 || !mounted) return;
    setState(() {
      _working = true;
      _error = null;
    });
    try {
      final result = await widget.api.renameConversation(id, cleanTitle);
      result.throwIfError();
      if (!mounted) return;
      setState(() {
        for (final item in _conversations) {
          if (item['id'] == id) item['title'] = cleanTitle;
        }
        if (_selected?['id'] == id) _selected!['title'] = cleanTitle;
        _working = false;
      });
    } catch (_) {
      if (mounted) setState(() {
        _working = false;
        _error = 'Could not rename that conversation.';
      });
    }
  }

  Future<void> _copyConversation(Map<String, dynamic> conversation) async {
    if (_messages.isEmpty) return;
    final title = conversation['title']?.toString() ?? 'KALI conversation';
    final totalMessages = int.tryParse(
          conversation['message_count']?.toString() ?? '',
        ) ??
        _messages.length;
    final isPartial = totalMessages > _messages.length;
    final transcript = <String>[
      title,
      if (isPartial)
        'Export note: showing the most recent ${_messages.length} of $totalMessages messages.',
      '',
      ..._messages.map((message) {
        final role = message['role'] == 'user' ? 'You' : 'KALI';
        final text = message['text']?.toString() ?? '';
        return '$role: $text';
      }),
    ].join('\\n\\n');
    try {
      await Clipboard.setData(ClipboardData(text: transcript));
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(
            isPartial
                ? 'Recent messages copied. Older messages are not included.'
                : 'Conversation copied to clipboard.',
          ),
        ),
      );
    } catch (_) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Could not copy the conversation.')),
      );
    }
  }

  Future<void> _deleteConversation(Map<String, dynamic> conversation) async {
    final id = conversation['id']?.toString();
    if (id == null || id.isEmpty || _working) return;
    final confirmed = await _confirm(
      'Delete conversation?',
      'This permanently deletes this conversation and its saved messages from the KALI server.',
    );
    if (!confirmed || !mounted) return;
    setState(() => _working = true);
    try {
      final result = await widget.api.deleteConversation(id);
      result.throwIfError();
      if (!mounted) return;
      final deletedActive = id == widget.activeConversationId;
      setState(() {
        _conversations.removeWhere((item) => item['id'] == id);
        if (_selected?['id'] == id) {
          _selected = null;
          _messages = [];
        }
        _working = false;
      });
      if (deletedActive && mounted) {
        Navigator.of(context).pop('');
      }
    } catch (_) {
      if (mounted) setState(() {
        _working = false;
        _error = 'Could not delete that conversation.';
      });
    }
  }

  Future<void> _deleteAll() async {
    if (_working || _conversations.isEmpty) return;
    final confirmed = await _confirm(
      'Delete all history?',
      'This permanently deletes every saved KALI conversation and its messages for this phone. This cannot be undone.',
    );
    if (!confirmed || !mounted) return;
    setState(() => _working = true);
    try {
      final result = await widget.api.deleteConversation();
      result.throwIfError();
      if (!mounted) return;
      setState(() {
        _conversations = [];
        _messages = [];
        _selected = null;
        _working = false;
      });
      if (widget.activeConversationId != null && mounted) {
        Navigator.of(context).pop('');
      }
    } catch (_) {
      if (mounted) setState(() {
        _working = false;
        _error = 'Could not clear conversation history.';
      });
    }
  }

  DateTime? _date(dynamic value) {
    if (value is! num) return null;
    return DateTime.fromMillisecondsSinceEpoch(
      (value.toDouble() * 1000).round(),
    );
  }

  String _formatDate(dynamic value) {
    final date = _date(value);
    if (date == null) return 'Saved conversation';
    final local = date.toLocal();
    return '${local.year}-${local.month.toString().padLeft(2, '0')}-'
        '${local.day.toString().padLeft(2, '0')} · '
        '${local.hour.toString().padLeft(2, '0')}:'
        '${local.minute.toString().padLeft(2, '0')}';
  }

  @override
  Widget build(BuildContext context) {
    final selected = _selected;
    return Scaffold(
      backgroundColor: _historyBg,
      appBar: AppBar(
        backgroundColor: _historyBg,
        title: Text(selected == null ? 'Conversation history' : 'Conversation'),
        leading: selected == null
            ? null
            : IconButton(
                tooltip: 'Back to history',
                onPressed: _working
                    ? null
                    : () => setState(() {
                          _selected = null;
                          _messages = [];
                          _error = null;
                        }),
                icon: const Icon(Icons.arrow_back_rounded),
              ),
        actions: [
          if (selected != null) ...[
            IconButton(
              tooltip: 'Copy conversation',
              onPressed: _working || _messages.isEmpty
                  ? null
                  : () => _copyConversation(selected),
              icon: const Icon(Icons.copy_all_outlined),
            ),
            IconButton(
              tooltip: 'Rename conversation',
              onPressed: _working ? null : () => _renameConversation(selected),
              icon: const Icon(Icons.edit_outlined),
            ),
            IconButton(
              tooltip: 'Delete conversation',
              onPressed: _working ? null : () => _deleteConversation(selected),
              icon: const Icon(Icons.delete_outline_rounded),
            ),
          ]
          else ...[
            IconButton(
              tooltip: 'Refresh history',
              onPressed: _loading || _working ? null : _loadConversations,
              icon: const Icon(Icons.refresh_rounded),
            ),
            if (_conversations.isNotEmpty)
              IconButton(
                tooltip: 'Delete all history',
                onPressed: _working ? null : _deleteAll,
                icon: const Icon(Icons.delete_sweep_outlined),
              ),
          ],
        ],
      ),
      body: _loading
          ? const Center(child: CircularProgressIndicator(color: _historyGold))
          : Column(
              children: [
                if (_error != null)
                  Padding(
                    padding: const EdgeInsets.fromLTRB(16, 8, 16, 0),
                    child: Text(_error!, style: const TextStyle(color: Colors.orangeAccent)),
                  ),
                if (selected == null)
                  Expanded(
                    child: _conversations.isEmpty
                        ? const Center(
                            child: Padding(
                              padding: EdgeInsets.all(28),
                              child: Text(
                                'No saved conversations yet. Your chats will appear here when server history is enabled.',
                                textAlign: TextAlign.center,
                                style: TextStyle(color: Colors.white60, height: 1.5),
                              ),
                            ),
                          )
                        : RefreshIndicator(
                            color: _historyGold,
                            onRefresh: _loadConversations,
                            child: ListView.separated(
                              padding: const EdgeInsets.all(16),
                              itemCount: _conversations.length,
                              separatorBuilder: (_, __) => const SizedBox(height: 10),
                              itemBuilder: (context, index) {
                                final item = _conversations[index];
                                final active = item['id'] == widget.activeConversationId;
                                return Container(
                                  decoration: BoxDecoration(
                                    color: _historySurface,
                                    borderRadius: BorderRadius.circular(16),
                                    border: Border.all(
                                      color: active
                                          ? _historyGold.withValues(alpha: 0.55)
                                          : Colors.white10,
                                    ),
                                  ),
                                  child: ListTile(
                                    onTap: _working ? null : () => _openConversation(item),
                                    title: Text(
                                      item['title']?.toString() ?? 'Conversation',
                                      maxLines: 1,
                                      overflow: TextOverflow.ellipsis,
                                      style: const TextStyle(fontWeight: FontWeight.w600),
                                    ),
                                    subtitle: Text(
                                      '${item['message_count'] ?? 0} messages · ${_formatDate(item['updated_at'])}',
                                      style: const TextStyle(color: Colors.white54, fontSize: 12),
                                    ),
                                    trailing: Row(
                                      mainAxisSize: MainAxisSize.min,
                                      children: [
                                        IconButton(
                                          tooltip: 'Rename conversation',
                                          onPressed: _working ? null : () => _renameConversation(item),
                                          icon: const Icon(Icons.edit_outlined, color: Colors.white54),
                                        ),
                                        IconButton(
                                          tooltip: 'Delete conversation',
                                          onPressed: _working ? null : () => _deleteConversation(item),
                                          icon: const Icon(Icons.delete_outline_rounded, color: Colors.white54),
                                        ),
                                      ],
                                    ),
                                  ),
                                );
                              },
                            ),
                          ),
                  )
                else ...[
                  Expanded(
                    child: _working
                        ? const Center(child: CircularProgressIndicator(color: _historyGold))
                        : _messages.isEmpty
                            ? const Center(
                                child: Text('This conversation has no saved messages.',
                                    style: TextStyle(color: Colors.white60)),
                              )
                            : ListView.builder(
                                padding: const EdgeInsets.all(16),
                                itemCount: _messages.length,
                                itemBuilder: (context, index) {
                                  final message = _messages[index];
                                  final isUser = message['role'] == 'user';
                                  return Align(
                                    alignment: isUser ? Alignment.centerRight : Alignment.centerLeft,
                                    child: Container(
                                      constraints: const BoxConstraints(maxWidth: 320),
                                      margin: const EdgeInsets.only(bottom: 10),
                                      padding: const EdgeInsets.all(14),
                                      decoration: BoxDecoration(
                                        color: isUser ? const Color(0xFF29251C) : _historySurface,
                                        borderRadius: BorderRadius.circular(16),
                                        border: Border.all(
                                          color: isUser
                                              ? _historyGold.withValues(alpha: 0.28)
                                              : Colors.white10,
                                        ),
                                      ),
                                      child: Column(
                                        crossAxisAlignment: CrossAxisAlignment.start,
                                        children: [
                                          Text(isUser ? 'You' : 'KALI',
                                              style: const TextStyle(
                                                color: _historyGold,
                                                fontSize: 11,
                                                fontWeight: FontWeight.w700,
                                              )),
                                          const SizedBox(height: 6),
                                          Text(message['text']?.toString() ?? '',
                                              style: const TextStyle(height: 1.45)),
                                        ],
                                      ),
                                    ),
                                  );
                                },
                              ),
                  ),
                  SafeArea(
                    top: false,
                    child: Padding(
                      padding: const EdgeInsets.fromLTRB(16, 8, 16, 16),
                      child: SizedBox(
                        width: double.infinity,
                        child: FilledButton.icon(
                          style: FilledButton.styleFrom(
                            backgroundColor: _historyGold,
                            foregroundColor: Colors.black,
                            padding: const EdgeInsets.symmetric(vertical: 14),
                          ),
                          onPressed: _working
                              ? null
                              : () => Navigator.of(context).pop(selected['id']?.toString()),
                          icon: const Icon(Icons.chat_bubble_outline_rounded),
                          label: const Text('Continue this conversation'),
                        ),
                      ),
                    ),
                  ),
                ],
                if (_working && selected == null)
                  const LinearProgressIndicator(color: _historyGold),
              ],
            ),
    );
  }
}
