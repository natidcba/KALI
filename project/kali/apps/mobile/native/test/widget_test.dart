// ignore_for_file: deprecated_member_use

import 'package:flutter_test/flutter_test.dart';
import 'package:kali_mobile/main.dart';

void main() {
  testWidgets('KALI native app renders navigation and opens pairing', (tester) async {
    await tester.pumpWidget(const KaliApp());

    expect(find.text('KALI'), findsOneWidget);
    expect(find.text('Your command center'), findsOneWidget);
    expect(find.text('Devices'), findsOneWidget);

    await tester.tap(find.text('Devices'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 100));

    expect(find.text('Your devices'), findsOneWidget);
    await tester.tap(find.text('Pair a computer'));
    await tester.pump();
    await tester.pump(const Duration(milliseconds: 100));
    expect(find.text('Secure device pairing'), findsOneWidget);
    expect(find.text('Server address'), findsOneWidget);
  });
}
