// ignore_for_file: deprecated_member_use

import 'package:flutter/material.dart';

import 'pairing_page.dart';

void main() {
  runApp(const KaliApp());
}

const _gold = Color(0xFFD6AE55);
const _background = Color(0xFF090A0D);
const _surface = Color(0xFF15171C);

class KaliApp extends StatelessWidget {
  const KaliApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'KALI',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        brightness: Brightness.dark,
        scaffoldBackgroundColor: _background,
        colorScheme: const ColorScheme.dark(
          primary: _gold,
          secondary: _gold,
          surface: _surface,
        ),
        appBarTheme: const AppBarTheme(
          backgroundColor: _background,
          foregroundColor: Colors.white,
          elevation: 0,
        ),
        navigationBarTheme: NavigationBarThemeData(
          backgroundColor: _surface,
          indicatorColor: _gold.withValues(alpha: 0.16),
          labelTextStyle: WidgetStateProperty.all(
            const TextStyle(fontSize: 11, fontWeight: FontWeight.w600),
          ),
        ),
        cardTheme: CardThemeData(
          color: _surface,
          margin: EdgeInsets.zero,
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(18),
            side: BorderSide(color: Colors.white.withValues(alpha: 0.07)),
          ),
        ),
        filledButtonTheme: FilledButtonThemeData(
          style: FilledButton.styleFrom(
            backgroundColor: _gold,
            foregroundColor: Colors.black,
            minimumSize: const Size(0, 48),
            shape: RoundedRectangleBorder(
              borderRadius: BorderRadius.circular(14),
            ),
          ),
        ),
      ),
      home: const KaliShell(),
    );
  }
}

class KaliShell extends StatefulWidget {
  const KaliShell({super.key});

  @override
  State<KaliShell> createState() => _KaliShellState();
}

class _KaliShellState extends State<KaliShell> {
  int _index = 0;

  static const _pages = [
    _HomePage(),
    _DevicesPage(),
    _ActivityPage(),
    _SettingsPage(),
  ];

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: SafeArea(
        child: IndexedStack(index: _index, children: _pages),
      ),
      bottomNavigationBar: NavigationBar(
        selectedIndex: _index,
        onDestinationSelected: (value) => setState(() => _index = value),
        destinations: const [
          NavigationDestination(
            icon: Icon(Icons.grid_view_rounded),
            label: 'Home',
          ),
          NavigationDestination(
            icon: Icon(Icons.devices_rounded),
            label: 'Devices',
          ),
          NavigationDestination(
            icon: Icon(Icons.history_rounded),
            label: 'Activity',
          ),
          NavigationDestination(
            icon: Icon(Icons.tune_rounded),
            label: 'Settings',
          ),
        ],
      ),
    );
  }
}

class _PageFrame extends StatelessWidget {
  const _PageFrame({required this.title, required this.subtitle, required this.child});

  final String title;
  final String subtitle;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    return CustomScrollView(
      slivers: [
        SliverToBoxAdapter(
          child: Padding(
            padding: const EdgeInsets.fromLTRB(22, 20, 22, 24),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Container(
                      width: 38,
                      height: 38,
                      decoration: BoxDecoration(
                        borderRadius: BorderRadius.circular(12),
                        color: _gold.withValues(alpha: 0.13),
                      ),
                      child: const Icon(Icons.auto_awesome, color: _gold),
                    ),
                    const SizedBox(width: 12),
                    const Text(
                      'KALI',
                      style: TextStyle(
                        letterSpacing: 4,
                        fontSize: 17,
                        fontWeight: FontWeight.w800,
                      ),
                    ),
                    const Spacer(),
                    const _PrototypePill(),
                  ],
                ),
                const SizedBox(height: 30),
                Text(title, style: const TextStyle(fontSize: 29, fontWeight: FontWeight.w700)),
                const SizedBox(height: 6),
                Text(subtitle, style: TextStyle(color: Colors.white.withValues(alpha: 0.55))),
                const SizedBox(height: 24),
                child,
              ],
            ),
          ),
        ),
      ],
    );
  }
}

