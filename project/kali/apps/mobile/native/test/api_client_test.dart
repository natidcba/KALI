import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:kali_mobile/protocol/api_client.dart';
import 'package:kali_mobile/protocol/ed25519_signer.dart';
import 'package:kali_mobile/protocol/messages.dart';

void main() {
  const seedB64 = 'AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8';

  Future<KaliEd25519Signer> testSigner() =>
      KaliEd25519Signer.fromSeed(kaliBase64UrlDecode(seedB64));

  test('signed REST request matches the published HTTP Ed25519 vector', () async {
    final signer = await testSigner();
    http.Request? captured;
    final client = KaliApiClient(
      baseUrl: 'https://kali.example.test',
      signer: signer,
      deviceId: 'ph_0123456789abcdef',
      clock: () => 1700000000,
      nonceFactory: () => 'AAAAAAAAAAAAAAAAAAAAAA',
      httpClient: MockClient((request) async {
        captured = request;
        return http.Response('{"ok":true}', 200);
      }),
    );

    final result = await client.request(
      'POST',
      '/api/v1/devices/ag_0123456789abcdef/commands?wait=10',
      body: {'envelope': <String, dynamic>{}},
    );

    expect(result.isSuccess, isTrue);
    expect(captured!.body, '{"envelope":{}}');
    expect(captured!.headers['X-Kali-Signature'],
        'AgSwNMdIHMo5-sqwxImfdY7QFfrxP2quUqA_2J1bZ3p-XoM8PQFUfqo36hZjo540uml8mDz1eDER-TzgLkF3Bw');
  });

  test('pairing completion sends a valid proof-of-possession payload', () async {
    final signer = await testSigner();
    http.Request? captured;
    final client = KaliApiClient(
      baseUrl: 'https://kali.example.test',
      signer: signer,
      deviceId: 'not-used-for-public-pairing',
      httpClient: MockClient((request) async {
        captured = request;
        return http.Response('{"state":"pending_approval"}', 200);
      }),
    );

    final result = await client.completePairing(
      code: 'ABCD-2345',
      deviceName: 'Galaxy A31',
      platform: 'android',
      requestedScopes: ['device.status', 'files.read'],
    );

    expect(result.isSuccess, isTrue);
    expect(captured!.url.path, '/api/v1/pairing/complete');
    expect(captured!.headers.containsKey('X-Kali-Signature'), isFalse);
    final body = jsonDecode(captured!.body) as Map<String, dynamic>;
    expect(body['public_key'], 'A6EHv_POEL4dcN0Y50vAmWfk1jCbpQ1fHdyGZBJVMbg');
    expect(
      await KaliEd25519Signer.verify(
        publicKeyBase64Url: body['public_key'] as String,
        message: utf8.encode(kaliPairingProofMessage(
          'ABCD2345',
          'Galaxy A31',
          body['public_key'] as String,
        )),
        signatureBase64Url: body['pop_sig'] as String,
      ),
      isTrue,
    );
  });

  test('rejects plaintext remote server URLs', () async {
    final signer = await testSigner();
    expect(
      () => KaliApiClient(
        baseUrl: 'http://kali.example.test',
        signer: signer,
        deviceId: 'ph_0123456789abcdef',
      ),
      throwsArgumentError,
    );
  });
}
