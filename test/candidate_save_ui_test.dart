import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:xline_car_app/main.dart';

import 'device_switch_test.dart' show FakeRover, until;

void main() {
  for (final confirm in [false, true]) {
    testWidgets('Switch a planning drawing with confirmation=$confirm', (
      tester,
    ) async {
      tester.view.physicalSize = const Size(1600, 1000);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.resetPhysicalSize);
      addTearDown(tester.view.resetDevicePixelRatio);
      HttpOverrides.global = null;
      final rover = FakeRover(66);
      await tester.runAsync(rover.start);
      SharedPreferences.setMockInitialValues({
        'devices_json': jsonEncode([rover.device('A').toJson()]),
        'selected_index': 0,
      });
      await tester.pumpWidget(const XLineCarApp());
      final dynamic state = tester.state(find.byType(RoverHomePage));
      try {
        await until(
          tester,
          () => state.battery == 66 && !state.missionFilesLoading,
        );
        state.setState(() {
          state.tabIndex = 1;
          state.missionFiles.add('second.json');
          state.missionStage = 'planning_preview';
          state.missionRuntimeFile = 'test_pattern.json';
          state.lineRunning = false;
        });
        await tester.pump();
        final dynamic page = tester.widget(
          find.byWidgetPredicate(
            (w) => w.runtimeType.toString() == '_MissionPage',
          ),
        );
        page.onFileChanged('second.json');
        await tester.pumpAndSettle();
        await tester.tap(find.text(confirm ? '取消规划并切换' : '保留当前规划'));
        await tester.pumpAndSettle();
        await until(
          tester,
          () =>
              !find.text('退出当前规划并切换图纸？').evaluate().isNotEmpty &&
              (!confirm || state.missionFile == 'second.json'),
        );
        expect(
          state.missionFile,
          confirm ? 'second.json' : 'test_pattern.json',
        );
        expect(
          rover.requests
              .where((r) => r['path'] == '/api/mission/control')
              .length,
          confirm ? 1 : 0,
        );
        if (confirm) {
          // A queued status from before cancellation must not reclaim selection.
          rover.sockets.first.add(
            jsonEncode({
              'op': 'status',
              'msg': {
                'mission_stage': 'planning_preview',
                'mission_running': false,
                'mission_file': 'test_pattern.json',
                'mission_plan_generation': 1,
              },
            }),
          );
          await until(tester, () => state.missionPlanGeneration == 1);
          expect(state.missionFile, 'second.json');
        }
      } finally {
        await tester.pumpWidget(const SizedBox());
        await tester.runAsync(rover.close);
        await tester.pump(const Duration(seconds: 6));
      }
    });
  }
  testWidgets('Saving AI candidate updates drawing library without planning', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(1600, 1200);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    HttpOverrides.global = null;
    final rover = FakeRover(66);
    await tester.runAsync(rover.start);
    final variant = <String, dynamic>{
      'id': 'v1',
      'name': '测试候选',
      'geometries': <dynamic>[],
      'preview_paths': [
        {
          'points': [
            [0, 0],
            [1, 0],
          ],
        },
      ],
      'assessment': {
        'score': 100,
        'feasibility': {'ok': true, 'errors': <String>[]},
      },
      'acceptance_summary': {'status': 'passed', 'review_required': false},
    };
    final project = <String, dynamic>{
      'id': 'p1',
      'name': '测试项目',
      'status': 'ready_for_planning',
      'selected_variant_id': 'v1',
      'variants': [variant],
    };
    var copies = 0;
    rover.responseFor = (req) {
      if (req.uri.path == '/api/agent/projects')
        return {
          'ok': true,
          'projects': [project],
        };
      if (req.uri.path == '/api/agent/projects/p1')
        return {'ok': true, 'project': project};
      if (req.uri.path.endsWith('/save-drawing')) {
        final body = rover.requests.last['body'] as Map;
        final copy = body['save_as'] == true;
        if (copy) {
          expect(body['request_id'], isNotEmpty);
          copies++;
        }
        final version = {
          'version': 1,
          'file_name': copy ? 'copy.json' : 'saved.json',
          'drawing_id': copy ? 'copy-id' : 'library-id',
        };
        variant['saved_drawing'] = version;
        return {
          'ok': true,
          'version': version,
          'file_name': version['file_name'],
        };
      }
      return null;
    };
    SharedPreferences.setMockInitialValues({
      'devices_json': jsonEncode([rover.device('A').toJson()]),
      'selected_index': 0,
    });
    await tester.pumpWidget(const XLineCarApp());
    final dynamic state = tester.state(find.byType(RoverHomePage));
    try {
      await until(tester, () => state.battery == 66);
      final dynamic ball = tester.widget(
        find.byWidgetPredicate(
          (w) => w.runtimeType.toString() == '_DraggableAgentBall',
        ),
      );
      ball.onTap();
      await tester.pumpAndSettle();
      final mode = tester.widget<DropdownButton<String>>(
        find.byWidgetPredicate(
          (w) =>
              w is DropdownButton<String> &&
              (w.items?.any((item) => item.value == 'advanced') ?? false),
        ),
      );
      mode.onChanged!('advanced');
      await until(
        tester,
        () => rover.requests.any((r) => r['path'] == '/api/agent/projects'),
      );
      final projectMenu = tester.widget<PopupMenuButton<String>>(
        find.byWidgetPredicate(
          (w) => w is PopupMenuButton<String> && w.tooltip == '切换当前项目',
        ),
      );
      projectMenu.onSelected!('project:p1');
      await until(tester, () => find.text('候选方案 · 1').evaluate().isNotEmpty);
      await tester.tap(find.text('候选方案 · 1'));
      await tester.pumpAndSettle();
      await tester.ensureVisible(find.text('保存到图纸库'));
      await tester.tap(find.text('保存到图纸库'));
      await until(tester, () => find.text('图纸已保存').evaluate().isNotEmpty);
      expect(state.missionFiles, contains('saved.json'));
      expect(rover.planCalls, 0);
      expect(
        rover.commands.where((c) => c['op'] == 'mission_control'),
        isEmpty,
      );
      await tester.tap(find.text('继续设计'));
      await tester.pumpAndSettle();
      await tester.ensureVisible(find.text('另存为'));
      await tester.tap(find.text('另存为'));
      await tester.pumpAndSettle();
      await tester.tap(find.widgetWithText(FilledButton, '另存为'));
      await until(tester, () => copies == 1);
      await until(tester, () => find.text('图纸已保存').evaluate().isNotEmpty);
      expect(state.missionFiles, contains('copy.json'));
      expect(rover.planCalls, 0);
      await tester.tap(find.text('前往任务'));
      await until(
        tester,
        () => state.tabIndex == 1 && state.missionFile == 'copy.json',
      );
      expect(rover.planCalls, 0);
      expect(
        rover.commands.where((c) => c['op'] == 'mission_control'),
        isEmpty,
      );
    } finally {
      await tester.pumpWidget(const SizedBox());
      await tester.runAsync(rover.close);
      await tester.pump(const Duration(seconds: 6));
    }
  });
}
