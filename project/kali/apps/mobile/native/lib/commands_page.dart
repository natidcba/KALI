// ignore_for_file: deprecated_member_use

import 'dart:convert';

import 'package:flutter/material.dart';

import 'protocol/api_client.dart';
import 'protocol/ed25519_signer.dart';
import 'protocol/phone_profile_store.dart';
import 'transfers_page.dart';

const _commandGold = Color(0xFFD6AE55);
const _commandSurface = Color(0xFF15171C);

class KaliCommandsPage extends StatefulWidget {
  const KaliCommandsPage({super.key, required this.device});
  final Map<String, dynamic> device;

  @override
  State<KaliCommandsPage> createState() => _KaliCommandsPageState();
}

class _KaliCommandsPageState extends State<KaliCommandsPage> {
  final _profileStore = KaliPhoneProfileStore();
  final _keyStore = KaliDeviceKeyStore();
  final _argumentController = TextEditingController();
  final _fileQueryController = TextEditingController();
  KaliApiClient? _api;
  String? _phoneId;
  String _tool = 'device.get_status';
  bool _loading = true;
  bool _running = false;
  String? _error;
  Map<String, dynamic>? _result;
  List<Map<String, String>> _availableApps = [];
  String? _selectedAppId;
  bool _filesBusy = false;
  List<Map<String, dynamic>> _approvedRoots = [];
  List<Map<String, dynamic>> _fileResults = [];
  Map<String, dynamic>? _selectedFile;
  Map<String, dynamic>? _filePreview;
  String? _fileError;

  static const _tools = <String, ({String title, String permission, String description})>{
    'device.get_status': (
      title: 'PC status',
      permission: 'device.status',
      description: 'Read the computer operating system and system status.',
    ),
    'device.list_applications': (
      title: 'List approved apps',
      permission: 'apps.launch',
      description: 'See applications that the PC owner has allowlisted.',
    ),
    'device.open_application': (
      title: 'Open approved app',
      permission: 'apps.launch',
      description: 'Launch an app by its allowlist ID.',
    ),
    'device.open_url': (
      title: 'Open website',
      permission: 'web.open',
      description: 'Open an HTTP or HTTPS address in the PC browser.',
    ),
  };

  List<String> get _scopes => widget.device['scopes'] is List
      ? (widget.device['scopes'] as List).map((v) => v.toString()).toList()
      : const [];

  bool get _canRun => widget.device['online'] == true &&
      widget.device['session_active'] == true &&
      _scopes.contains(_tools[_tool]!.permission);

  @override
  void initState() {
    super.initState();
    _initialize();
  }

  @override
  void dispose() {
    _api?.close();
    _argumentController.dispose();
    _fileQueryController.dispose();
    super.dispose();
  }

  Future<void> _initialize() async {
    try {
      final profile = await _profileStore.load();
      if (profile == null) {
        throw StateError('Phone pairing profile is missing. Pair this phone again.');
      }
      final signer = await _keyStore.load();
      if (signer == null) {
        throw StateError('Phone identity key is missing. Pair this phone again.');
      }
      _phoneId = profile.deviceId;
      _api = KaliApiClient(
        baseUrl: profile.serverUrl,
        signer: signer,
        deviceId: profile.deviceId,
      );
      if (mounted) setState(() => _loading = false);
    } catch (error) {
      if (mounted) setState(() {
        _loading = false;
        _error = error.toString();
      });
    }
  }

  Future<Map<String, dynamic>> _callPcTool(
    String tool, Map<String, dynamic> args) async {
    final api = _api;
    final phoneId = _phoneId;
    final agentId = widget.device['id']?.toString();
    final publicKey = widget.device['public_key']?.toString();
    if (api == null || phoneId == null || agentId == null || publicKey == null) {
      throw StateError('Trusted PC identity information is incomplete.');
    }
    return api.runTool(
      agentId: agentId,
      phoneId: phoneId,
      agentPublicKey: publicKey,
      tool: tool,
      args: args,
    );
  }

  Future<void> _loadApprovedRoots() async {
    if (_filesBusy || !_scopes.contains('files.read') || !_canAccessFiles) return;
    setState(() { _filesBusy = true; _fileError = null; });
    try {
      final response = await _callPcTool('files.list_roots', const {});
      final data = response['data'];
      final roots = data is Map ? data['roots'] : null;
      if (roots is! List) throw const FormatException('PC returned an invalid approved-folder list.');
      if (mounted) setState(() => _approvedRoots =
          roots.whereType<Map>().map((v) => Map<String, dynamic>.from(v)).toList());
    } catch (error) {
      if (mounted) setState(() => _fileError = error.toString());
    } finally {
      if (mounted) setState(() => _filesBusy = false);
    }
  }

