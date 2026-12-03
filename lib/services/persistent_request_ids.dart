import 'dart:convert';
import 'dart:math';

import 'package:shared_preferences/shared_preferences.dart';

import 'local_persistence.dart';

class PersistentRequestIds {
  static Future<void> _tail = Future<void>.value();
  static Future<T> _serial<T>(Future<T> Function() f) {
    final result = _tail.then((_) => f());
    _tail = result.then<void>((_) {}, onError: (Object _, StackTrace __) {});
    return result;
  }

  static Future<Map<String, dynamic>> _read() async {
    final value = await LocalPersistence.store?.read('pending_saves');
    if (value is Map) return Map<String, dynamic>.from(value);
    final prefs = await SharedPreferences.getInstance();
    return Map<String, dynamic>.from(
      jsonDecode(prefs.getString('pending_saves') ?? '{}') as Map,
    );
  }

  static Future<void> _write(Map<String, dynamic> value) async {
    if (LocalPersistence.store != null) {
      await LocalPersistence.store!.write('pending_saves', value);
      return;
    }
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString('pending_saves', jsonEncode(value));
  }

  static Future<String> acquire(String key) => _serial(() async {
    final value = await _read();
    if (value[key] is String) return value[key] as String;
    final id =
        'copy-${DateTime.now().microsecondsSinceEpoch}-${Random.secure().nextInt(0x7fffffff)}';
    value[key] = id;
    await _write(value);
    return id;
  });
  static Future<void> complete(String key, String id) => _serial(() async {
    final value = await _read();
    if (value[key] != id) return;
    value.remove(key);
    await _write(value);
  });
}
