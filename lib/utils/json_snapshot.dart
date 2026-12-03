/// Retain immutable JSON snapshots so unchanged maps do not repaint geometry.
bool jsonValuesEqual(Object? a, Object? b) {
  if (identical(a, b)) return true;
  if (a is List && b is List) {
    if (a.length != b.length) return false;
    for (var i = 0; i < a.length; i++) {
      if (!jsonValuesEqual(a[i], b[i])) return false;
    }
    return true;
  }
  if (a is Map && b is Map) {
    if (a.length != b.length) return false;
    for (final key in a.keys) {
      if (!b.containsKey(key) || !jsonValuesEqual(a[key], b[key])) return false;
    }
    return true;
  }
  return a == b;
}

T retainJsonSnapshot<T>(T previous, T next) =>
    jsonValuesEqual(previous, next) ? previous : next;
