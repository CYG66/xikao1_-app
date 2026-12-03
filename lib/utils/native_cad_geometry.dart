import 'dart:convert';
import 'dart:math' as math;
import 'dart:ui';

/// Recover the editor's similarity transform; never save sampled native curves.
Map<String, dynamic> transformNativeGeometry(
  Map<String, dynamic> geometry,
  List<Offset> original,
  List<Offset> current,
) {
  if (original.length != current.length || original.length < 2) {
    throw StateError('原生图元的预览结构已改变，请通过AI编辑该图元');
  }
  final index = original.indexWhere(
    (p) => (p - original.first).distance > 1e-9,
  );
  if (index < 0) throw StateError('原生图元缺少可用变换基准');
  final u = original[index] - original.first;
  final v = current[index] - current.first;
  final denominator = u.distanceSquared;
  final a = (u.dx * v.dx + u.dy * v.dy) / denominator;
  final b = (u.dx * v.dy - u.dy * v.dx) / denominator;
  final scale = math.sqrt(a * a + b * b);
  Offset vector(Offset p) => Offset(a * p.dx - b * p.dy, b * p.dx + a * p.dy);
  final shift = current.first - vector(original.first);
  if (!scale.isFinite ||
      scale <= 0 ||
      original.asMap().entries.any(
        (e) => (vector(e.value) + shift - current[e.key]).distance > 1e-7,
      )) {
    throw StateError('当前修改不是保持原生图元的平移、旋转或等比例缩放');
  }
  final result = Map<String, dynamic>.from(
    jsonDecode(jsonEncode(geometry)) as Map,
  );
  // An unchanged load/save retains the exact native fields and numbers.
  if (original.asMap().entries.every((e) => e.value == current[e.key]))
    return result;
  void point(dynamic raw, {bool isVector = false}) {
    if (raw is! Map || raw['x'] is! num || raw['y'] is! num) return;
    final p = vector(
      Offset((raw['x'] as num).toDouble(), (raw['y'] as num).toDouble()),
    );
    raw['x'] = p.dx + (isVector ? 0 : shift.dx * 1000);
    raw['y'] = p.dy + (isVector ? 0 : shift.dy * 1000);
  }

  for (final field in ['start', 'end', 'center', 'position']) {
    point(result[field]);
  }
  for (final field in [
    'vertices',
    'control_points',
    'fit_points',
    'fitPoints',
  ]) {
    for (final p in result[field] as List? ?? []) {
      point(p);
    }
  }
  point(result['major_axis'], isVector: true);
  for (final field in ['radius', 'radius_x', 'radius_y']) {
    if (result[field] is num) result[field] = (result[field] as num) * scale;
  }
  if (result['type'] == 'arc') {
    final angle = math.atan2(b, a) * 180 / math.pi;
    for (final field in ['start_angle', 'end_angle']) {
      result[field] = (result[field] as num) + angle;
    }
  }
  return result;
}
