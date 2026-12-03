import 'dart:convert';

import 'package:flutter/services.dart';

import 'local_persistence.dart';

import 'package:shared_preferences/shared_preferences.dart';

class FaultRecordPreferences {
  static const MethodChannel _channel = MethodChannel(
    'xline/device_preferences',
  );

  static Future<List<Map<String, dynamic>>> load() async {
    final persisted = await LocalPersistence.store?.read('fault_records');
    try {
      final prefs = await SharedPreferences.getInstance();
      String? raw = persisted as String?;
      try {
        raw ??= await _channel.invokeMethod<String>('load_fault_records');
      } on MissingPluginException {
        /* Portable fallback. */
      }
      raw ??= prefs.getString('fault_records');
      if (raw == null || raw.isEmpty) return [];
      if (persisted == null)
        await LocalPersistence.store?.write('fault_records', raw);
      final decoded = jsonDecode(raw);
      if (decoded is! List) return [];
      return decoded
          .whereType<Map>()
          .map((item) => Map<String, dynamic>.from(item))
          .toList();
    } on MissingPluginException {
      return [];
    } on FormatException {
      return [];
    }
  }

  static Future<void> save(List<Map<String, dynamic>> records) async {
    if (LocalPersistence.store != null) {
      await LocalPersistence.store!.write('fault_records', jsonEncode(records));
      return;
    }
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString('fault_records', jsonEncode(records));
    try {
      await _channel.invokeMethod<void>('save_fault_records', {
        'fault_records_json': jsonEncode(records),
      });
    } on MissingPluginException {
      // Widget tests and non-Android hosts do not register the native channel.
    }
  }
}
