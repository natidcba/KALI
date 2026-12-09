// ignore_for_file: deprecated_member_use

import 'package:flutter/material.dart';

import 'protocol/api_client.dart';
import 'protocol/ed25519_signer.dart';
import 'protocol/phone_profile_store.dart';
import 'protocol/messages.dart';

const _pairGold = Color(0xFFD6AE55);
const _pairSurface = Color(0xFF15171C);

class KaliPairingPage extends StatefulWidget {
  const KaliPairingPage({super.key});

  @override
  State<KaliPairingPage> createState() => _KaliPairingPageState();
}

class _KaliPairingPageState extends State<KaliPairingPage> {
  final _server = TextEditingController();
  final _code = TextEditingController();
  final _keyStore = KaliDeviceKeyStore();
  KaliApiClient? _api;
  String? _pairingId;
  String _state = 'not_started';
  String? _fingerprint;
  String? _pcFingerprint;
  String? _error;
  bool _fingerprintsVerified = false;
  List<String> _grantedScopes = [];
  final Set<String> _requestedScopes = {};
  bool _busy = false;

  static const _permissionInfo = <String, ({String title, String detail})>{
    'device.status': (title: 'PC status', detail: 'Read basic system status such as OS, CPU, memory and disk.'),
    'apps.launch': (title: 'Open approved apps', detail: 'View and launch apps already allowlisted by the PC owner.'),
    'web.open': (title: 'Open websites', detail: 'Open a web address in the PC default browser.'),
    'media.open': (title: 'Open media searches', detail: 'Open a search in a supported music or video service; does not press play.'),
    'files.read': (title: 'Search approved files', detail: 'Search and preview files only in folders approved on the PC.'),
    'files.open': (title: 'Open approved files', detail: 'Open files in the PC default application.'),
    'files.organize': (title: 'Organize approved folders', detail: 'Preview and apply file organization plans in approved folders. Changes require separate confirmation.'),
    'files.transfer': (title: 'Transfer files', detail: 'Transfer files through the KALI Inbox and approved roots. Uploads require confirmation.'),
  };

  @override
  void dispose() {
    _server.dispose();
    _code.dispose();
    _api?.close();
    super.dispose();
  }

  Future<KaliApiClient> _clientFor(String deviceId) async {
    final signer = await _keyStore.load() ?? await _keyStore.create();
    return KaliApiClient(
      baseUrl: _server.text.trim(),
      signer: signer,
      deviceId: deviceId,
    );
  }

