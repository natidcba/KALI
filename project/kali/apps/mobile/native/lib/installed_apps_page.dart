import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'installed_apps_service.dart';

const _appsGold = Color(0xFFD6AE55);
const _appsBackground = Color(0xFF090A0D);
const _appsSurface = Color(0xFF15171C);

class KaliInstalledAppsPage extends StatefulWidget {
  const KaliInstalledAppsPage({super.key});

  @override
  State<KaliInstalledAppsPage> createState() => _KaliInstalledAppsPageState();
}

class _KaliInstalledAppsPageState extends State<KaliInstalledAppsPage> {
  final KaliInstalledAppsService _service = KaliInstalledAppsService();
  final TextEditingController _search = TextEditingController();
  List<KaliInstalledApp> _apps = const [];
  bool _loading = true;
  String? _error;
  String? _launchingPackage;

  @override
  void initState() {
    super.initState();
    _load();
    _search.addListener(() {
      if (mounted) setState(() {});
    });
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final apps = await _service.listApps();
      if (!mounted) return;
      setState(() {
        _apps = apps;
        _loading = false;
      });
    } on PlatformException catch (error) {
      if (!mounted) return;
      setState(() {
        _error = error.message ?? 'Android could not list launchable apps.';
        _loading = false;
      });
    } on MissingPluginException {
      if (!mounted) return;
      setState(() {
        _error = 'The native Android app catalog is not included in this build yet.';
        _loading = false;
      });
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _error = 'Could not load apps: $error';
        _loading = false;
      });
    }
  }

  Future<void> _launch(KaliInstalledApp app) async {
    setState(() => _launchingPackage = app.packageName);
    try {
      await _service.launch(app);
    } on PlatformException catch (error) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(error.message ?? 'Android could not open this app.')),
      );
    } finally {
      if (mounted) setState(() => _launchingPackage = null);
    }
  }

  @override
  void dispose() {
    _search.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final query = KaliInstalledAppsService.normalize(_search.text);
    final visible = _apps.where((app) =>
      query.isEmpty ||
      KaliInstalledAppsService.normalize(app.label).contains(query) ||
      KaliInstalledAppsService.normalize(app.packageName).contains(query)
    ).toList(growable: false);

    return Scaffold(
      backgroundColor: _appsBackground,
      appBar: AppBar(
        title: const Text('Phone apps'),
        actions: [
          IconButton(
            tooltip: 'Refresh app list',
            onPressed: _loading ? null : _load,
            icon: const Icon(Icons.refresh_rounded),
          ),
        ],
      ),
      body: SafeArea(
        child: Column(
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(18, 12, 18, 14),
              child: TextField(
                controller: _search,
                decoration: InputDecoration(
                  hintText: 'Find an installed app',
                  prefixIcon: const Icon(Icons.search_rounded, color: _appsGold),
                  filled: true,
                  fillColor: _appsSurface,
                  border: OutlineInputBorder(
                    borderRadius: BorderRadius.circular(15),
                    borderSide: BorderSide.none,
                  ),
                ),
              ),
            ),
            Expanded(
              child: _loading
                  ? const Center(child: CircularProgressIndicator(color: _appsGold))
                  : _error != null
                      ? Center(
                          child: Padding(
                            padding: const EdgeInsets.all(24),
                            child: Column(
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                const Icon(Icons.apps_rounded, color: _appsGold, size: 42),
                                const SizedBox(height: 12),
                                Text(_error!, textAlign: TextAlign.center),
                                const SizedBox(height: 16),
                                FilledButton.icon(
                                  onPressed: _load,
                                  icon: const Icon(Icons.refresh_rounded),
                                  label: const Text('Try again'),
                                ),
                              ],
                            ),
                          ),
                        )
                      : visible.isEmpty
                          ? Center(
                              child: Text(
                                _apps.isEmpty ? 'No launchable apps were found.' : 'No apps match your search.',
                                style: const TextStyle(color: Colors.white60),
                              ),
                            )
                          : ListView.separated(
                              padding: const EdgeInsets.fromLTRB(16, 0, 16, 24),
                              itemCount: visible.length,
                              separatorBuilder: (_, __) => const SizedBox(height: 7),
                              itemBuilder: (context, index) {
                                final app = visible[index];
                                final launching = _launchingPackage == app.packageName;
                                return Container(
                                  decoration: BoxDecoration(
                                    color: _appsSurface,
                                    borderRadius: BorderRadius.circular(14),
                                  ),
                                  child: ListTile(
                                    leading: Container(
                                      width: 40,
                                      height: 40,
                                      decoration: BoxDecoration(
                                        color: _appsGold.withValues(alpha: 0.12),
                                        borderRadius: BorderRadius.circular(12),
                                      ),
                                      child: const Icon(Icons.apps_rounded, color: _appsGold),
                                    ),
                                    title: Text(app.label, maxLines: 1, overflow: TextOverflow.ellipsis),
                                    subtitle: Text(
                                      app.packageName,
                                      maxLines: 1,
                                      overflow: TextOverflow.ellipsis,
                                      style: const TextStyle(color: Colors.white38, fontSize: 10),
                                    ),
                                    trailing: launching
                                        ? const SizedBox(
                                            width: 20,
                                            height: 20,
                                            child: CircularProgressIndicator(strokeWidth: 2, color: _appsGold),
                                          )
                                        : const Icon(Icons.open_in_new_rounded, color: _appsGold),
                                    onTap: launching ? null : () => _launch(app),
                                  ),
                                );
                              },
                            ),
            ),
          ],
        ),
      ),
    );
  }
}
