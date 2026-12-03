import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:xline_car_app/main.dart';
import 'package:xline_car_app/viewmodels/rover_device.dart';

class FakeRover {
  late HttpServer server;
  final sockets = <WebSocket>[];
  final commands = <Map<String, dynamic>>[];
  final requests = <Map<String, dynamic>>[];
  dynamic Function(HttpRequest)? responseFor;
  Completer<void>? healthGate, telemetryGate, planGate;
  int healthCalls = 0, telemetryCalls = 0, planCalls = 0;
  final int battery;
  FakeRover(this.battery);
  Future<void> start() async {
    server = await HttpServer.bind(InternetAddress.loopbackIPv4, 0);
    server.listen((req) async {
      try {
        if (WebSocketTransformer.isUpgradeRequest(req)) {
          final ws = await WebSocketTransformer.upgrade(req);
          sockets.add(ws);
          ws.listen((raw) {
            commands.add(
              Map<String, dynamic>.from(jsonDecode(raw as String) as Map),
            );
          });
          return;
        }
        final text = await utf8.decoder.bind(req).join();
        requests.add({
          'path': req.uri.path,
          'body': text.isEmpty ? null : jsonDecode(text),
        });
        dynamic data = {'ok': true};
        if (req.uri.path == '/health') {
          healthCalls++;
          await healthGate?.future;
        }
        if (req.uri.path == '/api/telemetry') {
          telemetryCalls++;
          await telemetryGate?.future;
          data = {
            'ok': true,
            'telemetry': {
              'runtime': {
                'online': true,
                'ros_available': true,
                'control_ready': true,
              },
              'energy': {'battery_percent': battery},
            },
          };
        }
        if (req.uri.path == '/api/agent/plan-preview') {
          planCalls++;
          await planGate?.future;
          data = {'ok': true, 'plan_generation': 1};
        }
        if (req.uri.path == '/api/drawings')
          data = {'ok': true, 'files': <String>[]};
        data = responseFor?.call(req) ?? data;
        req.response.headers.contentType = ContentType.json;
        req.response.write(jsonEncode(data));
        await req.response.close();
      } catch (_) {
        /* The app deliberately cancels superseded connections. */
      }
    });
  }

  RoverDevice device(String id) => RoverDevice(
    name: id,
    ip: '127.0.0.1',
    port: server.port,
    domainId: 0,
    type: 'FastAPI Backend',
    connected: false,
    deviceId: id,
  );
  Future<void> close() async {
    for (final gate in [healthGate, telemetryGate, planGate]) {
      if (gate != null && !gate.isCompleted) gate.complete();
    }
    for (final ws in sockets) {
      await ws.close().timeout(
        const Duration(seconds: 1),
        onTimeout: () => null,
      );
    }
    await server.close(force: true);
  }
}

Future<void> until(WidgetTester tester, bool Function() condition) async {
  for (var i = 0; i < 150 && !condition(); i++) {
    await tester.pump();
    await tester.runAsync(
      () => Future<void>.delayed(const Duration(milliseconds: 20)),
    );
  }
  expect(condition(), true, reason: 'Timed out waiting for loopback rover');
  await tester.pump();
}

Future<void> switchToB(WidgetTester tester, dynamic state) async {
  state.setState(() {
    state.tabIndex = 0;
    state.homeModule = 3;
  });
  await tester.pump();
  final dynamic page = tester.widget(
    find.byWidgetPredicate((w) => w.runtimeType.toString() == '_DevicePage'),
  );
  page.onConnect(1);
  await tester.pump();
}

