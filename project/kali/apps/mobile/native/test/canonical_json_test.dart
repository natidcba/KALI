import 'package:flutter_test/flutter_test.dart';
import 'package:kali_mobile/protocol/canonical_json.dart';

void main() {
  group('KALI canonical JSON', () {
    test('sorts nested object keys and preserves array order', () {
      final value = {
        'b': 1,
        'a': [true, false, null, 0, -7, 9007199254740991],
        'c': {'z': 'x', 'y': ''},
      };
      expect(
        kaliCanonicalJson(value),
        r'{"a":[true,false,null,0,-7,9007199254740991],"b":1,"c":{"y":"","z":"x"}}',
      );
    });

    test('matches Python ensure_ascii escaping', () {
      expect(
        kaliCanonicalJson({'u': 'café 日本語 🎵'}),
        r'{"u":"caf\u00e9 \u65e5\u672c\u8a9e \ud83c\udfb5"}',
      );
    });

    test('escapes JSON control characters and quotes', () {
      expect(
        kaliCanonicalJson({'q': 'quote " slash / tab \t nl \n cr \r'}),
        r'{"q":"quote \" slash / tab \t nl \n cr \r"}',
      );
    });

    test('supports empty objects and nested arrays', () {
      expect(kaliCanonicalJson({}), '{}');
      expect(kaliCanonicalJson([[], {}, [{}]]), '[[],{},[{}]]');
    });

    test('rejects floating point numbers and unsafe integers', () {
      expect(() => kaliCanonicalJson({'x': 1.5}), throwsArgumentError);
      expect(() => kaliCanonicalJson(9007199254740992), throwsArgumentError);
    });

    test('rejects non-ASCII object keys', () {
      expect(() => kaliCanonicalJson({'é': 1}), throwsArgumentError);
    });
  });
}
