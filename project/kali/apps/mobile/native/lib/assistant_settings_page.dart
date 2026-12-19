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
  final _groqKey = TextEditingController();
  bool _loading = true;
  bool _saving = false;
  bool _keySaved = false;
  bool _showKey = false;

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
      KaliAssistantPreferences.hasGroqApiKey(),
    ]);
    if (!mounted) return;
    _name.text = values[0] as String;
    _wake.text = values[1] as String;
    _greeting.text = values[2] as String;
    _keySaved = values[3] as bool;
    setState(() => _loading = false);
  }

  Future<void> _save() async {
    if (_name.text.trim().isEmpty || _wake.text.trim().isEmpty || _greeting.text.trim().isEmpty) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Please fill in all three identity fields.')),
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

  Future<void> _saveGroqKey() async {
    final key = _groqKey.text.trim();
    if (key.isEmpty) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Paste your Groq API key first.')),
      );
      return;
    }
    setState(() => _saving = true);
    await KaliAssistantPreferences.saveGroqApiKey(key);
    _groqKey.clear();
    if (!mounted) return;
    setState(() {
      _keySaved = true;
      _saving = false;
    });
    ScaffoldMessenger.of(context).showSnackBar(
      const SnackBar(content: Text('Groq API key stored securely on this phone.')),
    );
  }

  Future<void> _removeGroqKey() async {
    await KaliAssistantPreferences.saveGroqApiKey('');
    if (!mounted) return;
    setState(() {
      _keySaved = false;
      _groqKey.clear();
    });
    ScaffoldMessenger.of(context).showSnackBar(
      const SnackBar(content: Text('Groq API key removed from this phone.')),
    );
  }

  @override
  void dispose() {
    _name.dispose();
    _wake.dispose();
    _greeting.dispose();
    _groqKey.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Scaffold(
        backgroundColor: const Color(0xFF090A0D),
        appBar: AppBar(title: const Text('Assistant settings')),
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
                  const SizedBox(height: 22),
                  FilledButton.icon(
                    onPressed: _saving ? null : _save,
                    icon: _saving
                        ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
                        : const Icon(Icons.save_rounded),
                    label: Text(_saving ? 'Saving…' : 'Save preferences'),
                  ),
                  const SizedBox(height: 28),
                  const Divider(color: Colors.white12),
                  const SizedBox(height: 18),
                  const Text('AI provider · Groq', style: TextStyle(fontSize: 20, fontWeight: FontWeight.w700)),
                  const SizedBox(height: 8),
                  Text(
                    _keySaved ? 'A Groq API key is saved securely on this phone.' : 'Add your Groq API key to prepare on-device AI configuration.',
                    style: const TextStyle(color: Colors.white60, height: 1.45),
                  ),
                  const SizedBox(height: 14),
                  TextField(
                    controller: _groqKey,
                    obscureText: !_showKey,
                    autocorrect: false,
                    enableSuggestions: false,
                    decoration: InputDecoration(
                      labelText: 'Groq API key',
                      hintText: _keySaved ? 'Saved key · paste a new one to replace' : 'Paste key here',
                      filled: true,
                      fillColor: _surface,
                      suffixIcon: IconButton(
                        onPressed: () => setState(() => _showKey = !_showKey),
                        icon: Icon(_showKey ? Icons.visibility_off_rounded : Icons.visibility_rounded),
                      ),
                      border: OutlineInputBorder(borderRadius: BorderRadius.circular(14), borderSide: BorderSide.none),
                    ),
                  ),
                  const SizedBox(height: 12),
                  FilledButton.icon(
                    onPressed: _saving ? null : _saveGroqKey,
                    icon: const Icon(Icons.lock_outline_rounded),
                    label: Text(_saving ? 'Saving…' : 'Securely save API key'),
                  ),
                  if (_keySaved) ...[
                    const SizedBox(height: 8),
                    OutlinedButton.icon(
                      onPressed: _saving ? null : _removeGroqKey,
                      icon: const Icon(Icons.delete_outline_rounded),
                      label: const Text('Remove saved API key'),
                    ),
                  ],
                  const SizedBox(height: 12),
                  Container(
                    padding: const EdgeInsets.all(14),
                    decoration: BoxDecoration(
                      color: _surface,
                      borderRadius: BorderRadius.circular(14),
                      border: Border.all(color: _gold.withValues(alpha: 0.22)),
                    ),
                    child: const Text(
                      'The key is stored with Android secure storage and is not shown again. This saves the credential locally; the Groq chat connection still needs to be wired and tested. For strongest protection, a future server-side setup is recommended.',
                      style: TextStyle(color: Colors.white60, height: 1.45, fontSize: 12),
                    ),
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