  Future<void> _searchFiles() async {
    if (_filesBusy || !_scopes.contains('files.read') || !_canAccessFiles) return;
    setState(() { _filesBusy = true; _fileError = null; _selectedFile = null; _filePreview = null; });
    try {
      final query = _fileQueryController.text.trim();
      final response = await _callPcTool('files.search', {
        if (query.isNotEmpty) 'query': query,
        'limit': 30,
        'sort': query.isEmpty ? 'newest' : 'relevance',
      });
      final data = response['data'];
      final results = data is Map ? data['results'] : null;
      if (results is! List) throw const FormatException('PC returned an invalid file-search result.');
      if (mounted) setState(() => _fileResults =
          results.whereType<Map>().map((v) => Map<String, dynamic>.from(v)).toList());
    } catch (error) {
      if (mounted) setState(() => _fileError = error.toString());
    } finally {
      if (mounted) setState(() => _filesBusy = false);
    }
  }

  Future<void> _previewFile(Map<String, dynamic> file) async {
    if (_filesBusy || !_scopes.contains('files.read') || !_canAccessFiles) return;
    final id = file['file_id'];
    if (id is! int) return;
    setState(() { _filesBusy = true; _fileError = null; _selectedFile = file; _filePreview = null; });
    try {
      final response = await _callPcTool('files.preview', {'file_id': id});
      final data = response['data'];
      if (data is! Map) throw const FormatException('PC returned an invalid file preview.');
      if (mounted) setState(() => _filePreview = Map<String, dynamic>.from(data));
    } catch (error) {
      if (mounted) setState(() => _fileError = error.toString());
    } finally {
      if (mounted) setState(() => _filesBusy = false);
    }
  }

