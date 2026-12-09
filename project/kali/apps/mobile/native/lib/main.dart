// ignore_for_file: deprecated_member_use

import 'package:flutter/cupertino.dart';
import 'package:flutter/material.dart';

import 'assistant_settings_page.dart';
import 'camera_scan_page.dart';
import 'devices_page.dart';
import 'installed_apps_page.dart';
import 'memory_page.dart';
import 'pairing_page.dart';
import 'reminders_page.dart';
import 'voice_page.dart';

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
      scrollBehavior: const MaterialScrollBehavior().copyWith(physics: const BouncingScrollPhysics()),
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        brightness: Brightness.dark,
        pageTransitionsTheme: const PageTransitionsTheme(builders: {
          TargetPlatform.android: _KaliCupertinoTransitionsBuilder(),
          TargetPlatform.iOS: _KaliCupertinoTransitionsBuilder(),
          TargetPlatform.linux: FadeUpwardsPageTransitionsBuilder(),
          TargetPlatform.macOS: _KaliCupertinoTransitionsBuilder(),
          TargetPlatform.windows: FadeUpwardsPageTransitionsBuilder(),
        }),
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
  final Set<int> _visited = {0};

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
        child: IndexedStack(
          index: _index,
          children: List<Widget>.generate(
            _pages.length,
            (index) => _visited.contains(index) ? _pages[index] : const SizedBox.shrink(),
          ),
        ),
      ),
      bottomNavigationBar: NavigationBar(
        selectedIndex: _index,
        onDestinationSelected: (value) => setState(() {
          _visited.add(value);
          _index = value;
        }),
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
          'NATIVE APP',
          style: TextStyle(color: _gold, fontSize: 9, letterSpacing: 1.2, fontWeight: FontWeight.bold),
        ),
      );
}

class _HomePage extends StatelessWidget {
  const _HomePage();

  Future<void> _openVoice(BuildContext context) async {
    await Navigator.of(context).push(
      MaterialPageRoute<void>(builder: (_) => const KaliVoicePage()),
    );
  }

  Future<void> _openCameraScan(BuildContext context) async {
    await Navigator.of(context).push(
      MaterialPageRoute<void>(builder: (_) => const KaliCameraScanPage()),
    );
  }

  Future<void> _openReminders(BuildContext context) async {
    await Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => const KaliRemindersPage()));
  }

  Future<void> _openPairing(BuildContext context) async {
    await Navigator.of(context).push(
      MaterialPageRoute<void>(builder: (_) => const KaliPairingPage()),
    );
  }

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
                  const Text('Connect your first computer',
                      style: TextStyle(fontSize: 20, fontWeight: FontWeight.w700)),
                  const SizedBox(height: 8),
                  Text(
                    'Pair this phone with your KALI PC agent to enable trusted device controls and file transfers.',
                    style: TextStyle(color: Colors.white.withValues(alpha: 0.65), height: 1.45),
                  ),
                  const SizedBox(height: 18),
                  FilledButton.icon(
                    onPressed: () => _openPairing(context),
                    icon: const Icon(Icons.add_link_rounded),
                    label: const Text('Pair a computer'),
                  ),
                ],
              ),
            ),
            const SizedBox(height: 18),
            const Row(
              children: [
                Expanded(child: _StatusCard(icon: Icons.devices_rounded, label: 'Paired PCs', value: 'Open Devices')),
                SizedBox(width: 12),
                Expanded(child: _StatusCard(icon: Icons.shield_outlined, label: 'Security', value: 'Owner approved')),
              ],
            ),
            const SizedBox(height: 18),
            _ActionTile(
              icon: Icons.mic_rounded,
              title: 'Talk to KALI',
              subtitle: 'Try push-to-talk and the selectable voice',
              onTap: () => _openVoice(context),
            ),
            const SizedBox(height: 10),
            _ActionTile(
              icon: Icons.apps_rounded,
              title: 'Phone apps',
              subtitle: 'Find and open apps installed on this phone',
              onTap: () => Navigator.of(context).push(
                MaterialPageRoute<void>(builder: (_) => const KaliInstalledAppsPage()),
              ),
            ),
            const SizedBox(height: 10),
            _ActionTile(
              icon: Icons.document_scanner_rounded,
              title: 'Scan with camera',
              subtitle: 'Read printed text privately on this device',
              onTap: () => _openCameraScan(context),
            ),
            const SizedBox(height: 10),
            _ActionTile(
              icon: Icons.notifications_active_outlined,
              title: 'Reminders & schedule',
              subtitle: 'Create local reminders and manage your day',
              onTap: () => _openReminders(context),
            ),
            const SizedBox(height: 10),
            _ActionTile(
              icon: Icons.psychology_alt_rounded,
              title: 'KALI memory',
              subtitle: 'Review, add, edit or delete saved notes',
              onTap: () => Navigator.of(context).push(
                MaterialPageRoute<void>(builder: (_) => const KaliMemoryPage()),
              ),
            ),
            const SizedBox(height: 18),
            const _SectionHeading('Quick actions'),
            const SizedBox(height: 10),
            _ActionTile(
              icon: Icons.add_link_rounded,
              title: 'Pair a computer',
              subtitle: 'Enter the PC server address and one-time pairing code',
              onTap: () => _openPairing(context),
            ),
            const SizedBox(height: 10),
            _ActionTile(
              icon: Icons.devices_rounded,
              title: 'Manage connected PCs',
              subtitle: 'View status, connect, control or revoke trusted devices',
              onTap: () => _showDevicesHint(context),
            ),
          ],
        ),
      );
}
class _DevicesPage extends StatelessWidget {
  const _DevicesPage();

