import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:xline_car_app/api/backend_client.dart';
import 'package:xline_car_app/services/device_preferences.dart';
import 'package:xline_car_app/services/agent_chat_preferences.dart';
import 'package:xline_car_app/services/fault_record_preferences.dart';
import 'package:xline_car_app/services/client_identity.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  setUp(() {
    SharedPreferences.setMockInitialValues({});
    HttpOverrides.global =
        null; // These transport tests use a loopback HTTP server.
  });
  test('Preserves planning rejection and structured recovery data', () {
    final data = BackendClient.decode(
      200,
      '{"ok":false,"code":"project_plan_rechecking","project":{"id":"p1"}}',
    );
    expect(data['ok'], false);
    expect(data['code'], 'project_plan_rechecking');
  });
  test('Rejects HTTP validation failure even if body is JSON', () {
    expect(
      () => BackendClient.decode(
        422,
        '{"detail":[{"loc":["body","name"],"msg":"Field required"}]}',
      ),
      throwsA(
        isA<HttpException>().having(
          (e) => e.message,
          'message',
          contains('422'),
        ),
      ),
    );
  });
  test('Explains proxy HTML errors', () {
    expect(
      () => BackendClient.decode(502, '<html>Bad gateway</html>'),
      throwsA(
        isA<HttpException>().having(
          (e) => e.message,
          'message',
          contains('502'),
        ),
      ),
    );
  });
  test('Rejects JSON list envelopes', () {
    expect(() => BackendClient.decode(200, '[]'), throwsFormatException);
  });
  test('Portable device store survives missing native channel', () async {
    await DevicePreferences.save(
      devicesJson: '[{"ip":"192.168.1.2"}]',
      selectedIndex: 0,
    );
    final loaded = await DevicePreferences.load();
    expect(loaded!.devicesJson, contains('192.168.1.2'));
    expect(loaded.selectedIndex, 0);
  });
  test('Portable chat store survives missing native channel', () async {
    await AgentChatPreferences.save('[{"id":"conversation-1"}]');
    expect(await AgentChatPreferences.load(), contains('conversation-1'));
  });
  test('Fault records are persisted without Android channel', () async {
    await FaultRecordPreferences.save([
      {'message': 'test fault'},
    ]);
    expect(
      (await FaultRecordPreferences.load()).single['message'],
      'test fault',
    );
  });
  test('Client ID is stable across initialization', () async {
    await ClientIdentity.initialize();
    final first = ClientIdentity.value;
    ClientIdentity.value = 'temporary';
    await ClientIdentity.initialize();
    expect(ClientIdentity.value, first);
  });
  test('Request serializes current backend JSON and content type', () async {
    final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    final done = Completer<void>();
    server.listen((request) async {
      try {
        expect(request.method, 'POST');
        expect(request.uri.path, '/api/drawings/import-json');
        expect(request.headers.contentType!.mimeType, 'application/json');
        final data = jsonDecode(await utf8.decoder.bind(request).join()) as Map;
        expect(data['name'], 'drawing');
        expect(data.containsKey('file_name'), false);
        request.response.headers.contentType = ContentType.json;
        request.response.write('{"ok":true,"file_name":"drawing.json"}');
        await request.response.close();
        done.complete();
      } catch (e, st) {
        done.completeError(e, st);
      }
    });
    try {
      final result = await BackendClient('http://127.0.0.1:${server.port}')
          .request(
            '/api/drawings/import-json',
            method: 'POST',
            body: {
              'name': 'drawing',
              'payload': {'lines': []},
            },
          );
      expect(result['ok'], true);
      await done.future;
    } finally {
      await server.close(force: true);
    }
  });
  test('Timeout includes stalled response body', () async {
    final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    server.listen((request) {
      request.response.headers.contentType = ContentType.json;
      request.response.write('{');
      request.response.flush();
    });
    try {
      await expectLater(
        BackendClient('http://127.0.0.1:${server.port}')
            .request('/health', timeout: const Duration(milliseconds: 80)),
        throwsA(isA<TimeoutException>()),
      );
    } finally {
      await server.close(force: true);
    }
  });
}
