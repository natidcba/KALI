import 'package:flutter/material.dart';
import 'memory_service.dart';

const _memoryGold = Color(0xFFD6AE55);
const _memoryBackground = Color(0xFF090A0D);
const _memorySurface = Color(0xFF15171C);

class KaliMemoryPage extends StatefulWidget {
  const KaliMemoryPage({super.key});
  @override
  State<KaliMemoryPage> createState() => _KaliMemoryPageState();
}

class _KaliMemoryPageState extends State<KaliMemoryPage> {
  List<KaliMemory> _memories = const [];
  bool _loading = true;
  @override
  void initState() { super.initState(); _load(); }

  Future<void> _load() async {
    final items = await KaliMemoryService.instance.list();
    if (!mounted) return;
    setState(() { _memories = items; _loading = false; });
  }

  Future<void> _edit([KaliMemory? memory]) async {
    final controller = TextEditingController(text: memory?.content ?? '');
    final result = await showDialog<String>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        backgroundColor: _memorySurface,
        title: Text(memory == null ? 'Add a memory' : 'Edit memory'),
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
    if (result == null || result.trim().isEmpty) return;
    try {
      if (memory == null) { await KaliMemoryService.instance.add(result); }
      else { await KaliMemoryService.instance.update(memory.id, result); }
      await _load();
    } catch (error) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(error.toString())));
    }
  }

  Future<void> _delete(KaliMemory memory) async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(backgroundColor: _memorySurface,
        title: const Text('Delete this memory?'),
        content: const Text('KALI will no longer keep this note on this phone.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(dialogContext, false), child: const Text('Keep')),
          FilledButton(onPressed: () => Navigator.pop(dialogContext, true), child: const Text('Delete')),
        ]));
    if (confirmed != true) return;
    await KaliMemoryService.instance.delete(memory.id);
    await _load();
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    backgroundColor: _memoryBackground,
    appBar: AppBar(title: const Text('KALI memory'), actions: [
      IconButton(tooltip: 'Add memory', onPressed: () => _edit(), icon: const Icon(Icons.add_rounded, color: _memoryGold)),
    ]),
    floatingActionButton: FloatingActionButton(backgroundColor: _memoryGold, foregroundColor: Colors.black,
      onPressed: () => _edit(), child: const Icon(Icons.add_rounded)),
    body: _loading ? const Center(child: CircularProgressIndicator(color: _memoryGold))
      : _memories.isEmpty
        ? Center(child: Padding(padding: const EdgeInsets.all(28),
            child: Column(mainAxisSize: MainAxisSize.min, children: [
              const Icon(Icons.psychology_alt_outlined, size: 48, color: _memoryGold),
              const SizedBox(height: 14),
              const Text('Your memory is yours to shape', style: TextStyle(fontSize: 19, fontWeight: FontWeight.w700)),
              const SizedBox(height: 8),
              const Text('Add useful preferences or facts you want KALI to keep. Nothing is saved unless you ask or add it here.',
                textAlign: TextAlign.center, style: TextStyle(color: Colors.white60, height: 1.5)),
              const SizedBox(height: 18),
              FilledButton.icon(onPressed: () => _edit(), icon: const Icon(Icons.add_rounded), label: const Text('Add your first memory')),
            ])))
        : ListView(padding: const EdgeInsets.fromLTRB(18, 12, 18, 90), children: [
            Text(_memories.length.toString() + ' of ' + KaliMemoryService.maxMemories.toString() + ' memories',
              style: const TextStyle(color: Colors.white54, fontSize: 12)),
            const SizedBox(height: 12),
            ..._memories.map((memory) => Container(
              margin: const EdgeInsets.only(bottom: 10),
              decoration: BoxDecoration(color: _memorySurface, borderRadius: BorderRadius.circular(15),
                border: Border.all(color: Colors.white.withValues(alpha: 0.06))),
              child: ListTile(contentPadding: const EdgeInsets.fromLTRB(16, 8, 8, 8),
                title: Text(memory.content, style: const TextStyle(height: 1.4)),
                subtitle: Padding(padding: const EdgeInsets.only(top: 7),
                  child: Text('Updated ' + MaterialLocalizations.of(context).formatMediumDate(memory.updatedAt),
                    style: const TextStyle(color: Colors.white38, fontSize: 11))),
                trailing: PopupMenuButton<String>(
                  onSelected: (value) { if (value == 'edit') _edit(memory); if (value == 'delete') _delete(memory); },
                  itemBuilder: (_) => const [PopupMenuItem(value: 'edit', child: Text('Edit')), PopupMenuItem(value: 'delete', child: Text('Delete'))],
                )))),
            const SizedBox(height: 8),
            const Text('Stored locally on this phone. These notes are not currently synced to your PC or sent with cloud chat requests.',
              style: TextStyle(color: Colors.white38, fontSize: 11, height: 1.5)),
          ]),
  );
}