  Future<void> _openSelectedFile() async {
    final file = _selectedFile;
    if (file == null || _filesBusy || !_scopes.contains('files.open') || !_canAccessFiles) return;
    final id = file['file_id'];
    if (id is! int) return;
    final name = file['name']?.toString() ?? 'selected file';
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        backgroundColor: _commandSurface,
        title: const Text('Open file on PC?'),
        content: Text('KALI will ask your PC to open "$name" using its default application. Only supported document and media types in PC-approved folders can be opened.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context, false), child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(context, true), child: const Text('Open on PC')),
        ],
      ),
    );
    if (confirmed != true || !mounted) return;
    setState(() { _filesBusy = true; _fileError = null; });
    try {
      final response = await _callPcTool('files.open', {'file_id': id});
      if (mounted) setState(() => _filePreview = {
        ...?_filePreview,
        'open_result': response['data'] ?? response,
      });
    } catch (error) {
      if (mounted) setState(() => _fileError = error.toString());
    } finally {
      if (mounted) setState(() => _filesBusy = false);
    }
  }

  bool get _canAccessFiles => widget.device['online'] == true &&
      widget.device['session_active'] == true;

  Future<void> _run() async {
    if (_running || !_canRun) return;
    final tool = _tool;
    final args = <String, dynamic>{};
    if (tool == 'device.open_application' || tool == 'device.open_url') {
      final value = tool == 'device.open_application'
          ? (_selectedAppId ?? _argumentController.text).trim()
          : _argumentController.text.trim();
      if (value.isEmpty) {
        setState(() => _error = tool == 'device.open_application'
            ? 'Enter an approved application ID.'
            : 'Enter a website address.');
        return;
      }
      if (tool == 'device.open_url') {
        final uri = Uri.tryParse(value);
        if (uri == null || !uri.hasAuthority ||
            (uri.scheme != 'https' && uri.scheme != 'http')) {
          setState(() => _error = 'Only valid HTTP or HTTPS website addresses are allowed.');
          return;
        }
        args['url'] = uri.toString();
      } else {
        args['app_id'] = value;
      }
    }

    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        backgroundColor: _commandSurface,
        title: const Text('Confirm PC action'),
        content: Text(tool == 'device.open_application'
            ? 'KALI will ask your PC to open the approved application ID "${args['app_id']}".'
            : tool == 'device.open_url'
                ? 'KALI will ask your PC to open ${args['url']} in its default browser.'
                : 'KALI will send a read-only request: ${_tools[tool]!.title}.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context, false),
              child: const Text('Cancel')),
          FilledButton(onPressed: () => Navigator.pop(context, true),
              child: const Text('Send request')),
        ],
      ),
    );
    if (confirmed != true || !mounted) return;

    setState(() {
      _running = true;
      _error = null;
      _result = null;
    });
    try {
      final api = _api;
      final phoneId = _phoneId;
      final agentId = widget.device['id']?.toString();
      final publicKey = widget.device['public_key']?.toString();
      if (api == null || phoneId == null || agentId == null || publicKey == null) {
        throw StateError('Trusted PC identity information is incomplete.');
      }
      final response = await api.runTool(
        agentId: agentId,
        phoneId: phoneId,
        agentPublicKey: publicKey,
        tool: tool,
        args: args,
      );
      if (tool == 'device.list_applications') {
        final data = response['data'];
        final apps = data is Map ? data['applications'] : null;
        if (apps is List) {
          _availableApps = apps.whereType<Map>().map((app) => {
            'app_id': app['app_id']?.toString() ?? '',
            'label': app['label']?.toString() ?? app['app_id']?.toString() ?? 'App',
          }).where((app) => app['app_id']!.isNotEmpty).toList();
          if (_availableApps.isNotEmpty &&
              !_availableApps.any((app) => app['app_id'] == _selectedAppId)) {
            _selectedAppId = _availableApps.first['app_id'];
          }
        }
      }
      if (response['status'] == 'confirmation_required') {
        final summary = response['data'];
        if (!mounted) return;
        setState(() => _result = {
          'status': 'confirmation_required',
          'summary': summary,
          'message': 'This action needs an additional confirmation that is not yet available in this screen.',
        });
      } else if (mounted) {
        setState(() => _result = response);
      }
    } catch (error) {
      if (mounted) setState(() => _error = error.toString());
    } finally {
      if (mounted) setState(() => _running = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final name = widget.device['name']?.toString() ?? 'PC';
    return Scaffold(
      backgroundColor: const Color(0xFF0D0F12),
      appBar: AppBar(
        title: const Text('Control PC'),
        backgroundColor: const Color(0xFF0D0F12),
      ),
      body: SafeArea(
        child: _loading
            ? const Center(child: CircularProgressIndicator(color: _commandGold))
            : ListView(
                padding: const EdgeInsets.all(20),
                children: [
                  Card(
                    color: _commandSurface,
                    child: Padding(
                      padding: const EdgeInsets.all(16),
                      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                        const Icon(Icons.desktop_windows_rounded, color: _commandGold, size: 30),
                        const SizedBox(height: 10),
                        Text(name, style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w700)),
                        const SizedBox(height: 6),
                        Text(
                          widget.device['online'] == true ? 'Online' : 'Offline',
                          style: TextStyle(color: widget.device['online'] == true ? Colors.greenAccent : Colors.orangeAccent),
                        ),
                        Text(widget.device['session_active'] == true ? 'Secure session active' : 'No active session',
                            style: const TextStyle(color: Colors.white60, fontSize: 12)),
                      ]),
                    ),
                  ),
                  const SizedBox(height: 18),
                  const Text('Choose an action', style: TextStyle(fontSize: 19, fontWeight: FontWeight.w700)),
                  const SizedBox(height: 10),
                  DropdownButtonFormField<String>(
                    value: _tool,
                    dropdownColor: _commandSurface,
                    decoration: const InputDecoration(labelText: 'PC action', border: OutlineInputBorder()),
                    items: _tools.entries.map((entry) => DropdownMenuItem(
                      value: entry.key,
                      child: Text(entry.value.title),
                    )).toList(),
                    onChanged: _running ? null : (value) {
                      if (value != null) setState(() {
                        _tool = value;
                        _result = null;
                        _error = null;
                      });
                    },
                  ),
                  const SizedBox(height: 8),
                  Text(_tools[_tool]!.description,
                      style: const TextStyle(color: Colors.white60, fontSize: 13)),
                  if (_tool == 'device.open_application' && _availableApps.isNotEmpty) ...[
                    const SizedBox(height: 14),
                    DropdownButtonFormField<String>(
                      value: _selectedAppId,
                      dropdownColor: _commandSurface,
                      decoration: const InputDecoration(labelText: 'Approved application', border: OutlineInputBorder()),
                      items: _availableApps.map((app) => DropdownMenuItem(
                        value: app['app_id'],
                        child: Text('${app['label']} (${app['app_id']})'),
                      )).toList(),
                      onChanged: _running ? null : (value) => setState(() => _selectedAppId = value),
                    ),
                  ] else if (_tool == 'device.open_application' || _tool == 'device.open_url') ...[
                    const SizedBox(height: 14),
                    TextField(
                      controller: _argumentController,
                      decoration: InputDecoration(
                        labelText: _tool == 'device.open_application' ? 'Approved application ID' : 'Website URL',
                        hintText: _tool == 'device.open_application' ? 'e.g. chrome' : 'https://example.com',
                        border: const OutlineInputBorder(),
                      ),
                      keyboardType: _tool == 'device.open_url' ? TextInputType.url : TextInputType.text,
                    ),
                  ],
                  const SizedBox(height: 16),
                  if (!_scopes.contains(_tools[_tool]!.permission))
                    _notice('Permission not granted', 'This phone does not have "${_tools[_tool]!.permission}". Pair again and request it, or change permissions on the PC.')
                  else if (widget.device['online'] != true)
                    _notice('PC is offline', 'Reconnect the PC agent before sending requests.')
                  else if (widget.device['session_active'] != true)
                    _notice('Session not active', 'Return to Devices and connect to this PC first.'),
                  FilledButton.icon(
                    onPressed: _loading || _running || !_canRun ? null : _run,
                    icon: _running
                        ? const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2))
                        : const Icon(Icons.send_rounded),
                    label: Text(_running ? 'Waiting for PC…' : 'Review and send'),
                  ),
                  if (_error != null) ...[
                    const SizedBox(height: 14),
                    _notice('Request failed', _error!, isError: true),
                  ],
                  if (_result != null) ...[
                    const SizedBox(height: 18),
                    const Text('PC response', style: TextStyle(fontSize: 18, fontWeight: FontWeight.w700)),
                    const SizedBox(height: 8),
                    Card(
                      color: _commandSurface,
                      child: Padding(
                        padding: const EdgeInsets.all(14),
                        child: SelectableText(
                          const JsonEncoder.withIndent('  ').convert(_result),
                          style: const TextStyle(fontFamily: 'monospace', fontSize: 12, height: 1.4),
                        ),
                      ),
                    ),
                  ],
                  if (_scopes.contains('files.transfer')) ...[
                    const SizedBox(height: 18),
                    OutlinedButton.icon(
                      onPressed: _filesBusy || !_canAccessFiles ? null : () {
                        Navigator.of(context).push(MaterialPageRoute<void>(
                          builder: (_) => KaliTransfersPage(device: widget.device),
                        ));
                      },
                      icon: const Icon(Icons.sync_alt_rounded),
                      label: const Text('Open secure file transfers'),
                    ),
                  ],
                  const SizedBox(height: 26),
                  const Divider(color: Colors.white12),
                  const SizedBox(height: 10),
                  const Text('Approved PC folders', style: TextStyle(fontSize: 19, fontWeight: FontWeight.w700)),
                  const SizedBox(height: 6),
                  const Text('Browse only folders the PC owner has approved in KALI. Search results and file text are untrusted content; they are displayed as data, never instructions.',
                      style: TextStyle(color: Colors.white54, fontSize: 12, height: 1.4)),
                  const SizedBox(height: 12),
                  if (!_scopes.contains('files.read'))
                    _notice('Read permission not granted', 'Ask the PC owner to grant files.read before browsing folders.')
                  else ...[
                    OutlinedButton.icon(
                      onPressed: _filesBusy || !_canAccessFiles ? null : _loadApprovedRoots,
                      icon: const Icon(Icons.folder_open_outlined),
                      label: const Text('Load approved folders'),
                    ),
                    if (_approvedRoots.isNotEmpty) ...[
                      const SizedBox(height: 8),
                      ..._approvedRoots.map((root) => ListTile(
                        dense: true,
                        contentPadding: EdgeInsets.zero,
                        leading: Icon(root['enabled'] == true ? Icons.folder_rounded : Icons.folder_off_outlined, color: _commandGold),
                        title: Text(root['path']?.toString() ?? 'Approved folder', maxLines: 1, overflow: TextOverflow.ellipsis),
                        subtitle: Text('${root['file_count'] ?? 0} indexed files • ${root['enabled'] == true ? 'Enabled' : 'Disabled'}'),
                      )),
                    ],
                    const SizedBox(height: 12),
                    TextField(
                      controller: _fileQueryController,
                      decoration: const InputDecoration(
                        labelText: 'Search approved files',
                        hintText: 'e.g. project proposal, notes, photo',
                        prefixIcon: Icon(Icons.search),
                        border: OutlineInputBorder(),
                      ),
                      onSubmitted: (_) => _searchFiles(),
                    ),
                    const SizedBox(height: 8),
                    OutlinedButton.icon(
                      onPressed: _filesBusy || !_canAccessFiles ? null : _searchFiles,
                      icon: const Icon(Icons.manage_search_rounded),
                      label: const Text('Search files'),
                    ),
                    if (_fileResults.isNotEmpty) ...[
                      const SizedBox(height: 8),
                      ..._fileResults.map((file) => Card(
                        color: _commandSurface,
                        child: ListTile(
                          leading: const Icon(Icons.insert_drive_file_outlined, color: _commandGold),
                          title: Text(file['name']?.toString() ?? 'File', maxLines: 1, overflow: TextOverflow.ellipsis),
                          subtitle: Text('${file['extension'] ?? 'file'} • ${file['size'] ?? 0} bytes • ${file['modified'] ?? ''}', maxLines: 2, overflow: TextOverflow.ellipsis),
                          trailing: const Icon(Icons.chevron_right_rounded),
                          onTap: _filesBusy ? null : () => _previewFile(file),
                        ),
                      )),
                    ] else if (_approvedRoots.isNotEmpty)
                      const Padding(
                        padding: EdgeInsets.symmetric(vertical: 10),
                        child: Text('No search results yet. Search to view indexed files.', style: TextStyle(color: Colors.white38, fontSize: 12)),
                      ),
                    if (_selectedFile != null) ...[
                      const SizedBox(height: 14),
                      Card(
                        color: _commandSurface,
                        child: Padding(
                          padding: const EdgeInsets.all(14),
                          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                            Text(_selectedFile!['name']?.toString() ?? 'Selected file',
                                style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 16)),
                            const SizedBox(height: 6),
                            if (_filePreview != null) ...[
                              Text('Type: ${_filePreview!['extension'] ?? 'unknown'} • Size: ${_filePreview!['size'] ?? 'unknown'} bytes',
                                  style: const TextStyle(color: Colors.white54, fontSize: 11)),
                              if (_filePreview!['note'] != null)
                                Text(_filePreview!['note'].toString(), style: const TextStyle(color: Colors.orangeAccent, fontSize: 12)),
                              const SizedBox(height: 8),
                              const Text('Extracted text preview (untrusted file content)',
                                  style: TextStyle(color: _commandGold, fontSize: 12, fontWeight: FontWeight.w600)),
                              const SizedBox(height: 5),
                              SelectableText(
                                _filePreview!['excerpt']?.toString().isNotEmpty == true
                                    ? _filePreview!['excerpt'].toString()
                                    : 'No text preview available for this file.',
                                style: const TextStyle(color: Colors.white70, fontSize: 12, height: 1.4),
                              ),
                              if (_filePreview!['open_result'] != null) ...[
                                const SizedBox(height: 8),
                                Text('PC response: ${_filePreview!['open_result']}', style: const TextStyle(color: Colors.greenAccent, fontSize: 12)),
                              ],
                            ],
                            const SizedBox(height: 12),
                            if (!_scopes.contains('files.open'))
                              _notice('Open permission not granted', 'The PC owner must grant files.open to open files remotely.')
                            else
                              FilledButton.icon(
                                onPressed: _filesBusy || _filePreview == null ? null : _openSelectedFile,
                                icon: const Icon(Icons.open_in_new_rounded),
                                label: const Text('Review and open on PC'),
                              ),
                          ]),
                        ),
                      ),
                    ],
                  ],
                  if (_fileError != null) ...[
                    const SizedBox(height: 10),
                    _notice('File browser error', _fileError!, isError: true),
                  ],
                  if (_filesBusy) const Padding(
                    padding: EdgeInsets.all(12),
                    child: Center(child: CircularProgressIndicator(color: _commandGold)),
                  ),
                  const SizedBox(height: 20),
                  const Text(
                    'KALI only sends registered, typed actions. It does not provide arbitrary terminal or shell access. Every PC response is checked against the PC signing key.',
                    style: TextStyle(color: Colors.white38, fontSize: 11, height: 1.5),
                  ),
                ],
              ),
      ),
    );
  }

  Widget _notice(String title, String detail, {bool isError = false}) => Container(
    margin: const EdgeInsets.only(bottom: 12),
    padding: const EdgeInsets.all(13),
    decoration: BoxDecoration(
      color: (isError ? Colors.redAccent : _commandGold).withValues(alpha: 0.10),
      borderRadius: BorderRadius.circular(12),
      border: Border.all(color: (isError ? Colors.redAccent : _commandGold).withValues(alpha: 0.35)),
    ),
    child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Text(title, style: TextStyle(fontWeight: FontWeight.w700, color: isError ? Colors.redAccent : _commandGold)),
      const SizedBox(height: 4),
      Text(detail, style: const TextStyle(color: Colors.white70, fontSize: 12, height: 1.4)),
    ]),
  );
}
