import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:kali_mobile/protocol/api_client.dart';
import 'package:kali_mobile/protocol/canonical_json.dart';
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
      requestedScopes: const <String>[],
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

  test('pairing status and confirmation use the owner-approved API routes', () async {
    final signer = await testSigner();
    final requests = <http.Request>[];
    final client = KaliApiClient(
      baseUrl: 'https://kali.example.test',
      signer: signer,
      deviceId: 'ph_0123456789abcdef',
      clock: () => 1700000000,
      nonceFactory: () => 'AAAAAAAAAAAAAAAAAAAAAA',
      httpClient: MockClient((request) async {
        requests.add(request);
        return http.Response('{"state":"pending_approval"}', 200);
      }),
    );

    await client.pairingStatus('pr_0123456789abcdef');
    await client.confirmPairing('pr_0123456789abcdef');

    expect(requests[0].method, 'GET');
    expect(requests[0].url.path, '/api/v1/pairing/pr_0123456789abcdef');
    expect(requests[0].headers.containsKey('X-Kali-Signature'), isTrue);
    expect(requests[1].method, 'POST');
    expect(requests[1].url.path,
        '/api/v1/pairing/pr_0123456789abcdef/confirm');
    expect(requests[1].body, '{}');
    expect(requests[1].headers.containsKey('X-Kali-Signature'), isTrue);
  });

  test('device operations use validated IDs and signed requests', () async {
    final signer = await testSigner();
    http.Request? captured;
    final client = KaliApiClient(
      baseUrl: 'https://kali.example.test',
      signer: signer,
      deviceId: 'ph_0123456789abcdef',
      httpClient: MockClient((request) async {
        captured = request;
        return http.Response('{"devices":[]}', 200);
      }),
    );

    await client.devices();
    expect(captured!.url.path, '/api/v1/devices');
    expect(captured!.headers.containsKey('X-Kali-Signature'), isTrue);
    expect(() => client.pairingStatus('../not-an-id'), throwsArgumentError);
  });

  test('phone commands are signed and PC results are verified', () async {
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
        final body = jsonDecode(request.body) as Map<String, dynamic>;
        final envelope = body['envelope'] as Map<String, dynamic>;
        final command = envelope['payload'] as Map<String, dynamic>;
        final resultPayload = <String, dynamic>{
          'v': 1,
          'type': 'command.result',
          'command_id': command['command_id'],
          'agent_id': 'ag_0123456789abcdef',
          'status': 'ok',
          'data': {'os': 'Windows'},
          'error': null,
          'ts': 1700000000,
        };
        final signature = await signer.signText(
            'KALI-ENV1\n${kaliCanonicalJson(resultPayload)}');
        return http.Response(jsonEncode({
          'command_id': command['command_id'],
          'status': 'completed',
          'result': {'payload': resultPayload, 'sig': signature},
        }), 200);
      }),
    );

    final result = await client.runTool(
      agentId: 'ag_0123456789abcdef',
      phoneId: 'ph_0123456789abcdef',
      agentPublicKey: signer.publicKeyBase64Url,
      tool: 'device.get_status',
    );

    expect(captured!.method, 'POST');
    expect(captured!.url.path,
        '/api/v1/devices/ag_0123456789abcdef/commands');
    expect(captured!.url.queryParameters['wait'], '20');
    expect(captured!.headers.containsKey('X-Kali-Signature'), isTrue);
    expect(result['status'], 'ok');
    expect((result['data'] as Map)['os'], 'Windows');
    client.close();
  });

  test('rejects a PC result signed by an unexpected key', () async {
    final signer = await testSigner();
    final wrongSigner = await KaliEd25519Signer.fromSeed(
      kaliBase64UrlDecode('AQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQE'),
    );
    final client = KaliApiClient(
      baseUrl: 'https://kali.example.test',
      signer: signer,
      deviceId: 'ph_0123456789abcdef',
      clock: () => 1700000000,
      nonceFactory: () => 'AAAAAAAAAAAAAAAAAAAAAA',
      httpClient: MockClient((request) async {
        final body = jsonDecode(request.body) as Map<String, dynamic>;
        final command = (body['envelope'] as Map)['payload'] as Map;
        final payload = <String, dynamic>{
          'v': 1,
          'type': 'command.result',
          'command_id': command['command_id'],
          'agent_id': 'ag_0123456789abcdef',
          'status': 'ok',
          'data': {},
          'error': null,
          'ts': 1700000000,
        };
        final signature = await wrongSigner.signText(
            'KALI-ENV1\n${kaliCanonicalJson(payload)}');
        return http.Response(jsonEncode({
          'command_id': command['command_id'],
          'status': 'completed',
          'result': {'payload': payload, 'sig': signature},
        }), 200);
      }),
    );
    await expectLater(
      client.runTool(
        agentId: 'ag_0123456789abcdef',
        phoneId: 'ph_0123456789abcdef',
        agentPublicKey: signer.publicKeyBase64Url,
        tool: 'device.get_status',
      ),
      throwsA(isA<FormatException>()),
    );
    client.close();
  });


  test('assistant chat uses the signed conversation endpoint', () async {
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
        return http.Response(jsonEncode({
          'conversation_id': 'cv_0123456789abcdef',
          'plan': {
            'reply': 'Hello from KALI.',
            'proposals': [],
            'rejected': [],
            'source': 'deterministic',
            'ai_available': false,
            'notice': 'No AI model is configured; using basic commands.',
          },
        }), 200);
      }),
    );

    final response = await client.chat(
      agentId: 'ag_0123456789abcdef',
      text: 'Hello KALI',
    );

    expect(captured!.method, 'POST');
    expect(captured!.url.path, '/api/v1/assistant/chat');
    expect(captured!.headers.containsKey('X-Kali-Signature'), isTrue);
    final body = jsonDecode(captured!.body) as Map<String, dynamic>;
    expect(body['agent_id'], 'ag_0123456789abcdef');
    expect(body['text'], 'Hello KALI');
    expect(body['conversation_id'], isNull);
    expect(body['incognito'], isFalse);
    expect(response['conversation_id'], 'cv_0123456789abcdef');
    expect((response['plan'] as Map)['reply'], 'Hello from KALI.');
    client.close();
  });

  test('conversation history uses signed owner-scoped API routes', () async {
    final signer = await testSigner();
    final requests = <http.Request>[];
    final client = KaliApiClient(
      baseUrl: 'https://kali.example.test',
      signer: signer,
      deviceId: 'ph_0123456789abcdef',
      clock: () => 1700000000,
      nonceFactory: () => 'AAAAAAAAAAAAAAAAAAAAAA',
      httpClient: MockClient((request) async {
        requests.add(request);
        if (request.url.path == '/api/v1/conversations' &&
            request.method == 'GET') {
          return http.Response('{"conversations":[]}', 200);
        }
        if (request.url.path.endsWith('/messages')) {
          return http.Response('{"messages":[]}', 200);
        }
        return http.Response('{"deleted":1,"conversation_id":"cv_0123456789abcdef"}', 200);
      }),
    );

    await client.createConversation(title: 'Study notes');
    final listed = await client.conversations();
    final messages = await client.conversationMessages(
      'cv_0123456789abcdef', limit: 40,
    );
    await client.renameConversation('cv_0123456789abcdef', 'New title');
    await client.deleteConversation('cv_0123456789abcdef');
    await client.deleteConversation();

    expect(listed.body['conversations'], isEmpty);
    expect(messages.body['messages'], isEmpty);
    expect(requests.map((r) => '${r.method} ${r.url.path}').toList(), [
      'POST /api/v1/conversations',
      'GET /api/v1/conversations',
      'GET /api/v1/conversations/cv_0123456789abcdef/messages',
      'PATCH /api/v1/conversations/cv_0123456789abcdef',
      'DELETE /api/v1/conversations/cv_0123456789abcdef',
      'DELETE /api/v1/conversations',
    ]);
    expect(requests[0].body, '{"title":"Study notes"}');
    expect(requests[2].url.queryParameters['limit'], '40');
    expect(requests[3].body, '{"title":"New title"}');
    expect(requests.every((r) => r.headers.containsKey('X-Kali-Signature')), isTrue);
    expect(
      () => client.conversationMessages('../invalid'),
      throwsArgumentError,
    );
    expect(
      () => client.conversationMessages('cv_0123456789abcdef', limit: 501),
      throwsArgumentError,
    );
    client.close();
  });

  test('memory and privacy settings use the signed personal API routes', () async {
    final signer = await testSigner();
    final requests = <http.Request>[];
    final client = KaliApiClient(
      baseUrl: 'https://kali.example.test',
      signer: signer,
      deviceId: 'ph_0123456789abcdef',
      clock: () => 1700000000,
      nonceFactory: () => 'AAAAAAAAAAAAAAAAAAAAAA',
      httpClient: MockClient((request) async {
        requests.add(request);
        if (request.url.path == '/api/v1/settings' && request.method == 'GET') {
          return http.Response('{"memory_enabled":true}', 200);
        }
        if (request.url.path == '/api/v1/memory' && request.method == 'GET') {
          return http.Response('{"items":[]}', 200);
        }
        return http.Response('{"ok":true}', 200);
      }),
    );

    final settings = await client.settings();
    final memories = await client.memories();
    await client.updateSettings({'memory_enabled': false});
    await client.addMemory('I prefer step-by-step explanations.');
    await client.deleteMemory('mm_0123456789abcdef');

    expect(settings.body['memory_enabled'], isTrue);
    expect(memories.body['items'], isEmpty);
    expect(requests.map((r) => r.url.path), [
      '/api/v1/settings',
      '/api/v1/memory',
      '/api/v1/settings',
      '/api/v1/memory',
      '/api/v1/memory/mm_0123456789abcdef',
    ]);
    expect(requests.every((r) => r.headers.containsKey('X-Kali-Signature')), isTrue);
    expect(jsonDecode(requests[2].body), {'memory_enabled': false});
    expect(jsonDecode(requests[3].body), {'text': 'I prefer step-by-step explanations.'});
    client.close();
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
