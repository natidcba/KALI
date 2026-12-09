import 'package:flutter/material.dart';

import 'memory_service.dart';
import 'protocol/api_client.dart';
import 'protocol/ed25519_signer.dart';
import 'protocol/phone_profile_store.dart';

const _memoryGold = Color(0xFFD6AE55);
const _memoryBackground = Color(0xFF090A0D);
const _memorySurface = Color(0xFF15171C);

class KaliMemoryPage extends StatefulWidget {
  const KaliMemoryPage({super.key});
  @override
  State<KaliMemoryPage> createState() => _KaliMemoryPageState();
}

class _KaliMemoryPageState extends State<KaliMemoryPage> {
  List<KaliMemory> _localMemories = const [];
  List<Map<String, dynamic>> _remoteMemories = const [];
  KaliApiClient? _api;
  bool _remoteMemoryEnabled = true;
  bool _loading = true;
  bool _busy = false;

  @override
  void initState() { super.initState(); _load(); }

  Future<void> _load() async {
    final local = await KaliMemoryService.instance.list();
    var api = _api;
    try {
      if (api == null) {
        final profile = await KaliPhoneProfileStore().load();
        final signer = await KaliDeviceKeyStore().load();
        if (profile != null && signer != null) {
          api = KaliApiClient(baseUrl: profile.serverUrl, signer: signer, deviceId: profile.deviceId);
          _api = api;
        }
      }
      if (api != null) {
        final settings = await api.settings();
        settings.throwIfError();
        final memories = await api.memories();
        memories.throwIfError();
        final rawItems = memories.body['items'];
        _remoteMemories = rawItems is List
            ? rawItems.whereType<Map>().map((item) => Map<String, dynamic>.from(item)).toList()
            : <Map<String, dynamic>>[];
        _remoteMemoryEnabled = settings.body['memory_enabled'] as bool? ?? true;
      }
    } catch (_) {
      _api?.close();
      _api = null;
      _remoteMemories = [];
    }
    if (!mounted) return;
    setState(() {
      _localMemories = local;
      _loading = false;
    });
  }

  Future<void> _refresh() async {
    setState(() => _loading = true);
    _api?.close();
    _api = null;
    await _load();
  }

