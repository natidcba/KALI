import 'package:flutter/material.dart';

import 'assistant_preferences.dart';

const _gold = Color(0xFFD6AE55);
const _surface = Color(0xFF15171C);

class KaliAssistantSettingsPage extends StatefulWidget {
  const KaliAssistantSettingsPage({super.key});

  @override
  State<KaliAssistantSettingsPage> createState() => _KaliAssistantSettingsPageState();
}

class _KaliAssistantSettingsPageState extends State<KaliAssistantSettingsPage> {
  final _name = TextEditingController(text: KaliAssistantPreferences.defaultName);
  final _wake = TextEditingController(text: KaliAssistantPreferences.defaultWakePhrase);
  final _greeting = TextEditingController(text: KaliAssistantPreferences.defaultGreeting);
  bool _loading = true;
  bool _saving = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    final values = await Future.wait([
      KaliAssistantPreferences.name(),
      KaliAssistantPreferences.wakePhrase(),
      KaliAssistantPreferences.greeting(),
    ]);
    if (!mounted) return;
    _name.text = values[0];
    _wake.text = values[1];
    _greeting.text = values[2];
    setState(() => _loading = false);
  }

  Future<void> _save() async {
    if (_name.text.trim().isEmpty || _wake.text.trim().isEmpty || _greeting.text.trim().isEmpty) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Please fill in all three fields.')),
      );
      return;
    }
    setState(() => _saving = true);
    await KaliAssistantPreferences.save(
      name: _name.text,
      wakePhrase: _wake.text,
      greeting: _greeting.text,
    );
    if (!mounted) return;
    setState(() => _saving = false);
    ScaffoldMessenger.of(context).showSnackBar(
      const SnackBar(content: Text('Assistant preferences saved on this phone.')),
    );
  }

  @override
  void dispose() {
    _name.dispose();
    _wake.dispose();
    _greeting.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        backgroundColor: const Color(0xFF090A0D),
        appBar: AppBar(title: const Text('Assistant identity')),
        body: _loading
            ? const Center(child: CircularProgressIndicator())
            : ListView(
                padding: const EdgeInsets.all(22),
                children: [
                  const Text('Make KALI yours', style: TextStyle(fontSize: 25, fontWeight: FontWeight.w700)),
                  const SizedBox(height: 8),
                  const Text(
                    'Choose the name you call your assistant, the phrase that should activate her, and the greeting she should use.',
                    style: TextStyle(color: Colors.white60, height: 1.45),
                  ),
                  const SizedBox(height: 24),
                  _field('Assistant name', _name, 'KALI'),
                  const SizedBox(height: 16),
                  _field('Wake phrase', _wake, 'Hey KALI'),
                  const SizedBox(height: 16),
                  _field('Wake response', _greeting, 'Hey Nati'),
                  const SizedBox(height: 18),
                  Container(
                    padding: const EdgeInsets.all(14),
                    decoration: BoxDecoration(
                      color: _surface,
                      borderRadius: BorderRadius.circular(14),
                      border: Border.all(color: _gold.withValues(alpha: 0.22)),
                    ),
                    child: const Text(
                      'These preferences are saved now. Background wake-word listening is a separate feature and is not active yet; push-to-talk remains the working voice mode.',
                      style: TextStyle(color: Colors.white60, height: 1.45, fontSize: 12),
                    ),
                  ),
                  const SizedBox(height: 22),
                  FilledButton.icon(
                    onPressed: _saving ? null : _save,
                    icon: _saving
                        ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
                        : const Icon(Icons.save_rounded),
                    label: Text(_saving ? 'Saving…' : 'Save preferences'),
                  ),
                ],
              ),
      );

  Widget _field(String label, TextEditingController controller, String hint) => Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(label, style: const TextStyle(fontWeight: FontWeight.w600)),
          const SizedBox(height: 8),
          TextField(
            controller: controller,
            textCapitalization: TextCapitalization.sentences,
            decoration: InputDecoration(
              hintText: hint,
              filled: true,
              fillColor: _surface,
              border: OutlineInputBorder(borderRadius: BorderRadius.circular(14), borderSide: BorderSide.none),
            ),
          ),
        ],
      );
}