  Future<void> _startPairing() async {
    if (_busy) return;
    KaliApiClient? pendingClient;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final client = await _clientFor('pending-phone');
      pendingClient = client;
      final result = await client.completePairing(
        code: _code.text.trim(),
        deviceName: 'KALI Android phone',
        platform: 'android',
        // Start with no PC permissions. The owner can only grant scopes
        // explicitly requested here; broader access will be added separately.
        requestedScopes: _requestedScopes.toList()..sort(),
      );
      result.throwIfError();
      final pairingId = result.body['pairing_id']?.toString();
      final phoneId = result.body['phone_id']?.toString();
      if (pairingId == null || phoneId == null) {
        throw const FormatException('Server response did not include pairing identifiers.');
      }
      final signedClient = await _clientFor(phoneId);
      client.close();
      pendingClient = null;
      await KaliPhoneProfileStore().save(KaliPhoneProfile(
        serverUrl: _server.text.trim(), deviceId: phoneId));
      _api?.close();
      _api = signedClient;
      if (!mounted) return;
      setState(() {
        _pairingId = pairingId;
        _fingerprint = result.body['phone_fingerprint']?.toString();
        _pcFingerprint = null;
        _fingerprintsVerified = false;
        _state = result.body['state']?.toString() ?? 'pending_approval';
        _grantedScopes = const <String>[];
      });
    } catch (error) {
      if (mounted) setState(() => _error = _friendly(error));
    } finally {
      pendingClient?.close();
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _refreshStatus() async {
    final api = _api;
    final id = _pairingId;
    if (_busy || api == null || id == null) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final result = await api.pairingStatus(id);
      result.throwIfError();
      final nextState = result.body['state']?.toString() ?? 'unknown';
      final granted = result.body['granted_scopes'];
      final agent = result.body['agent'];
      final publicKey = agent is Map ? agent['public_key']?.toString() : null;
      final serverFingerprint = agent is Map ? agent['fingerprint']?.toString() : null;
      String? verifiedPcFingerprint;
      if (publicKey != null && serverFingerprint != null) {
        final computed = kaliPublicKeyFingerprint(publicKey);
        if (computed != serverFingerprint) {
          throw const FormatException('PC identity fingerprint mismatch. Pairing stopped.');
        }
        verifiedPcFingerprint = computed;
      }
      if (!mounted) return;
      setState(() {
        _state = nextState;
        _pcFingerprint = verifiedPcFingerprint;
        _fingerprintsVerified = false;
        _grantedScopes = granted is List ? granted.map((v) => v.toString()).toList() : [];
      });
    } catch (error) {
      if (mounted) setState(() => _error = _friendly(error));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _confirmPairing() async {
    final api = _api;
    final id = _pairingId;
    if (_busy || api == null || id == null || !_fingerprintsVerified) return;
    setState(() { _busy = true; _error = null; });
    try {
      final confirmed = await api.confirmPairing(id);
      confirmed.throwIfError();
      final scopes = confirmed.body['scopes'];
      if (!mounted) return;
      setState(() {
        _state = confirmed.body['state']?.toString() ?? 'active';
        _grantedScopes = scopes is List ? scopes.map((v) => v.toString()).toList() : [];
      });
    } catch (error) {
      if (mounted) setState(() => _error = _friendly(error));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  String _friendly(Object error) {
    if (error is KaliApiException) return '${error.code}: ${error.message}';
    if (error is ArgumentError || error is FormatException) return error.toString();
    return 'Could not reach the KALI server. Check the address and network connection.';
  }

  @override
  Widget build(BuildContext context) {
    final started = _pairingId != null;
    return Scaffold(
      appBar: AppBar(title: const Text('Pair a computer')),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(22),
          children: [
            const Icon(Icons.shield_outlined, color: _pairGold, size: 42),
            const SizedBox(height: 14),
            const Text('Secure device pairing',
                textAlign: TextAlign.center,
                style: TextStyle(fontSize: 23, fontWeight: FontWeight.w700)),
            const SizedBox(height: 8),
            Text(
              'Enter the KALI server address and the one-time code displayed by your PC agent.',
              textAlign: TextAlign.center,
              style: TextStyle(color: Colors.white.withValues(alpha: 0.62), height: 1.45),
            ),
            const SizedBox(height: 24),
            _field(_server, 'Server address', hint: 'https://your-kali-server.example'),
            const SizedBox(height: 12),
            _field(_code, 'One-time pairing code', hint: 'ABCD-1234',
                enabled: !started),
            const SizedBox(height: 16),
            if (!started) ...[
              _permissionSelector(),
              const SizedBox(height: 14),
              FilledButton(
                onPressed: _busy ? null : _startPairing,
                child: Text(_busy ? 'Starting…' : 'Request pairing'),
              ),
            ] else ...[
              _statusCard(),
              const SizedBox(height: 14),
              if (_fingerprint != null)
                _infoLine('Phone fingerprint — compare with the PC screen', _fingerprint!),
              if (_pcFingerprint != null)
                _infoLine('PC fingerprint — compare with the PC identity', _pcFingerprint!),
              if (_state == 'approved') ...[
                CheckboxListTile(
                  value: _fingerprintsVerified,
                  onChanged: _busy || _pcFingerprint == null ? null : (value) => setState(() => _fingerprintsVerified = value == true),
                  activeColor: _pairGold,
                  title: const Text('I checked both fingerprints and they match.'),
                  subtitle: const Text('If either fingerprint differs, cancel pairing.'),
                  controlAffinity: ListTileControlAffinity.leading,
                  contentPadding: EdgeInsets.zero,
                ),
                FilledButton.icon(
                  onPressed: _busy || !_fingerprintsVerified ? null : _confirmPairing,
                  icon: const Icon(Icons.verified_user_outlined),
                  label: const Text('Confirm secure pairing'),
                ),
              ],
              if (_state == 'active')
                _infoLine('Permissions approved by PC owner', _grantedScopes.isEmpty ? 'None' : _grantedScopes.join(' • ')),
              const SizedBox(height: 14),
              FilledButton.icon(
                onPressed: _busy ? null : _refreshStatus,
                icon: const Icon(Icons.refresh_rounded),
                label: Text(_busy ? 'Checking…' : 'Check approval status'),
              ),
              TextButton(
                onPressed: () {
                  _api?.close();
                  setState(() {
                    _api = null;
                    _pairingId = null;
                    _fingerprint = null;
                    _pcFingerprint = null;
                    _fingerprintsVerified = false;
                    _state = 'not_started';
                    _error = null;
                  });
                },
                child: const Text('Start over'),
              ),
            ],
            if (_error != null) ...[
              const SizedBox(height: 14),
              Container(
                padding: const EdgeInsets.all(14),
                decoration: BoxDecoration(
                  color: Colors.red.withValues(alpha: 0.10),
                  borderRadius: BorderRadius.circular(12),
                  border: Border.all(color: Colors.redAccent.withValues(alpha: 0.35)),
                ),
                child: Text(_error!, style: const TextStyle(color: Colors.redAccent)),
              ),
            ],
            const SizedBox(height: 20),
            Text(
              'Security: only permissions you select are requested. The PC owner must approve the request and may grant fewer permissions. The phone confirms only after approval. You can revoke the pairing later.',
              style: TextStyle(color: Colors.white.withValues(alpha: 0.48), fontSize: 12, height: 1.5),
            ),
          ],
        ),
      ),
    );
  }

  Widget _permissionSelector() {
    return Card(
      color: _pairSurface,
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text('PC permissions to request',
                style: TextStyle(fontWeight: FontWeight.w700, fontSize: 16)),
            const SizedBox(height: 6),
            const Text(
              'Everything starts unchecked. Choose only what you need. The PC owner makes the final decision.',
              style: TextStyle(color: Colors.white60, fontSize: 12, height: 1.4),
            ),
            const SizedBox(height: 8),
            ..._permissionInfo.entries.map((entry) => CheckboxListTile(
              value: _requestedScopes.contains(entry.key),
              onChanged: _busy ? null : (checked) => setState(() {
                if (checked == true) {
                  _requestedScopes.add(entry.key);
                } else {
                  _requestedScopes.remove(entry.key);
                }
              }),
              activeColor: _pairGold,
              checkColor: Colors.black,
              contentPadding: EdgeInsets.zero,
              dense: true,
              title: Text(entry.value.title,
                  style: const TextStyle(fontSize: 13, fontWeight: FontWeight.w600)),
              subtitle: Text(entry.value.detail,
                  style: const TextStyle(fontSize: 11, color: Colors.white54)),
              controlAffinity: ListTileControlAffinity.leading,
            )),
            TextButton(
              onPressed: _busy || _requestedScopes.isEmpty
                  ? null
                  : () => setState(_requestedScopes.clear),
              child: const Text('Clear all permissions'),
            ),
          ],
        ),
      ),
    );
  }

  Widget _field(TextEditingController controller, String label,
      {required String hint, bool enabled = true}) {
    return TextField(
      controller: controller,
      enabled: enabled,
      autocorrect: false,
      enableSuggestions: false,
      keyboardType: TextInputType.url,
      decoration: InputDecoration(
        labelText: label,
        hintText: hint,
        filled: true,
        fillColor: _pairSurface,
        border: OutlineInputBorder(borderRadius: BorderRadius.circular(14)),
      ),
    );
  }

  Widget _statusCard() {
    final (label, detail, icon) = switch (_state) {
      'pending_approval' => ('Waiting for PC approval', 'Approve this phone on the trusted PC before continuing.', Icons.hourglass_top_rounded),
      'approved' => ('Approved — verify fingerprints', 'Compare the PC and phone fingerprints on both screens before confirming.', Icons.verified_outlined),
      'active' => ('Paired successfully', 'The phone is registered with the permissions approved by the PC owner.', Icons.check_circle_outline_rounded),
      'denied' => ('Request denied', 'The PC owner declined this pairing request.', Icons.cancel_outlined),
      'expired' => ('Request expired', 'Create a new one-time code on the PC and start again.', Icons.timer_off_outlined),
      'cancelled' || 'locked' => ('Pairing unavailable', 'The PC pairing request is no longer valid.', Icons.lock_outline_rounded),
      _ => ('Pairing status: $_state', 'Refresh to check the latest server status.', Icons.info_outline_rounded),
    };
    return Card(
      color: _pairSurface,
      child: Padding(
        padding: const EdgeInsets.all(18),
        child: Row(
          children: [
            Icon(icon, color: _pairGold, size: 30),
            const SizedBox(width: 14),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(label, style: const TextStyle(fontWeight: FontWeight.w700)),
                  const SizedBox(height: 5),
                  Text(detail, style: const TextStyle(color: Colors.white60, height: 1.4)),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _infoLine(String label, String value) => Card(
        color: _pairSurface,
        child: Padding(
          padding: const EdgeInsets.all(14),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(label, style: const TextStyle(color: Colors.white54, fontSize: 12)),
              const SizedBox(height: 5),
              SelectableText(value, style: const TextStyle(fontSize: 12)),
            ],
          ),
        ),
      );
}
