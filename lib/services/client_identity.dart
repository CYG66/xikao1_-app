import 'package:shared_preferences/shared_preferences.dart';

import 'local_persistence.dart';

/// Stable request owner for backend per-client model config; not a login token.
class ClientIdentity {
  static String value = 'xline-app-${DateTime.now().microsecondsSinceEpoch}';
  static Future<void> initialize() async {
    final prefs = await SharedPreferences.getInstance();
    value =
        await LocalPersistence.store?.read('client_id') as String? ??
        prefs.getString('client_id') ??
        value;
    await LocalPersistence.store?.write('client_id', value);
    await prefs.setString('client_id', value);
  }
}
