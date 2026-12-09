// ignore_for_file: deprecated_member_use

import 'package:flutter/material.dart';

import 'pairing_page.dart';
import 'commands_page.dart';
import 'transfers_page.dart';
import 'protocol/api_client.dart';
import 'protocol/ed25519_signer.dart';
import 'protocol/phone_profile_store.dart';

const _gold = Color(0xFFD6AE55);
const _surface = Color(0xFF15171C);

class KaliDevicesPage extends StatefulWidget {
  const KaliDevicesPage({super.key});

  @override
  State<KaliDevicesPage> createState() => _KaliDevicesPageState();
}

class _KaliDevicesPageState extends State<KaliDevicesPage> {
  final _profileStore = KaliPhoneProfileStore();
  final _keyStore = KaliDeviceKeyStore();
  KaliApiClient? _api;
  List<Map<String, dynamic>> _devices = [];
  bool _loading = true;
  bool _busy = false;
  bool _configured = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _loadDevices();
  }

  @override
  void dispose() {
    _api?.close();
    super.dispose();
  }

  Future<void> _loadDevices() async {
    if (_busy) return;
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final profile = await _profileStore.load();
      if (profile == null) {
        _api?.close();
        _api = null;
        if (!mounted) return;
        setState(() {
          _configured = false;
          _devices = [];
          _loading = false;
        });
        return;
      }
      final signer = await _keyStore.load();
      if (signer == null) {
        throw StateError('This phone has no saved KALI identity key. Pair it again.');
      }
      final oldApi = _api;
      final api = KaliApiClient(
        baseUrl: profile.serverUrl,
        signer: signer,
        deviceId: profile.deviceId,
      );
      _api = api;
      oldApi?.close();
      final result = await api.devices();
      result.throwIfError();
      final raw = result.body['devices'];
      if (raw is! List) {
        throw const FormatException('KALI server returned an invalid device list.');
      }
      final devices = raw
          .whereType<Map>()
          .map((item) => Map<String, dynamic>.from(item))
          .toList(growable: false);
      if (!mounted) return;
      setState(() {
        _configured = true;
        _devices = devices;
        _loading = false;
      });
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _loading = false;
        _error = _friendly(error);
      });
    }
  }

  String _friendly(Object error) {
    if (error is KaliApiException) return '${error.code}: ${error.message}';
    if (error is StateError || error is FormatException) return error.toString();
    return 'Could not load paired computers. Check the server connection.';
  }

  Future<void> _runDeviceAction(
      Map<String, dynamic> device, String action) async {
    if (_busy) return;
    final id = device['id']?.toString();
    if (id == null || id.isEmpty) return;
    final name = device['name']?.toString() ?? 'this computer';
    final isRevoke = action == 'revoke';
    final accepted = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        backgroundColor: _surface,
        title: Text(isRevoke ? 'Remove trusted computer?' :
            action == 'connect' ? 'Connect to $name?' : 'Disconnect from $name?'),
        content: Text(isRevoke
            ? 'This revokes the pairing. You will need to pair this computer again to use it.'
            : action == 'connect'
                ? 'KALI will open a session with this online computer. No commands will run until you request an action.'
                : 'This ends the current KALI session with this computer.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context, false),
              child: const Text('Cancel')),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: Text(isRevoke ? 'Revoke pairing' :
                action == 'connect' ? 'Connect' : 'Disconnect'),
          ),
        ],
      ),
    );
    if (accepted != true || !mounted) return;
    final api = _api;
    if (api == null) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final result = switch (action) {
        'connect' => await api.connectToPc(id),
        'disconnect' => await api.disconnectFromPc(id),
        _ => await api.revokeDevice(id),
      };
      result.throwIfError();
      await _refreshAfterAction(api);
    } catch (error) {
      if (mounted) setState(() => _error = _friendly(error));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _refreshAfterAction(KaliApiClient api) async {
    final result = await api.devices();
    result.throwIfError();
    final raw = result.body['devices'];
    if (raw is! List) {
      throw const FormatException('KALI server returned an invalid device list.');
    }
    if (!mounted) return;
    setState(() {
      _devices = raw.whereType<Map>()
          .map((item) => Map<String, dynamic>.from(item)).toList(growable: false);
    });
  }

  Future<void> _openPairing() async {
    await Navigator.of(context).push(
      MaterialPageRoute<void>(builder: (_) => const KaliPairingPage()),
    );
    if (mounted) await _loadDevices();
  }

  @override
  Widget build(BuildContext context) {
    return CustomScrollView(
      physics: const AlwaysScrollableScrollPhysics(),
      slivers: [
        SliverToBoxAdapter(
          child: Padding(
            padding: const EdgeInsets.fromLTRB(22, 20, 22, 18),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(children: [
                  Container(
                    width: 38, height: 38,
                    decoration: BoxDecoration(
                      borderRadius: BorderRadius.circular(12),
                      color: _gold.withValues(alpha: 0.13),
                    ),
                    child: const Icon(Icons.auto_awesome, color: _gold),
                  ),
                  const SizedBox(width: 12),
                  const Text('KALI', style: TextStyle(
                    letterSpacing: 4, fontSize: 17, fontWeight: FontWeight.w800)),
                  const Spacer(),
                  IconButton(
                    tooltip: 'Refresh devices',
                    onPressed: _loading || _busy ? null : _loadDevices,
                    icon: const Icon(Icons.refresh_rounded, color: _gold),
                  ),
                ]),
                const SizedBox(height: 28),
                const Text('Your devices', style: TextStyle(
                    fontSize: 29, fontWeight: FontWeight.w700)),
                const SizedBox(height: 6),
                Text('Trusted computers connected to this phone.',
                    style: TextStyle(color: Colors.white.withValues(alpha: 0.55))),
                const SizedBox(height: 20),
                if (_error != null) _errorCard(_error!),
                if (_loading)
                  const Padding(
                    padding: EdgeInsets.all(36),
                    child: Center(child: CircularProgressIndicator(color: _gold)),
                  )
                else if (!_configured)
                  _emptyState(
                    icon: Icons.phonelink_lock_rounded,
                    title: 'No phone connection set up',
                    detail: 'Pair this phone with your KALI PC first. Your secure connection details will be saved on this device.',
                  )
                else if (_devices.isEmpty)
                  _emptyState(
                    icon: Icons.devices_other_rounded,
                    title: 'No paired devices loaded',
                    detail: 'No active PC pairings were returned by your KALI server. Pair a computer to see it here.',
                  )
                else ...[
                  Row(children: [
                    const Text('PAIRED COMPUTERS', style: TextStyle(
                      color: _gold, fontSize: 11, letterSpacing: 1.4,
                      fontWeight: FontWeight.w700)),
                    const Spacer(),
                    Text('${_devices.length} device(s)',
                      style: const TextStyle(color: Colors.white54, fontSize: 12)),
                  ]),
                  const SizedBox(height: 10),
                  ..._devices.map(_deviceCard),
                ],
                const SizedBox(height: 18),
                SizedBox(
                  width: double.infinity,
                  child: FilledButton.icon(
                    onPressed: _busy ? null : _openPairing,
                    icon: const Icon(Icons.add_link_rounded),
                    label: const Text('Pair a computer'),
                  ),
                ),
                if (_busy) ...[
                  const SizedBox(height: 12),
                  const LinearProgressIndicator(color: _gold),
                ],
                const SizedBox(height: 16),
                Text(
                  'Connection status comes from your KALI server. An offline PC cannot start a session; KALI will not silently queue commands.',
                  style: TextStyle(color: Colors.white.withValues(alpha: 0.42),
                      fontSize: 12, height: 1.5),
                ),
              ],
            ),
          ),
        ),
      ],
    );
  }

  Widget _emptyState({required IconData icon, required String title,
      required String detail}) => Card(
    child: Padding(
      padding: const EdgeInsets.all(24),
      child: Column(children: [
        Icon(icon, color: _gold, size: 42),
        const SizedBox(height: 14),
        Text(title, textAlign: TextAlign.center,
          style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w700)),
        const SizedBox(height: 8),
        Text(detail, textAlign: TextAlign.center,
          style: const TextStyle(color: Colors.white60, height: 1.45)),
      ]),
    ),
  );

  Widget _errorCard(String message) => Container(
    width: double.infinity,
    margin: const EdgeInsets.only(bottom: 14),
    padding: const EdgeInsets.all(13),
    decoration: BoxDecoration(
      color: Colors.red.withValues(alpha: 0.10),
      borderRadius: BorderRadius.circular(12),
      border: Border.all(color: Colors.redAccent.withValues(alpha: 0.35)),
    ),
    child: Text(message, style: const TextStyle(color: Colors.redAccent)),
  );

  Widget _deviceCard(Map<String, dynamic> device) {
    final name = device['name']?.toString() ?? 'Unnamed computer';
    final platform = device['platform']?.toString() ?? 'Unknown platform';
    final online = device['online'] == true;
    final active = device['session_active'] == true;
    final scopes = device['scopes'] is List
        ? (device['scopes'] as List).map((scope) => scope.toString()).toList()
        : <String>[];
    final fingerprint = device['fingerprint']?.toString();
    return Card(
      margin: const EdgeInsets.only(bottom: 12),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(children: [
            Container(
              width: 44, height: 44,
              decoration: BoxDecoration(
                color: _gold.withValues(alpha: 0.12),
                borderRadius: BorderRadius.circular(13),
              ),
              child: const Icon(Icons.desktop_windows_rounded, color: _gold),
            ),
            const SizedBox(width: 12),
            Expanded(child: Column(crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(name, style: const TextStyle(fontSize: 16,
                    fontWeight: FontWeight.w700)),
                const SizedBox(height: 3),
                Text(platform, style: const TextStyle(
                    color: Colors.white54, fontSize: 12)),
              ])),
            _statusPill(online ? 'ONLINE' : 'OFFLINE', online),
          ]),
          const SizedBox(height: 14),
          Row(children: [
            Icon(active ? Icons.link_rounded : Icons.link_off_rounded,
              size: 16, color: active ? _gold : Colors.white54),
            const SizedBox(width: 7),
            Text(active ? 'Session active' : 'No active session',
              style: const TextStyle(color: Colors.white70, fontSize: 12)),
          ]),
          const SizedBox(height: 10),
          Text('Granted permissions: ${scopes.isEmpty ? 'None' : scopes.join(', ')}',
            style: const TextStyle(color: Colors.white54, fontSize: 12)),
          if (fingerprint != null && fingerprint.isNotEmpty) ...[
            const SizedBox(height: 8),
            Text('Fingerprint: $fingerprint',
              style: const TextStyle(color: Colors.white38, fontSize: 10)),
          ],
          const SizedBox(height: 14),
          Row(children: [
            Expanded(child: OutlinedButton(
              onPressed: _busy || (!online && !active) ? null :
                  () => _runDeviceAction(device, active ? 'disconnect' : 'connect'),
              child: Text(active ? 'Disconnect' : 'Connect'),
            )),
            if (active) ...[
              const SizedBox(width: 8),
              Expanded(child: FilledButton(
                onPressed: _busy || !online ? null : () {
                  Navigator.of(context).push(MaterialPageRoute<void>(
                    builder: (_) => KaliCommandsPage(device: device),
                  ));
                },
                child: const Text('Control PC'),
              )),
            ],
            const SizedBox(width: 8),
            IconButton(
              tooltip: 'Revoke pairing',
              onPressed: _busy ? null : () => _runDeviceAction(device, 'revoke'),
              icon: const Icon(Icons.delete_outline_rounded, color: Colors.redAccent),
            ),
          ]),
          if (active && online && scopes.contains('files.transfer')) ...[
            const SizedBox(height: 10),
            SizedBox(
              width: double.infinity,
              child: OutlinedButton.icon(
                onPressed: _busy ? null : () {
                  Navigator.of(context).push(MaterialPageRoute<void>(
                    builder: (_) => KaliTransfersPage(device: device),
                  ));
                },
                icon: const Icon(Icons.folder_open_rounded),
                label: const Text('Secure file transfers'),
              ),
            ),
          ],
        ]),
      ),
    );
  }

  Widget _statusPill(String label, bool online) => Container(
    padding: const EdgeInsets.symmetric(horizontal: 9, vertical: 5),
    decoration: BoxDecoration(
      color: (online ? Colors.greenAccent : Colors.white24).withValues(alpha: 0.12),
      borderRadius: BorderRadius.circular(20),
      border: Border.all(color: online ? Colors.greenAccent.withValues(alpha: 0.45)
          : Colors.white24),
    ),
    child: Text(label, style: TextStyle(fontSize: 9, letterSpacing: 0.8,
      fontWeight: FontWeight.w700,
      color: online ? Colors.greenAccent : Colors.white60)),
  );
}
