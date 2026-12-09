import 'dart:convert';
import 'dart:math';

import 'package:cryptography/cryptography.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

import 'messages.dart';

/// Ed25519 signer for KALI's existing protocol.
///
/// The private seed is stored only through Android encrypted secure storage.
/// The seed is necessarily present in app memory while signing; this is not
/// equivalent to a non-exportable hardware-backed Ed25519 Keystore key.
class KaliEd25519Signer {
  KaliEd25519Signer._(this._keyPair, this.publicKeyBytes);

  static final Ed25519 _algorithm = Ed25519();
  final KeyPair _keyPair;
  final List<int> publicKeyBytes;

  String get publicKeyBase64Url => kaliBase64UrlEncode(publicKeyBytes);

  static Future<KaliEd25519Signer> fromSeed(List<int> seed) async {
    if (seed.length != 32) {
      throw ArgumentError.value(seed.length, 'seed.length', 'must be 32 bytes');
    }
    final keyPair = await _algorithm.newKeyPairFromSeed(seed);
    final publicKey = await keyPair.extractPublicKey();
    return KaliEd25519Signer._(keyPair, List<int>.unmodifiable(publicKey.bytes));
  }

  static Future<(KaliEd25519Signer, List<int>)> generate() async {
    final random = Random.secure();
    final seed = List<int>.generate(32, (_) => random.nextInt(256));
    return (await fromSeed(seed), List<int>.unmodifiable(seed));
  }

  Future<List<int>> sign(List<int> message) async {
    final signature = await _algorithm.sign(message, keyPair: _keyPair);
    return signature.bytes;
  }

  Future<String> signText(String message) async =>
      kaliBase64UrlEncode(await sign(utf8.encode(message)));

  static Future<bool> verify({
    required String publicKeyBase64Url,
    required List<int> message,
    required String signatureBase64Url,
  }) async {
    try {
      final publicKey = SimplePublicKey(
        kaliBase64UrlDecode(publicKeyBase64Url, maxLength: 64),
        type: KeyPairType.ed25519,
      );
      final signature = Signature(
        kaliBase64UrlDecode(signatureBase64Url, maxLength: 256),
        publicKey: publicKey,
      );
      return await _algorithm.verify(message, signature: signature);
    } catch (_) {
      return false;
    }
  }
}

/// Persists the 32-byte Ed25519 seed using the platform secure-storage plugin.
/// Android's encrypted preferences are backed by Android Keystore encryption;
/// hardware-backed Ed25519 signing is not assumed or claimed.
class KaliDeviceKeyStore {
  KaliDeviceKeyStore({FlutterSecureStorage? storage})
      : _storage = storage ?? const FlutterSecureStorage(
          aOptions: AndroidOptions(encryptedSharedPreferences: true),
        );

  static const _seedKey = 'kali.phone.ed25519.seed.v1';
  final FlutterSecureStorage _storage;

  Future<KaliEd25519Signer?> load() async {
    final encoded = await _storage.read(key: _seedKey);
    if (encoded == null) return null;
    final seed = kaliBase64UrlDecode(encoded, maxLength: 64);
    if (seed.length != 32) {
      throw const FormatException('stored KALI device key is invalid; refusing to replace it');
    }
    return KaliEd25519Signer.fromSeed(seed);
  }

  Future<KaliEd25519Signer> create() async {
    if (await _storage.containsKey(key: _seedKey)) {
      throw StateError('A KALI device key already exists. Load or explicitly reset it first.');
    }
    final (signer, seed) = await KaliEd25519Signer.generate();
    await _storage.write(key: _seedKey, value: kaliBase64UrlEncode(seed));
    return signer;
  }

  Future<void> delete() => _storage.delete(key: _seedKey);
}
