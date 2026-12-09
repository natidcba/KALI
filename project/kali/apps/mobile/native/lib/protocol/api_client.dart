import 'dart:convert';
import 'dart:math';

import 'package:http/http.dart' as http;

import 'canonical_json.dart';
import 'ed25519_signer.dart';
import 'messages.dart';

class KaliApiException implements Exception {
  const KaliApiException(this.statusCode, this.code, this.message);
  final int statusCode;
  final String code;
  final String message;
  @override
  String toString() => 'KaliApiException($statusCode, $code): $message';
}

class KaliApiResult {
  const KaliApiResult(this.statusCode, this.body);
  final int statusCode;
  final Map<String, dynamic> body;
  bool get isSuccess => statusCode >= 200 && statusCode < 300;

  void throwIfError() {
    if (isSuccess) return;
    final error = body['error'];
    final map = error is Map<String, dynamic> ? error : const <String, dynamic>{};
    throw KaliApiException(statusCode, map['code']?.toString() ?? 'http_error',
        map['message']?.toString() ?? 'KALI request failed.');
  }
}

/// Signed REST transport matching the KALI1 request-signing protocol.
class KaliApiClient {
  KaliApiClient({
    required String baseUrl,
    required this.signer,
    required this.deviceId,
    http.Client? httpClient,
    int Function()? clock,
    String Function()? nonceFactory,
  })  : baseUri = Uri.parse(baseUrl),
        _http = httpClient ?? http.Client(),
        _ownsHttp = httpClient == null,
        _clock = clock ?? (() => DateTime.now().millisecondsSinceEpoch ~/ 1000),
        _nonceFactory = nonceFactory ?? _newNonce {
    if (!baseUri.hasAuthority || baseUri.host.isEmpty ||
        (baseUri.scheme != 'https' && baseUri.scheme != 'http')) {
      throw ArgumentError.value(baseUrl, 'baseUrl',
          'must be an absolute HTTP(S) URL');
    }
    final loopback = baseUri.host == 'localhost' ||
        baseUri.host == '127.0.0.1' || baseUri.host == '::1';
    if (baseUri.scheme != 'https' && !loopback) {
      throw ArgumentError(
          'KALI requires HTTPS except for loopback development.');
    }
    if (baseUri.path != '' && baseUri.path != '/') {
      throw ArgumentError.value(baseUrl, 'baseUrl',
          'must be the server origin without an API path');
    }
    if (baseUri.query.isNotEmpty || baseUri.fragment.isNotEmpty) {
      throw ArgumentError.value(baseUrl, 'baseUrl',
          'must not contain a query or fragment');
    }
  }

  final Uri baseUri;
  final KaliEd25519Signer signer;
  final String deviceId;
  final http.Client _http;
  final bool _ownsHttp;
  final int Function() _clock;
  final String Function() _nonceFactory;

  static String _newNonce() => kaliBase64UrlEncode(
      List<int>.generate(16, (_) => Random.secure().nextInt(256)));

  Future<KaliApiResult> health() =>
      request('GET', '/api/v1/health', signed: false);

  Future<KaliApiResult> completePairing({
    required String code,
    required String deviceName,
    required String platform,
    required List<String> requestedScopes,
  }) async {
    final normalized = kaliNormalizePairingCode(code);
    if (normalized.length != 8) {
      throw ArgumentError.value(
          code, 'code', 'must contain 8 code characters');
    }
    final publicKey = signer.publicKeyBase64Url;
    final proof = await signer.signText(
        kaliPairingProofMessage(normalized, deviceName, publicKey));
    return request('POST', '/api/v1/pairing/complete', body: {
      'code': code,
      'name': deviceName,
      'platform': platform,
      'public_key': publicKey,
      'requested_scopes': requestedScopes,
      'pop_sig': proof,
    }, signed: false);
  }

  Future<KaliApiResult> pairingStatus(String pairingId) =>
      request('GET', '/api/v1/pairing/${_safeId(pairingId)}');

  Future<KaliApiResult> confirmPairing(String pairingId) =>
      request('POST', '/api/v1/pairing/${_safeId(pairingId)}/confirm',
          body: <String, dynamic>{});

  Future<KaliApiResult> devices() => request('GET', '/api/v1/devices');

  Future<KaliApiResult> settings() => request('GET', '/api/v1/settings');

  Future<KaliApiResult> updateSettings(Map<String, dynamic> patch) =>
      request('PUT', '/api/v1/settings', body: patch);

  Future<KaliApiResult> createConversation({String title = 'New conversation'}) =>
      request('POST', '/api/v1/conversations', body: {'title': title.trim()});

