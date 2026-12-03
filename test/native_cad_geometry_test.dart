
import 'package:flutter_test/flutter_test.dart';
import 'package:xline_car_app/utils/native_cad_geometry.dart';

void main() {
  final spline = <String, dynamic>{
    'id': 7,
    'type': 'spline',
    'layer_id': 3,
    'degree': 2,
    'control_points': [
      {'x': 0, 'y': 0},
      {'x': 1000, 'y': 2000},
      {'x': 2000, 'y': 0},
    ],
    'knots': [0, 0, 0, 1, 1, 1],
    'weights': [1, 2, 1],
    'periodic': false,
  };
  const samples = [Offset(0, 0), Offset(1, 1.3), Offset(2, 0)];
  test(
    'unchanged native snapshot retains knots weights and control points',
    () {
      expect(transformNativeGeometry(spline, samples, samples), spline);
    },
  );
  test(
    'native translation uses millimetres and preserves identity and basis',
    () {
      final saved = transformNativeGeometry(spline, samples, [
        for (final p in samples) p + const Offset(.3, -.2),
      ]);
      expect(saved['id'], 7);
      expect(saved['degree'], 2);
      expect(saved['weights'], [1, 2, 1]);
      expect((saved['control_points'] as List)[1]['x'], closeTo(1300, 1e-8));
      expect((saved['control_points'] as List)[1]['y'], closeTo(1800, 1e-8));
      expect(spline['control_points'], [
        {'x': 0, 'y': 0},
        {'x': 1000, 'y': 2000},
        {'x': 2000, 'y': 0},
      ]);
    },
  );
  test('ellipse axis transforms as a vector, not a position', () {
    final g = {
      'id': 4,
      'type': 'ellipse',
      'center': {'x': 1000, 'y': 0},
      'major_axis': {'x': 500, 'y': 0},
      'ratio': .5,
    };
    final saved = transformNativeGeometry(g, samples, [
      for (final p in samples) Offset(-2 * p.dy + 3, 2 * p.dx - 1),
    ]);
    expect(saved['center']['x'], closeTo(3000, 1e-8));
    expect(saved['center']['y'], closeTo(1000, 1e-8));
    expect(saved['major_axis']['x'], closeTo(0, 1e-8));
    expect(saved['major_axis']['y'], closeTo(1000, 1e-8));
  });
  test('nonuniform deformation cannot silently flatten native geometry', () {
    expect(
      () => transformNativeGeometry(spline, samples, [
        samples[0],
        const Offset(1, 2),
        samples[2],
      ]),
      throwsStateError,
    );
  });
}
