import 'package:flutter_test/flutter_test.dart';
import 'package:kali_mobile/protocol/canonical_json.dart';

void main() {
  group('KALI canonical JSON', () {
    test('matches signing vector: sorted nested keys and safe integers', () {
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

    test('matches signing vector: all JSON control escapes', () {
      const value = 'quote " backslash \\ slash / tab \t nl \n cr \r bs \b ff \f nul \u0000 bell \u0007 del \u007f';
      expect(
        kaliCanonicalJson({'q': value}),
        r'{"q":"quote \" backslash \\\\ slash / tab \t nl \n cr \r bs \b ff \f nul \u0000 bell \u0007 del \u007f"}',
      );
    });

    test('matches signing vector: non-ASCII and supplementary Unicode', () {
      expect(
        kaliCanonicalJson({'u': 'café 日本語 🎵   '}),
        r'{"u":"caf\u00e9 \u65e5\u672c\u8a9e \ud83c\udfb5 \u2028 \u0085"}',
      );
    });

    test('matches signing vector: nested tool payload', () {
      expect(
        kaliCanonicalJson({
          'tool': 'media.open_in_app',
          'args': {'provider': 'spotify', 'query': 'Blinding Lights — The Weeknd'},
        }),
        r'{"args":{"provider":"spotify","query":"Blinding Lights \u2014 The Weeknd"},"tool":"media.open_in_app"}',
      );
    });

    test('supports empty objects, arrays, and nested arrays', () {
      expect(kaliCanonicalJson({}), '{}');
      expect(kaliCanonicalJson([]), '[]');
      expect(kaliCanonicalJson([[], {}, [{}]]), '[[],{},[{}]]');
    });

    test('rejects floating point numbers and unsafe integers', () {
      expect(() => kaliCanonicalJson({'x': 1.5}), throwsArgumentError);
      expect(() => kaliCanonicalJson(9007199254740992), throwsArgumentError);
    });

    test('rejects non-ASCII object keys, matching the web signer', () {
      expect(() => kaliCanonicalJson({'é': 1}), throwsArgumentError);
    });
  });
}
