import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:kali_mobile/memory_service.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  setUp(() { SharedPreferences.setMockInitialValues({}); });

  group('KALI user-controlled memory', () {
    test('adds, lists, updates and deletes a memory', () async {
      final service = KaliMemoryService.instance;
      final saved = await service.add('I prefer worked examples.');
      expect((await service.list()).single.content, 'I prefer worked examples.');
      await service.update(saved.id, 'I prefer step-by-step worked examples.');
      expect((await service.list()).single.content, 'I prefer step-by-step worked examples.');
      await service.delete(saved.id);
      expect(await service.list(), isEmpty);
    });
    test('clear removes all phone-only memories', () async {
      final service = KaliMemoryService.instance;
      await service.add('First saved note.');
      await service.add('Second saved note.');
      await service.clear();
      expect(await service.list(), isEmpty);
    });
    test('rejects empty and oversized memories', () async {
      final service = KaliMemoryService.instance;
      expect(() => service.add('  '), throwsArgumentError);
      expect(() => service.add('ok'), throwsArgumentError);
      expect(() => service.update('missing', 'ok'), throwsArgumentError);
      expect(() => service.add(List<String>.filled(501, 'x').join()), throwsArgumentError);
    });
    test('parses explicit remember commands only', () {
      expect(KaliMemoryService.memoryFromCommand('Hey Kali, remember that I prefer short explanations'), 'I prefer short explanations');
      expect(KaliMemoryService.memoryFromCommand('save this: my meeting is on Friday'), 'my meeting is on Friday');
      expect(KaliMemoryService.memoryFromCommand('Can you help me?'), isNull);
    });
  });
}
