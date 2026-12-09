/// KALI's byte-compatible canonical JSON for signed protocol payloads.
///
/// Mirrors packages/protocol/kali_protocol/crypto.py:
/// json.dumps(sort_keys=True, separators=(',', ':'), ensure_ascii=True).
/// Only safe integers are accepted; floating-point values are never signed.
String kaliCanonicalJson(Object? value) {
  if (value == null) return 'null';
  if (value is bool) return value ? 'true' : 'false';
  if (value is int) {
    if (value.abs() > 9007199254740991) {
      throw ArgumentError('only safe integers may appear in signed payloads');
    }
    return value.toString();
  }
  if (value is double) {
    throw ArgumentError('floating-point values are not allowed in signed payloads');
  }
  if (value is String) return _quote(value);
  if (value is List) {
    return '[${value.map(kaliCanonicalJson).join(',')}]';
  }
  if (value is Map) {
    final entries = <String, Object?>{};
    for (final entry in value.entries) {
      if (entry.key is! String) {
        throw ArgumentError('signed payload keys must be strings');
      }
      final key = entry.key as String;
      if (key.codeUnits.any((unit) => unit < 0x20 || unit > 0x7e)) {
        throw ArgumentError('signed payload keys must be ASCII');
      }
      entries[key] = entry.value;
    }
    final keys = entries.keys.toList()..sort();
    return '{${keys.map((key) => '${_quote(key)}:${kaliCanonicalJson(entries[key])}').join(',')}}';
  }
  throw ArgumentError('unsupported value in signed payload');
}

String _quote(String value) {
  final out = StringBuffer('"');
  for (final unit in value.codeUnits) {
    switch (unit) {
      case 0x22:
        out.write(r'\"');
      case 0x5c:
        out.write(r'\\');
      case 0x0a:
        out.write(r'\n');
      case 0x0d:
        out.write(r'\r');
      case 0x09:
        out.write(r'\t');
      case 0x08:
        out.write(r'\b');
      case 0x0c:
        out.write(r'\f');
      default:
        if (unit < 0x20 || unit > 0x7e) {
          out.write('\\u${unit.toRadixString(16).padLeft(4, '0')}');
        } else {
          out.writeCharCode(unit);
        }
    }
  }
  out.write('"');
  return out.toString();
}