void main() {
  testWidgets(
    'Switching during health handshake cannot mix A socket with B health',
    (tester) async {
      tester.view.physicalSize = const Size(1600, 1000);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      HttpOverrides.global = null;
      final a = FakeRover(11)..healthGate = Completer<void>(),
          b = FakeRover(22);
      await tester.runAsync(() async {
        await a.start();
        await b.start();
      });
      SharedPreferences.setMockInitialValues({
        'devices_json': jsonEncode([
          a.device('A').toJson(),
          b.device('B').toJson(),
        ]),
        'selected_index': 0,
      });
      await tester.pumpWidget(const XLineCarApp());
      final dynamic state = tester.state(find.byType(RoverHomePage));
      try {
        await until(tester, () => a.healthCalls == 1);
        await switchToB(tester, state);
        await until(
          tester,
          () =>
              state.carApiReady == true &&
              b.commands.any((c) => c['op'] == 'claim_control'),
        );
        expect(state.activeDevice.deviceId, 'B');
        expect(a.commands.where((c) => c['op'] == 'claim_control'), isEmpty);
        a.healthGate!.complete();
        await tester.runAsync(
          () => Future<void>.delayed(const Duration(milliseconds: 100)),
        );
        await tester.pump();
        expect(state.activeDevice.deviceId, 'B');
        expect(state.carApiReady, true);
      } finally {
        await tester.pumpWidget(const SizedBox());
        await tester.runAsync(() async {
          await a.close();
          await b.close();
        });
        await tester.pump(const Duration(seconds: 6));
      }
    },
  );
  testWidgets('Late telemetry from A cannot overwrite connected B', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(1600, 1000);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    HttpOverrides.global = null;
    final a = FakeRover(11)..telemetryGate = Completer<void>(),
        b = FakeRover(22);
    await tester.runAsync(() async {
      await a.start();
      await b.start();
    });
    SharedPreferences.setMockInitialValues({
      'devices_json': jsonEncode([
        a.device('A').toJson(),
        b.device('B').toJson(),
      ]),
      'selected_index': 0,
    });
    await tester.pumpWidget(const XLineCarApp());
    final dynamic state = tester.state(find.byType(RoverHomePage));
    try {
      await until(tester, () => a.telemetryCalls > 0);
      await switchToB(tester, state);
      await until(tester, () => state.battery == 22);
      a.telemetryGate!.complete();
      await tester.runAsync(
        () => Future<void>.delayed(const Duration(milliseconds: 100)),
      );
      await tester.pump();
      expect(state.battery, 22);
      expect(state.telemetryApiOnline, true);
      expect(state.activeDevice.deviceId, 'B');
    } finally {
      await tester.pumpWidget(const SizedBox());
      await tester.runAsync(() async {
        await a.close();
        await b.close();
      });
      await tester.pump(const Duration(seconds: 6));
    }
  });

  for (final delayResponse in [true, false]) {
    testWidgets(
      'Old planning work cannot start B (delayed response: $delayResponse)',
      (tester) async {
        tester.view.physicalSize = const Size(1600, 1000);
        tester.view.devicePixelRatio = 1;
        addTearDown(tester.view.resetPhysicalSize);
        addTearDown(tester.view.resetDevicePixelRatio);
        HttpOverrides.global = null;
        final a = FakeRover(11), b = FakeRover(22);
        if (delayResponse) a.planGate = Completer<void>();
        await tester.runAsync(() async {
          await a.start();
          await b.start();
        });
        SharedPreferences.setMockInitialValues({
          'devices_json': jsonEncode([
            a.device('A').toJson(),
            b.device('B').toJson(),
          ]),
          'selected_index': 0,
        });
        await tester.pumpWidget(const XLineCarApp());
        final dynamic state = tester.state(find.byType(RoverHomePage));
        try {
          await until(
            tester,
            () => state.battery == 11 && !state.missionFilesLoading,
          );
          state.setState(() {
            state.tabIndex = 1;
            state.controlGranted = true;
            state.rosAvailable = true;
            state.backendOnline = true;
            state.missionNodesReady = true;
            state.localizationValid = true;
            state.robotPose = <String, dynamic>{'x': 0.0, 'y': 0.0};
            state.telemetryAgeMs = 0;
          });
          await tester.pump();
          expect(state.missionReady, true);
          final dynamic page = tester.widget(
            find.byWidgetPredicate(
              (w) => w.runtimeType.toString() == '_MissionPage',
            ),
          );
          page.onStart();
          await until(
            tester,
            () => delayResponse
                ? a.planCalls == 1
                : state.missionExpectedPlanGeneration == 1,
          );
          await switchToB(tester, state);
          await until(
            tester,
            () => state.battery == 22 && !state.missionFilesLoading,
          );
          state.setState(() {
            state.controlGranted = true;
            state.rosAvailable = true;
            state.backendOnline = true;
            state.missionNodesReady = true;
            state.localizationValid = true;
            state.robotPose = <String, dynamic>{'x': 0.0, 'y': 0.0};
            state.telemetryAgeMs = 0;
            state.missionStage = 'ready';
            state.missionRuntimeFile = state.missionFile;
            state.missionPrepared = true;
            state.missionPreparedFile = state.missionFile;
            state.missionPlanGeneration = 1;
            state.missionPreparedGeneration = 1;
            state.missionTotal = 4;
          });
          if (delayResponse) a.planGate!.complete();
          await tester.pump(const Duration(milliseconds: 500));
          for (var i = 0; i < 10; i++) {
            await tester.pump();
            await tester.runAsync(
              () => Future<void>.delayed(const Duration(milliseconds: 20)),
            );
          }
          expect(
            b.commands.where((c) => c['op'] == 'mission_control'),
            isEmpty,
          );
          expect(state.missionStage, 'ready');
          expect(state.missionPlanStartInProgress, false);
        } finally {
          await tester.pumpWidget(const SizedBox());
          await tester.runAsync(() async {
            await a.close();
            await b.close();
          });
          await tester.pump(const Duration(seconds: 6));
        }
      },
    );
  }
  testWidgets(
    'A delayed telemetry response cannot revive a disconnected page',
    (tester) async {
      tester.view.physicalSize = const Size(1600, 1000);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      HttpOverrides.global = null;
      final a = FakeRover(11)..telemetryGate = Completer<void>();
      await tester.runAsync(a.start);
      SharedPreferences.setMockInitialValues({
        'devices_json': jsonEncode([a.device('A').toJson()]),
        'selected_index': 0,
      });
      await tester.pumpWidget(const XLineCarApp());
      final dynamic state = tester.state(find.byType(RoverHomePage));
      try {
        await until(tester, () => a.telemetryCalls > 0);
        state.setState(() {
          state.tabIndex = 0;
          state.homeModule = 3;
        });
        await tester.pump();
        final dynamic page = tester.widget(
          find.byWidgetPredicate(
            (w) => w.runtimeType.toString() == '_DevicePage',
          ),
        );
        page.onDisconnect();
        await until(
          tester,
          () => state.bridgeState == BridgeState.disconnected,
        );
        a.telemetryGate!.complete();
        for (var i = 0; i < 10; i++) {
          await tester.pump();
          await tester.runAsync(
            () => Future<void>.delayed(const Duration(milliseconds: 20)),
          );
        }
        expect(state.telemetryApiOnline, false);
        expect(state.backendOnline, false);
        expect(state.carApiReady, false);
      } finally {
        await tester.pumpWidget(const SizedBox());
        await tester.runAsync(a.close);
        await tester.pump(const Duration(seconds: 6));
      }
    },
  );

  testWidgets(
    'Duplicate task start stays blocked until authoritative execution state',
    (tester) async {
      tester.view.physicalSize = const Size(1600, 1000);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      HttpOverrides.global = null;
      final rover = FakeRover(66);
      await tester.runAsync(rover.start);
      SharedPreferences.setMockInitialValues({
        'devices_json': jsonEncode([rover.device('A').toJson()]),
        'selected_index': 0,
      });
      await tester.pumpWidget(const XLineCarApp());
      final dynamic state = tester.state(find.byType(RoverHomePage));
      try {
        await until(
          tester,
          () => state.battery == 66 && !state.missionFilesLoading,
        );
        state.setState(() {
          state.tabIndex = 1;
          state.controlGranted = true;
          state.rosAvailable = true;
          state.backendOnline = true;
          state.missionNodesReady = true;
          state.localizationValid = true;
          state.robotPose = <String, dynamic>{'x': 0.0, 'y': 0.0};
          state.telemetryAgeMs = 0;
          state.missionStage = 'ready';
          state.missionRuntimeFile = state.missionFile;
          state.missionPrepared = true;
          state.missionPreparedFile = state.missionFile;
          state.missionPlanGeneration = 1;
          state.missionPreparedGeneration = 1;
          state.missionTotal = 4;
        });
        await tester.pump();
        final dynamic page = tester.widget(
          find.byWidgetPredicate(
            (w) => w.runtimeType.toString() == '_MissionPage',
          ),
        );
        page.onExecutePrepared();
        page.onExecutePrepared();
        await until(
          tester,
          () => rover.commands.any((c) => c['op'] == 'mission_control'),
        );
        final sent = rover.commands
            .where((c) => c['op'] == 'mission_control')
            .toList();
        expect(sent.length, 1);
        final requestId = sent.single['request_id'];
        expect(state.pendingMissionRequestId, requestId);
        rover.sockets.first.add(
          jsonEncode({
            'op': 'mission_response',
            'ok': true,
            'request_id': 'old-request',
          }),
        );
        await tester.runAsync(
          () => Future<void>.delayed(const Duration(milliseconds: 40)),
        );
        await tester.pump();
        expect(state.pendingMissionRequestId, requestId);
        rover.sockets.first.add(
          jsonEncode({
            'op': 'mission_response',
            'ok': true,
            'request_id': requestId,
          }),
        );
        await tester.runAsync(
          () => Future<void>.delayed(const Duration(milliseconds: 40)),
        );
        await tester.pump();
        expect(state.pendingMissionRequestId, requestId);
        rover.sockets.first.add(
          jsonEncode({
            'op': 'status',
            'msg': {
              'mission_stage': 'executing',
              'mission_running': true,
              'mission_file': state.missionFile,
              'mission_plan_generation': 1,
            },
          }),
        );
        await until(tester, () => state.pendingMissionRequestId == null);
      } finally {
        await tester.pumpWidget(const SizedBox());
        await tester.runAsync(rover.close);
        await tester.pump(const Duration(seconds: 10));
      }
    },
  );
}
