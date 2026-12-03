import 'dart:async';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:xline_car_app/services/local_persistence.dart';
import 'package:xline_car_app/services/agent_chat_preferences.dart';
import 'package:xline_car_app/services/device_preferences.dart';
import 'package:xline_car_app/services/persistent_request_ids.dart';
import 'package:xline_car_app/services/update_batcher.dart';
import 'package:xline_car_app/utils/json_snapshot.dart';

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  late Directory directory;
  late JsonDocumentStore store;
  setUp(() async {
    SharedPreferences.setMockInitialValues({});
    directory = await Directory.systemTemp.createTemp('xline-store-test-');
    store = JsonDocumentStore(directory);
    LocalPersistence.store = store;
  });
  tearDown(() async {
    LocalPersistence.store = null;
    expect(
      directory.absolute.path.startsWith(
        '${Directory.systemTemp.absolute.path}${Platform.pathSeparator}xline-store-test-',
      ),
      true,
    );
    await directory.delete(recursive: true);
  });
  test('Concurrent saves keep invocation order', () async {
    await Future.wait(
      List.generate(30, (i) => store.write('history', {'revision': i})),
    );
    expect((await store.read('history'))['revision'], 29);
  });
  test('Corrupt primary recovers last good snapshot', () async {
    await store.write('history', {'revision': 1});
    await store.write('history', {'revision': 2});
    await File('${directory.path}/history.json').writeAsString('{');
    expect((await store.read('history'))['revision'], 1);
    await store.write('history', {'revision': 3});
    expect((await store.read('history'))['revision'], 3);
    // Recovery must not rotate corrupt bytes over the known-good backup.
    await File('${directory.path}/history.json').writeAsString('{');
    expect((await store.read('history'))['revision'], 1);
  });
  test(
    'Interrupted rename recovers backup and ignores uncommitted staging',
    () async {
      await store.write('history', {'revision': 1});
      await File('${directory.path}/history.json')
          .rename('${directory.path}/history.json.backup');
      await File('${directory.path}/history.json.tmp')
          .writeAsString('{"schema":1,"value":{"revision":2}}');
      expect((await store.read('history'))['revision'], 1);
    },
  );
  test(
    'Both damaged copies report failure instead of an empty history',
    () async {
      await File('${directory.path}/history.json').writeAsString('{');
      await File('${directory.path}/history.json.backup').writeAsString('{');
      await expectLater(store.read('history'), throwsFormatException);
    },
  );
  test('A failed document does not poison subsequent writes', () async {
    await expectLater(store.write('../escape', 1), throwsArgumentError);
    await store.write('history', 'ok');
    expect(await store.read('history'), 'ok');
  });
  test(
    'Preferences migrate once and durable snapshot wins over stale legacy data',
    () async {
      SharedPreferences.setMockInitialValues({
        'agent_chats': '[{"id":"legacy"}]',
      });
      expect(await AgentChatPreferences.load(), contains('legacy'));
      await AgentChatPreferences.save('[{"id":"latest"}]');
      SharedPreferences.setMockInitialValues({
        'agent_chats': '[{"id":"legacy"}]',
      });
      expect(await AgentChatPreferences.load(), contains('latest'));
    },
  );
  test('Device selection survives process-style store recreation', () async {
    await DevicePreferences.save(
      devicesJson: '[{"device_id":"A"},{"device_id":"B"}]',
      selectedIndex: 1,
    );
    LocalPersistence.store = JsonDocumentStore(directory);
    final saved = await DevicePreferences.load();
    expect(saved!.selectedIndex, 1);
    expect(saved.devicesJson, contains('B'));
  });
  test('Copy retry key survives store recreation and completion starts a new operation', () async {
    final first = await PersistentRequestIds.acquire('server:p:v:name');
    LocalPersistence.store = JsonDocumentStore(directory);
    expect(await PersistentRequestIds.acquire('server:p:v:name'), first);
    await PersistentRequestIds.complete('server:p:v:name', 'wrong-request');
    expect(await PersistentRequestIds.acquire('server:p:v:name'), first);
    await PersistentRequestIds.complete('server:p:v:name', first);
    expect(await PersistentRequestIds.acquire('server:p:v:name'), isNot(first));
  });
  test(
    'Slow saves coalesce pending snapshots without writing out of order',
    () async {
      final gate = Completer<void>();
      final written = <int>[];
      final writer = LatestValueWriter<int>(
        write: (v) async {
          if (v == 1) await gate.future;
          written.add(v);
        },
        onError: (e) => fail('$e'),
      );
      writer.schedule(1);
      final flush = writer.flush();
      await Future<void>.delayed(Duration.zero);
      writer.schedule(2);
      writer.schedule(3);
      gate.complete();
      await flush;
      expect(written, [1, 3]);
      await writer.flush();
    },
  );
  test('Failed save retains latest snapshot for a later retry', () async {
    var failed = true;
    var errors = 0;
    final written = <int>[];
    final writer = LatestValueWriter<int>(
      write: (v) async {
        if (failed) throw const FileSystemException('disk full');
        written.add(v);
      },
      onError: (_) => errors++,
    );
    writer.schedule(1);
    await writer.flush();
    expect(errors, 1);
    failed = false;
    await writer.flush();
    expect(written, [1]);
  });
  test(
    'Token bursts cause one final refresh and cancellation blocks stale work',
    () async {
      var count = 0;
      var shown = '';
      final batch = RefreshBatcher(const Duration(milliseconds: 30));
      for (var i = 0; i < 100; i++) {
        batch.schedule(() {
          count++;
          shown = '$i';
        });
      }
      await Future<void>.delayed(const Duration(milliseconds: 60));
      expect(count, 1);
      expect(shown, '99');
      batch.schedule(() => count++);
      batch.cancel();
      await Future<void>.delayed(const Duration(milliseconds: 60));
      expect(count, 1);
    },
  );
  test(
    'Equal geometry retains painter identity; changed points invalidate it',
    () {
      final old = [
        {
          'points': [
            [0, 0],
            [1, 1],
          ],
        },
      ];
      final equal = [
        {
          'points': [
            [0, 0],
            [1, 1],
          ],
        },
      ];
      final changed = [
        {
          'points': [
            [0, 0],
            [2, 1],
          ],
        },
      ];
      expect(identical(retainJsonSnapshot(old, equal), old), true);
      expect(identical(retainJsonSnapshot(old, changed), old), false);
    },
  );

  test('First committed snapshot also has a recoverable backup', () async {
    await store.write('history', {'revision': 1});
    await File('${directory.path}/history.json').writeAsString('{');
    expect((await store.read('history'))['revision'], 1);
  });
  test('Malformed legacy chat cannot overwrite durable history', () async {
    await AgentChatPreferences.save('[{"id":"good"}]');
    await expectLater(AgentChatPreferences.save('{'), throwsFormatException);
    expect(await AgentChatPreferences.load(), contains('good'));
  });
}