  Future<String?> _askForText({String initial = ''}) async {
    final controller = TextEditingController(text: initial);
    final result = await showDialog<String>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        backgroundColor: _memorySurface,
        title: Text(initial.isEmpty ? 'Add a memory' : 'Edit memory'),
        content: TextField(controller: controller, autofocus: true, minLines: 2, maxLines: 5,
          maxLength: KaliMemoryService.maxContentLength,
          textCapitalization: TextCapitalization.sentences,
          decoration: const InputDecoration(hintText: 'Example: I prefer explanations with worked examples.')),
        actions: [
          TextButton(onPressed: () => Navigator.pop(dialogContext), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(dialogContext, controller.text.trim()), child: const Text('Save')),
        ],
      ));
    controller.dispose();
    if (result == null || result.trim().isEmpty) return null;
    return result.trim();
  }

  Future<void> _editLocal([KaliMemory? memory]) async {
    final value = await _askForText(initial: memory?.content ?? '');
    if (value == null) return;
    try {
      if (memory == null) { await KaliMemoryService.instance.add(value); }
      else { await KaliMemoryService.instance.update(memory.id, value); }
      await _load();
    } catch (error) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(error.toString())));
    }
  }

  Future<void> _editRemote([Map<String, dynamic>? memory]) async {
    final value = await _askForText(initial: memory?['text']?.toString() ?? '');
    if (value == null || _api == null) return;
    setState(() => _busy = true);
    try {
      final added = await _api!.addMemory(value);
      added.throwIfError();
      final id = memory?['id']?.toString();
      if (id != null && id.isNotEmpty) {
        final deleted = await _api!.deleteMemory(id);
        deleted.throwIfError();
      }
      await _load();
    } catch (error) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(error.toString())));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _deleteLocal(KaliMemory memory) async {
    final confirmed = await _confirmDelete();
    if (confirmed != true) return;
    await KaliMemoryService.instance.delete(memory.id);
    await _load();
  }

  Future<void> _deleteRemote(Map<String, dynamic> memory) async {
    final confirmed = await _confirmDelete();
    if (confirmed != true || _api == null) return;
    setState(() => _busy = true);
    try {
      final result = await _api!.deleteMemory(memory['id']?.toString());
      result.throwIfError();
      await _load();
    } catch (error) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(error.toString())));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<bool> _confirmClearAll(String location) async {
    return await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        backgroundColor: _memorySurface,
        title: Text('Clear all $location memories?'),
        content: const Text('This permanently deletes every saved note in this location. This cannot be undone.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(dialogContext, false), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(dialogContext, true), child: const Text('Clear all')),
        ],
      ),
    ) ?? false;
  }

  Future<void> _clearLocalMemories() async {
    if (_localMemories.isEmpty || !await _confirmClearAll('phone')) return;
    setState(() => _busy = true);
    try {
      await KaliMemoryService.instance.clear();
      await _load();
    } catch (error) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(error.toString())));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _clearServerMemories() async {
    final api = _api;
    if (api == null || _remoteMemories.isEmpty || !await _confirmClearAll('server')) return;
    setState(() => _busy = true);
    try {
      final result = await api.deleteMemory();
      result.throwIfError();
      await _load();
    } catch (error) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(error.toString())));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<bool?> _confirmDelete() => showDialog<bool>(
    context: context,
    builder: (dialogContext) => AlertDialog(
      backgroundColor: _memorySurface,
      title: const Text('Delete this memory?'),
      content: const Text('KALI will no longer use this saved note.'),
      actions: [
        TextButton(onPressed: () => Navigator.pop(dialogContext, false), child: const Text('Keep')),
        FilledButton(onPressed: () => Navigator.pop(dialogContext, true), child: const Text('Delete')),
      ],
    ),
  );

  Future<void> _setRemoteMemory(bool enabled) async {
    final api = _api;
    if (api == null) return;
    setState(() => _busy = true);
    try {
      final result = await api.updateSettings({'memory_enabled': enabled});
      result.throwIfError();
      if (!mounted) return;
      setState(() => _remoteMemoryEnabled = enabled);
    } catch (error) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(error.toString())));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Widget _memoryTile(String text, VoidCallback onEdit, VoidCallback onDelete) => Container(
    margin: const EdgeInsets.only(bottom: 9),
    decoration: BoxDecoration(color: _memorySurface, borderRadius: BorderRadius.circular(14)),
    child: ListTile(
      title: Text(text, style: const TextStyle(height: 1.4)),
      trailing: PopupMenuButton<String>(
        onSelected: (value) { if (value == 'edit') onEdit(); if (value == 'delete') onDelete(); },
        itemBuilder: (_) => const [
          PopupMenuItem(value: 'edit', child: Text('Edit')),
          PopupMenuItem(value: 'delete', child: Text('Delete')),
        ],
      ),
    ),
  );

  @override
  void dispose() {
    _api?.close();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    backgroundColor: _memoryBackground,
    appBar: AppBar(title: const Text('KALI memory'), actions: [
      IconButton(tooltip: 'Refresh', onPressed: _loading || _busy ? null : _refresh, icon: const Icon(Icons.refresh_rounded)),
      PopupMenuButton<String>(
        enabled: !_loading && !_busy,
        onSelected: (value) {
          if (value == 'clear_phone') _clearLocalMemories();
          if (value == 'clear_server') _clearServerMemories();
        },
        itemBuilder: (_) => [
          const PopupMenuItem(value: 'clear_phone', child: Text('Clear all phone memories')),
          if (_api != null)
            const PopupMenuItem(value: 'clear_server', child: Text('Clear all server memories')),
        ],
      ),
    ]),
    floatingActionButton: FloatingActionButton(
      backgroundColor: _memoryGold, foregroundColor: Colors.black,
      onPressed: _busy ? null : () => _api == null ? _editLocal() : _editRemote(),
      child: const Icon(Icons.add_rounded),
    ),
    body: _loading
      ? const Center(child: CircularProgressIndicator(color: _memoryGold))
      : ListView(padding: const EdgeInsets.fromLTRB(18, 12, 18, 90), children: [
          if (_api != null) ...[
            const Text('AI memory on your KALI server', style: TextStyle(fontSize: 18, fontWeight: FontWeight.w700)),
            const SizedBox(height: 5),
            const Text('When enabled, these notes can personalize AI conversations for this phone.', style: TextStyle(color: Colors.white54, height: 1.4, fontSize: 12)),
            SwitchListTile(
              contentPadding: EdgeInsets.zero,
              title: const Text('Use saved memories in AI replies'),
              subtitle: Text(_remoteMemoryEnabled ? 'Enabled for normal chats; private chats do not use memory.' : 'Disabled. Your saved notes remain stored.'),
              value: _remoteMemoryEnabled,
              activeThumbColor: _memoryGold,
              onChanged: _busy ? null : _setRemoteMemory,
            ),
            Row(children: [
              const Expanded(child: Text('Server memories', style: TextStyle(fontWeight: FontWeight.w600))),
              TextButton.icon(onPressed: _busy ? null : () => _editRemote(), icon: const Icon(Icons.add_rounded), label: const Text('Add')),
            ]),
            if (_remoteMemories.isEmpty)
              const Padding(padding: EdgeInsets.only(bottom: 12), child: Text('No server memories saved yet.', style: TextStyle(color: Colors.white54)))
            else
              ..._remoteMemories.map((item) => _memoryTile(
                item['text']?.toString() ?? '',
                () => _editRemote(item),
                () => _deleteRemote(item),
              )),
            const SizedBox(height: 18),
            const Divider(color: Colors.white12),
          ] else ...[
            const Text('Server memory is unavailable. Pair this phone with your KALI server to use memories in AI conversations.', style: TextStyle(color: Colors.white54, height: 1.4)),
            const SizedBox(height: 18),
          ],
          Row(children: [
            const Expanded(child: Text('Memories stored only on this phone', style: TextStyle(fontSize: 17, fontWeight: FontWeight.w700))),
            TextButton.icon(onPressed: _busy ? null : () => _editLocal(), icon: const Icon(Icons.add_rounded), label: const Text('Add')),
          ]),
          if (_localMemories.isEmpty)
            const Padding(padding: EdgeInsets.only(top: 8), child: Text('No phone-only memories saved.', style: TextStyle(color: Colors.white54)))
          else
            ..._localMemories.map((memory) => _memoryTile(
              memory.content,
              () => _editLocal(memory),
              () => _deleteLocal(memory),
            )),
          const SizedBox(height: 10),
          const Text('Phone-only notes are not sent to the server. Server memories are stored for this paired phone and can be disabled above without deleting them. Do not save passwords or recovery secrets.', style: TextStyle(color: Colors.white38, fontSize: 11, height: 1.5)),
        ]),
  );
}
