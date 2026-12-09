import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:kali_mobile/protocol/ed25519_signer.dart';
import 'package:kali_mobile/protocol/messages.dart';

void main() {
  group('KALI Ed25519 signing vectors', () {
    const phoneSeed = 'AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8';
    const phonePublic = 'A6EHv_POEL4dcN0Y50vAmWfk1jCbpQ1fHdyGZBJVMbg';

    test('derives the exact phone public key from the protocol test seed', () async {
      final signer = await KaliEd25519Signer.fromSeed(
        kaliBase64UrlDecode(phoneSeed),
      );
      expect(signer.publicKeyBase64Url, phonePublic);
      expect(kaliPublicKeyFingerprint(signer.publicKeyBase64Url),
          '5647-5AA7-5463-474C-0285');
    });

    test('matches the HTTP request Ed25519 signature vector', () async {
      final signer = await KaliEd25519Signer.fromSeed(
        kaliBase64UrlDecode(phoneSeed),
      );
      final message = kaliRequestSigningString(
        method: 'POST',
        target: '/api/v1/devices/ag_0123456789abcdef/commands?wait=10',
        deviceId: 'ph_0123456789abcdef',
        timestamp: 1700000000,
        nonce: 'AAAAAAAAAAAAAAAAAAAAAA',
        bodyBytes: utf8.encode('{"envelope":{}}'),
      );
      const expected =
          'AgSwNMdIHMo5-sqwxImfdY7QFfrxP2quUqA_2J1bZ3p-XoM8PQFUfqo36hZjo540uml8mDz1eDER-TzgLkF3Bw';
      expect(await signer.signText(message), expected);
    });

    test('matches the pairing proof Ed25519 signature vector', () async {
      final signer = await KaliEd25519Signer.fromSeed(
        kaliBase64UrlDecode(phoneSeed),
      );
      final message = kaliPairingProofMessage(
        'ABCD2345',
        'Galaxy A31',
        phonePublic,
      );
      const expected =
          'XylCA8haaWa9wUz_tQripeZEJSfiyo4UDdGTIqOwNS-CJ6eWjYf7zgiKkzziD_BPoS8O6GwiQwH4sCpcKRwjAQ';
      expect(await signer.signText(message), expected);
      expect(
        await KaliEd25519Signer.verify(
          publicKeyBase64Url: phonePublic,
          message: utf8.encode(message),
          signatureBase64Url: expected,
        ),
        isTrue,
      );
    });

    test('matches the signed command-envelope vector', () async {
      final signer = await KaliEd25519Signer.fromSeed(
        kaliBase64UrlDecode(phoneSeed),
      );
      final payload = {
        'v': 1,
        'type': 'command.request',
        'command_id': 'cccccccccccccccccccccccccccccccc',
        'agent_id': 'ag_0123456789abcdef',
        'phone_id': 'ph_0123456789abcdef',
        'tool': 'files.search',
        'args': {'query': 'chemistry', 'limit': 5},
        'ts': 1700000000,
        'nonce': 'BBBBBBBBBBBBBBBBBBBBBB',
      };
      const expected =
          'akIZycDHofuK2Zh8xpQ0Eo4vA0QQJsj_U1O671Qj1b0KlAtNLW9l6hPSd2YNDo5JL-Zxaqd2wU6p4vyWFx8GAA';
      expect(
        await signer.signText(kaliEnvelopeSigningMessage(payload)),
        expected,
      );
    });
  });
}
