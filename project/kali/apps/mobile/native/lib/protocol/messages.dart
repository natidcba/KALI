import 'dart:convert';
import 'package:crypto/crypto.dart';

import 'canonical_json.dart';

/// Protocol helpers mirrored from apps/web/public/js/crypto.js.
String kaliBase64UrlEncode(List<int> bytes) {
  return base64Url.encode(bytes).replaceAll('=', '');
}

List<int> kaliBase64UrlDecode(String value, {int maxLength = 4096}) {
  if (value.length > maxLength ||
      !RegExp(r'^[A-Za-z0-9_-]*$').hasMatch(value)) {
    throw const FormatException('invalid base64url');
  }
  final padded = value.padRight(value.length + ((4 - value.length % 4) % 4), '=');
  try {
    return base64Url.decode(padded);
  } on FormatException {
    throw const FormatException('invalid base64url');
  }
}

String kaliNormalizePairingCode(String code) =>
    code.replaceAll(RegExp(r'[\s-]'), '').toUpperCase();

String kaliPairingProofMessage(
  String normalizedCode,
  String deviceName,
  String publicKeyBase64Url,
) =>
    'KALI-PAIR1\n$normalizedCode\n$deviceName\n$publicKeyBase64Url';

String kaliEnvelopeSigningMessage(Object payload) =>
    'KALI-ENV1\n${kaliCanonicalJson(payload)}';

String kaliSha256Hex(List<int> bytes) =>
    sha256.convert(bytes).toString();

String kaliRequestSigningString({
  required String method,
  required String target,
  required String deviceId,
  required int timestamp,
  required String nonce,
  required List<int> bodyBytes,
}) {
  return [
    'KALI1',
    method.toUpperCase(),
    target,
    deviceId,
    timestamp.toString(),
    nonce,
    kaliSha256Hex(bodyBytes),
  ].join('\n');
}

String kaliPublicKeyFingerprint(String publicKeyBase64Url) {
  final publicKey = kaliBase64UrlDecode(publicKeyBase64Url, maxLength: 64);
  if (publicKey.length != 32) {
    throw const FormatException('Ed25519 public keys must be 32 bytes');
  }
  final digest = sha256.convert(publicKey).toString().substring(0, 20).toUpperCase();
  return RegExp(r'.{4}').allMatches(digest).map((m) => m.group(0)).join('-');
}
