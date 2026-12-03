import 'dart:convert';
import 'dart:io';

import 'package:path_provider/path_provider.dart';

/// Serialized, flushed document commits with a last-good backup for recovery.
/// The target is never removed until a complete replacement has been staged.
class JsonDocumentStore {
  JsonDocumentStore(this.directory);
  final Directory directory;
  Future<void> _tail = Future<void>.value();
  Future<T> _serial<T>(Future<T> Function() action) {
    final result = _tail.then((_) => action());
    _tail = result.then<void>((_) {}, onError: (Object _, StackTrace __) {});
    return result;
  }

  File _file(String key, [String suffix = '']) {
    if (!RegExp(r'^[a-z_]+$').hasMatch(key))
      throw ArgumentError('Invalid document key');
    return File('${directory.path}/$key.json$suffix');
  }

  dynamic _decode(String raw) {
    final envelope = jsonDecode(raw);
    if (envelope is! Map ||
        envelope['schema'] != 1 ||
        !envelope.containsKey('value'))
      throw const FormatException('Invalid local document');
    return envelope['value'];
  }

  Future<dynamic> read(String key) => _serial(() async {
    Object? failure;
    for (final file in [_file(key), _file(key, '.backup')]) {
      if (!await file.exists()) continue;
      try {
        return _decode(await file.readAsString());
      } on FormatException catch (e) {
        failure = e;
      }
    }
    if (failure != null) throw const FormatException('本地数据和恢复副本均无法读取');
    return null;
  });
  Future<void> write(String key, Object? value) => _serial(() async {
    await directory.create(recursive: true);
    final target = _file(key),
        backup = _file(key, '.backup'),
        staging = _file(key, '.tmp');
    await staging.writeAsString(
      jsonEncode({'schema': 1, 'value': value}),
      flush: true,
    );
    if (await target.exists()) {
      var valid = true;
      try {
        _decode(await target.readAsString());
      } on FormatException {
        valid = false;
      }
      if (valid) {
        if (await backup.exists()) await backup.delete();
        await target.rename(backup.path);
      } else {
        await target.delete();
      }
    }
    await staging.rename(target.path);
    if (!await backup.exists())
      await backup.writeAsString(
        jsonEncode({'schema': 1, 'value': value}),
        flush: true,
      );
  });
}

class LocalPersistence {
  static JsonDocumentStore? store;
  static Future<void> initialize() async {
    final directory = await getApplicationSupportDirectory();
    store = JsonDocumentStore(Directory('${directory.path}/documents'));
    await store!.directory.create(recursive: true);
  }
}
