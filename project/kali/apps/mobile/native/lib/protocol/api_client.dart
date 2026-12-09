import 'dart:convert';
import 'dart:math';

import 'package:http/http.dart' as http;

import 'canonical_json.dart';
import 'ed25519_signer.dart';
import 'messages.dart';

class KaliApiException implements Exception {
  KaliApiException(this.statusCode, this.code, this.message);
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

/// Signed REST transport matching KALI1 exactly. The exact body bytes sent are
/// the bytes hashed and signed; [target] is the literal path plus query string.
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
      throw ArgumentError.value(baseUrl, 'baseUrl', 'must be an absolute HTTP(S) URL');
    }
    final loopback = baseUri.host == 'localhost' ||
        baseUri.host == '127.0.0.1' || baseUri.host == '::1';
    if (baseUri.scheme != 'https' && !loopback) {
      throw ArgumentError('KALI requires HTTPS except for loopback development.');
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

  Future<KaliApiResult> health() => request('GET', '/api/v1/health', signed: false);

  /// Redeems the PC's one-time code. PC-owner approval is still required.
  Future<KaliApiResult> completePairing({
    required String code,
    required String deviceName,
    required String platform,
    required List<String> requestedScopes,
  }) async {
    final normalized = kaliNormalizePairingCode(code);
    if (normalized.length != 8) {
      throw ArgumentError.value(code, 'code', 'must contain 8 code characters');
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

  Future<KaliApiResult> connectToPc(String deviceId) =>
      request('POST', '/api/v1/devices/${_safeId(deviceId)}/connect');

  Future<KaliApiResult> disconnectFromPc(String deviceId) =>
      request('POST', '/api/v1/devices/${_safeId(deviceId)}/disconnect');

  Future<KaliApiResult> revokeDevice(String deviceId) =>
      request('DELETE', '/api/v1/devices/${_safeId(deviceId)}');

  static String _safeId(String value) {
    if (!RegExp(r'^[A-Za-z0-9_-]{8,64}      {Map<String, dynamic>? body, bool signed = true}) async {
    final verb = method.toUpperCase();
    if (!target.startsWith('/') || target.contains('#')) {
      throw ArgumentError.value(target, 'target',
          'must begin with / and contain no URL fragment');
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
    if (verb != 'GET' && bodyBytes.isNotEmpty) request.bodyBytes = bodyBytes;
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
).hasMatch(value)) {
      throw ArgumentError.value(value, 'id', 'is not a valid KALI identifier');
    }
    return value;
  }

  Future<KaliApiResult> request(String method, String target,
      {Map<String, dynamic>? body, bool signed = true}) async {
    final verb = method.toUpperCase();
    if (!target.startsWith('/') || target.contains('#')) {
      throw ArgumentError.value(target, 'target',
          'must begin with / and contain no URL fragment');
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
    if (verb != 'GET' && bodyBytes.isNotEmpty) request.bodyBytes = bodyBytes;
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