  Future<KaliApiResult> conversations() =>
      request('GET', '/api/v1/conversations');

  Future<KaliApiResult> conversationMessages(
    String conversationId, {int limit = 100}
  ) {
    if (limit < 1 || limit > 500) {
      throw ArgumentError.value(limit, 'limit', 'must be between 1 and 500');
    }
    return request(
      'GET',
      '/api/v1/conversations/${_safeId(conversationId)}/messages?limit=$limit',
    );
  }

  Future<KaliApiResult> deleteConversation([String? conversationId]) =>
      request('DELETE', conversationId == null
          ? '/api/v1/conversations'
          : '/api/v1/conversations/${_safeId(conversationId)}');

  Future<KaliApiResult> renameConversation(
    String conversationId, String title,
  ) => request(
    'PATCH',
    '/api/v1/conversations/${_safeId(conversationId)}',
    body: {'title': title.trim()},
  );

  Future<KaliApiResult> memories() => request('GET', '/api/v1/memory');

  Future<KaliApiResult> addMemory(String text) =>
      request('POST', '/api/v1/memory', body: {'text': text.trim()});

  Future<KaliApiResult> deleteMemory([String? memoryId]) =>
      request('DELETE', memoryId == null
          ? '/api/v1/memory'
          : '/api/v1/memory/${_safeId(memoryId)}');

  Future<Map<String, dynamic>> chat({
    required String agentId,
    required String text,
    String? conversationId,
    bool incognito = false,
  }) async {
    final response = await request('POST', '/api/v1/assistant/chat', body: {
      'agent_id': _safeId(agentId),
      'text': text.trim(),
      'conversation_id': conversationId,
      'incognito': incognito,
    });
    response.throwIfError();
    final plan = response.body['plan'];
    if (plan is! Map) {
      throw const FormatException('KALI returned an invalid assistant response.');
    }
    return <String, dynamic>{
      'conversation_id': response.body['conversation_id'],
      'plan': Map<String, dynamic>.from(plan),
    };
  }


  Future<KaliApiResult> connectToPc(String pcId) =>
      request('POST', '/api/v1/devices/${_safeId(pcId)}/connect');

  Future<KaliApiResult> disconnectFromPc(String pcId) =>
      request('POST', '/api/v1/devices/${_safeId(pcId)}/disconnect');

  Future<KaliApiResult> revokeDevice(String id) =>
      request('DELETE', '/api/v1/devices/${_safeId(id)}');

  String _randomToken(int bytes) => kaliBase64UrlEncode(
      List<int>.generate(bytes, (_) => Random.secure().nextInt(256)));

  String _commandId() => List<int>.generate(
      16, (_) => Random.secure().nextInt(256))
      .map((v) => v.toRadixString(16).padLeft(2, '0')).join();

  Future<Map<String, dynamic>> _signedEnvelope(Map<String, dynamic> payload) async {
    final message = 'KALI-ENV1\n${kaliCanonicalJson(payload)}';
    return <String, dynamic>{
      'payload': payload,
      'sig': await signer.signText(message),
    };
  }

  Future<Map<String, dynamic>> _verifyCommandResult(
    Map<String, dynamic> response, {
    required String commandId,
    required String agentId,
    required String agentPublicKey,
  }) async {
    final raw = response['result'];
    if (raw is! Map) {
      throw const FormatException('PC response did not include a signed result.');
    }
    final envelope = Map<String, dynamic>.from(raw);
    final payload = envelope['payload'];
    final signature = envelope['sig']?.toString();
    if (payload is! Map || signature == null) {
      throw const FormatException('PC result envelope is malformed.');
    }
    final result = Map<String, dynamic>.from(payload);
    if (result['type'] != 'command.result' ||
        result['command_id'] != commandId ||
        result['agent_id'] != agentId) {
      throw const FormatException('PC result is for a different command or device.');
    }
    final valid = await KaliEd25519Signer.verify(
      publicKeyBase64Url: agentPublicKey,
      message: utf8.encode('KALI-ENV1\n${kaliCanonicalJson(result)}'),
      signatureBase64Url: signature,
    );
    if (!valid) {
      throw const FormatException('PC result signature is invalid. The response was rejected.');
    }
    return result;
  }

