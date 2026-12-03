import 'package:flutter/services.dart';

import 'dart:convert';

import 'local_persistence.dart';

import 'package:shared_preferences/shared_preferences.dart';

class SavedDevicePreferences {
  const SavedDevicePreferences({
    required this.devicesJson,
    required this.selectedIndex,
  });
  final String devicesJson;
  final int selectedIndex;
}

class DevicePreferences {
  static const _channel = MethodChannel('xline/device_preferences');
  static Future<SavedDevicePreferences?> load() async {
    final local = await LocalPersistence.store?.read('devices');
    if (local is Map)
      return SavedDevicePreferences(
        devicesJson: local['devices_json'] as String,
        selectedIndex: local['selected_index'] as int,
      );
    final prefs = await SharedPreferences.getInstance();
    // Prefer the existing Android store so upgrades keep the original devices.
    try {
      final result = await _channel.invokeMapMethod<String, dynamic>('load');
      final raw = result?['devices_json']?.toString();
      if (raw != null && raw.isNotEmpty) {
        final index = (result?['selected_index'] as num?)?.toInt() ?? 0;
        await LocalPersistence.store?.write('devices', {
          'devices_json': raw,
          'selected_index': index,
        });
        await prefs.setString('devices_json', raw);
        await prefs.setInt('selected_index', index);
        return SavedDevicePreferences(devicesJson: raw, selectedIndex: index);
      }
    } on MissingPluginException {
      /* New hosts use the portable store. */
    }
    final raw = prefs.getString('devices_json');
    if (raw != null) {
      jsonDecode(raw);
      await LocalPersistence.store?.write('devices', {
        'devices_json': raw,
        'selected_index': prefs.getInt('selected_index') ?? 0,
      });
    }
    return raw == null
        ? null
        : SavedDevicePreferences(
            devicesJson: raw,
            selectedIndex: prefs.getInt('selected_index') ?? 0,
          );
  }

  static Future<void> save({
    required String devicesJson,
    required int selectedIndex,
  }) async {
    if (LocalPersistence.store != null) {
      await LocalPersistence.store!.write('devices', {
        'devices_json': devicesJson,
        'selected_index': selectedIndex,
      });
      return;
    }
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString('devices_json', devicesJson);
    await prefs.setInt('selected_index', selectedIndex);
    try {
      await _channel.invokeMethod<void>('save', {
        'devices_json': devicesJson,
        'selected_index': selectedIndex,
      });
    } on MissingPluginException {
      /* Portable store. */
    }
  }
}
