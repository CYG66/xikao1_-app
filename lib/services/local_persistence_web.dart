import 'dart:convert';

import 'package:web/web.dart' as web;

/// Atomic browser document writes with a last-good backup.
class JsonDocumentStore {
  Future<void> _tail = Future<void>.value();
  Future<T> _serial<T>(Future<T> Function() action) {
    final result = _tail.then((_) => action());
    _tail = result.then<void>((_) {}, onError: (Object _, StackTrace __) {});
    return result;
  }

  String _key(String key) {
    if (!RegExp(r'^[a-z_]+$').hasMatch(key))
      throw ArgumentError('Invalid document key');
    return 'xline.documents.$key';
  }

  dynamic _decode(String raw) {
    final data = jsonDecode(raw);
    if (data is! Map || data['schema'] != 1 || !data.containsKey('value'))
      throw const FormatException('Invalid document');
    return data['value'];
  }

  Future<dynamic> read(String key) => _serial(() async {
    final name = _key(key);
    bool invalid = false;
    for (final suffix in ['', '.backup']) {
      final raw = web.window.localStorage.getItem(name + suffix);
      if (raw == null) continue;
      try {
        return _decode(raw);
      } on FormatException {
        invalid = true;
      }
    }
    if (invalid) throw const FormatException('浏览器本地数据和恢复副本均无法读取');
    return null;
  });
  Future<void> write(String key, Object? value) => _serial(() async {
    final name = _key(key);
    final previous = web.window.localStorage.getItem(name);
    if (previous != null) {
      try {
        _decode(previous);
        web.window.localStorage.setItem('$name.backup', previous);
      } on FormatException {
        /* retain good backup */
      }
    }
    web.window.localStorage.setItem(
      name,
      jsonEncode({'schema': 1, 'value': value}),
    );
  });
}

class LocalPersistence {
  static JsonDocumentStore? store;
  static Future<void> initialize() async {
    store = JsonDocumentStore();
  }
}