  @override
  Widget build(BuildContext context) => const KaliDevicesPage();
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
                Text('Actions and approvals will appear here as you use connected features.',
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
          children: [
            _SettingTile(
              icon: Icons.person_outline_rounded,
              title: 'Assistant identity',
              subtitle: 'Change name, wake phrase and greeting',
              onTap: () => Navigator.of(context).push(
                MaterialPageRoute<void>(builder: (_) => const KaliAssistantSettingsPage()),
              ),
            ),
            const SizedBox(height: 10),
            const _SettingTile(icon: Icons.lock_outline_rounded, title: 'Security & permissions', subtitle: 'Device keys and approvals'),
            const SizedBox(height: 10),
            const _SettingTile(icon: Icons.mic_none_rounded, title: 'Voice activation', subtitle: 'Push-to-talk is active; background wake word is not enabled yet'),
            const SizedBox(height: 10),
            const _SettingTile(icon: Icons.power_settings_new_rounded, title: 'KALI master switch', subtitle: 'Pause assistant connections'),
            const SizedBox(height: 10),
            const _SettingTile(icon: Icons.info_outline_rounded, title: 'About KALI', subtitle: 'Native Android app · v0.4'),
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
  const _SettingTile({required this.icon, required this.title, required this.subtitle, this.onTap});
  final IconData icon;
  final String title;
  final String subtitle;
  final VoidCallback? onTap;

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

void _showDevicesHint(BuildContext context) {
  showDialog<void>(
    context: context,
    builder: (context) => AlertDialog(
      backgroundColor: _surface,
      title: const Text('Manage your computers'),
      content: const Text('Open the Devices tab to view and manage paired computers.'),
      actions: [TextButton(onPressed: () => Navigator.pop(context), child: const Text('Got it'))],
    ),
  );
}



class _KaliCupertinoTransitionsBuilder extends PageTransitionsBuilder {
  const _KaliCupertinoTransitionsBuilder();

  @override
  Widget buildTransitions<T>(
    PageRoute<T> route,
    BuildContext context,
    Animation<double> animation,
    Animation<double> secondaryAnimation,
    Widget child,
  ) {
    return CupertinoPageTransition(
      primaryRouteAnimation: animation,
      secondaryRouteAnimation: secondaryAnimation,
      linearTransition: false,
      child: child,
    );
  }
}
