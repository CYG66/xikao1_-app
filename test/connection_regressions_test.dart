import 'dart:async';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:xline_car_app/api/backend_client.dart';
import 'package:xline_car_app/stores/connection_store.dart';
import 'package:xline_car_app/constants/app_constants.dart';
import 'package:xline_car_app/viewmodels/rover_device.dart';

void main() {
  test('Reconnect to same host invalidates outstanding work', () {
    expect(
      const ConnectionTicket(
        1,
        'localhost',
        8000,
      ).matches(const ConnectionTicket(2, 'localhost', 8000)),
      false,
    );
  });
  test('Device and port changes invalidate outstanding work', () {
    const a = ConnectionTicket(1, '192.168.0.1', 8000);
    expect(a.matches(const ConnectionTicket(1, '192.168.0.2', 8000)), false);
    expect(a.matches(const ConnectionTicket(1, '192.168.0.1', 8001)), false);
  });
  test('Late request cleanup cannot unlock the new device request', () {
    final slot = ConnectionRequestSlot();
    const a = ConnectionTicket(1, 'A', 8000),
        b = ConnectionTicket(2, 'B', 8000);
    expect(slot.begin(a), true);
    expect(slot.begin(b), true);
    slot.finish(a);
    expect(slot.begin(const ConnectionTicket(2, 'B', 8000)), false);
    slot.finish(b);
    expect(slot.begin(const ConnectionTicket(2, 'B', 8000)), true);
  });
  test(
    'Connection flag changes and JSON round trip retain discovered identity',
    () {
      const rover = RoverDevice(
        name: 'A',
        ip: '127.0.0.1',
        port: 8000,
        domainId: 0,
        type: 'FastAPI Backend',
        connected: true,
        deviceId: 'physical-A',
      );
      final next = RoverDevice.fromJson(rover.withConnected(false).toJson());
      expect(next.deviceId, 'physical-A');
      expect(next.connected, false);
    },
  );
  test(
    'Agent rejects long pasted and programmatic messages at backend boundary',
    () {
      expect(AppConstants.isAgentMessageWithinLimit('a' * 2000), true);
      expect(AppConstants.isAgentMessageWithinLimit('a' * 2001), false);
      expect(AppConstants.isAgentMessageWithinLimit('😀' * 2000), true);
      expect(AppConstants.isAgentMessageWithinLimit('😀' * 2001), false);
    },
  );
  test('AI test uses the saved client identity as a query parameter', () async {
    HttpOverrides.global = null;
    final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    server.listen((req) async {
      expect(req.uri.path, '/api/agent/test');
      expect(req.uri.queryParameters['client_id'], 'owner:a+b');
      expect(req.method, 'POST');
      req.response.write('{"ok":true,"message":"client config tested"}');
      await req.response.close();
    });
    try {
      final result = await BackendClient('http://127.0.0.1:${server.port}')
          .testAgentConnection('owner:a+b');
      expect(result['ok'], true);
    } finally {
      await server.close(force: true);
    }
  });
  test('Legacy response body timeout releases a stalled reader', () async {
    HttpOverrides.global = null;
    final server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    server.listen((req) {
      req.response.write('{');
      req.response.flush();
    });
    final client = HttpClient();
    try {
      final response = await (await client.getUrl(
        Uri.parse('http://127.0.0.1:${server.port}'),
      )).close();
      await expectLater(
        BackendClient.readText(
          response,
          timeout: const Duration(milliseconds: 50),
        ),
        throwsA(isA<TimeoutException>()),
      );
    } finally {
      client.close(force: true);
      await server.close(force: true);
    }
  });
}