class _PrototypePill extends StatelessWidget {
  const _PrototypePill();

  @override
  Widget build(BuildContext context) => Container(
        padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 6),
        decoration: BoxDecoration(
          border: Border.all(color: _gold.withValues(alpha: 0.45)),
          borderRadius: BorderRadius.circular(30),
        ),
        child: const Text(
          'UI PREVIEW',
          style: TextStyle(color: _gold, fontSize: 9, letterSpacing: 1.2, fontWeight: FontWeight.bold),
        ),
      );
}

class _HomePage extends StatelessWidget {
  const _HomePage();

  @override
  Widget build(BuildContext context) => _PageFrame(
        title: 'Your command center',
        subtitle: 'Your devices and assistant, in one place.',
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Container(
              padding: const EdgeInsets.all(22),
              decoration: BoxDecoration(
                borderRadius: BorderRadius.circular(22),
                gradient: LinearGradient(
                  begin: Alignment.topLeft,
                  end: Alignment.bottomRight,
                  colors: [_gold.withValues(alpha: 0.19), _surface, _surface],
                ),
                border: Border.all(color: _gold.withValues(alpha: 0.25)),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Icon(Icons.graphic_eq_rounded, color: _gold, size: 30),
                  const SizedBox(height: 18),
                  const Text('KALI is ready to be connected', style: TextStyle(fontSize: 20, fontWeight: FontWeight.w700)),
                  const SizedBox(height: 8),
                  Text(
                    'The native interface is being prepared. No PC is connected in this preview.',
                    style: TextStyle(color: Colors.white.withValues(alpha: 0.65), height: 1.45),
                  ),
                  const SizedBox(height: 18),
                  FilledButton.icon(
                    onPressed: () => _showNotReady(context),
                    icon: const Icon(Icons.mic_none_rounded),
                    label: const Text('Push to talk — coming next'),
                  ),
                ],
              ),
            ),
            const SizedBox(height: 18),
            const Row(
              children: [
                Expanded(child: _StatusCard(icon: Icons.devices_rounded, label: 'Paired PCs', value: '0')),
                SizedBox(width: 12),
                Expanded(child: _StatusCard(icon: Icons.shield_outlined, label: 'Security', value: 'Not paired')),
              ],
            ),
            const SizedBox(height: 18),
            const _SectionHeading('Quick actions'),
            const SizedBox(height: 10),
            _ActionTile(icon: Icons.add_link_rounded, title: 'Pair a computer', subtitle: 'Secure pairing will be enabled in a later build', onTap: () => _showNotReady(context)),
            const SizedBox(height: 10),
            _ActionTile(icon: Icons.folder_open_rounded, title: 'Browse PC files', subtitle: 'Available after a trusted device is connected', onTap: () => _showNotReady(context)),
          ],
        ),
      );
}

class _DevicesPage extends StatelessWidget {
  const _DevicesPage();

  @override
  Widget build(BuildContext context) => _PageFrame(
        title: 'Your devices',
        subtitle: 'Trusted computers connected to this phone.',
        child: Card(
          child: Padding(
            padding: const EdgeInsets.all(24),
            child: Column(
              children: [
                const Icon(Icons.devices_other_rounded, color: _gold, size: 42),
                const SizedBox(height: 14),
                const Text('No paired devices loaded',
                    style: TextStyle(fontSize: 18, fontWeight: FontWeight.w700)),
                const SizedBox(height: 8),
                Text(
                  'Pairing is now available. Connected-device listing and live session controls will be added after the pairing flow is verified.',
                  textAlign: TextAlign.center,
                  style: TextStyle(color: Colors.white.withValues(alpha: 0.6), height: 1.45),
                ),
                const SizedBox(height: 18),
                FilledButton.icon(
                  onPressed: () => Navigator.of(context).push(
                    MaterialPageRoute<void>(
                      builder: (_) => const KaliPairingPage(),
                    ),
                  ),
                  icon: const Icon(Icons.add_link_rounded),
                  label: const Text('Pair a computer'),
                ),
              ],
            ),
          ),
        ),
      );
}

class _ActivityPage extends StatelessWidget {
  const _ActivityPage();

