import 'dart:convert';

import 'package:flutter/services.dart';

import 'local_persistence.dart';

import 'package:shared_preferences/shared_preferences.dart';

class AgentChatPreferences {
  static void _validate(String raw) {
    if (jsonDecode(raw) is! List)
      throw const FormatException('Invalid chat history');
  }

  static const _channel = MethodChannel('xline/device_preferences');
  static Future<String?> load() async {
    final persisted = await LocalPersistence.store?.read('agent_chats');
    if (persisted is String) return persisted;
    final prefs = await SharedPreferences.getInstance();
    try {
      final raw = await _channel.invokeMethod<String>('load_agent_chats');
      if (raw != null && raw.isNotEmpty) {
        _validate(raw);
        await LocalPersistence.store?.write('agent_chats', raw);
        await prefs.setString('agent_chats', raw);
        return raw;
      }
    } on MissingPluginException {
      /* Portable fallback. */
    }
    final legacy = prefs.getString('agent_chats');
    if (legacy != null) _validate(legacy);
    if (legacy != null)
      await LocalPersistence.store?.write('agent_chats', legacy);
    return legacy;
  }

  static Future<void> save(String conversationsJson) async {
    _validate(conversationsJson);
    if (LocalPersistence.store != null) {
      await LocalPersistence.store!.write('agent_chats', conversationsJson);
      return;
    }
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString('agent_chats', conversationsJson);
    try {
      await _channel.invokeMethod<void>('save_agent_chats', {
        'conversations_json': conversationsJson,
      });
    } on MissingPluginException {
      /* Portable store. */
    }
  }
}
