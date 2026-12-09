import 'package:flutter_test/flutter_test.dart';
import 'package:flutter/material.dart';
import 'package:kali_mobile/main.dart';

void main() {
  testWidgets('KALI native preview renders its main navigation', (tester) async {
    await tester.pumpWidget(const KaliApp());

    expect(find.text('KALI'), findsOneWidget);
    expect(find.text('Your command center'), findsOneWidget);
    expect(find.text('Devices'), findsOneWidget);

    await tester.tap(find.text('Devices'));
    await tester.pumpAndSettle();

    expect(find.text('Your devices'), findsOneWidget);
    expect(find.text('No paired devices'), findsOneWidget);
  });
}