  @override
  Widget build(BuildContext context) => _PageFrame(
        title: 'Activity',
        subtitle: 'A transparent record of assistant actions.',
        child: const Card(
          child: Padding(
            padding: EdgeInsets.all(22),
            child: Column(
              children: [
                Icon(Icons.receipt_long_rounded, color: _gold, size: 38),
                SizedBox(height: 12),
                Text('No activity yet', style: TextStyle(fontSize: 17, fontWeight: FontWeight.w700)),
                SizedBox(height: 6),
                Text('Actions and approvals will appear here after pairing is implemented.',
                    textAlign: TextAlign.center, style: TextStyle(color: Colors.white54)),
              ],
            ),
          ),
        ),
      );
}

class _SettingsPage extends StatelessWidget {
  const _SettingsPage();

  @override
  Widget build(BuildContext context) => _PageFrame(
        title: 'Settings',
        subtitle: 'Control KALI’s access and behavior.',
        child: Column(
          children: const [
            _SettingTile(icon: Icons.lock_outline_rounded, title: 'Security & permissions', subtitle: 'Device keys and approvals'),
            SizedBox(height: 10),
            _SettingTile(icon: Icons.mic_none_rounded, title: 'Voice activation', subtitle: 'Push-to-talk first; wake word is optional'),
            SizedBox(height: 10),
            _SettingTile(icon: Icons.power_settings_new_rounded, title: 'KALI master switch', subtitle: 'Pause assistant connections'),
            SizedBox(height: 10),
            _SettingTile(icon: Icons.info_outline_rounded, title: 'About KALI', subtitle: 'Native app foundation · v0.4 preview'),
          ],
        ),
      );
}

class _StatusCard extends StatelessWidget {
  const _StatusCard({required this.icon, required this.label, required this.value});
  final IconData icon;
  final String label;
  final String value;

  @override
  Widget build(BuildContext context) => Card(
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Icon(icon, color: _gold),
              const SizedBox(height: 16),
              Text(value, style: const TextStyle(fontSize: 18, fontWeight: FontWeight.bold)),
              const SizedBox(height: 4),
              Text(label, style: const TextStyle(color: Colors.white54, fontSize: 12)),
            ],
          ),
        ),
      );
}

class _SectionHeading extends StatelessWidget {
  const _SectionHeading(this.text);
  final String text;

  @override
  Widget build(BuildContext context) => Text(text, style: const TextStyle(fontSize: 17, fontWeight: FontWeight.w700));
}

class _ActionTile extends StatelessWidget {
  const _ActionTile({required this.icon, required this.title, required this.subtitle, required this.onTap});
  final IconData icon;
  final String title;
  final String subtitle;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => Card(
        child: ListTile(
          onTap: onTap,
          leading: Icon(icon, color: _gold),
          title: Text(title, style: const TextStyle(fontWeight: FontWeight.w600)),
          subtitle: Text(subtitle, style: const TextStyle(color: Colors.white54, fontSize: 12)),
          trailing: const Icon(Icons.chevron_right_rounded, color: Colors.white38),
        ),
      );
}

class _SettingTile extends StatelessWidget {
  const _SettingTile({required this.icon, required this.title, required this.subtitle});
  final IconData icon;
  final String title;
  final String subtitle;

  @override
  Widget build(BuildContext context) => Card(
        child: ListTile(
          leading: Icon(icon, color: _gold),
          title: Text(title, style: const TextStyle(fontWeight: FontWeight.w600)),
          subtitle: Text(subtitle, style: const TextStyle(color: Colors.white54, fontSize: 12)),
          trailing: const Icon(Icons.chevron_right_rounded, color: Colors.white38),
        ),
      );
}

void _showNotReady(BuildContext context) {
  showDialog<void>(
    context: context,
    builder: (context) => AlertDialog(
      backgroundColor: _surface,
      title: const Text('Not connected yet'),
      content: const Text(
        'This screen is currently a UI foundation. Secure pairing, voice capture, and device commands are not enabled in this preview.',
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context), child: const Text('Understood')),
      ],
    ),
  );
}