  Future<Map<String, dynamic>> runTool({
    required String agentId,
    required String phoneId,
    required String agentPublicKey,
    required String tool,
    Map<String, dynamic> args = const {},
  }) async {
    final commandId = _commandId();
    final payload = <String, dynamic>{
      'v': 1,
      'type': 'command.request',
      'command_id': commandId,
      'agent_id': _safeId(agentId),
      'phone_id': _safeId(phoneId),
      'tool': tool,
      'args': args,
      'ts': _clock(),
      'nonce': _randomToken(16),
    };
    final envelope = await _signedEnvelope(payload);
    final response = await request(
      'POST',
      '/api/v1/devices/${_safeId(agentId)}/commands?wait=20',
      body: {'envelope': envelope},
    );
    response.throwIfError();
    if (response.statusCode == 202 || response.body['status'] == 'pending') {
      for (var attempt = 0; attempt < 10; attempt++) {
        await Future<void>.delayed(const Duration(seconds: 2));
        final polled = await request(
          'GET', '/api/v1/commands/$commandId');
        polled.throwIfError();
        final state = polled.body['status']?.toString();
        if (state == 'completed' || state == 'failed' ||
            state == 'rejected' || state == 'confirmation_required') {
          if (polled.body['result'] is Map) {
            return _verifyCommandResult(polled.body,
              commandId: commandId, agentId: agentId,
              agentPublicKey: agentPublicKey);
          }
          if (state == 'failed' || state == 'rejected') {
            throw KaliApiException(409, polled.body['error_code']?.toString() ?? (state ?? 'unknown'),
                'The PC did not complete this action.');
          }
        }
      }
      throw const KaliApiException(408, 'command_timeout',
          'The PC has not responded yet. Check its connection and activity.');
    }
    return _verifyCommandResult(response.body,
      commandId: commandId, agentId: agentId,
      agentPublicKey: agentPublicKey);
  }

  Future<Map<String, dynamic>> confirmTool({
    required String agentId,
    required String phoneId,
    required String agentPublicKey,
    required String commandId,
    required String confirmationId,
  }) async {
    final payload = <String, dynamic>{
      'v': 1,
      'type': 'command.confirm',
      'command_id': _safeId(commandId),
      'confirmation_id': confirmationId,
      'agent_id': _safeId(agentId),
      'phone_id': _safeId(phoneId),
      'ts': _clock(),
      'nonce': _randomToken(16),
    };
    final envelope = await _signedEnvelope(payload);
    final response = await request(
      'POST',
      '/api/v1/commands/${_safeId(commandId)}/confirm?wait=20',
      body: {'envelope': envelope},
    );
    response.throwIfError();
    return _verifyCommandResult(response.body,
      commandId: commandId, agentId: agentId,
      agentPublicKey: agentPublicKey);
  }

  static String _safeId(String value) {
    if (!RegExp(r'^[A-Za-z0-9_-]{8,64}$').hasMatch(value)) {
      throw ArgumentError.value(
          value, 'id', 'is not a valid KALI identifier');
    }
    return value;
  }

  Future<KaliApiResult> request(String method, String target,
      {Map<String, dynamic>? body, bool signed = true}) async {
    final verb = method.toUpperCase();
    if (!target.startsWith('/') || target.contains('#')) {
      throw ArgumentError.value(
          target, 'target', 'must begin with / and contain no URL fragment');
    }
    final bodyBytes =
        body == null ? <int>[] : utf8.encode(kaliCanonicalJson(body));
    final headers = <String, String>{'Accept': 'application/json'};
    if (body != null) headers['Content-Type'] = 'application/json';
    if (signed) {
      final timestamp = _clock();
      final nonce = _nonceFactory();
      final signingText = kaliRequestSigningString(
        method: verb,
        target: target,
        deviceId: deviceId,
        timestamp: timestamp,
        nonce: nonce,
        bodyBytes: bodyBytes,
      );
      headers.addAll({
        'X-Kali-Device': deviceId,
        'X-Kali-Timestamp': timestamp.toString(),
        'X-Kali-Nonce': nonce,
        'X-Kali-Signature': await signer.signText(signingText),
      });
    }
    final request = http.Request(verb, baseUri.resolve(target))
      ..headers.addAll(headers);
    if (verb != 'GET' && bodyBytes.isNotEmpty) {
      request.bodyBytes = bodyBytes;
    }
    final streamed = await _http.send(request);
    final response = await http.Response.fromStream(streamed);
    Map<String, dynamic> decoded;
    try {
      final value = jsonDecode(response.body.isEmpty ? '{}' : response.body);
      decoded = value is Map<String, dynamic>
          ? value
          : <String, dynamic>{'data': value};
    } on FormatException {
      decoded = <String, dynamic>{
        'error': <String, dynamic>{
          'code': 'non_json',
          'message': 'KALI returned an invalid JSON response.',
        }
      };
    }
    return KaliApiResult(response.statusCode, decoded);
  }

  void close() {
    if (_ownsHttp) _http.close();
  }
}
