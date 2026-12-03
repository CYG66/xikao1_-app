import 'package:flutter_test/flutter_test.dart';
import 'package:xline_car_app/main.dart' as app;

void main() {
  test('A persisted draft is not advertised as a completed operation', () {
    expect(app.agentOperationStatusTitle([
      {'kind': 'cad_construction_commit', 'ok': true,
       'acceptance_summary': {'status': 'review_required'}},
    ], status: 'success', onlyProjectCreation: false,
       completedDesignVariant: false), '草稿待复核');
  });
}
