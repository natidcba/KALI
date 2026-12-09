import 'dart:convert';
import 'package:flutter_test/flutter_test.dart';
import 'package:kali_mobile/protocol/messages.dart';

void main() {
  group('KALI protocol message helpers', () {
    test('matches pairing proof signing vector', () {
      const publicKey = 'A6EHv_POEL4dcN0Y50vAmWfk1jCbpQ1fHdyGZBJVMbg';
      expect(kaliNormalizePairingCode(' abcd-2345 '), 'ABCD2345');
      expect(
        kaliPairingProofMessage('ABCD2345', 'Galaxy A31', publicKey),
        'KALI-PAIR1\nABCD2345\nGalaxy A31\n$publicKey',
      );
    });

    test('matches HTTP request signing vector exactly', () {
      final body = utf8.encode('{"envelope":{}}');
      expect(
        kaliRequestSigningString(
          method: 'post',
          target: '/api/v1/devices/ag_0123456789abcdef/commands?wait=10',
          deviceId: 'ph_0123456789abcdef',
          timestamp: 1700000000,
          nonce: 'AAAAAAAAAAAAAAAAAAAAAA',
          bodyBytes: body,
        ),
        'KALI1\nPOST\n/api/v1/devices/ag_0123456789abcdef/commands?wait=10\n'
        'ph_0123456789abcdef\n1700000000\nAAAAAAAAAAAAAAAAAAAAAA\n'
        '77e2ffde1324de5d3cdd2395d8403d9c86f3d5995804a7db4c27500a13fdb4ad',
      );
    });

    test('matches phone public-key fingerprint vector', () {
      expect(
        kaliPublicKeyFingerprint('A6EHv_POEL4dcN0Y50vAmWfk1jCbpQ1fHdyGZBJVMbg'),
        '5647-5AA7-5463-474C-0285',
      );
    });

    test('rejects malformed public keys while computing fingerprints', () {
      expect(() => kaliPublicKeyFingerprint('not-a-key'), throwsFormatException);
      expect(() => kaliPublicKeyFingerprint('AA'), throwsFormatException);
    });

    test('matches command envelope signing prefix and canonical payload', () {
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
      expect(
        kaliEnvelopeSigningMessage(payload),
        'KALI-ENV1\n'
        r'{"agent_id":"ag_0123456789abcdef","args":{"limit":5,"query":"chemistry"},'
        r'"command_id":"cccccccccccccccccccccccccccccccc","nonce":"BBBBBBBBBBBBBBBBBBBBBB",'
        r'"phone_id":"ph_0123456789abcdef","tool":"files.search","ts":1700000000,'
        r'"type":"command.request","v":1}',
      );
    });

    test('base64url is unpadded and rejects invalid characters', () {
      expect(kaliBase64UrlEncode([0, 1, 2, 253, 254, 255]), 'AAEC_f7_');
      expect(kaliBase64UrlDecode('AAEC_f7_'), [0, 1, 2, 253, 254, 255]);
      expect(() => kaliBase64UrlDecode('bad='), throwsFormatException);
      expect(() => kaliBase64UrlDecode('a' * 4097), throwsFormatException);
    });
  });
}
