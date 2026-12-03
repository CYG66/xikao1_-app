// XLine 划线小车 App 入口与主状态调度。
// 页面、通用组件和数据模型按职责拆分到对应目录。
import 'dart:async';
import 'dart:convert';

import 'api/platform_io.dart';

import 'dart:math' as math;

import 'package:flutter/foundation.dart' show ValueListenable, compute, kIsWeb;
import 'package:material_ui/material_ui.dart';
import 'package:flutter/services.dart';

import 'services/file_picker_compat.dart';
import 'api/backend_client.dart';
import 'stores/connection_store.dart';
import 'utils/json_snapshot.dart';
import 'utils/native_cad_geometry.dart';
import 'services/client_identity.dart';
import 'services/local_persistence.dart';
import 'services/update_batcher.dart';
import 'services/persistent_request_ids.dart';

import 'constants/app_constants.dart';
import 'models/mission_status.dart';
import 'models/vehicle_status.dart';
import 'services/agent_chat_preferences.dart';
import 'services/device_preferences.dart';
import 'services/fault_record_preferences.dart';
import 'services/offline_speech_service.dart';
import 'utils/ros_messages.dart';
import 'viewmodels/rover_device.dart';
import 'utils/agent_page_helpers.dart' as agent_page_helpers;

part 'components/shell_components.dart';
part 'pages/dashboard_page.dart';
part 'pages/device_page.dart';
part 'pages/map_page.dart';
part 'pages/control_page.dart';
part 'pages/mission_page.dart';
part 'pages/drawing_editor_page.dart';
part 'pages/agent_page.dart';
part 'models/agent_models.dart';
part 'pages/settings_page.dart';
part 'pages/monitor_page.dart';
part 'components/common_components.dart';
part 'components/map_components.dart';
part 'models/tab_item.dart';

enum _DrawingImportActivity { cad, image }

extension on _DrawingImportActivity {
  String get statusText => switch (this) {
    _DrawingImportActivity.cad => '正在导入 CAD',
    _DrawingImportActivity.image => '正在识别图片',
  };
}

// Keep these library-level names stable for the existing agent page and tests
// while the implementation lives in a dedicated helper module.
Map<String, dynamic> agentCadRevision(Map<dynamic, dynamic> variant) =>
    agent_page_helpers.agentCadRevision(variant);
Map<String, dynamic> agentSpatialPartition(Map<dynamic, dynamic> variant) =>
    agent_page_helpers.agentSpatialPartition(variant);
Map<String, dynamic> agentSpatialPartitionSummary(
  Map<dynamic, dynamic> variant,
) => agent_page_helpers.agentSpatialPartitionSummary(variant);
Map<String, dynamic> agentRouteOptimizationComparison(
  Map<dynamic, dynamic> planning,
) => agent_page_helpers.agentRouteOptimizationComparison(planning);
String agentPartitionZoneStatusLabel(String status) =>
    agent_page_helpers.agentPartitionZoneStatusLabel(status);
Map<String, dynamic> agentCadRevisionDiff(Map<dynamic, dynamic> variant) =>
    agent_page_helpers.agentCadRevisionDiff(variant);
Map<String, dynamic> agentCadRevisionPathImpact(
  Map<dynamic, dynamic> variant,
) => agent_page_helpers.agentCadRevisionPathImpact(variant);
Map<String, dynamic> agentReviewMap(Object? value) =>
    agent_page_helpers.agentReviewMap(value);
List<Map<String, dynamic>> agentReviewMapList(Object? value) =>
    agent_page_helpers.agentReviewMapList(value);
List<String> agentReviewStringList(Object? value) =>
    agent_page_helpers.agentReviewStringList(value);

bool missionUsesLiveDrawing(String stage, bool running) =>
    missionExecutionIsActive(stage, running) ||
    const {
      'planning',
      'planning_preview',
      'executing',
      'paused',
    }.contains(stage);

bool missionExecutionIsActive(String stage, bool running) =>
    running && !const {'completed', 'failed', 'cancelled'}.contains(stage);

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(const AppBootstrap());
}

class AppBootstrap extends StatefulWidget {
  const AppBootstrap({super.key});
  @override
  State<AppBootstrap> createState() => _AppBootstrapState();
}

class _AppBootstrapState extends State<AppBootstrap> {
  late Future<void> startup = _initialize();
  Future<void> _initialize() async {
    await LocalPersistence.initialize();
    await ClientIdentity.initialize();
  }

  @override
  Widget build(BuildContext context) => FutureBuilder<void>(
    future: startup,
    builder: (context, snapshot) {
      if (snapshot.connectionState == ConnectionState.done &&
          !snapshot.hasError)
        return const XLineCarApp();
      return MaterialApp(
        home: Scaffold(
          body: Center(
            child: snapshot.hasError
                ? Padding(
                    padding: const EdgeInsets.all(24),
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        const Text('无法读取本地数据，请检查存储空间后重试。'),
                        const SizedBox(height: 16),
                        FilledButton(
                          onPressed: () =>
                              setState(() => startup = _initialize()),
                          child: const Text('重试'),
                        ),
                      ],
                    ),
                  )
                : const CircularProgressIndicator(),
          ),
        ),
      );
    },
  );
}

class _AgentPreviewWaitingState extends StatelessWidget {
  const _AgentPreviewWaitingState();

  @override
  Widget build(BuildContext context) => DecoratedBox(
    decoration: BoxDecoration(
      color: Colors.white.withValues(alpha: 0.88),
      borderRadius: BorderRadius.circular(7),
      border: Border.all(color: const Color(0xffdbe3ec)),
    ),
    child: const Padding(
      padding: EdgeInsets.symmetric(horizontal: 14, vertical: 10),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(
            Icons.pending_actions_rounded,
            size: 18,
            color: Color(0xff64748b),
          ),
          SizedBox(width: 7),
          Text(
            '暂无正式图纸',
            style: TextStyle(
              color: Color(0xff475569),
              fontSize: 12,
              fontWeight: FontWeight.w600,
            ),
          ),
        ],
      ),
    ),
  );
}

class _ImageVectorReviewView extends StatelessWidget {
  const _ImageVectorReviewView({
    required this.imageBytes,
    required this.paths,
    required this.analysis,
  });

  final Uint8List imageBytes;
  final List<Map<String, dynamic>> paths;
  final Map<String, dynamic> analysis;

  @override
  Widget build(BuildContext context) => ClipRRect(
    borderRadius: BorderRadius.circular(8),
    child: InteractiveViewer(
      minScale: 0.7,
      maxScale: 10,
      boundaryMargin: const EdgeInsets.all(160),
      child: LayoutBuilder(
        builder: (context, constraints) {
          final size = Size(
            math.max(1, constraints.maxWidth),
            math.max(1, constraints.maxHeight),
          );
          return SizedBox.fromSize(
            size: size,
            child: Stack(
              children: [
                Positioned.fill(
                  child: Opacity(
                    opacity: 0.68,
                    child: Image.memory(
                      imageBytes,
                      fit: BoxFit.contain,
                      filterQuality: FilterQuality.medium,
                      gaplessPlayback: true,
                    ),
                  ),
                ),
                Positioned.fill(
                  child: IgnorePointer(
                    child: CustomPaint(
                      painter: _ImageVectorOverlayPainter(
                        paths: paths,
                        analysis: analysis,
                      ),
                    ),
                  ),
                ),
                Positioned(
                  left: 10,
                  bottom: 10,
                  child: Container(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 9,
                      vertical: 6,
                    ),
                    decoration: BoxDecoration(
                      color: const Color(0xf2ffffff),
                      border: Border.all(color: const Color(0xffcbd5e1)),
                      borderRadius: BorderRadius.circular(6),
                    ),
                    child: const Text(
                      '原图叠加仅用于复核，不参与路径规划',
                      style: TextStyle(
                        color: Color(0xff475569),
                        fontSize: 11,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                  ),
                ),
              ],
            ),
          );
        },
      ),
    ),
  );
}

class _ImageVectorOverlayPainter extends CustomPainter {
  const _ImageVectorOverlayPainter({
    required this.paths,
    required this.analysis,
  });

  final List<Map<String, dynamic>> paths;
  final Map<String, dynamic> analysis;

  @override
  void paint(Canvas canvas, Size size) {
    final imageWidth = (analysis['image_width_px'] as num?)?.toDouble() ?? 0;
    final imageHeight = (analysis['image_height_px'] as num?)?.toDouble() ?? 0;
    final physicalWidthMm =
        (analysis['physical_width_mm'] as num?)?.toDouble() ?? 0;
    if (imageWidth <= 0 || imageHeight <= 0 || physicalWidthMm <= 0) return;
    final sourceSize = Size(imageWidth, imageHeight);
    final fitted = applyBoxFit(BoxFit.contain, sourceSize, size);
    final imageRect = Alignment.center.inscribe(
      fitted.destination,
      Offset.zero & size,
    );
    final physicalWidthM = physicalWidthMm / 1000;
    final physicalHeightM = physicalWidthM * imageHeight / imageWidth;
    if (physicalWidthM <= 0 || physicalHeightM <= 0) return;

    Offset toCanvas(List<dynamic> raw) => Offset(
      imageRect.left +
          (raw[0] as num).toDouble() / physicalWidthM * imageRect.width,
      imageRect.bottom -
          (raw[1] as num).toDouble() / physicalHeightM * imageRect.height,
    );

    final halo = Paint()
      ..color = Colors.white.withValues(alpha: 0.9)
      ..strokeWidth = 5
      ..strokeCap = StrokeCap.round
      ..strokeJoin = StrokeJoin.round
      ..style = PaintingStyle.stroke;
    final vector = Paint()
      ..color = const Color(0xff16a34a)
      ..strokeWidth = 2.4
      ..strokeCap = StrokeCap.round
      ..strokeJoin = StrokeJoin.round
      ..style = PaintingStyle.stroke;
    for (final item in paths) {
      final rawPoints = (item['points'] as List? ?? const [])
          .whereType<List>()
          .where(
            (point) => point.length >= 2 && point[0] is num && point[1] is num,
          )
          .map((point) => List<dynamic>.from(point))
          .toList(growable: false);
      if (rawPoints.length < 2) continue;
      final path = Path()
        ..moveTo(toCanvas(rawPoints.first).dx, toCanvas(rawPoints.first).dy);
      for (final point in rawPoints.skip(1)) {
        final mapped = toCanvas(point);
        path.lineTo(mapped.dx, mapped.dy);
      }
      canvas.drawPath(path, halo);
      canvas.drawPath(path, vector);
    }
  }

  @override
  bool shouldRepaint(covariant _ImageVectorOverlayPainter oldDelegate) =>
      oldDelegate.paths != paths || oldDelegate.analysis != analysis;
}

@visibleForTesting
double agentSheetHeight(double screenHeight, double keyboardHeight) {
  final availableHeight = math.max(320.0, screenHeight - keyboardHeight);
  return math.min(screenHeight * 0.92, availableHeight * 0.98);
}

// -----------------------------------------------------------------------------
// 应用入口与全局主题
// -----------------------------------------------------------------------------

/// App 根组件：设置 Material 3 主题、色彩和首页。
/// 如需修改全局配色、字体或按钮样式，从这里入手。
class XLineCarApp extends StatelessWidget {
  const XLineCarApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      debugShowCheckedModeBanner: false,
      title: AppConstants.appTitle,
      theme: ThemeData(
        colorScheme: ColorScheme.fromSeed(
          seedColor: const Color(0xff16a66a),
          brightness: Brightness.light,
        ),
        scaffoldBackgroundColor: const Color(0xfff4f6f8),
        useMaterial3: true,
        visualDensity: VisualDensity.compact,
        fontFamilyFallback: const ['HarmonyOS Sans', 'Microsoft YaHei'],
        cardTheme: CardThemeData(
          color: Colors.white,
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(10),
            side: const BorderSide(color: Color(0xffdce3ea)),
          ),
        ),
        dividerTheme: const DividerThemeData(
          color: Color(0xffe2e8f0),
          thickness: 1,
          space: 1,
        ),
        filledButtonTheme: FilledButtonThemeData(
          style: FilledButton.styleFrom(
            minimumSize: const Size(0, 40),
            backgroundColor: const Color(0xff16a66a),
            foregroundColor: Colors.white,
            shape: RoundedRectangleBorder(
              borderRadius: BorderRadius.circular(8),
            ),
          ),
        ),
        outlinedButtonTheme: OutlinedButtonThemeData(
          style: OutlinedButton.styleFrom(
            minimumSize: const Size(0, 40),
            foregroundColor: const Color(0xff334155),
            side: const BorderSide(color: Color(0xffcbd5e1)),
            shape: RoundedRectangleBorder(
              borderRadius: BorderRadius.circular(8),
            ),
          ),
        ),
        navigationBarTheme: const NavigationBarThemeData(
          height: 64,
          backgroundColor: Colors.white,
          indicatorColor: Color(0xffd9f3e7),
          labelTextStyle: WidgetStatePropertyAll(
            TextStyle(fontSize: 12, fontWeight: FontWeight.w700),
          ),
          iconTheme: WidgetStatePropertyAll(
            IconThemeData(size: 22, color: Color(0xff334155)),
          ),
        ),
        inputDecorationTheme: InputDecorationTheme(
          filled: true,
          fillColor: const Color(0xfff8fafc),
          contentPadding: const EdgeInsets.symmetric(
            horizontal: 12,
            vertical: 11,
          ),
          border: OutlineInputBorder(borderRadius: BorderRadius.circular(8)),
          enabledBorder: OutlineInputBorder(
            borderRadius: BorderRadius.circular(8),
            borderSide: const BorderSide(color: Color(0xffcbd5e1)),
          ),
        ),
      ),
      home: const RoverHomePage(),
    );
  }
}

/// 可展开的左侧一级导航，适合平板横屏操作。
class _SideNavigation extends StatelessWidget {
  const _SideNavigation({
    required this.tabs,
    required this.selectedIndex,
    required this.expanded,
    required this.device,
    required this.bridgeState,
    required this.lineRunning,
    required this.emergencyStopped,
    required this.onEmergencyPressed,
    required this.onToggle,
    required this.onSelected,
  });

  final List<_TabItem> tabs;
  final int selectedIndex;
  final bool expanded;
  final RoverDevice device;
  final BridgeState bridgeState;
  final bool lineRunning;
  final bool emergencyStopped;
  final VoidCallback onEmergencyPressed;
  final VoidCallback onToggle;
  final ValueChanged<int> onSelected;

  @override
  Widget build(BuildContext context) {
    if (!expanded) {
      return Container(
        width: 44,
        color: const Color(0xfff7fbfa),
        child: Material(
          color: Colors.transparent,
          child: Column(
            children: [
              const SizedBox(height: 12),
              const AppLogo(size: 28),
              const SizedBox(height: 18),
              Expanded(
                child: ListView.separated(
                  padding: const EdgeInsets.symmetric(horizontal: 5),
                  itemCount: tabs.length,
                  separatorBuilder: (_, _) => const SizedBox(height: 6),
                  itemBuilder: (context, index) {
                    final tab = tabs[index];
                    final selected = selectedIndex == index;
                    return Tooltip(
                      message: tab.label,
                      child: InkWell(
                        borderRadius: BorderRadius.circular(8),
                        onTap: () => onSelected(index),
                        child: AnimatedContainer(
                          duration: const Duration(milliseconds: 160),
                          height: 42,
                          alignment: Alignment.center,
                          decoration: BoxDecoration(
                            color: selected
                                ? const Color(0xffdff7eb)
                                : Colors.transparent,
                            borderRadius: BorderRadius.circular(8),
                          ),
                          child: Icon(
                            tab.icon,
                            size: 21,
                            color: selected
                                ? const Color(0xff16865a)
                                : const Color(0xff64748b),
                          ),
                        ),
                      ),
                    );
                  },
                ),
              ),
              Padding(
                padding: const EdgeInsets.fromLTRB(4, 8, 4, 12),
                child: Tooltip(
                  message: '展开导航栏',
                  child: IconButton(
                    onPressed: onToggle,
                    icon: const Icon(Icons.chevron_right_rounded),
                    color: const Color(0xff475569),
                    constraints: const BoxConstraints.tightFor(
                      width: 36,
                      height: 36,
                    ),
                    padding: EdgeInsets.zero,
                  ),
                ),
              ),
            ],
          ),
        ),
      );
    }
    const width = 156.0;
    return AnimatedContainer(
      duration: const Duration(milliseconds: 220),
      curve: Curves.easeOutCubic,
      width: width,
      color: const Color(0xfff7fbfa),
      child: Material(
        color: Colors.transparent,
        child: Column(
          children: [
            const SizedBox(height: 12),
            Padding(
              padding: EdgeInsets.symmetric(horizontal: expanded ? 14 : 10),
              child: Row(
                mainAxisAlignment: expanded
                    ? MainAxisAlignment.start
                    : MainAxisAlignment.center,
                children: [
                  const AppLogo(size: 30),
                  if (expanded) ...[
                    const SizedBox(width: 10),
                    const Flexible(
                      child: Text(
                        AppConstants.roverTitle,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: TextStyle(
                          fontSize: 16,
                          fontWeight: FontWeight.w800,
                          color: Color(0xff14532d),
                        ),
                      ),
                    ),
                  ],
                ],
              ),
            ),
            const SizedBox(height: 18),
            Expanded(
              child: ListView.separated(
                padding: const EdgeInsets.symmetric(horizontal: 8),
                itemCount: tabs.length,
                separatorBuilder: (_, _) => const SizedBox(height: 6),
                itemBuilder: (context, index) {
                  final tab = tabs[index];
                  final selected = selectedIndex == index;
                  final item = InkWell(
                    borderRadius: BorderRadius.circular(8),
                    onTap: () => onSelected(index),
                    child: AnimatedContainer(
                      duration: const Duration(milliseconds: 160),
                      height: 44,
                      padding: EdgeInsets.symmetric(
                        horizontal: expanded ? 14 : 0,
                      ),
                      decoration: BoxDecoration(
                        color: selected
                            ? const Color(0xffdff7eb)
                            : Colors.transparent,
                        borderRadius: BorderRadius.circular(8),
                      ),
                      child: Row(
                        mainAxisAlignment: expanded
                            ? MainAxisAlignment.start
                            : MainAxisAlignment.center,
                        children: [
                          Icon(
                            tab.icon,
                            size: 22,
                            color: selected
                                ? const Color(0xff16865a)
                                : const Color(0xff64748b),
                          ),
                          if (expanded) ...[
                            const SizedBox(width: 12),
                            Expanded(
                              child: Text(
                                tab.label,
                                maxLines: 1,
                                overflow: TextOverflow.ellipsis,
                                style: TextStyle(
                                  fontSize: 14,
                                  fontWeight: selected
                                      ? FontWeight.w700
                                      : FontWeight.w500,
                                  color: selected
                                      ? const Color(0xff166534)
                                      : const Color(0xff334155),
                                ),
                              ),
                            ),
                          ],
                        ],
                      ),
                    ),
                  );
                  return expanded
                      ? item
                      : Tooltip(message: tab.label, child: item);
                },
              ),
            ),
            if (expanded)
              Padding(
                padding: const EdgeInsets.fromLTRB(10, 4, 10, 8),
                child: _SideDeviceStatus(
                  device: device,
                  bridgeState: bridgeState,
                  lineRunning: lineRunning,
                  emergencyStopped: emergencyStopped,
                  onEmergencyPressed: onEmergencyPressed,
                ),
              ),
            Padding(
              padding: const EdgeInsets.fromLTRB(8, 8, 8, 12),
              child: Tooltip(
                message: expanded ? '收起导航栏' : '展开导航栏',
                child: IconButton(
                  onPressed: onToggle,
                  icon: Icon(
                    expanded
                        ? Icons.chevron_left_rounded
                        : Icons.chevron_right_rounded,
                  ),
                  style: IconButton.styleFrom(
                    minimumSize: const Size(44, 44),
                    foregroundColor: const Color(0xff475569),
                  ),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _SideDeviceStatus extends StatelessWidget {
  const _SideDeviceStatus({
    required this.device,
    required this.bridgeState,
    required this.lineRunning,
    required this.emergencyStopped,
    required this.onEmergencyPressed,
  });

  final RoverDevice device;
  final BridgeState bridgeState;
  final bool lineRunning;
  final bool emergencyStopped;
  final VoidCallback onEmergencyPressed;

  @override
  Widget build(BuildContext context) {
    final connected = bridgeState == BridgeState.connected;
    return Container(
      padding: const EdgeInsets.fromLTRB(10, 10, 8, 8),
      decoration: BoxDecoration(
        color: Colors.white,
        borderRadius: BorderRadius.circular(8),
        border: Border.all(color: const Color(0xffdce3ea)),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            device.name,
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 12),
          ),
          const SizedBox(height: 3),
          Text(
            device.bridgeUrl,
            maxLines: 1,
            overflow: TextOverflow.ellipsis,
            style: const TextStyle(color: Color(0xff64748b), fontSize: 10),
          ),
          const SizedBox(height: 7),
          Row(
            children: [
              Expanded(
                child: _StatusChip(
                  text: lineRunning ? '划线中' : bridgeState.label,
                  color: lineRunning
                      ? const Color(0xfff59e0b)
                      : bridgeState.color,
                ),
              ),
              if (connected) ...[
                const SizedBox(width: 4),
                IconButton(
                  tooltip: emergencyStopped ? '解除急停' : '紧急停车',
                  onPressed: onEmergencyPressed,
                  padding: EdgeInsets.zero,
                  constraints: const BoxConstraints.tightFor(
                    width: 32,
                    height: 32,
                  ),
                  style: IconButton.styleFrom(
                    backgroundColor: emergencyStopped
                        ? const Color(0xffdc2626)
                        : const Color(0xfffff1f2),
                    foregroundColor: emergencyStopped
                        ? Colors.white
                        : const Color(0xffdc2626),
                  ),
                  icon: Icon(
                    emergencyStopped
                        ? Icons.lock_open_rounded
                        : Icons.stop_rounded,
                    size: 16,
                  ),
                ),
              ],
            ],
          ),
        ],
      ),
    );
  }
}

/// App 的主容器，承载“首页 / 任务 / 监控 / 设置”四个一级入口。
class RoverHomePage extends StatefulWidget {
  const RoverHomePage({super.key});

  @override
  State<RoverHomePage> createState() => _RoverHomePageState();
}

/// 主页面运行状态和业务调度中心。
///
/// 这里管理页面切换、设备列表、WebSocket、任务、速度和日志。
/// 项目扩展后，建议将通信与状态逐步拆分到 `api/` 和 `stores/`。
class _RoverHomePageState extends State<RoverHomePage>
    with WidgetsBindingObserver {
  static const _platform = MethodChannel('xline/device_preferences');
  int tabIndex = 0;
  bool sideNavExpanded = true;
  bool homeControlOverlayVisible = false;
  int homeModule = 0;
  int selectedDeviceIndex = 0;
  bool lineRunning = false;
  bool printerEnabled = true;
  double linearSpeed = AppConstants.defaultLinearVelocity;
  double angularSpeed = 0.40;
  double currentLinearVelocity = 0.0;
  double currentAngularVelocity = 0.0;
  bool rosAvailable = false;
  bool backendOnline = false;
  bool emergencyStopped = false;
  bool controlGranted = false;
  bool releaseEmergencyAfterControlClaim = false;
  bool emergencyStopInProgress = false;
  bool emergencyReleaseInProgress = false;
  String? controlOwner;
  bool controlReady = false;
  bool agentMotionActive = false;
  int agentMotionRemainingMs = 0;
  final ValueNotifier<int> agentMotionNotifier = ValueNotifier<int>(-1);
  final ValueNotifier<String?> agentProjectActivation = ValueNotifier<String?>(
    null,
  );
  bool driveDeviceConnected = false;
  bool motorDriverReady = false;
  String driveTransport = 'socketcan';
  String driveDevicePath = 'can0';
  bool missionNodesReady = false;
  bool localizationValid = false;
  String localizationSource = 'unavailable';
  bool ln150Ready = false;
  String ln150Status = '';
  bool preferTotalStation = false;
  bool showRelativeMap = false;
  double? liveMapOriginX;
  double? liveMapOriginY;
  List<List<double>> liveMapTrace = const [];
  bool printerReady = false;
  VehicleStatus? vehicleStatus;
  double? linearVelocity;
  double? localizationAccuracyMm;
  int? telemetryAgeMs;
  Map<String, dynamic> robotPose = const {};
  Map<String, dynamic> odometry = const {};
  Map<String, dynamic> reflectorPosition = const {};
  Map<String, dynamic> gridMap = const {};
  List<Map<String, dynamic>> plannedPaths = const [];
  List<Map<String, dynamic>> pathAnnotations = const [];
  int? mapAgeMs;
  int? pathsAgeMs;
  List<Map<String, dynamic>> missionPreviewPaths = const [];
  String? missionPreviewFile;
  List<List<double>> poseTrace = const [];
  Map<String, dynamic> printerStatus = const {};
  final Map<String, bool> printerSprayPending = {};
  final Map<String, Timer> printerSprayTimeouts = {};
  Map<String, dynamic> obstacleDistances = const {};
  int? obstacleAgeMs;
  Map<String, dynamic> wheelSpeeds = const {};
  Map<String, dynamic> motorStatus = const {};
  Map<String, dynamic> telemetryContract = const {};
  bool telemetryApiOnline = false;
  final telemetryRequests = ConnectionRequestSlot();
  String telemetryApiError = '';
  int? telemetryRequestLatencyMs;
  // Backend reachability is independent from the rover control channel.
  // CAD/AI work may continue while the WebSocket is being restored.
  bool backendApiReady = false;
  bool carApiReady = false;
  final apiProbeRequests = ConnectionRequestSlot();
  int apiProbeFailureCount = 0;
  _DrawingImportActivity? drawingImportActivity;
  bool get drawingImportInProgress => drawingImportActivity != null;
  DateTime? apiProbeGraceUntil;
  String carApiError = '尚未检查小车 API';
  Timer? apiHealthPoll;
  Timer? emergencyStopTimeout;
  Timer? emergencyReleaseTimeout;
  int? battery;
  String localizationCalibration = 'idle';
  bool localizationCalibrationAvailable = false;
  String missionStage = 'idle';
  String missionRuntimeFile = '';
  int missionPlanGeneration = 0;
  int missionExpectedPlanGeneration = 0;
  bool missionPrepared = false;
  String missionPreparedFile = '';
  int missionPreparedGeneration = 0;
  bool missionPaused = false;
  String missionFile = 'test_pattern.json';
  String? pendingAgentCadFileName;
  final List<String> missionFiles = [
    'test_pattern.json',
    'huanong_skeleton.json',
    'square_image.json',
  ];
  bool missionFilesLoading = false;
  int? missionCurrentId;
  int missionCompleted = 0;
  int missionTotal = 0;
  String missionError = '';
  bool missionPlanStartInProgress = false;
  int missionPlanOperation = 0;
  String connectionMessage = '已加载默认设备，等待连接测试';
  BridgeState bridgeState = BridgeState.disconnected;
  WebSocket? socket;
  StreamSubscription? socketSub;
  Timer? statusWatchdog;
  Timer? telemetryPoll;
  Timer? controlHeartbeat;
  Timer? reconnectTimer;
  int reconnectAttempt = 0;
  DateTime? lastBridgeStatusAt;
  String? pendingMissionRequestId;
  String? pendingMissionAction;
  String? pendingMissionFile;
  Timer? missionCommandTimeout;
  int connectionGeneration = 0;
  ConnectionTicket get _connectionTicket => ConnectionTicket(
    connectionGeneration,
    activeDevice.ip,
    activeDevice.port,
  );
  bool _isCurrentConnection(ConnectionTicket ticket) =>
      mounted && ticket.matches(_connectionTicket);

  bool reconnectSuppressed = false;
  bool appInBackground = false;
  DateTime? lastControlWarningAt;
  final String controlClientId = ClientIdentity.value;
  final List<String> bridgeLogs = ['App 已就绪，可连接小车端 ROS2 Bridge'];

  final List<RoverDevice> devices = [];

  /// 返回当前选中的小车；若无已连接设备，则返回第一台。
  RoverDevice get activeDevice {
    if (devices.isEmpty) return RoverDevice.unconfigured;
    return devices[selectedDeviceIndex.clamp(0, devices.length - 1)];
  }

  void _setActiveDeviceConnected(bool connected) {
    if (devices.isEmpty) return;
    final index = selectedDeviceIndex.clamp(0, devices.length - 1);
    final device = devices[index];
    devices[index] = RoverDevice(
      name: device.name,
      ip: device.ip,
      port: device.port,
      domainId: device.domainId,
      type: device.type,
      connected: connected,
      deviceId: device.deviceId,
    );
  }

  bool get localizationReady =>
      localizationValid &&
      robotPose.isNotEmpty &&
      telemetryAgeMs != null &&
      telemetryAgeMs! <= 750;

  /// AI/CAD only needs the HTTP backend and project services.
  bool get aiCadReady => backendApiReady;

  /// Execution is the only path that requires the live rover channel.
  bool get executionReady =>
      bridgeState == BridgeState.connected && carApiReady;

  bool get missionReady =>
      executionReady &&
      rosAvailable &&
      backendOnline &&
      missionNodesReady &&
      controlGranted &&
      localizationReady;

  Map<String, dynamic> get liveMapPose {
    final sourcePose = realtimePose;
    final x = (sourcePose['x'] as num?)?.toDouble();
    final y = (sourcePose['y'] as num?)?.toDouble();
    if (x == null ||
        y == null ||
        liveMapOriginX == null ||
        liveMapOriginY == null) {
      return sourcePose;
    }
    return {
      ...sourcePose,
      'x': x - liveMapOriginX!,
      'y': y - liveMapOriginY!,
      'frame_id': 'app_live_map',
    };
  }

  Map<String, dynamic> get realtimePose {
    if (robotPose['x'] is num && robotPose['y'] is num) return robotPose;
    if (odometry['x'] is num && odometry['y'] is num) return odometry;
    return const {'x': 0.0, 'y': 0.0, 'theta': 0.0, 'frame_id': 'map'};
  }

  Map<String, dynamic> get liveMapGrid {
    if (gridMap.isEmpty || liveMapOriginX == null || liveMapOriginY == null) {
      return gridMap;
    }
    return {
      ...gridMap,
      'origin_x':
          ((gridMap['origin_x'] as num?)?.toDouble() ?? 0) - liveMapOriginX!,
      'origin_y':
          ((gridMap['origin_y'] as num?)?.toDouble() ?? 0) - liveMapOriginY!,
      'frame_id': 'app_live_map',
    };
  }

  List<Map<String, dynamic>> get liveMapPlannedPaths {
    final sourcePaths = _displayedPlannedPaths;
    if (liveMapOriginX == null || liveMapOriginY == null) return sourcePaths;
    return sourcePaths
        .map((segment) {
          final transformedPoints = <List<double>>[];
          for (final raw in segment['points'] as List? ?? const []) {
            if (raw is List &&
                raw.length >= 2 &&
                raw[0] is num &&
                raw[1] is num) {
              transformedPoints.add([
                (raw[0] as num).toDouble() - liveMapOriginX!,
                (raw[1] as num).toDouble() - liveMapOriginY!,
              ]);
            }
          }
          return {
            ...segment,
            'points': transformedPoints,
            'frame_id': 'app_live_map',
          };
        })
        .toList(growable: false);
  }

  void _appendLiveMapPoint() {
    final x = (realtimePose['x'] as num?)?.toDouble();
    final y = (realtimePose['y'] as num?)?.toDouble();
    if (x == null || y == null) return;
    liveMapOriginX ??= x;
    liveMapOriginY ??= y;
    final point = [x - liveMapOriginX!, y - liveMapOriginY!];
    if (liveMapTrace.isNotEmpty) {
      final last = liveMapTrace.last;
      final dx = point[0] - last[0];
      final dy = point[1] - last[1];
      if (math.sqrt(dx * dx + dy * dy) < .005) return;
    }
    liveMapTrace = [...liveMapTrace, point];
    if (liveMapTrace.length > 5000) {
      liveMapTrace = liveMapTrace.sublist(liveMapTrace.length - 5000);
    }
  }

  void _refreshLiveMap() {
    final x = (robotPose['x'] as num?)?.toDouble();
    final y = (robotPose['y'] as num?)?.toDouble();
    if (x == null || y == null) {
      setState(() {
        liveMapOriginX = null;
        liveMapOriginY = null;
        liveMapTrace = const [
          <double>[0, 0],
        ];
      });
      ScaffoldMessenger.of(context)
          .showSnackBar(const SnackBar(content: Text('相对地图已刷新，下一帧里程计将作为原点')));
      return;
    }
    setState(() {
      liveMapOriginX = x;
      liveMapOriginY = y;
      liveMapTrace = const [
        <double>[0, 0],
      ];
    });
    ScaffoldMessenger.of(context)
        .showSnackBar(const SnackBar(content: Text('已将当前位置设为地图原点，并从这里继续构建轨迹')));
  }

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    if (AppConstants.layoutPreviewMode) {
      _enableLayoutPreview();
    } else {
      _startTelemetryPolling();
      unawaited(_restoreDevices());
    }
  }

  /// Populate realistic read-only data for Android layout work.
  /// Outbound commands are blocked by [_sendBridge] below.
  void _enableLayoutPreview() {
    const previewDevice = RoverDevice(
      name: 'XLine Rover · 布局预览',
      ip: '192.168.0.100',
      port: 8000,
      domainId: 0,
      type: 'FastAPI Backend',
      connected: true,
    );
    devices
      ..clear()
      ..add(previewDevice);
    bridgeState = BridgeState.connected;
    // Preview uses simulated telemetry and never sends requests, but the UI
    // should still render the complete connected state for layout review.
    carApiReady = true;
    backendApiReady = true;
    carApiError = '布局预览：未连接真实小车 API';
    connectionMessage = '已连接（布局预览）';
    rosAvailable = true;
    backendOnline = true;
    emergencyStopped = false;
    controlGranted = true;
    controlOwner = controlClientId;
    controlReady = true;
    driveDeviceConnected = true;
    motorDriverReady = true;
    missionNodesReady = true;
    localizationValid = true;
    localizationSource = 'odom_imu_relative';
    localizationCalibration = 'accepted';
    localizationCalibrationAvailable = true;
    ln150Ready = false;
    printerReady = true;
    printerEnabled = true;
    linearVelocity = 0.0;
    telemetryAgeMs = 32;
    battery = 86;
    robotPose = const {'x': 0.0, 'y': 0.0, 'theta': 0.0, 'frame_id': 'map'};
    odometry = const {'x': 0.0, 'y': 0.0, 'theta': 0.0, 'frame_id': 'odom'};
    gridMap = const {
      'frame_id': 'map',
      'resolution': 0.05,
      'width': 160,
      'height': 120,
      'origin_x': -4.0,
      'origin_y': -3.0,
      'runs': <List<Object>>[],
    };
    plannedPaths = _previewPaths;
    missionPreviewPaths = _previewPaths;
    missionPreviewFile = missionFile;
    printerStatus = const {
      'printer_center': {
        'connected': true,
        'is_online': true,
        'enabled': false,
        'spraying': false,
        'status': 'ready',
      },
    };
    obstacleDistances = const {
      'front': 2.4,
      'back': 2.8,
      'left': 1.6,
      'right': 1.7,
    };
    obstacleAgeMs = 120;
    wheelSpeeds = const {'left_mps': 0.0, 'right_mps': 0.0};
    motorStatus = const {'ready': true, 'error': ''};
    pathAnnotations = const [];
    poseTrace = const [
      [0.0, 0.0],
      [0.12, 0.0],
      [0.24, 0.02],
      [0.36, 0.04],
    ];
    mapAgeMs = 32;
    pathsAgeMs = 32;
    vehicleStatus = const VehicleStatus(
      deviceId: 'preview-rover',
      model: 'XLine Rover',
      softwareVersion: 'layout-preview',
      online: true,
      rosAvailable: true,
      controlReady: true,
      localizationValid: true,
      localizationSource: 'odom_imu_relative',
      emergencyStopped: false,
      capabilities: VehicleCapabilities(
        manualDrive: true,
        pathPlanning: true,
        pathExecution: true,
        localization: true,
        printing: true,
        emergencyStop: true,
      ),
    );
  }

  List<Map<String, dynamic>> get _previewPaths => const [
    {
      'id': 0,
      'frame_id': 'map',
      'route_type': 'transition',
      'points': [
        [-0.8, -0.8],
        [0.0, 0.0],
      ],
    },
    {
      'id': 1,
      'frame_id': 'map',
      'route_type': 'drawing',
      'points': [
        [0.0, 0.0],
        [1.2, 0.0],
        [1.2, 0.8],
        [0.0, 0.8],
        [0.0, 0.0],
      ],
    },
  ];

  Future<void> _restoreDevices() async {
    if (kIsWeb) {
      setState(() {
        devices
          ..clear()
          ..add(
            RoverDevice(
              name: '本地 CAD 测试后端',
              ip: Uri.base.host,
              port: Uri.base.hasPort
                  ? Uri.base.port
                  : (Uri.base.scheme == 'https' ? 443 : 80),
              domainId: 0,
              type: 'FastAPI Backend',
              connected: false,
            ),
          );
        selectedDeviceIndex = 0;
      });
      await _connectActiveDevice();
      return;
    }
    try {
      final preferences = await DevicePreferences.load();
      if (preferences == null) {
        await _autoDiscoverDevice();
        return;
      }
      final decoded = jsonDecode(preferences.devicesJson);
      if (decoded is! List) {
        await _autoDiscoverDevice();
        return;
      }
      final restored = decoded
          .whereType<Map>()
          .map((item) => RoverDevice.fromJson(Map<String, dynamic>.from(item)))
          .where((device) => device.isConfigured)
          .toList();
      if (restored.isEmpty || !mounted) {
        await _autoDiscoverDevice();
        return;
      }
      final selectedIndex = preferences.selectedIndex.clamp(
        0,
        restored.length - 1,
      );
      setState(() {
        selectedDeviceIndex = selectedIndex;
        devices
          ..clear()
          ..addAll([
            for (var index = 0; index < restored.length; index++)
              RoverDevice(
                name: restored[index].name,
                ip: restored[index].ip,
                port: restored[index].port,
                domainId: restored[index].domainId,
                type: restored[index].type,
                connected: false,
                deviceId: restored[index].deviceId,
              ),
          ]);
        connectionMessage = '已恢复 ${restored.length} 台设备，正在重新连接';
      });
      await _connectActiveDevice();
    } catch (error) {
      if (!mounted) return;
      setState(() {
        connectionMessage = '设备配置恢复失败，请重新添加';
        _addLog('restore devices failed: $error');
      });
    }
  }

  Future<void> _persistDevices() async {
    try {
      await DevicePreferences.save(
        devicesJson: jsonEncode(
          devices.map((device) => device.toJson()).toList(),
        ),
        selectedIndex: devices.isEmpty
            ? 0
            : selectedDeviceIndex.clamp(0, devices.length - 1),
      );
    } catch (error) {
      if (mounted) setState(() => _addLog('persist devices failed: $error'));
    }
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    switch (state) {
      case AppLifecycleState.resumed:
        if (!appInBackground) return;
        appInBackground = false;
        // Android's document picker may return before the network stack and
        // Flutter activity are fully resumed. Give the first health probe a
        // short recovery window instead of treating one timeout as a drop.
        apiProbeGraceUntil = DateTime.now().add(const Duration(seconds: 5));
        // Returning from the launcher must not require the user to connect
        // again. Reclaim the control lease and repair only a connection that
        // the OS or network actually dropped while the app was hidden.
        if (AppConstants.layoutPreviewMode) return;
        if (bridgeState == BridgeState.connected && socket != null) {
          _sendBridge(RosMessages.claimControl());
          unawaited(_probeCarApi());
          _startTelemetryPolling();
        } else if (activeDevice.isConfigured && !reconnectSuppressed) {
          unawaited(_connectActiveDevice());
        }
      case AppLifecycleState.inactive:
      case AppLifecycleState.hidden:
      case AppLifecycleState.paused:
        if (appInBackground) return;
        appInBackground = true;
        // Backgrounding is not a disconnect request. Stop motion for safety,
        // but retain the socket, heartbeat, and device session. Android may
        // keep the activity alive, and resume can then continue immediately.
        _sendBridge(RosMessages.cmdVel(0, 0));
      case AppLifecycleState.detached:
        // Do not close the socket here. A detached callback can be emitted
        // during an activity transition; dispose is the final teardown path.
        return;
    }
  }

  Map<String, dynamic> get centerPrinter =>
      _asStringMap(printerStatus['printer_center']);

  String get centerPrinterLabel {
    if (!printerReady) return '节点未就绪';
    if (centerPrinter.isEmpty) return '未知';
    return centerPrinter['status']?.toString() ??
        (centerPrinter['connected'] == true ? '已连接' : '已断开');
  }

  @override
  void dispose() {
    connectionGeneration++;
    missionCommandTimeout?.cancel();
    WidgetsBinding.instance.removeObserver(this);
    statusWatchdog?.cancel();
    telemetryPoll?.cancel();
    apiHealthPoll?.cancel();
    controlHeartbeat?.cancel();
    reconnectTimer?.cancel();
    emergencyStopTimeout?.cancel();
    emergencyReleaseTimeout?.cancel();
    _lnTrackFollowUpTimer?.cancel();
    for (final timer in printerSprayTimeouts.values) {
      timer.cancel();
    }
    if (socket != null) socket!.add(jsonEncode(RosMessages.cmdVel(0, 0)));
    socketSub?.cancel();
    socket?.close();
    agentMotionNotifier.dispose();
    agentProjectActivation.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final tabs = const [
      _TabItem('首页', Icons.home_rounded),
      _TabItem('任务', Icons.route_rounded),
      _TabItem('监控', Icons.monitor_heart_rounded),
      _TabItem('设置', Icons.tune_rounded),
    ];
    final narrowLayout = MediaQuery.sizeOf(context).width < 720;

    return Scaffold(
      body: SafeArea(
        child: Row(
          children: [
            _SideNavigation(
              tabs: tabs,
              selectedIndex: tabIndex,
              expanded: sideNavExpanded && !narrowLayout,
              device: activeDevice,
              bridgeState: bridgeState,
              lineRunning: lineRunning,
              emergencyStopped: emergencyStopped,
              onEmergencyPressed: _toggleEmergencyStop,
              onToggle: () => setState(() {
                sideNavExpanded = !sideNavExpanded;
              }),
              onSelected: (value) => setState(() {
                tabIndex = value;
                if (value == 0) homeModule = 0;
              }),
            ),
            Expanded(
              child: Stack(
                children: [
                  Column(
                    children: [
                      Expanded(
                        child: AnimatedSwitcher(
                          duration: const Duration(milliseconds: 220),
                          child: _buildPage(),
                        ),
                      ),
                    ],
                  ),
                  Positioned.fill(
                    child: _DraggableAgentBall(onTap: _openAgentSheet),
                  ),
                  if (agentMotionActive)
                    Positioned(
                      left: 16,
                      right: 16,
                      top: 16,
                      child: FilledButton.icon(
                        style: FilledButton.styleFrom(
                          backgroundColor: const Color(0xffdc2626),
                          foregroundColor: Colors.white,
                          minimumSize: const Size.fromHeight(52),
                        ),
                        onPressed: _stopAgentMotion,
                        icon: const Icon(Icons.stop_circle_rounded),
                        label: Text(
                          '停止 AI 控制小车运动'
                          '${agentMotionRemainingMs > 0 ? ' · ${(agentMotionRemainingMs / 1000).ceil()} 秒' : ''}',
                        ),
                      ),
                    ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }

  /// 根据底部栏索引组装三个一级页面。
  /// 任务页在离线时会被连接引导页替代。
  Widget _buildPage() {
    final selectedMissionFile = missionFile;
    final selectedMissionMatchesRuntime = missionStateBelongsToDrawing(
      selectedFile: selectedMissionFile,
      missionFile: missionRuntimeFile,
    );
    final selectedMissionStage = missionStageForDrawing(
      selectedFile: selectedMissionFile,
      missionFile: missionRuntimeFile,
      stage: missionStage,
    );
    switch (tabIndex) {
      case 1:
        if (bridgeState != BridgeState.connected || !carApiReady) {
          return _ConnectionRequiredPage(
            device: activeDevice,
            connecting: bridgeState == BridgeState.connecting,
            onConnect: _connectActiveDevice,
            onManageDevices: () => setState(() {
              tabIndex = 0;
              homeModule = 3;
            }),
            hasConfiguredDevice: devices.isNotEmpty,
          );
        }
        return _MissionPage(
          device: activeDevice,
          operationPending:
              missionPlanStartInProgress || pendingMissionRequestId != null,
          previewMode: AppConstants.layoutPreviewMode,
          lineRunning: selectedMissionMatchesRuntime && lineRunning,
          missionPaused: selectedMissionMatchesRuntime && missionPaused,
          emergencyStopped: emergencyStopped,
          missionStage: selectedMissionStage,
          missionFile: selectedMissionFile,
          missionCurrentId: selectedMissionMatchesRuntime
              ? missionCurrentId
              : null,
          completed: selectedMissionMatchesRuntime ? missionCompleted : 0,
          total: selectedMissionMatchesRuntime ? missionTotal : 0,
          error: selectedMissionMatchesRuntime ? missionError : '',
          missionFiles: missionFiles,
          missionFilesLoading: missionFilesLoading,
          gridMap: gridMap,
          plannedPaths: _displayedPlannedPaths,
          pathAnnotations: pathAnnotations,
          robotPose: robotPose,
          poseTrace: poseTrace,
          showLivePose: localizationReady,
          onFileChanged: _selectMissionFile,
          onCreateDrawing: _openDrawingEditor,
          onImportJson: _openJsonImporter,
          onImportCad: _importCadDrawing,
          onRefreshFiles: _loadMissionFiles,
          onDeleteFile: _deleteMissionFile,
          onStart: () => _controlMission('start'),
          onExecutePrepared: () => _executePreparedMission(selectedMissionFile),
          onRetry: _confirmRetryMission,
          onPause: () => _controlMission('pause'),
          onResume: () => _controlMission('resume'),
          onCancel: _confirmCancelMission,
          localizationSource: localizationSource,
          localizationValid: localizationValid,
        );
      case 2:
        return _MonitorPage(
          device: activeDevice,
          previewMode: AppConstants.layoutPreviewMode,
          backendOnline: backendOnline,
          rosAvailable: rosAvailable,
          controlReady: controlReady,
          controlGranted: controlGranted,
          driveDeviceConnected: driveDeviceConnected,
          motorDriverReady: motorDriverReady,
          driveTransport: driveTransport,
          driveDevicePath: driveDevicePath,
          telemetryAgeMs: telemetryAgeMs,
          wheelSpeeds: wheelSpeeds,
          motorStatus: motorStatus,
          telemetryContract: telemetryContract,
          telemetryApiOnline: telemetryApiOnline,
          telemetryApiError: telemetryApiError,
          telemetryRequestLatencyMs: telemetryRequestLatencyMs,
          controlChannelConnected: bridgeState == BridgeState.connected,
          battery: battery,
          printerReady: printerReady,
          printerStatus: centerPrinter,
          localizationValid: localizationValid,
          linearVelocity: linearVelocity,
          onRefreshTelemetry: _pollTelemetryContract,
          onRunDiagnosis: _runMonitorDiagnosis,
        );
      case 3:
        return _SettingsPage(
          device: activeDevice,
          clientId: controlClientId,
          previewMode: AppConstants.layoutPreviewMode,
          localizationSource: localizationSource,
          onAddDevice: _openAddDeviceSheet,
          onOpenDevices: () => setState(() {
            tabIndex = 0;
            homeModule = 3;
          }),
          bridgeState: bridgeState,
          printerStatus: centerPrinterLabel,
          printerStatusData: printerStatus,
          onPrinterChanged: _setNamedPrinterActive,
          onPrinterEnabledChanged: _setNamedPrinterEnabled,
          onPrinterCommand: _sendPrinterCommand,
          onPrinterRawCommand: _sendPrinterRawCommand,
        );
      default:
        return _buildHomePage();
    }
  }

  Future<void> _openDrawingEditor({String? fileName}) async {
    final savedFileName = await Navigator.of(context).push<String>(
      MaterialPageRoute(
        builder: (context) => _DrawingEditorPage(
          device: activeDevice,
          apiReady: aiCadReady,
          previewMode: AppConstants.layoutPreviewMode,
          localizationSource: localizationSource,
          initialFileName: fileName,
          existingFileNames: missionFiles,
        ),
      ),
    );
    if (savedFileName == null || !mounted) return;
    setState(() {
      if (!missionFiles.contains(savedFileName)) {
        missionFiles.add(savedFileName);
      }
    });
    await _selectMissionFile(savedFileName);
  }

  Future<void> _openJsonImporter() async {
    if (AppConstants.layoutPreviewMode) {
      ScaffoldMessenger.of(context)
          .showSnackBar(const SnackBar(content: Text('布局预览模式不会写入小车图纸')));
      return;
    }
    if (!aiCadReady) {
      _showControlWarning('AI/CAD 后端服务尚未就绪，请稍后重试');
      return;
    }
    final fileName = await showDialog<String>(
      context: context,
      builder: (context) => _JsonDrawingDialog(device: activeDevice),
    );
    if (fileName == null || !mounted) return;
    setState(() {
      if (!missionFiles.contains(fileName)) missionFiles.add(fileName);
    });
    await _selectMissionFile(fileName);
  }

  Future<String?> _importCadDrawing({bool createAgentProject = false}) async {
    if (drawingImportInProgress) return null;
    if (mounted) {
      setState(() => drawingImportActivity = _DrawingImportActivity.cad);
    } else {
      drawingImportActivity = _DrawingImportActivity.cad;
    }
    try {
      return await _importCadDrawingImpl(
        createAgentProject: createAgentProject,
      );
    } finally {
      if (mounted) {
        setState(() => drawingImportActivity = null);
      } else {
        drawingImportActivity = null;
      }
      apiProbeFailureCount = 0;
      apiProbeGraceUntil = DateTime.now().add(const Duration(seconds: 2));
    }
  }

  Future<String?> _importImageDrawing({bool createAgentProject = false}) async {
    if (drawingImportInProgress) return null;
    if (AppConstants.layoutPreviewMode) {
      ScaffoldMessenger.of(context)
          .showSnackBar(const SnackBar(content: Text('布局预览模式不会写入小车图纸')));
      return null;
    }
    if (!aiCadReady) {
      _showControlWarning('AI/CAD 后端服务尚未就绪，请稍后重试');
      return null;
    }
    final widthController = TextEditingController(text: '28000');
    final physicalWidthMm = await showDialog<double>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: const Text('图片转图纸'),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            const Text('请输入整张图片宽度对应的实际尺寸。图片四周的留白也包含在该宽度内。'),
            const SizedBox(height: 16),
            TextField(
              controller: widthController,
              autofocus: true,
              keyboardType: const TextInputType.numberWithOptions(
                decimal: true,
              ),
              decoration: const InputDecoration(
                labelText: '实际宽度',
                suffixText: 'mm',
                border: OutlineInputBorder(),
              ),
            ),
          ],
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(dialogContext),
            child: const Text('取消'),
          ),
          FilledButton.icon(
            onPressed: () {
              final value = double.tryParse(widthController.text.trim());
              if (value == null || value < 1 || value > 1000000) {
                ScaffoldMessenger.of(dialogContext).showSnackBar(
                  const SnackBar(content: Text('请输入 1 至 1000000 之间的毫米数')),
                );
                return;
              }
              Navigator.pop(dialogContext, value);
            },
            icon: const Icon(Icons.image_search_outlined),
            label: const Text('选择图片'),
          ),
        ],
      ),
    );
    widthController.dispose();
    if (physicalWidthMm == null || !mounted) return null;
    final picked = await FilePicker.platform.pickFiles(
      type: FileType.custom,
      allowedExtensions: const ['jpg', 'jpeg', 'png', 'webp'],
      withData: true,
      withReadStream: true,
    );
    if (picked == null || !mounted) return null;
    final selected = picked.files.single;
    if (selected.size > 10 * 1024 * 1024) {
      ScaffoldMessenger.of(context)
          .showSnackBar(const SnackBar(content: Text('图片不能超过 10 MB')));
      return null;
    }
    setState(() => drawingImportActivity = _DrawingImportActivity.image);
    final messenger = ScaffoldMessenger.of(context);
    messenger
      ..hideCurrentSnackBar()
      ..showSnackBar(
        const SnackBar(
          duration: Duration(minutes: 3),
          content: Row(
            children: [
              SizedBox(
                width: 18,
                height: 18,
                child: CircularProgressIndicator(
                  strokeWidth: 2,
                  color: Colors.white,
                ),
              ),
              SizedBox(width: 12),
              Expanded(child: Text('正在识别线条并生成可编辑图纸…')),
            ],
          ),
        ),
      );
    final boundary = '----XLineImage${DateTime.now().microsecondsSinceEpoch}';
    final client = HttpClient()..connectionTimeout = const Duration(seconds: 8);
    try {
      final uri = Uri.parse(
        'http://${activeDevice.ip}:${activeDevice.port}/api/drawings/import-image',
      ).replace(queryParameters: {'physical_width_mm': '$physicalWidthMm'});
      final request = await client.postUrl(uri);
      request.headers.contentType = ContentType(
        'multipart',
        'form-data',
        parameters: {'boundary': boundary},
      );
      final safeName = selected.name.replaceAll(
        RegExp(r'[^A-Za-z0-9_.-]'),
        '_',
      );
      request.write(
        '--$boundary\r\nContent-Disposition: form-data; name="file"; filename="$safeName"\r\nContent-Type: application/octet-stream\r\n\r\n',
      );
      final stream =
          selected.readStream ??
          (selected.bytes != null
              ? Stream<List<int>>.value(selected.bytes!)
              : selected.path == null
              ? null
              : File(selected.path!).openRead());
      if (stream == null) throw StateError('无法读取图片内容');
      await request.addStream(stream);
      request.write('\r\n--$boundary--\r\n');
      final response = await request.close().timeout(
        const Duration(minutes: 3),
      );
      final text = await BackendClient.readText(response);
      messenger.hideCurrentSnackBar();
      final decoded = jsonDecode(text);
      if (decoded is! Map || decoded['ok'] != true) {
        throw StateError(
          decoded is Map
              ? decoded['message']?.toString() ?? '图片转图纸失败'
              : '图片转图纸失败',
        );
      }
      final fileName = decoded['file_name']?.toString();
      if (fileName == null || fileName.isEmpty) {
        throw StateError('后端没有返回图纸文件名');
      }
      if (!mounted) return null;
      setState(() {
        if (!missionFiles.contains(fileName)) missionFiles.add(fileName);
      });
      await _selectMissionFile(fileName);
      if (createAgentProject) await _ensureAgentCadProject(fileName);
      if (!mounted) return fileName;
      final warnings = (decoded['warnings'] as List? ?? const [])
          .map((item) => item.toString())
          .where((item) => item.isNotEmpty)
          .toList();
      messenger.showSnackBar(
        SnackBar(
          content: Text(
            warnings.isEmpty
                ? '图片已转换为可编辑图纸：$fileName'
                : '图片已转换为图纸，请核对尺寸和漏线：${warnings.first}',
          ),
        ),
      );
      return fileName;
    } catch (error) {
      messenger.hideCurrentSnackBar();
      if (mounted) {
        messenger.showSnackBar(SnackBar(content: Text('图片转图纸失败：$error')));
      }
      return null;
    } finally {
      client.close(force: true);
      if (mounted) setState(() => drawingImportActivity = null);
      apiProbeFailureCount = 0;
      apiProbeGraceUntil = DateTime.now().add(const Duration(seconds: 2));
    }
  }

  Future<String?> _importCadDrawingImpl({
    bool createAgentProject = false,
  }) async {
    if (AppConstants.layoutPreviewMode) {
      ScaffoldMessenger.of(context)
          .showSnackBar(const SnackBar(content: Text('布局预览模式不会写入小车图纸')));
      return null;
    }
    if (!aiCadReady) {
      _showControlWarning('AI/CAD 后端服务尚未就绪，请稍后重试');
      return null;
    }
    final unit = await showDialog<String>(
      context: context,
      builder: (context) => SimpleDialog(
        title: const Text('选择 CAD 图纸单位'),
        children: [
          const Padding(
            padding: EdgeInsets.fromLTRB(24, 0, 24, 12),
            child: Text(
              '若系统“最近”中没有 DWG，请点左上角菜单，进入“我的平板”中的下载或文档目录。',
              style: TextStyle(fontSize: 12, color: Color(0xff64748b)),
            ),
          ),
          for (final item in const {
            'mm': '毫米（推荐）',
            'cm': '厘米',
            'm': '米',
          }.entries)
            SimpleDialogOption(
              onPressed: () => Navigator.pop(context, item.key),
              child: Text(item.value),
            ),
        ],
      ),
    );
    if (unit == null || !mounted) return null;
    FilePickerResult? picked;
    if (!kIsWeb && Platform.isAndroid) {
      try {
        final native = await _platform.invokeMapMethod<String, dynamic>(
          'pick_cad_file',
        );
        final path = native?['path']?.toString();
        final name = native?['name']?.toString();
        if (path != null &&
            path.isNotEmpty &&
            name != null &&
            name.isNotEmpty) {
          picked = FilePickerResult([
            PlatformFile(
              name: name,
              path: path,
              size:
                  (native?['size'] as num?)?.toInt() ?? File(path).lengthSync(),
            ),
          ]);
        }
      } on MissingPluginException {
        // Use file_picker on hosts without the original native CAD channel.
      } on PlatformException catch (error) {
        if (error.code == 'unsupported_cad') {
          if (mounted) {
            ScaffoldMessenger.of(context).showSnackBar(
              const SnackBar(content: Text('仅支持导入 DXF / DWG 文件，请重新选择')),
            );
          }
          return null;
        }
        // Older builds may not provide the native picker yet. Keep the
        // cross-platform file_picker path as a compatibility fallback.
      }
    }
    picked ??= await FilePicker.platform.pickFiles(
      type: FileType.any,
      withData: true,
      withReadStream: true,
    );
    if (picked == null || !mounted) return null;
    final selected = picked.files.single;
    final selectedName = selected.name.toLowerCase();
    if (!selectedName.endsWith('.dxf') && !selectedName.endsWith('.dwg')) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('仅支持导入 DXF / DWG 文件，请重新选择')),
        );
      }
      return null;
    }
    final messenger = ScaffoldMessenger.of(context);
    var importFeedbackVisible = true;
    void hideImportFeedback() {
      if (!importFeedbackVisible) return;
      importFeedbackVisible = false;
      messenger.hideCurrentSnackBar();
    }

    messenger
      ..hideCurrentSnackBar()
      ..showSnackBar(
        SnackBar(
          duration: const Duration(minutes: 3),
          content: Row(
            children: [
              const SizedBox(
                width: 18,
                height: 18,
                child: CircularProgressIndicator(
                  strokeWidth: 2,
                  color: Colors.white,
                ),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: Text(
                  selectedName.endsWith('.dwg')
                      ? '正在上传并转换 DWG，请稍候…'
                      : '正在上传并解析 DXF，请稍候…',
                ),
              ),
            ],
          ),
        ),
      );
    final boundary = '----XLine${DateTime.now().microsecondsSinceEpoch}';
    final client = HttpClient()..connectionTimeout = const Duration(seconds: 5);
    try {
      final request = await client.postUrl(
        Uri.parse(
          'http://${activeDevice.ip}:${activeDevice.port}/api/drawings/import-cad?unit=$unit',
        ),
      );
      request.headers.contentType = ContentType(
        'multipart',
        'form-data',
        parameters: {'boundary': boundary},
      );
      final name = selected.name.replaceAll(RegExp(r'[^A-Za-z0-9_.-]'), '_');
      request.write(
        '--$boundary\r\nContent-Disposition: form-data; name="file"; filename="$name"\r\nContent-Type: application/octet-stream\r\n\r\n',
      );
      final sourceStream =
          selected.readStream ??
          (selected.bytes == null
              ? selected.path == null
                    ? null
                    : File(selected.path!).openRead()
              : Stream<List<int>>.value(selected.bytes!));
      if (sourceStream == null) {
        throw const FileSystemException('系统未授予所选文件的读取权限');
      }
      await request.addStream(sourceStream);
      request.write('\r\n--$boundary--\r\n');
      final response = await request.close().timeout(
        Duration(
          seconds: selected.name.toLowerCase().endsWith('.dwg') ? 180 : 60,
        ),
      );
      final responseText = await BackendClient.readText(response);
      dynamic decoded;
      try {
        decoded = jsonDecode(responseText);
      } on FormatException {
        throw HttpException('CAD 服务返回了无法识别的响应（HTTP ${response.statusCode}）');
      }
      if (!mounted) return null;
      if (decoded is Map && decoded['ok'] == true) {
        hideImportFeedback();
        final staged = decoded['requires_layer_selection'] == true;
        final fileName = staged ? null : decoded['file_name']?.toString();
        final confirmedFile = await _confirmCadLayerRoles(fileName, decoded);
        if (!mounted || confirmedFile == null) return null;
        setState(() {
          if (!missionFiles.contains(confirmedFile)) {
            missionFiles.add(confirmedFile);
          }
        });
        await _selectMissionFile(confirmedFile);
        if (createAgentProject) {
          await _ensureAgentCadProject(confirmedFile);
        }
        if (!mounted) return confirmedFile;
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('CAD 已转换、确认图层并导入：$confirmedFile')),
        );
        return confirmedFile;
      } else {
        hideImportFeedback();
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(
              decoded is Map
                  ? decoded['message']?.toString() ?? 'CAD 导入失败'
                  : 'CAD 导入失败（HTTP ${response.statusCode}）',
            ),
          ),
        );
      }
    } catch (error) {
      hideImportFeedback();
      if (mounted) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text('CAD 导入失败：${error.toString()}')));
      }
    } finally {
      hideImportFeedback();
      client.close(force: true);
    }
    return null;
  }

  Future<String?> _ensureAgentCadProject(String fileName) async {
    final client = HttpClient()..connectionTimeout = const Duration(seconds: 5);
    try {
      Future<Map<String, dynamic>> request(
        String method,
        String path, {
        Map<String, dynamic>? body,
        Duration timeout = const Duration(seconds: 45),
      }) async {
        final uri = Uri.parse(
          'http://${activeDevice.ip}:${activeDevice.port}$path',
        );
        final request = method == 'GET'
            ? await client.getUrl(uri)
            : await client.postUrl(uri);
        if (body != null) {
          request.headers.contentType = ContentType.json;
          request.write(jsonEncode(body));
        }
        final response = await request.close().timeout(timeout);
        final text = await BackendClient.readText(response);
        final value = jsonDecode(text);
        if (value is! Map) {
          throw const FormatException('AI 项目服务返回了无效响应');
        }
        final result = Map<String, dynamic>.from(value);
        if (response.statusCode < 200 || response.statusCode >= 300) {
          throw HttpException(
            result['message']?.toString() ??
                'AI 项目服务请求失败（HTTP ${response.statusCode}）',
          );
        }
        return result;
      }

      final listed = await request('GET', '/api/agent/projects?limit=50');
      final projects = (listed['projects'] as List? ?? const [])
          .whereType<Map>()
          .map((item) => Map<String, dynamic>.from(item))
          .toList();
      Map<String, dynamic>? project;
      for (final item in projects) {
        final source = item['source_drawing'];
        if (source is Map && source['file_name']?.toString() == fileName) {
          project = item;
          break;
        }
      }
      if (project == null) {
        final baseName = fileName
            .replaceFirst(RegExp(r'_v\d{3}\.json$'), '')
            .replaceFirst('.json', '');
        final created = await request(
          'POST',
          '/api/agent/projects',
          body: {
            'name': '$baseName CAD 修改',
            'original_prompt': '基于已导入 CAD 图纸 $fileName 进行局部修改，并保持未指定部分不变。',
            'source_file_name': fileName,
          },
        );
        final value = created['project'];
        if (value is! Map) throw StateError('AI 项目服务未返回项目');
        project = Map<String, dynamic>.from(value);
      }
      final projectId = project['id']?.toString() ?? '';
      if (projectId.isEmpty) throw StateError('AI 项目缺少项目编号');
      final variants = (project['variants'] as List? ?? const [])
          .whereType<Map>()
          .toList();
      if (variants.isEmpty) {
        await request(
          'POST',
          '/api/agent/projects/${Uri.encodeComponent(projectId)}/generate-candidate',
          body: const {},
          timeout: const Duration(seconds: 90),
        );
      }
      if (mounted) {
        setState(() => pendingAgentCadFileName = fileName);
      }
      agentProjectActivation.value = projectId;
      return projectId;
    } catch (error) {
      if (mounted) {
        ScaffoldMessenger.of(
          context,
        ).showSnackBar(SnackBar(content: Text('CAD 已导入，但 AI 项目创建失败：$error')));
      }
    } finally {
      client.close(force: true);
    }
    return null;
  }

  Future<String?> _confirmCadLayerRoles(
    String? fileName,
    Map<dynamic, dynamic> decoded,
  ) async {
    final rawLayers = decoded['layers'];
    if (rawLayers is! List || rawLayers.isEmpty) return fileName;
    final layers = rawLayers
        .whereType<Map>()
        .map((item) => Map<String, dynamic>.from(item))
        .toList();
    if (layers.isEmpty) return fileName;
    final roles = <String, String>{
      for (final layer in layers)
        '${layer['id']}': layer['path_semantic']?.toString() ?? 'AUXILIARY',
    };
    String? roleValidationMessage;
    final confirmed = await showDialog<bool>(
      context: context,
      barrierDismissible: false,
      builder: (dialogContext) => StatefulBuilder(
        builder: (context, setDialogState) => AlertDialog(
          title: Text(
            decoded['layer_selection_reason'] == 'large'
                ? '筛选大型 CAD 图纸'
                : '确认 CAD 图层用途',
          ),
          content: SizedBox(
            width: 560,
            height: 420,
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  decoded['layer_selection_reason'] == 'large'
                      ? '图纸较大。关闭标注、填充和辅助图层后，只保留需要查看或喷墨的内容。'
                      : '图元所在图层尚未标明用途。请将需要施工的图层设为“喷墨路径”。',
                ),
                const SizedBox(height: 12),
                if (decoded['requires_layer_selection'] == true)
                  Wrap(
                    spacing: 8,
                    children: [
                      OutlinedButton.icon(
                        onPressed: () => setDialogState(() {
                          for (final layer in layers) {
                            final id = '${layer['id']}';
                            if (layer['path_semantic'] == 'AUXILIARY') {
                              roles[id] = 'SKIP';
                            }
                          }
                          roleValidationMessage = null;
                        }),
                        icon: const Icon(Icons.layers_clear_rounded),
                        label: const Text('关闭辅助图层'),
                      ),
                      OutlinedButton.icon(
                        onPressed: () => setDialogState(() {
                          for (final layer in layers) {
                            final id = '${layer['id']}';
                            final name = '${layer['name']}'.toLowerCase();
                            if (name.contains('hatch') ||
                                name.contains('填充') ||
                                name.contains('fill')) {
                              roles[id] = 'SKIP';
                            }
                          }
                          roleValidationMessage = null;
                        }),
                        icon: const Icon(Icons.format_color_fill_outlined),
                        label: const Text('关闭填充图层'),
                      ),
                      OutlinedButton.icon(
                        onPressed: () => setDialogState(() {
                          for (final layer in layers) {
                            final id = '${layer['id']}';
                            final name = '${layer['name']}'.toLowerCase();
                            if (name.contains('dim') ||
                                name.contains('text') ||
                                name.contains('标注') ||
                                name.contains('尺寸') ||
                                name.contains('文字')) {
                              roles[id] = 'SKIP';
                            }
                          }
                          roleValidationMessage = null;
                        }),
                        icon: const Icon(Icons.text_fields_rounded),
                        label: const Text('关闭标注图层'),
                      ),
                    ],
                  ),
                if (decoded['requires_layer_selection'] == true)
                  const Padding(
                    padding: EdgeInsets.only(top: 8),
                    child: Text(
                      '标注和填充实体也会自动关闭；保留图元过多时可继续关闭图层。',
                      style: TextStyle(color: Color(0xff64748b)),
                    ),
                  ),
                if (decoded['requires_layer_selection'] == true)
                  Padding(
                    padding: const EdgeInsets.only(top: 8),
                    child: Text(
                      '当前保留：${layers.where((layer) => roles['${layer['id']}'] != 'SKIP').fold<int>(0, (total, layer) => total + ((layer['entity_count'] as num?)?.toInt() ?? 0))} 个原始实体；喷墨图层：${roles.values.where((value) => value == 'DRAW').length} 个',
                      style: const TextStyle(fontWeight: FontWeight.w700),
                    ),
                  ),
                if (roleValidationMessage != null)
                  Container(
                    width: double.infinity,
                    margin: const EdgeInsets.only(top: 8),
                    padding: const EdgeInsets.symmetric(
                      horizontal: 10,
                      vertical: 8,
                    ),
                    decoration: BoxDecoration(
                      color: const Color(0xfffff1f2),
                      border: Border.all(color: const Color(0xfffda4af)),
                      borderRadius: BorderRadius.circular(6),
                    ),
                    child: Row(
                      children: [
                        const Icon(
                          Icons.info_outline_rounded,
                          size: 18,
                          color: Color(0xffbe123c),
                        ),
                        const SizedBox(width: 7),
                        Expanded(
                          child: Text(
                            roleValidationMessage!,
                            style: const TextStyle(
                              color: Color(0xff9f1239),
                              fontWeight: FontWeight.w700,
                            ),
                          ),
                        ),
                      ],
                    ),
                  ),
                const SizedBox(height: 8),
                Expanded(
                  child: ListView.separated(
                    itemCount: layers.length,
                    separatorBuilder: (_, _) => const Divider(height: 1),
                    itemBuilder: (context, index) {
                      final layer = layers[index];
                      final id = '${layer['id']}';
                      return ListTile(
                        contentPadding: EdgeInsets.zero,
                        title: Text(layer['name']?.toString() ?? '未命名图层'),
                        subtitle: Text(
                          '${layer['entity_count'] ?? 0} 个实体 · ${layer['locked'] == true ? '已锁定' : '可编辑'}',
                        ),
                        trailing: SizedBox(
                          width: 132,
                          child: DropdownButton<String>(
                            value: roles[id],
                            isExpanded: true,
                            items: const [
                              DropdownMenuItem(
                                value: 'DRAW',
                                child: Text('喷墨路径'),
                              ),
                              DropdownMenuItem(
                                value: 'TRAVEL',
                                child: Text('转场路径'),
                              ),
                              DropdownMenuItem(
                                value: 'AUXILIARY',
                                child: Text('辅助/标注'),
                              ),
                              DropdownMenuItem(
                                value: 'SKIP',
                                child: Text('忽略'),
                              ),
                            ],
                            onChanged: (value) {
                              if (value != null) {
                                setDialogState(() {
                                  roles[id] = value;
                                  roleValidationMessage = null;
                                });
                              }
                            },
                          ),
                        ),
                      );
                    },
                  ),
                ),
              ],
            ),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(dialogContext, false),
              child: const Text('取消导入'),
            ),
            FilledButton.icon(
              onPressed: () {
                if (!roles.values.contains('DRAW')) {
                  setDialogState(() {
                    roleValidationMessage = '当前没有喷墨图层。请在下方图层右侧选择“喷墨路径”，再确认导入。';
                  });
                  return;
                }
                Navigator.pop(dialogContext, true);
              },
              icon: const Icon(Icons.check_rounded),
              label: const Text('确认图层'),
            ),
          ],
        ),
      ),
    );
    if (confirmed != true || !mounted) return null;
    final messenger = ScaffoldMessenger.of(context);
    messenger
      ..hideCurrentSnackBar()
      ..showSnackBar(
        const SnackBar(
          duration: Duration(minutes: 2),
          content: Row(
            children: [
              SizedBox(
                width: 18,
                height: 18,
                child: CircularProgressIndicator(
                  strokeWidth: 2,
                  color: Colors.white,
                ),
              ),
              SizedBox(width: 12),
              Expanded(child: Text('正在筛选并转换 CAD 图层，请稍候…')),
            ],
          ),
        ),
      );
    final client = HttpClient()..connectionTimeout = const Duration(seconds: 5);
    try {
      final request = await client.postUrl(
        Uri.parse(
          fileName == null
              ? 'http://${activeDevice.ip}:${activeDevice.port}/api/drawings/import-cad/filtered'
              : 'http://${activeDevice.ip}:${activeDevice.port}/api/drawings/${Uri.encodeComponent(fileName)}/layer-roles',
        ),
      );
      request.headers.contentType = ContentType.json;
      final requestBody = <String, dynamic>{'roles': roles};
      if (fileName == null) {
        requestBody['import_token'] = decoded['import_token'];
        requestBody['excluded_entity_types'] = const [
          'TEXT',
          'MTEXT',
          'DIMENSION',
          'LEADER',
          'HATCH',
          'SOLID',
          'TRACE',
        ];
      }
      request.write(jsonEncode(requestBody));
      final response = await request.close().timeout(
        Duration(seconds: fileName == null ? 120 : 10),
      );
      final responseBody = jsonDecode(await BackendClient.readText(response));
      if (responseBody is Map && responseBody['ok'] == true) {
        messenger.hideCurrentSnackBar();
        return responseBody['file_name']?.toString();
      }
      messenger.hideCurrentSnackBar();
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(
              responseBody is Map
                  ? responseBody['message']?.toString() ?? '图层确认失败'
                  : '图层确认失败',
            ),
          ),
        );
      }
    } catch (_) {
      messenger.hideCurrentSnackBar();
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(const SnackBar(content: Text('图层确认失败，请检查后端连接')));
      }
    } finally {
      messenger.hideCurrentSnackBar();
      client.close(force: true);
    }
    return null;
  }

  List<Map<String, dynamic>> get _displayedPlannedPaths {
    final belongs = missionStateBelongsToDrawing(
      selectedFile: missionFile,
      missionFile: missionRuntimeFile,
    );
    if (belongs && missionUsesLiveDrawing(missionStage, lineRunning))
      return plannedPaths;
    return missionPreviewFile == missionFile
        ? missionPreviewPaths
        : belongs
        ? plannedPaths
        : const [];
  }

  Future<void> _selectMissionFile(String fileName) async {
    if (!mounted) return;
    final ticketAtSelection = _connectionTicket;
    if (fileName != missionFile &&
        missionExecutionIsActive(missionStage, lineRunning)) {
      _showControlWarning('请先取消当前执行任务，再切换图纸');
      return;
    }
    if (fileName != missionFile &&
        (missionPlanStartInProgress ||
            const {'planning', 'planning_preview'}.contains(missionStage))) {
      final confirmed = await showDialog<bool>(
        context: context,
        builder: (c) => AlertDialog(
          title: const Text('退出当前规划并切换图纸？'),
          content: const Text('当前规划将取消，新图纸需要重新规划后才能执行。'),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(c, false),
              child: const Text('保留当前规划'),
            ),
            FilledButton(
              onPressed: () => Navigator.pop(c, true),
              child: const Text('取消规划并切换'),
            ),
          ],
        ),
      );
      if (confirmed != true || !_isCurrentConnection(ticketAtSelection)) return;
      try {
        final result = await BackendClient(ticketAtSelection.baseUrl).request(
          '/api/mission/control',
          method: 'POST',
          body: {
            'client_id': controlClientId,
            'action': 'cancel',
            'file_name': missionRuntimeFile.isNotEmpty
                ? missionRuntimeFile
                : missionFile,
          },
        );
        if (!_isCurrentConnection(ticketAtSelection)) return;
        if (result['ok'] != true)
          throw StateError(result['message']?.toString() ?? '取消规划失败');
        missionPlanOperation++;
        missionPlanStartInProgress = false;
        missionExpectedPlanGeneration = 0;
        missionStage = 'cancelled';
        missionPrepared = false;
        missionPreparedFile = '';
      } catch (e) {
        if (_isCurrentConnection(ticketAtSelection))
          _showControlWarning('无法退出规划：$e');
        return;
      }
    }
    if (!_isCurrentConnection(ticketAtSelection)) return;
    setState(() {
      missionFile = fileName;
      missionPreviewFile = null;
      missionPreviewPaths = const [];
    });
    if (AppConstants.layoutPreviewMode) {
      setState(() {
        missionPreviewFile = fileName;
        missionPreviewPaths = _previewPaths;
        plannedPaths = _previewPaths;
      });
      return;
    }
    if (bridgeState != BridgeState.connected || !carApiReady) {
      _showControlWarning('小车 HTTP API 尚未就绪，请先连接小车');
      return;
    }

    final ticket = _connectionTicket;
    final client = HttpClient()..connectionTimeout = const Duration(seconds: 4);
    try {
      final uri = Uri.parse(
        'http://${activeDevice.ip}:${activeDevice.port}/api/drawings/${Uri.encodeComponent(fileName)}',
      );
      final response = await (await client.getUrl(uri))
          .close()
          .timeout(const Duration(seconds: 8));
      final decoded = jsonDecode(await BackendClient.readText(response));
      if (!_isCurrentConnection(ticket) || missionFile != fileName) return;
      if (decoded is Map && decoded['ok'] == true) {
        setState(() {
          missionPreviewFile = fileName;
          missionPreviewPaths = _asMapList(decoded['planned_paths']);
          poseTrace = const [];
        });
      } else {
        setState(() => _addLog('drawing preview unavailable: $fileName'));
      }
    } catch (error) {
      if (_isCurrentConnection(ticket) && missionFile == fileName) {
        setState(() => _addLog('drawing preview failed: $error'));
      }
    } finally {
      client.close(force: true);
    }
  }

  /// 组装首页内部模块：概览、地图、控制和设备管理。
  Widget _buildHomePage() {
    switch (homeModule) {
      case 1:
        return _HomeModulePage(
          title: '地图与路径',
          onBack: () => setState(() => homeModule = 0),
          child: _MapPage(
            connected: bridgeState == BridgeState.connected,
            lineRunning: lineRunning,
            gridMap: gridMap,
            plannedPaths: _displayedPlannedPaths,
            pathAnnotations: pathAnnotations,
            robotPose: robotPose,
            poseTrace: poseTrace,
            localizationValid: localizationValid,
            localizationSource: localizationSource,
            telemetryAgeMs: telemetryAgeMs,
            mapAgeMs: mapAgeMs,
            pathsAgeMs: pathsAgeMs,
            missionStage: missionStage,
            missionCurrentId: missionCurrentId,
            missionCompleted: missionCompleted,
            missionTotal: missionTotal,
          ),
        );
      case 2:
        return LayoutBuilder(
          builder: (context, constraints) {
            final control = _ControlPage(
              linearSpeed: linearSpeed,
              angularSpeed: angularSpeed,
              currentLinearVelocity: currentLinearVelocity,
              currentAngularVelocity: currentAngularVelocity,
              onLinearSpeedChanged: (value) =>
                  setState(() => linearSpeed = value),
              onAngularSpeedChanged: (value) =>
                  setState(() => angularSpeed = value),
              onDriveCommand: _sendDriveCommand,
              printerStatus: printerStatus,
              onPrinterChanged: _setNamedPrinterActive,
              fixedLayout: true,
              showPrinterPanel: false,
            );
            if (MediaQuery.sizeOf(context).width >= 840) {
              final realtimeMap = _Panel(
                title: '实时地图',
                trailing: Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    IconButton(
                      tooltip: '刷新当前位置',
                      onPressed: _refreshLivePosition,
                      icon: const Icon(Icons.gps_fixed_rounded, size: 20),
                    ),
                    IconButton(
                      tooltip: '打开完整地图',
                      onPressed: () => setState(() => homeModule = 1),
                      icon: const Icon(Icons.open_in_full_rounded, size: 20),
                    ),
                  ],
                ),
                child: _RealtimeRobotView(
                  rosAvailable: rosAvailable,
                  pose: liveMapPose,
                  gridMap: liveMapGrid,
                  plannedPaths: liveMapPlannedPaths,
                  poseTrace: liveMapTrace,
                  lineRunning: lineRunning,
                  onTap: () => setState(() => homeModule = 1),
                  height: constraints.hasBoundedHeight
                      ? math.max(260, constraints.maxHeight - 72)
                      : null,
                ),
              );
              final printerPanel = _PrinterTogglePanel(
                status: printerStatus,
                onSprayChanged: _setNamedPrinterActive,
              );
              return _HomeModulePage(
                title: '手动控制 · 地图',
                onBack: () => setState(() => homeModule = 0),
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Expanded(flex: 62, child: realtimeMap),
                    const SizedBox(width: 8),
                    Expanded(
                      flex: 38,
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          Expanded(flex: 28, child: printerPanel),
                          const SizedBox(height: 8),
                          Expanded(flex: 72, child: control),
                        ],
                      ),
                    ),
                  ],
                ),
              );
            }
            return _HomeModulePage(
              title: '手动控制',
              onBack: () => setState(() => homeModule = 0),
              child: Column(
                children: [
                  SizedBox(
                    height: 230,
                    child: _RealtimeRobotView(
                      rosAvailable: rosAvailable,
                      pose: liveMapPose,
                      gridMap: liveMapGrid,
                      plannedPaths: liveMapPlannedPaths,
                      poseTrace: liveMapTrace,
                      lineRunning: lineRunning,
                      onTap: () => setState(() => homeModule = 1),
                    ),
                  ),
                  const SizedBox(height: 8),
                  Expanded(
                    child: _ControlPage(
                      linearSpeed: linearSpeed,
                      angularSpeed: angularSpeed,
                      currentLinearVelocity: currentLinearVelocity,
                      currentAngularVelocity: currentAngularVelocity,
                      onLinearSpeedChanged: (value) =>
                          setState(() => linearSpeed = value),
                      onAngularSpeedChanged: (value) =>
                          setState(() => angularSpeed = value),
                      onDriveCommand: _sendDriveCommand,
                      printerStatus: printerStatus,
                      onPrinterChanged: _setNamedPrinterActive,
                    ),
                  ),
                ],
              ),
            );
          },
        );
      case 3:
        return _HomeModulePage(
          title: '设备管理',
          onBack: () => setState(() => homeModule = 0),
          child: _DevicePage(
            devices: devices,
            activeDevice: activeDevice,
            message: connectionMessage,
            bridgeState: bridgeState,
            logs: bridgeLogs,
            previewMode: AppConstants.layoutPreviewMode,
            apiReady: carApiReady,
            backendOnline: backendOnline,
            rosAvailable: rosAvailable,
            controlReady: controlReady,
            driveDeviceConnected: driveDeviceConnected,
            motorDriverReady: motorDriverReady,
            telemetryAgeMs: telemetryAgeMs,
            localizationValid: localizationValid,
            printerReady: printerReady,
            onAddDevice: _openAddDeviceSheet,
            onDiscoverDevice: () => unawaited(_autoDiscoverDevice()),
            onConnect: _connectDevice,
            onDelete: _deleteDevice,
            onTestActive: _connectActiveDevice,
            onDisconnect: _disconnectBridge,
            onProvisionWifi: _openWifiProvisionSheet,
          ),
        );
      default:
        return _DashboardPage(
          device: activeDevice,
          hasConfiguredDevice: devices.isNotEmpty,
          lineRunning: lineRunning,
          bridgeState: bridgeState,
          apiReady: carApiReady,
          rosAvailable: rosAvailable,
          backendOnline: backendOnline,
          controlGranted: controlGranted,
          controlOwner: controlOwner,
          controlReady: controlReady,
          driveDeviceConnected: driveDeviceConnected,
          motorDriverReady: motorDriverReady,
          driveTransport: driveTransport,
          driveDevicePath: driveDevicePath,
          linearVelocity: linearVelocity,
          localizationAccuracyMm: localizationAccuracyMm,
          telemetryAgeMs: telemetryAgeMs,
          robotPose: showRelativeMap ? liveMapPose : robotPose,
          gridMap: showRelativeMap ? liveMapGrid : gridMap,
          plannedPaths: showRelativeMap
              ? liveMapPlannedPaths
              : _displayedPlannedPaths,
          poseTrace: showRelativeMap ? liveMapTrace : poseTrace,
          obstacleDistances: obstacleDistances,
          obstacleAgeMs: obstacleAgeMs,
          wheelSpeeds: wheelSpeeds,
          motorStatus: motorStatus,
          battery: battery,
          localizationReady: localizationReady,
          localizationSource: localizationSource,
          localizationCalibration: localizationCalibration,
          localizationCalibrationAvailable: localizationCalibrationAvailable,
          ln150Ready: ln150Ready,
          ln150Status: ln150Status,
          preferTotalStation: preferTotalStation,
          showRelativeMap: showRelativeMap,
          onLnCommand: _sendLnCommand,
          onTotalStationChanged: _setTotalStationPreference,
          onMapModeChanged: _setMapMode,
          onRefreshMap: _refreshLiveMap,
          onCalibrateLocalization: () => _sendBridge(
            localizationCalibration == 'sampling'
                ? RosMessages.calibrateLocalization()
                : RosMessages.prepareLocalizationCalibration(),
          ),
          printerStatus: centerPrinterLabel,
          printerStatusData: printerStatus,
          onPrinterChanged: _setNamedPrinterActive,
          onPrinterEnabledChanged: _setNamedPrinterEnabled,
          onPrinterCommand: _sendPrinterCommand,
          onPrinterRawCommand: _sendPrinterRawCommand,
          linearSpeed: linearSpeed,
          angularSpeed: angularSpeed,
          currentLinearVelocity: currentLinearVelocity,
          currentAngularVelocity: currentAngularVelocity,
          onLinearSpeedChanged: (value) => setState(() => linearSpeed = value),
          onAngularSpeedChanged: (value) =>
              setState(() => angularSpeed = value),
          onDriveCommand: _sendDriveCommand,
          missionReady: missionReady,
          onStartMission: () =>
              _controlMission(lineRunning ? 'cancel' : 'start'),
          onAddDevice: _openAddDeviceSheet,
          onConnect: _connectActiveDevice,
          onOpenMap: () => setState(() => homeModule = 1),
          onOpenControl: () => setState(
            () => homeControlOverlayVisible = !homeControlOverlayVisible,
          ),
          controlOverlayVisible: homeControlOverlayVisible,
          onToggleControlOverlay: () => setState(
            () => homeControlOverlayVisible = !homeControlOverlayVisible,
          ),
          onOpenDrawingEditor: _openDrawingEditor,
          onOpenDevices: () => setState(() => homeModule = 3),
          onOpenTasks: () => setState(() => tabIndex = 1),
          onOpenMonitor: () => setState(() => tabIndex = 2),
          emergencyStopped: emergencyStopped,
          missionStage: missionStage,
          missionError: missionError,
        );
    }
  }

  Future<Uint8List?> _fetchDrawingSourceImage(String fileName) async {
    if (fileName.isEmpty) return null;
    final client = HttpClient()..connectionTimeout = const Duration(seconds: 5);
    try {
      final uri = Uri.parse(
        'http://${activeDevice.ip}:${activeDevice.port}/api/drawings/'
        '${Uri.encodeComponent(fileName)}/source-image',
      );
      final response = await (await client.getUrl(uri))
          .close()
          .timeout(const Duration(seconds: 12));
      if (response.statusCode != HttpStatus.ok) {
        await response.drain<void>().timeout(const Duration(seconds: 15));
        return null;
      }
      final bytes = <int>[];
      await for (final chunk in response.timeout(const Duration(seconds: 30))) {
        bytes.addAll(chunk);
        if (bytes.length > 10 * 1024 * 1024) return null;
      }
      return bytes.isEmpty ? null : Uint8List.fromList(bytes);
    } catch (_) {
      return null;
    } finally {
      client.close(force: true);
    }
  }

  Future<void> _openAgentSheet({
    Map<String, dynamic>? drawingSelection,
    Future<void> Function(String fileName)? onDrawingApplied,
  }) async {
    final sheetConnection = _connectionTicket;
    var agentPreviewPaths = const <Map<String, dynamic>>[];
    // Keep the AI drawing preview and the executable route result separate.
    // The route result is generated from the displayed AI candidate, never
    // inherited from the home map.
    var agentRoutePaths = const <Map<String, dynamic>>[];
    var agentMapView = 'drawing';
    final routePreviewRequest = ValueNotifier<int>(0);
    var agentPreviewContext = const <String, dynamic>{};
    Uint8List? agentSourceImageBytes;
    var agentSourceImageFileName = '';
    var agentSourceImageAnalysis = const <String, dynamic>{};
    var agentSourceImageLoading = false;
    var showSourceImageOverlay = false;
    var sourceImageLoadGeneration = 0;
    Map<String, dynamic>? agentDrawingSelection = drawingSelection == null
        ? null
        : Map<String, dynamic>.from(drawingSelection);
    await showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      useSafeArea: true,
      backgroundColor: Colors.white,
      constraints: const BoxConstraints(maxWidth: double.infinity),
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(16)),
      ),
      builder: (context) => StatefulBuilder(
        builder: (context, setSheetState) {
          final media = MediaQuery.of(context);
          final keyboardHeight = media.viewInsets.bottom;
          final sheetHeight = agentSheetHeight(
            media.size.height,
            keyboardHeight,
          );
          return AnimatedPadding(
            duration: const Duration(milliseconds: 180),
            curve: Curves.easeOut,
            padding: EdgeInsets.only(bottom: keyboardHeight),
            child: SizedBox(
              width: double.infinity,
              height: sheetHeight,
              child: Column(
                children: [
                  SizedBox(
                    height: 38,
                    child: Stack(
                      children: [
                        Align(
                          alignment: Alignment.topCenter,
                          child: Container(
                            width: 36,
                            height: 4,
                            margin: const EdgeInsets.only(top: 8),
                            decoration: BoxDecoration(
                              color: const Color(0xff334155),
                              borderRadius: BorderRadius.circular(999),
                            ),
                          ),
                        ),
                        Positioned(
                          top: 0,
                          right: 6,
                          child: IconButton(
                            tooltip: '关闭助手',
                            onPressed: () => Navigator.pop(context),
                            visualDensity: VisualDensity.compact,
                            constraints: const BoxConstraints.tightFor(
                              width: 36,
                              height: 36,
                            ),
                            icon: const Icon(Icons.close_rounded, size: 22),
                          ),
                        ),
                      ],
                    ),
                  ),
                  Expanded(
                    child: LayoutBuilder(
                      builder: (context, constraints) {
                        final wide = MediaQuery.sizeOf(context).width >= 840;
                        final agent = _AgentPage(
                          device: activeDevice,
                          bridgeConnected: bridgeState == BridgeState.connected,
                          apiReady: aiCadReady,
                          drawingImportActivity: drawingImportActivity,
                          previewMode: AppConstants.layoutPreviewMode,
                          agentMotionNotifier: agentMotionNotifier,
                          onStopAgentMotion: _stopAgentMotion,
                          clientId: controlClientId,
                          printerStatus: printerStatus,
                          onPrinterSprayChanged: (printerName, spraying) {
                            _setNamedPrinterActive(printerName, spraying);
                            setSheetState(() {});
                          },
                          onPreviewPathsChanged: (paths) {
                            setSheetState(() {
                              if (agentPreviewContainsMotionPath(paths)) {
                                agentRoutePaths = List.unmodifiable(paths);
                              } else {
                                agentPreviewPaths = List.unmodifiable(paths);
                              }
                            });
                          },
                          onRoutePathsChanged: (paths) {
                            setSheetState(
                              () => agentRoutePaths = List.unmodifiable(paths),
                            );
                          },
                          routePreviewRequest: routePreviewRequest,
                          onPreviewContextChanged: (value) {
                            final previousVariant =
                                agentPreviewContext['variant_id']?.toString();
                            final nextVariant = value?['variant_id']
                                ?.toString();
                            final nextContext = value == null
                                ? const <String, dynamic>{}
                                : Map<String, dynamic>.from(value);
                            final nextSourceFile =
                                nextContext['source_file_name']?.toString() ??
                                '';
                            final sourceFormat =
                                nextContext['source_format']?.toString() ?? '';
                            final rawAnalysis = nextContext['cad_analysis'];
                            final nextAnalysis = rawAnalysis is Map
                                ? Map<String, dynamic>.from(rawAnalysis)
                                : const <String, dynamic>{};
                            final hasReviewImage =
                                sourceFormat == 'image' &&
                                nextSourceFile.isNotEmpty &&
                                nextAnalysis['source_image_available'] == true;
                            final shouldLoadSource =
                                hasReviewImage &&
                                nextSourceFile != agentSourceImageFileName;
                            setSheetState(() {
                              agentPreviewContext = nextContext;
                              agentSourceImageAnalysis = nextAnalysis;
                              if (!hasReviewImage) {
                                sourceImageLoadGeneration++;
                                agentSourceImageFileName = '';
                                agentSourceImageBytes = null;
                                agentSourceImageLoading = false;
                                showSourceImageOverlay = false;
                              } else if (shouldLoadSource) {
                                agentSourceImageFileName = nextSourceFile;
                                agentSourceImageBytes = null;
                                agentSourceImageLoading = true;
                                showSourceImageOverlay = false;
                              }
                              final selectedVariant =
                                  agentDrawingSelection?['variant_id']
                                      ?.toString();
                              final activeVariant =
                                  agentPreviewContext['variant_id']?.toString();
                              // A polling/detail refresh may temporarily omit
                              // preview context. Keep the explicit selection in
                              // that case; clear it only for a confirmed switch
                              // to a different candidate.
                              if (selectedVariant?.isNotEmpty == true &&
                                  activeVariant?.isNotEmpty == true &&
                                  selectedVariant != activeVariant) {
                                agentDrawingSelection = null;
                              }
                            });
                            if (shouldLoadSource) {
                              final generation = ++sourceImageLoadGeneration;
                              unawaited(() async {
                                final bytes = await _fetchDrawingSourceImage(
                                  nextSourceFile,
                                );
                                if (!context.mounted ||
                                    generation != sourceImageLoadGeneration ||
                                    nextSourceFile !=
                                        agentSourceImageFileName) {
                                  return;
                                }
                                setSheetState(() {
                                  agentSourceImageBytes = bytes;
                                  agentSourceImageLoading = false;
                                });
                              }());
                            }
                            if (agentMapView == 'route' &&
                                nextVariant != null &&
                                nextVariant.isNotEmpty &&
                                nextVariant != previousVariant) {
                              routePreviewRequest.value++;
                            }
                          },
                          onDrawingSelectionChanged: (value) {
                            setSheetState(() {
                              agentDrawingSelection = value == null
                                  ? null
                                  : Map<String, dynamic>.from(value);
                            });
                          },
                          onImportImageDrawing: () =>
                              _importImageDrawing(createAgentProject: true),
                          onImportCad: () =>
                              _importCadDrawing(createAgentProject: true),
                          preferredCadFileName: pendingAgentCadFileName,
                          projectActivationRequest: agentProjectActivation,
                          onPreferredCadConsumed: () {
                            if (pendingAgentCadFileName == null || !mounted) {
                              return;
                            }
                            setState(() => pendingAgentCadFileName = null);
                          },
                          onOpenDrawingEditor: _openDrawingEditor,
                          drawingSelection: agentDrawingSelection,
                          onDrawingApplied: onDrawingApplied,
                          onDrawingSaved: (file) async {
                            if (!_isCurrentConnection(sheetConnection)) return;
                            setState(() {
                              if (!missionFiles.contains(file))
                                missionFiles.add(file);
                            });
                          },
                          onUseSavedDrawing: (file) async {
                            if (!_isCurrentConnection(sheetConnection)) return;
                            await _selectMissionFile(file);
                            if (!mounted ||
                                missionFile != file ||
                                !context.mounted)
                              return;
                            Navigator.of(context).pop();
                            setState(() => tabIndex = 1);
                          },
                        );
                        if (!wide) return agent;
                        final usesTotalStation =
                            localizationSource == 'ln150_imu' && ln150Ready;
                        final relativePlanning = !usesTotalStation;
                        final planningGrid =
                            usesTotalStation && gridMap.isNotEmpty
                            ? gridMap
                            : <String, dynamic>{
                                'width': 20,
                                'height': 20,
                                'resolution': 0.5,
                                'origin_x': -5.0,
                                'origin_y': -5.0,
                                'frame_id': usesTotalStation
                                    ? 'map'
                                    : 'relative_map',
                              };
                        final planningPose = usesTotalStation
                            ? robotPose
                            : const <String, dynamic>{
                                'x': 0.0,
                                'y': 0.0,
                                'theta': 0.0,
                                'frame_id': 'relative_map',
                              };
                        final viewingRoute = agentMapView == 'route';
                        final visiblePaths = viewingRoute
                            ? agentRoutePaths
                            : agentPreviewPaths;
                        final hasSourceImageReview =
                            !viewingRoute &&
                            agentSourceImageFileName.isNotEmpty &&
                            (agentSourceImageLoading ||
                                agentSourceImageBytes != null);
                        final showExecutionLayers = viewingRoute;
                        final drawingPathCount = visiblePaths
                            .where(
                              (path) => previewPathRole(path) == 'printing',
                            )
                            .length;
                        final transitionPathCount = visiblePaths
                            .where(
                              (path) => previewPathRole(path) == 'transition',
                            )
                            .length;
                        final referencePathCount = visiblePaths
                            .where(
                              (path) => previewPathRole(path) == 'reference',
                            )
                            .length;
                        final planningMap = _Panel(
                          expandChild: true,
                          title: viewingRoute
                              ? usesTotalStation
                                    ? '查看路径 · 全站仪定位'
                                    : '查看路径 · 相对定位'
                              : usesTotalStation
                              ? 'AI 图纸预览 · 全站仪定位'
                              : 'AI 图纸预览 · 相对定位',
                          trailing: Row(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              DropdownButtonHideUnderline(
                                child: DropdownButton<String>(
                                  value: agentMapView,
                                  icon: const Icon(
                                    Icons.keyboard_arrow_down_rounded,
                                    size: 19,
                                  ),
                                  isDense: true,
                                  borderRadius: BorderRadius.circular(8),
                                  style: const TextStyle(
                                    color: Color(0xff1e293b),
                                    fontSize: 13,
                                    fontWeight: FontWeight.w700,
                                  ),
                                  items: const [
                                    DropdownMenuItem<String>(
                                      value: 'drawing',
                                      child: Text('AI 图纸预览'),
                                    ),
                                    DropdownMenuItem<String>(
                                      value: 'route',
                                      child: Text('查看路径'),
                                    ),
                                  ],
                                  onChanged: (value) {
                                    if (value != null) {
                                      setSheetState(() => agentMapView = value);
                                      if (value == 'route') {
                                        routePreviewRequest.value++;
                                      }
                                    }
                                  },
                                ),
                              ),
                              const SizedBox(width: 8),
                              _StatusChip(
                                text: relativePlanning ? '车头为坐标原点' : '全局坐标系',
                                color: relativePlanning
                                    ? const Color(0xff2563eb)
                                    : const Color(0xff16a66a),
                              ),
                              const SizedBox(width: 6),
                              _StatusChip(
                                text: visiblePaths.isEmpty
                                    ? '暂无正式图纸'
                                    : viewingRoute
                                    ? '${visiblePaths.length} 段路径'
                                    : '$drawingPathCount 段划线路径',
                                color: visiblePaths.isEmpty
                                    ? const Color(0xff64748b)
                                    : const Color(0xff16a66a),
                              ),
                              if (hasSourceImageReview) ...[
                                const SizedBox(width: 4),
                                agentSourceImageLoading
                                    ? const SizedBox.square(
                                        dimension: 32,
                                        child: Padding(
                                          padding: EdgeInsets.all(8),
                                          child: CircularProgressIndicator(
                                            strokeWidth: 2,
                                          ),
                                        ),
                                      )
                                    : IconButton(
                                        tooltip: showSourceImageOverlay
                                            ? '返回可编辑图纸'
                                            : '原图叠加复核',
                                        isSelected: showSourceImageOverlay,
                                        onPressed: agentSourceImageBytes == null
                                            ? null
                                            : () => setSheetState(
                                                () => showSourceImageOverlay =
                                                    !showSourceImageOverlay,
                                              ),
                                        icon: Icon(
                                          showSourceImageOverlay
                                              ? Icons.layers_rounded
                                              : Icons.layers_outlined,
                                          size: 20,
                                        ),
                                      ),
                              ],
                              IconButton(
                                tooltip: viewingRoute ? '清除查看路径' : '清除图纸预览',
                                onPressed: visiblePaths.isEmpty
                                    ? null
                                    : () => setSheetState(() {
                                        if (viewingRoute) {
                                          agentRoutePaths = const [];
                                        } else {
                                          agentPreviewPaths = const [];
                                        }
                                      }),
                                icon: const Icon(
                                  Icons.clear_all_rounded,
                                  size: 20,
                                ),
                              ),
                            ],
                          ),
                          child: Column(
                            children: [
                              if (viewingRoute && visiblePaths.isNotEmpty)
                                Align(
                                  alignment: Alignment.centerLeft,
                                  child: Padding(
                                    padding: const EdgeInsets.fromLTRB(
                                      12,
                                      2,
                                      12,
                                      6,
                                    ),
                                    child: Text(
                                      '当前施工路径：划线 $drawingPathCount 段 · '
                                      '转场 $transitionPathCount 段'
                                      '${referencePathCount > 0 ? ' · 参考 $referencePathCount 段' : ''}',
                                      style: const TextStyle(
                                        fontSize: 11,
                                        color: Color(0xff475569),
                                        fontWeight: FontWeight.w700,
                                      ),
                                    ),
                                  ),
                                ),
                              Expanded(
                                child: Stack(
                                  children: [
                                    Positioned.fill(
                                      child:
                                          showSourceImageOverlay &&
                                              !viewingRoute &&
                                              agentSourceImageBytes != null
                                          ? _ImageVectorReviewView(
                                              imageBytes:
                                                  agentSourceImageBytes!,
                                              paths: visiblePaths,
                                              analysis:
                                                  agentSourceImageAnalysis,
                                            )
                                          : _EngineeringMapView(
                                              lineRunning: false,
                                              gridMap: planningGrid,
                                              plannedPaths: visiblePaths,
                                              pathAnnotations: viewingRoute
                                                  ? pathAnnotations
                                                  : const [],
                                              robotPose: planningPose,
                                              poseTrace: viewingRoute
                                                  ? poseTrace
                                                  : const [],
                                              showLivePose:
                                                  viewingRoute &&
                                                  (usesTotalStation ||
                                                      relativePlanning),
                                              relativeMode: relativePlanning,
                                              showExecutionLayers:
                                                  showExecutionLayers,
                                              previewContext: viewingRoute
                                                  ? const {}
                                                  : agentPreviewContext,
                                              drawingSelection: viewingRoute
                                                  ? null
                                                  : agentDrawingSelection,
                                              onDrawingSelectionChanged:
                                                  viewingRoute
                                                  ? null
                                                  : (value) {
                                                      setSheetState(() {
                                                        agentDrawingSelection =
                                                            value == null
                                                            ? null
                                                            : Map<
                                                                String,
                                                                dynamic
                                                              >.from(value);
                                                      });
                                                    },
                                            ),
                                    ),
                                    if (visiblePaths.isEmpty)
                                      const Positioned.fill(
                                        child: IgnorePointer(
                                          child: Center(
                                            child: _AgentPreviewWaitingState(),
                                          ),
                                        ),
                                      ),
                                  ],
                                ),
                              ),
                            ],
                          ),
                        );
                        return Row(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: [
                            Expanded(flex: 44, child: agent),
                            const VerticalDivider(width: 1),
                            Expanded(flex: 56, child: planningMap),
                          ],
                        );
                      },
                    ),
                  ),
                ],
              ),
            ),
          );
        },
      ),
    );
    routePreviewRequest.dispose();
  }

  void _setTotalStationPreference(bool enabled) {
    if (enabled && !ln150Ready) {
      setState(() {
        preferTotalStation = false;
        showRelativeMap = false;
        connectionMessage = '未检测到全站仪，继续使用实时地图';
      });
      ScaffoldMessenger.of(context)
          .showSnackBar(const SnackBar(content: Text('未检测到全站仪，已保持实时地图模式')));
      return;
    }
    setState(() {
      preferTotalStation = enabled;
      // LN150 publishes the engineering/global map frame. Do not
      // automatically subtract the current rover origin here: the mission
      // page renders the same drawing in the original map frame, and the
      // implicit conversion made identical geometry appear shifted between
      // the home and mission pages. Relative view remains an explicit map
      // display choice through _setMapMode.
      showRelativeMap = false;
      connectionMessage = enabled ? '已选择全站仪工程坐标' : '已选择实时地图';
    });
  }

  void _setMapMode(bool relative) {
    if (relative && !(ln150Ready && localizationSource == 'ln150_imu')) {
      setState(() => showRelativeMap = false);
      ScaffoldMessenger.of(context)
          .showSnackBar(const SnackBar(content: Text('相对地图需要全站仪定位数据，已保持实时地图')));
      return;
    }
    setState(() => showRelativeMap = relative);
  }

  void _refreshLivePosition() {
    final x = (realtimePose['x'] as num?)?.toDouble() ?? 0;
    final y = (realtimePose['y'] as num?)?.toDouble() ?? 0;
    setState(() {
      liveMapOriginX = x;
      liveMapOriginY = y;
      liveMapTrace = const [
        <double>[0, 0],
      ];
    });
    ScaffoldMessenger.of(context)
        .showSnackBar(const SnackBar(content: Text('已清除轨迹，并将当前位置设置为原点')));
  }

  /// 打开“添加设备”弹窗，保存后切换到新设备并尝试连接。
  Future<void> _openAddDeviceSheet() async {
    final device = await showModalBottomSheet<RoverDevice>(
      context: context,
      isScrollControlled: true,
      backgroundColor: const Color(0xff0f172a),
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(28)),
      ),
      builder: (context) => const _AddDeviceSheet(),
    );

    if (device == null || !mounted) return;
    setState(() {
      for (var index = 0; index < devices.length; index++) {
        devices[index] = devices[index].withConnected(false);
      }
      devices.add(device.withConnected(false));
      selectedDeviceIndex = devices.length - 1;
      connectionMessage = '已添加并连接 ${device.name}';
      tabIndex = 0;
      homeModule = 3;
    });
    unawaited(_persistDevices());
    unawaited(_connectActiveDevice());
  }

  Future<Map<String, dynamic>> _networkRequest(
    String path, {
    String method = 'GET',
    Map<String, dynamic>? body,
    bool requireReady = true,
  }) async {
    if (AppConstants.layoutPreviewMode) {
      throw StateError('布局预览模式不会发送网络请求');
    }
    if (!activeDevice.isConfigured) {
      throw StateError('请先添加并连接小车');
    }
    if (requireReady && !carApiReady) {
      throw StateError('小车 HTTP API 尚未就绪，请先重新连接小车');
    }
    return BackendClient('http://${activeDevice.ip}:${activeDevice.port}')
        .request(
          path,
          method: method,
          body: body,
          timeout: const Duration(seconds: 25),
        );
  }

  void _adoptWifiAddress(String ip) {
    final normalized = ip.trim();
    if (devices.isEmpty ||
        normalized.isEmpty ||
        normalized == activeDevice.ip) {
      return;
    }
    final index = selectedDeviceIndex.clamp(0, devices.length - 1);
    final device = devices[index];
    setState(() {
      devices[index] = RoverDevice(
        name: device.name,
        ip: normalized,
        port: device.port,
        domainId: device.domainId,
        type: device.type,
        connected: false,
        deviceId: device.deviceId,
      );
      connectionMessage = '已自动更新小车网络地址';
    });
    unawaited(_persistDevices());
  }

  /// Discover the same rover after it changes networks, without asking the
  /// operator to inspect a router or type a new IP address.
  Future<Map<String, dynamic>> _discoverRover(String ssid) async {
    if (kIsWeb) {
      return {'ok': true, 'ip_address': Uri.base.host};
    }
    if (AppConstants.layoutPreviewMode) {
      return {'ok': false, 'error_code': 'discovery_unavailable'};
    }
    final socket = await RawDatagramSocket.bind(InternetAddress.anyIPv4, 0);
    StreamSubscription<RawSocketEvent>? subscription;
    try {
      socket.broadcastEnabled = true;
      final request = jsonEncode({
        'type': 'dashes_discover',
        if (devices.isNotEmpty && activeDevice.deviceId.isNotEmpty)
          'device_id': activeDevice.deviceId,
      });
      final bytes = utf8.encode(request);
      final candidate = Completer<Map<String, dynamic>?>();
      subscription = socket.listen((event) {
        if (event != RawSocketEvent.read || candidate.isCompleted) return;
        Datagram? datagram;
        while ((datagram = socket.receive()) != null) {
          final packet = datagram!;
          try {
            final value = jsonDecode(utf8.decode(packet.data));
            if (value is! Map || value['type'] != 'dashes_rover') continue;
            final found = Map<String, dynamic>.from(value);
            final expected = devices.isEmpty ? '' : activeDevice.deviceId;
            final foundId = found['device_id']?.toString() ?? '';
            if (foundId.isEmpty ||
                (expected.isNotEmpty && foundId != expected)) {
              continue;
            }
            found['_source_address'] = packet.address.address;
            candidate.complete(found);
            return;
          } catch (_) {
            continue;
          }
        }
      });
      // Send more than once because some access points drop the first broadcast
      // while a phone is finishing its own Wi-Fi transition.
      for (var attempt = 0; attempt < 3; attempt++) {
        socket.send(bytes, InternetAddress('255.255.255.255'), 8765);
        if (attempt < 2) {
          await Future<void>.delayed(const Duration(milliseconds: 350));
        }
      }
      final found = await candidate.future.timeout(
        const Duration(seconds: 8),
        onTimeout: () => null,
      );
      if (found != null) {
        try {
          if (!mounted) {
            return {'ok': false, 'error_code': 'discovery_cancelled'};
          }
          final foundId = found['device_id']?.toString() ?? '';
          final advertisedIp = found['address']?.toString().trim() ?? '';
          final sourceIp = found['_source_address']?.toString() ?? '';
          final ip = sourceIp.isNotEmpty
              ? sourceIp
              : advertisedIp.isNotEmpty && advertisedIp != '127.0.0.1'
              ? advertisedIp
              : '';
          if (ip.isEmpty) {
            return {'ok': false, 'error_code': 'discovery_unavailable'};
          }
          final port =
              (found['http_port'] as num?)?.toInt() ??
              (devices.isEmpty ? 8000 : activeDevice.port);
          if (devices.isEmpty) {
            setState(() {
              devices.add(
                RoverDevice(
                  name: found['name']?.toString().trim().isNotEmpty == true
                      ? found['name'].toString()
                      : 'Dashes 小车',
                  ip: ip,
                  port: port,
                  domainId: 0,
                  type: 'FastAPI Backend',
                  connected: false,
                  deviceId: foundId,
                ),
              );
              selectedDeviceIndex = 0;
              connectionMessage = '已自动发现 Dashes 小车';
            });
            unawaited(_persistDevices());
          } else {
            _adoptWifiAddress(ip);
            final index = selectedDeviceIndex.clamp(0, devices.length - 1);
            final device = devices[index];
            setState(() {
              devices[index] = RoverDevice(
                name: device.name,
                ip: ip,
                port: port,
                domainId: device.domainId,
                type: device.type,
                connected: false,
                deviceId: foundId,
              );
            });
            unawaited(_persistDevices());
          }
          try {
            final health = await _networkRequest(
              '/health',
              requireReady: false,
            );
            if (health['ok'] != true) {
              return {
                'ok': false,
                'error_code': 'backend_not_restored',
                'message': '已找到小车，但小车后端尚未恢复。',
              };
            }
          } catch (_) {
            return {
              'ok': false,
              'error_code': 'backend_not_restored',
              'message': '已找到小车，但小车后端尚未恢复。',
            };
          }
          return {'ok': true, 'ip_address': ip, 'device_id': foundId};
        } catch (_) {
          return {
            'ok': false,
            'error_code': 'backend_not_restored',
            'message': '已找到小车，但小车后端尚未恢复。',
          };
        }
      }
      String? currentWifi;
      if (ssid.trim().isNotEmpty) {
        try {
          currentWifi = await _platform.invokeMethod<String>(
            'current_wifi_ssid',
          );
        } catch (_) {
          // Wi-Fi permission or platform support is optional; discovery remains usable.
        }
      }
      final phoneNotOnTargetWifi = currentWifi != null && currentWifi != ssid;
      return {
        'ok': false,
        'error_code': phoneNotOnTargetWifi
            ? 'phone_not_on_target_wifi'
            : 'rover_not_found',
        'message': phoneNotOnTargetWifi ? '手机尚未连接目标 Wi-Fi。' : '同一网络中暂未发现小车。',
        'ssid': ssid,
      };
    } finally {
      await subscription?.cancel();
      socket.close();
    }
  }

  Future<void> _autoDiscoverDevice() async {
    if (kIsWeb) {
      await _connectActiveDevice();
      return;
    }
    if (!mounted || AppConstants.layoutPreviewMode) return;
    setState(() => connectionMessage = '正在自动查找同一网络中的小车');
    final result = await _discoverRover('');
    if (!mounted) return;
    if (result['ok'] == true) {
      await _connectActiveDevice();
      return;
    }
    final errorCode = result['error_code']?.toString();
    setState(() {
      connectionMessage = switch (errorCode) {
        'phone_not_on_target_wifi' => '请让手机连接小车所在的 Wi-Fi，App 随后会自动找到小车',
        'backend_not_restored' => '已找到小车，但小车服务尚未恢复，请稍候重试',
        _ => '暂时没有发现小车，请确认手机和小车连接了同一个 Wi-Fi',
      };
    });
  }

  Future<void> _openWifiProvisionSheet() async {
    if (!activeDevice.isConfigured) {
      ScaffoldMessenger.of(context)
          .showSnackBar(const SnackBar(content: Text('请先添加小车并连接到初始热点')));
      return;
    }
    await showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      backgroundColor: const Color(0xfff8fafc),
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(14)),
      ),
      builder: (context) => _WifiProvisionSheet(
        device: activeDevice,
        onStatus: () => _networkRequest('/api/network/status'),
        onScan: () => _networkRequest('/api/network/wifi'),
        onConnect:
            ({
              required String ssid,
              required String password,
              required bool hidden,
            }) => _networkRequest(
              '/api/network/wifi',
              method: 'POST',
              body: {'ssid': ssid, 'password': password, 'hidden': hidden},
            ),
        onConnectSaved: (ssid) => _networkRequest(
          '/api/network/wifi/connect-saved',
          method: 'POST',
          body: {'ssid': ssid},
        ),
        onVerify: (ssid) => _networkRequest(
          '/api/network/wifi/verify?ssid=${Uri.encodeQueryComponent(ssid)}',
          requireReady: false,
        ),
        onAddressChanged: _adoptWifiAddress,
        onReconnect: () => unawaited(_connectActiveDevice()),
        onDiscover: _discoverRover,
        onDisconnect: (ssid) => _networkRequest(
          '/api/network/wifi/disconnect',
          method: 'POST',
          body: {'ssid': ssid},
        ),
        onForget: (ssid) => _networkRequest(
          '/api/network/wifi/forget',
          method: 'POST',
          body: {'ssid': ssid},
        ),
      ),
    );
  }

  /// 将指定设备设为当前设备，然后重新连接。
  void _connectDevice(int selectedIndex) {
    setState(() {
      selectedDeviceIndex = selectedIndex;
      for (var index = 0; index < devices.length; index++) {
        final device = devices[index];
        devices[index] = device.withConnected(false);
      }
      connectionMessage = '已切换到 ${devices[selectedIndex].name}';
    });
    unawaited(_persistDevices());
    unawaited(_connectActiveDevice());
  }

  Future<void> _deleteDevice(int index) async {
    if (index < 0 || index >= devices.length) return;
    final device = devices[index];
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('删除设备'),
        content: Text('确认删除“${device.name}”？此操作只删除 App 中的连接配置。'),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('取消'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            style: FilledButton.styleFrom(
              backgroundColor: const Color(0xffdc2626),
            ),
            child: const Text('删除'),
          ),
        ],
      ),
    );
    if (confirmed != true || !mounted) return;

    final deletingSelected = index == selectedDeviceIndex;
    if (deletingSelected) await _disconnectBridge();
    if (!mounted || index >= devices.length) return;
    setState(() {
      devices.removeAt(index);
      if (devices.isEmpty) {
        selectedDeviceIndex = 0;
        bridgeState = BridgeState.disconnected;
        connectionMessage = '尚未配置小车，请先添加设备';
      } else if (index < selectedDeviceIndex) {
        selectedDeviceIndex--;
        connectionMessage = '已删除 ${device.name}';
      } else if (deletingSelected) {
        selectedDeviceIndex = index.clamp(0, devices.length - 1);
        connectionMessage = '已删除 ${device.name}，请选择是否连接当前设备';
      } else {
        connectionMessage = '已删除 ${device.name}';
      }
      _addLog('device deleted ${device.name}');
    });
    unawaited(_persistDevices());
  }

  /// 验证小车端的 HTTP API。WebSocket 能握手不代表 `/api/*` 已经可用，
  /// 因此真实操作前必须先通过同一端口的健康检查。
  Future<bool> _probeCarApi({
    bool logResult = false,
    int? expectedGeneration,
  }) async {
    if (expectedGeneration != null &&
        expectedGeneration != connectionGeneration) {
      return false;
    }
    if (AppConstants.layoutPreviewMode || !activeDevice.isConfigured) {
      return false;
    }
    // Opening Android's document picker backgrounds the Flutter activity.
    // Do not turn that activity transition into a false vehicle disconnect.
    if (appInBackground && expectedGeneration == null) return carApiReady;
    final ticket = _connectionTicket;
    if (!apiProbeRequests.begin(ticket)) return carApiReady;
    try {
      final decoded = await BackendClient(ticket.baseUrl)
          .request('/health', timeout: const Duration(seconds: 4));
      if (!_isCurrentConnection(ticket)) return false;
      final healthy = decoded['ok'] == true;
      final probeProtected =
          drawingImportInProgress ||
          (apiProbeGraceUntil?.isAfter(DateTime.now()) ?? false);
      if (!healthy && probeProtected) {
        if (logResult) {
          _addLog('car HTTP API probe deferred during CAD import recovery');
        }
        return carApiReady;
      }
      apiProbeFailureCount = healthy ? 0 : apiProbeFailureCount + 1;
      final confirmedUnavailable =
          !healthy &&
          (expectedGeneration != null ||
              !carApiReady ||
              apiProbeFailureCount >= 2);
      if (confirmedUnavailable &&
          bridgeState == BridgeState.connected &&
          carApiReady) {
        _sendBridge(RosMessages.cmdVel(0, 0));
      }
      setState(() {
        if (healthy) {
          backendApiReady = true;
          carApiReady = true;
        } else if (confirmedUnavailable) {
          backendApiReady = false;
          carApiReady = false;
        }
        carApiError = healthy
            ? ''
            : confirmedUnavailable
            ? '健康检查失败：响应不是有效的小车 API'
            : '小车 API 短暂未响应，正在复核连接';
        if (confirmedUnavailable && bridgeState == BridgeState.connected) {
          connectionMessage = '小车 HTTP API 不可用';
        } else if (healthy &&
            bridgeState == BridgeState.connected &&
            (connectionMessage == '小车 HTTP API 不可用' ||
                connectionMessage.contains('正在复核连接'))) {
          connectionMessage = '已连接 ${activeDevice.name}，API 已就绪';
        } else if (!healthy &&
            !confirmedUnavailable &&
            bridgeState == BridgeState.connected) {
          connectionMessage = '已连接 ${activeDevice.name}，正在复核连接';
        }
      });
      if (logResult) {
        _addLog(
          healthy ? 'car HTTP API ready' : 'car HTTP API rejected health check',
        );
      }
      return healthy;
    } catch (error) {
      if (!_isCurrentConnection(ticket)) return false;
      final probeProtected =
          drawingImportInProgress ||
          (apiProbeGraceUntil?.isAfter(DateTime.now()) ?? false);
      if (probeProtected) {
        if (logResult) {
          _addLog('car HTTP API probe deferred during CAD import recovery');
        }
        return carApiReady;
      }
      apiProbeFailureCount++;
      final confirmedUnavailable =
          expectedGeneration != null ||
          !carApiReady ||
          apiProbeFailureCount >= 2;
      if (mounted) {
        if (confirmedUnavailable &&
            bridgeState == BridgeState.connected &&
            carApiReady) {
          _sendBridge(RosMessages.cmdVel(0, 0));
        }
        setState(() {
          if (confirmedUnavailable) {
            backendApiReady = false;
            carApiReady = false;
          }
          carApiError = confirmedUnavailable
              ? '无法访问小车 HTTP API：$error'
              : '小车 API 短暂未响应，正在复核连接';
          if (confirmedUnavailable && bridgeState == BridgeState.connected) {
            connectionMessage = '小车 HTTP API 不可用';
          } else if (bridgeState == BridgeState.connected) {
            connectionMessage = '已连接 ${activeDevice.name}，正在复核连接';
          }
        });
        if (logResult) _addLog('car HTTP API unavailable: $error');
      }
      return false;
    } finally {
      apiProbeRequests.finish(ticket);
    }
  }

  /// 关闭旧连接，然后连接当前设备的 WebSocket Bridge。
  /// WebSocket 和 HTTP `/health` 都成功后，才把设备标记为可操作。
  Future<void> _connectActiveDevice() async {
    if (AppConstants.layoutPreviewMode) {
      _enableLayoutPreview();
      if (mounted) setState(() {});
      return;
    }
    final generation = ++connectionGeneration;
    missionCommandTimeout?.cancel();
    pendingMissionRequestId = null;
    pendingMissionAction = null;
    lastBridgeStatusAt = null;
    final ticket = _connectionTicket;
    final device = activeDevice;
    apiProbeFailureCount = 0;
    reconnectSuppressed = false;
    reconnectTimer?.cancel();
    reconnectTimer = null;
    if (!activeDevice.isConfigured) {
      setState(() {
        bridgeState = BridgeState.disconnected;
        backendApiReady = false;
        carApiReady = false;
        carApiError = '尚未配置小车 HTTP API';
        _setActiveDeviceConnected(false);
        connectionMessage = 'Please add and configure a real vehicle first';
        _addLog('connect blocked: no configured device');
      });
      return;
    }
    if (bridgeState == BridgeState.connected && carApiReady && socket != null) {
      _sendBridge(RosMessages.cmdVel(0, 0));
    }
    final previousSubscription = socketSub;
    final previousSocket = socket;
    socketSub = null;
    socket = null;
    carApiReady = false;
    backendApiReady = false;
    controlReady = false;
    controlGranted = false;
    telemetryApiOnline = false;
    missionFilesLoading = false;
    missionPlanStartInProgress = false;
    missionExpectedPlanGeneration = 0;
    missionPrepared = false;
    missionPreparedGeneration = 0;
    missionPreparedFile = '';
    missionStage = 'idle';
    lineRunning = false;
    controlHeartbeat?.cancel();
    apiHealthPoll?.cancel();
    emergencyStopTimeout?.cancel();
    emergencyReleaseTimeout?.cancel();
    _lnTrackFollowUpTimer?.cancel();
    await previousSubscription?.cancel();
    await previousSocket?.close().timeout(
      const Duration(seconds: 2),
      onTimeout: () => null,
    );
    if (!_isCurrentConnection(ticket)) return;
    setState(() {
      bridgeState = BridgeState.connecting;
      backendApiReady = false;
      carApiReady = false;
      carApiError = '正在检查小车 HTTP API…';
      liveMapOriginX = null;
      liveMapOriginY = null;
      liveMapTrace = const [
        <double>[0, 0],
      ];
      _setActiveDeviceConnected(false);
      connectionMessage = '正在连接 ${activeDevice.bridgeUrl}';
      _addLog('connect ${activeDevice.bridgeUrl}');
    });

    try {
      final ws = await WebSocket.connect(device.bridgeUrl)
          .timeout(const Duration(seconds: 4));
      if (!mounted || !_isCurrentConnection(ticket)) {
        await ws.close();
        return;
      }
      socket = ws;
      final subscription = ws.listen(
        (data) {
          if (_isCurrentConnection(ticket) && identical(socket, ws))
            _handleBridgeMessage(data);
        },
        onDone: () {
          if (!mounted ||
              !_isCurrentConnection(ticket) ||
              !identical(socket, ws)) {
            return;
          }
          connectionGeneration++;
          carApiReady = false;
          backendApiReady = false;
          controlHeartbeat?.cancel();
          apiHealthPoll?.cancel();
          emergencyStopTimeout?.cancel();
          emergencyReleaseTimeout?.cancel();
          setState(() {
            bridgeState = BridgeState.disconnected;
            carApiError = 'WebSocket Bridge 已断开';
            telemetryApiOnline = false;
            _setActiveDeviceConnected(false);
            backendOnline = false;
            rosAvailable = false;
            controlReady = false;
            currentLinearVelocity = 0.0;
            currentAngularVelocity = 0.0;
            controlGranted = false;
            lineRunning = false;
            emergencyStopInProgress = false;
            emergencyReleaseInProgress = false;
            releaseEmergencyAfterControlClaim = false;
            agentMotionActive = false;
            agentMotionRemainingMs = 0;
            agentMotionNotifier.value = -1;
            connectionMessage = 'Bridge 已断开';
            _addLog('bridge closed');
          });
          _scheduleReconnect('Bridge 已断开');
        },
        onError: (error) {
          if (!mounted ||
              !_isCurrentConnection(ticket) ||
              !identical(socket, ws)) {
            return;
          }
          connectionGeneration++;
          carApiReady = false;
          backendApiReady = false;
          controlHeartbeat?.cancel();
          apiHealthPoll?.cancel();
          emergencyStopTimeout?.cancel();
          emergencyReleaseTimeout?.cancel();
          setState(() {
            bridgeState = BridgeState.failed;
            carApiError = 'WebSocket Bridge 出错：$error';
            telemetryApiOnline = false;
            _setActiveDeviceConnected(false);
            backendOnline = false;
            rosAvailable = false;
            controlReady = false;
            currentLinearVelocity = 0.0;
            currentAngularVelocity = 0.0;
            controlGranted = false;
            lineRunning = false;
            emergencyStopInProgress = false;
            emergencyReleaseInProgress = false;
            releaseEmergencyAfterControlClaim = false;
            agentMotionActive = false;
            agentMotionRemainingMs = 0;
            agentMotionNotifier.value = -1;
            connectionMessage = 'Bridge 错误：$error';
            _addLog('error $error');
          });
          _scheduleReconnect('Bridge 连接出错');
        },
      );
      socketSub = subscription;
      final apiReady = await _probeCarApi(
        logResult: true,
        expectedGeneration: generation,
      );
      if (!mounted || !_isCurrentConnection(ticket)) {
        await subscription.cancel();
        await ws.close();
        return;
      }
      if (!apiReady) {
        await subscription.cancel();
        await ws.close();
        if (!_isCurrentConnection(ticket)) return;
        apiHealthPoll?.cancel();
        emergencyStopTimeout?.cancel();
        emergencyReleaseTimeout?.cancel();
        if (!_isCurrentConnection(ticket)) return;
        socket = null;
        socketSub = null;
        setState(() {
          bridgeState = BridgeState.failed;
          _setActiveDeviceConnected(false);
          emergencyStopInProgress = false;
          emergencyReleaseInProgress = false;
          releaseEmergencyAfterControlClaim = false;
          agentMotionActive = false;
          agentMotionRemainingMs = 0;
          agentMotionNotifier.value = -1;
          connectionMessage = 'WebSocket 已连接，但小车 HTTP API 未就绪';
          _addLog(carApiError);
        });
        _scheduleReconnect('小车 HTTP API 未就绪');
        return;
      }
      setState(() {
        bridgeState = BridgeState.connected;
        apiProbeFailureCount = 0;
        reconnectAttempt = 0;
        _setActiveDeviceConnected(true);
        connectionMessage = '已连接 ${activeDevice.name}，API 已就绪';
        _addLog('connected');
      });
      _subscribeCoreTopics();
      _sendBridge(RosMessages.claimControl());
      controlHeartbeat?.cancel();
      controlHeartbeat = Timer.periodic(const Duration(seconds: 1), (_) {
        _sendBridge(RosMessages.controlHeartbeat());
      });
      _startTelemetryPolling();
      apiHealthPoll?.cancel();
      apiHealthPoll = Timer.periodic(const Duration(seconds: 10), (_) {
        if (bridgeState == BridgeState.connected) {
          unawaited(_probeCarApi());
        }
      });
      unawaited(_loadMissionFiles());
    } catch (error) {
      if (!mounted || !_isCurrentConnection(ticket)) return;
      apiHealthPoll?.cancel();
      emergencyStopTimeout?.cancel();
      emergencyReleaseTimeout?.cancel();
      setState(() {
        bridgeState = BridgeState.failed;
        carApiReady = false;
        carApiError = '连接失败：$error';
        _setActiveDeviceConnected(false);
        emergencyStopInProgress = false;
        emergencyReleaseInProgress = false;
        releaseEmergencyAfterControlClaim = false;
        agentMotionActive = false;
        agentMotionRemainingMs = 0;
        agentMotionNotifier.value = -1;
        connectionMessage = '连接失败：请确认小车端 Bridge 已启动';
        _addLog('connect failed $error');
      });
      _scheduleReconnect('连接失败');
    }
  }

  /// 网络短暂中断时自动恢复连接；指数退避避免持续占用小车端口。
  void _scheduleReconnect(String reason) {
    if (!mounted ||
        reconnectSuppressed ||
        AppConstants.layoutPreviewMode ||
        !activeDevice.isConfigured ||
        reconnectTimer != null) {
      return;
    }
    reconnectAttempt++;
    final seconds = math.min(30, math.pow(2, reconnectAttempt).toInt());
    setState(() {
      connectionMessage = '$reason，$seconds 秒后自动重连';
      _addLog('reconnect scheduled in ${seconds}s');
    });
    reconnectTimer = Timer(Duration(seconds: seconds), () {
      reconnectTimer = null;
      if (mounted && !reconnectSuppressed) {
        unawaited(() async {
          await _discoverRover('');
          if (mounted && !reconnectSuppressed) await _connectActiveDevice();
        }());
      }
    });
  }

  void _startTelemetryPolling() {
    telemetryPoll ??= Timer.periodic(const Duration(seconds: 2), (_) {
      unawaited(_pollTelemetryContract());
    });
    unawaited(_pollTelemetryContract());
  }

  Future<void> _pollTelemetryContract() async {
    if (!mounted ||
        AppConstants.layoutPreviewMode ||
        !carApiReady ||
        !activeDevice.isConfigured) {
      return;
    }
    if (appInBackground) return;
    if (tabIndex != 2 &&
        lastBridgeStatusAt != null &&
        DateTime.now().difference(lastBridgeStatusAt!).inSeconds < 4)
      return;
    final ticket = _connectionTicket;
    if (!telemetryRequests.begin(ticket)) return;
    final stopwatch = Stopwatch()..start();
    try {
      final payload = await BackendClient(ticket.baseUrl)
          .request('/api/telemetry', timeout: const Duration(seconds: 3));
      stopwatch.stop();
      if (!_isCurrentConnection(ticket) || !carApiReady) return;
      final telemetry = _asStringMap(payload['telemetry']);
      if (telemetry.isEmpty) return;
      final runtime = _asStringMap(telemetry['runtime']);
      final drive = _asStringMap(telemetry['drive']);
      final localization = _asStringMap(telemetry['localization']);
      final energy = _asStringMap(telemetry['energy']);
      final printerEnvelope = _asStringMap(payload['printer']);
      final printers = _asStringMap(printerEnvelope['printers']);
      final center = _asStringMap(printers['printer_center']);
      if (!mounted) return;
      setState(() {
        telemetryContract = telemetry;
        telemetryApiOnline = true;
        telemetryApiError = '';
        telemetryRequestLatencyMs = stopwatch.elapsedMilliseconds;
        backendOnline = runtime['online'] == true;
        rosAvailable = runtime['ros_available'] == true;
        controlReady = runtime['control_ready'] == true;
        telemetryAgeMs = (runtime['telemetry_age_ms'] as num?)?.toInt();
        driveDeviceConnected = drive['device_connected'] == true;
        motorDriverReady = drive['driver_ready'] == true;
        driveTransport = drive['transport']?.toString() ?? driveTransport;
        driveDevicePath = drive['device_path']?.toString() ?? driveDevicePath;
        wheelSpeeds = _asStringMap(drive['wheel_speeds']);
        motorStatus = _asStringMap(drive['motor_status']);
        linearVelocity = (drive['linear_velocity'] as num?)?.toDouble();
        localizationValid = localization['valid'] == true;
        localizationSource =
            localization['source']?.toString() ?? localizationSource;
        localizationAccuracyMm = (localization['accuracy_mm'] as num?)
            ?.toDouble();
        robotPose = retainJsonSnapshot(
          robotPose,
          _asStringMap(localization['pose']),
        );
        odometry = _asStringMap(localization['odometry']);
        battery = (energy['battery_percent'] as num?)?.toInt();
        if (center.isNotEmpty) {
          printerReady =
              center['connected'] == true && center['online'] == true;
          final lifecycle =
              center['lifecycle']?.toString() ??
              center['spray_state']?.toString() ??
              'idle';
          printerStatus = {
            ...printerStatus,
            'printer_center': {
              ...center,
              'is_online': center['online'] == true,
              'spray_state': lifecycle,
              'spraying': center['spraying'] == true || lifecycle == 'spraying',
              'spray_error': center['error']?.toString() ?? '',
            },
          };
        } else {
          printerReady = false;
          printerStatus = {
            ...printerStatus,
            'printer_center': {
              'connected': false,
              'is_online': false,
              'spraying': false,
              'spray_state': 'disconnected',
              'spray_error': '喷码状态未上报',
            },
          };
        }
      });
    } catch (error) {
      if (_isCurrentConnection(ticket)) {
        stopwatch.stop();
        final message = '监控接口不可达：$error';
        if (telemetryApiOnline || telemetryApiError != message) {
          setState(() {
            telemetryApiOnline = false;
            telemetryApiError = message;
          });
        }
      }
    } finally {
      telemetryRequests.finish(ticket);
    }
  }

  Future<Map<String, dynamic>> _runMonitorDiagnosis() async {
    if (!activeDevice.isConfigured) {
      throw StateError('未配置小车地址，无法发起真实诊断');
    }
    if (!carApiReady) {
      throw StateError('小车 HTTP API 尚未就绪，请先重新连接小车');
    }
    final snapshot = <String, Object?>{
      'telemetry': telemetryContract,
      'app_link': {
        'telemetry_api_online': telemetryApiOnline,
        'telemetry_request_latency_ms': telemetryRequestLatencyMs,
        'control_websocket_connected': bridgeState == BridgeState.connected,
      },
      'observed_at': DateTime.now().toIso8601String(),
    };
    final client = HttpClient()..connectionTimeout = const Duration(seconds: 5);
    try {
      final request = await client.postUrl(
        Uri.parse(
          'http://${activeDevice.ip}:${activeDevice.port}/api/monitor/diagnose',
        ),
      );
      request.headers.contentType = ContentType.json;
      request.write(jsonEncode({'snapshot': snapshot}));
      final response = await request.close().timeout(
        const Duration(seconds: 20),
      );
      final body = jsonDecode(await BackendClient.readText(response));
      if (response.statusCode != 200 || body is! Map || body['ok'] != true) {
        final message = body is Map ? body['message']?.toString() : null;
        throw HttpException(message ?? '诊断接口返回 HTTP ${response.statusCode}');
      }
      return Map<String, dynamic>.from(body);
    } finally {
      client.close(force: true);
    }
  }

  Future<void> _loadMissionFiles() async {
    if (AppConstants.layoutPreviewMode) return;
    if (bridgeState != BridgeState.connected ||
        !carApiReady ||
        missionFilesLoading) {
      return;
    }
    setState(() => missionFilesLoading = true);
    final ticket = _connectionTicket;
    final client = HttpClient()..connectionTimeout = const Duration(seconds: 4);
    try {
      final request = await client.getUrl(
        Uri.parse(
          'http://${activeDevice.ip}:${activeDevice.port}/api/drawings',
        ),
      );
      final response = await request.close().timeout(
        const Duration(seconds: 8),
      );
      final decoded = jsonDecode(await BackendClient.readText(response));
      if (decoded is! Map || decoded['ok'] != true) return;
      final remoteFiles = ((decoded['files'] as List?) ?? const [])
          .map((item) => item.toString())
          .where((file) => file.endsWith('.json'));
      if (!_isCurrentConnection(ticket)) return;
      var selectedFile = missionFile;
      setState(() {
        const builtIn = [
          'test_pattern.json',
          'huanong_skeleton.json',
          'square_image.json',
        ];
        missionFiles
          ..clear()
          ..addAll({...builtIn, ...remoteFiles});
        if (!missionFiles.contains(missionFile)) {
          missionFile = missionFiles.first;
          selectedFile = missionFile;
        }
        connectionMessage = '已同步 ${missionFiles.length} 个任务图纸';
      });
      await _selectMissionFile(selectedFile);
    } catch (error) {
      if (_isCurrentConnection(ticket)) {
        setState(() => _addLog('drawing sync failed $error'));
      }
    } finally {
      client.close(force: true);
      if (mounted) {
        setState(() => missionFilesLoading = false);
      }
    }
  }

  Future<void> _deleteMissionFile(String fileName) async {
    if (AppConstants.layoutPreviewMode) {
      if (mounted) {
        setState(() => _addLog('preview blocked drawing delete $fileName'));
      }
      return;
    }
    if (!carApiReady) {
      _showControlWarning('小车 HTTP API 尚未就绪，请先连接小车');
      return;
    }
    const builtIn = {
      'test_pattern.json',
      'huanong_skeleton.json',
      'square_image.json',
    };
    if (builtIn.contains(fileName)) {
      return;
    }
    if (lineRunning && missionFile == fileName) {
      ScaffoldMessenger.of(context)
          .showSnackBar(const SnackBar(content: Text('任务正在执行，不能删除当前图纸')));
      return;
    }
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('删除图纸'),
        content: Text('确定删除 $fileName 吗？此操作无法撤销。'),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('取消'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            style: FilledButton.styleFrom(
              backgroundColor: const Color(0xffdc2626),
            ),
            child: const Text('删除'),
          ),
        ],
      ),
    );
    if (confirmed != true) return;
    final client = HttpClient()..connectionTimeout = const Duration(seconds: 4);
    try {
      final uri = Uri.parse(
        'http://${activeDevice.ip}:${activeDevice.port}/api/drawings/${Uri.encodeComponent(fileName)}',
      );
      final request = await client.deleteUrl(uri);
      final response = await request.close().timeout(
        const Duration(seconds: 8),
      );
      final decoded = jsonDecode(await BackendClient.readText(response));
      if (!mounted) return;
      if (decoded is Map && decoded['ok'] == true) {
        var nextFile = missionFile;
        setState(() {
          missionFiles.remove(fileName);
          if (missionFile == fileName) {
            missionFile = 'test_pattern.json';
            nextFile = missionFile;
          }
        });
        if (fileName == missionPreviewFile || fileName == nextFile) {
          await _selectMissionFile(nextFile);
        }
        if (!mounted) return;
        ScaffoldMessenger.of(context)
            .showSnackBar(const SnackBar(content: Text('图纸已删除')));
      } else {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(
              decoded is Map
                  ? decoded['message']?.toString() ?? '删除失败'
                  : '删除失败',
            ),
          ),
        );
      }
    } catch (_) {
      if (mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(const SnackBar(content: Text('删除失败，请检查后端连接')));
      }
    } finally {
      client.close(force: true);
    }
  }

  /// 主动断开 WebSocket，清理订阅并将界面设为离线。
  Future<void> _disconnectBridge() async {
    if (AppConstants.layoutPreviewMode) {
      if (mounted) {
        setState(() => _addLog('preview blocked disconnect request'));
      }
      return;
    }
    connectionGeneration++;
    _clearMissionRequest();
    final ticket = _connectionTicket;
    _sendBridge(RosMessages.cmdVel(0, 0));
    _sendBridge(RosMessages.releaseControl());
    reconnectSuppressed = true;
    reconnectAttempt = 0;
    controlHeartbeat?.cancel();
    apiHealthPoll?.cancel();
    reconnectTimer?.cancel();
    reconnectTimer = null;
    emergencyStopTimeout?.cancel();
    emergencyReleaseTimeout?.cancel();
    final previousSubscription = socketSub;
    final previousSocket = socket;
    socketSub = null;
    socket = null;
    carApiReady = false;
    backendApiReady = false;
    controlReady = false;
    await previousSubscription?.cancel();
    await previousSocket?.close().timeout(
      const Duration(seconds: 2),
      onTimeout: () => null,
    );
    if (!_isCurrentConnection(ticket)) return;
    setState(() {
      socket = null;
      socketSub = null;
      bridgeState = BridgeState.disconnected;
      carApiReady = false;
      carApiError = '已断开小车 HTTP API';
      telemetryApiOnline = false;
      _setActiveDeviceConnected(false);
      backendOnline = false;
      rosAvailable = false;
      controlReady = false;
      currentLinearVelocity = 0.0;
      currentAngularVelocity = 0.0;
      emergencyStopInProgress = false;
      emergencyReleaseInProgress = false;
      releaseEmergencyAfterControlClaim = false;
      lineRunning = false;
      agentMotionActive = false;
      agentMotionRemainingMs = 0;
      agentMotionNotifier.value = -1;
      controlGranted = false;
      connectionMessage = '已断开 Bridge';
      _addLog('disconnect');
    });
  }

  /// 处理后端推送的消息。
  ///
  /// 当前先写入通信日志。要展示真实电量、位姿和喷码状态，
  /// 需在此将 JSON 解析为遥测数据模型并更新界面。
  void _handleBridgeMessage(dynamic data) {
    if (!mounted) return;
    try {
      final decoded = data is String ? jsonDecode(data) : data;
      if (decoded is! Map) return;
      final envelope = Map<String, dynamic>.from(decoded);
      final operation = envelope['op']?.toString();
      if (operation == 'control_response') {
        final granted =
            envelope['ok'] == true &&
            envelope['owner']?.toString() == controlClientId;
        setState(() {
          controlOwner = envelope['owner']?.toString();
          controlGranted = granted;
          if (!controlGranted) connectionMessage = '控制权正被其他客户端占用';
        });
        if (granted && releaseEmergencyAfterControlClaim) {
          releaseEmergencyAfterControlClaim = false;
          // Give the backend one event-loop turn to commit the lease before
          // authorizing the safety-state transition.
          Future<void>.delayed(const Duration(milliseconds: 80), () {
            if (!mounted || bridgeState != BridgeState.connected) return;
            _sendBridge(RosMessages.emergencyStop(false));
            _startEmergencyReleaseTimeout();
          });
        }
        if (!granted && releaseEmergencyAfterControlClaim) {
          releaseEmergencyAfterControlClaim = false;
          emergencyReleaseInProgress = false;
          _showControlWarning(
            '取得控制权失败：${envelope['message']?.toString() ?? '控制权被其他客户端占用'}',
          );
        }
        return;
      }
      if (operation == 'emergency_stop_response') {
        final accepted = envelope['ok'] == true;
        final active = envelope['active'] != false;
        final wasRelease = emergencyReleaseInProgress;
        emergencyStopTimeout?.cancel();
        emergencyReleaseTimeout?.cancel();
        setState(() {
          emergencyStopInProgress = false;
          emergencyReleaseInProgress = false;
          if (accepted) {
            emergencyStopped = active;
          }
        });
        if (!accepted) {
          _showControlWarning(
            '${wasRelease ? '解除急停' : '急停'}失败：${envelope['message']?.toString() ?? '后端拒绝了请求'}',
          );
        }
        return;
      }
      if (operation == 'mission_response' &&
          envelope['request_id'] == pendingMissionRequestId &&
          pendingMissionRequestId != null &&
          envelope['ok'] != true) {
        setState(_clearMissionRequest);
      }
      if (operation == 'service_response' || operation == 'mission_response') {
        final service = envelope['service']?.toString() ?? '';
        final message = envelope['message']?.toString().trim() ?? '';
        if (envelope['ok'] == true) {
          if (service.contains('printer')) {
            _showControlNotice(message.isEmpty ? '喷码机指令已发送' : message);
          } else if (service.contains('/ln_driver/')) {
            _showControlNotice(message.isEmpty ? '全站仪指令已提交，等待设备回执' : message);
          } else if (service.contains('/localization/')) {
            _showControlNotice(message.isEmpty ? '定位设置已提交，请留意状态更新' : message);
          }
        } else {
          final prefix = service.contains('printer')
              ? '喷码机操作失败：'
              : service.contains('/ln_driver/')
              ? '全站仪操作失败：'
              : service.contains('/localization/')
              ? '定位设置失败：'
              : '';
          _showControlWarning('$prefix${message.isEmpty ? '后端操作失败' : message}');
        }
        return;
      }
      if (operation == 'printer_spray_response') {
        final message = envelope['message']?.toString().trim() ?? '';
        final printerName = envelope['printer_name']?.toString() ?? 'center';
        if (envelope['ok'] == true) {
          _showControlNotice(message.isEmpty ? '喷墨状态已更新' : message);
        } else {
          setState(() {
            printerSprayPending.remove(printerName);
            printerSprayTimeouts.remove(printerName)?.cancel();
            final key = 'printer_$printerName';
            final current = _asStringMap(printerStatus[key]);
            printerStatus = {
              ...printerStatus,
              key: {
                ...current,
                'spray_state': 'error',
                'spray_error': message.isEmpty ? '后端拒绝了请求' : message,
              },
            };
          });
          _showControlWarning(
            '喷墨操作失败：${message.isEmpty ? '后端拒绝了请求' : message}',
          );
        }
        return;
      }
      if (operation != null &&
          operation != 'status' &&
          operation != 'control_heartbeat_response') {
        return;
      }
      if (operation == 'control_heartbeat_response') {
        if (envelope['ok'] != true) {
          setState(() => controlGranted = false);
          _sendBridge(RosMessages.claimControl());
        }
        return;
      }
      final rawStatus = envelope['op'] == 'status' ? envelope['msg'] : envelope;
      if (rawStatus is! Map) return;
      final status = Map<String, dynamic>.from(rawStatus);
      lastBridgeStatusAt = DateTime.now();
      final parsedVehicleStatus = VehicleStatus.fromEnvelope(status);
      statusWatchdog?.cancel();
      statusWatchdog = Timer(const Duration(seconds: 8), () {
        if (!mounted) return;
        setState(() {
          backendOnline = false;
          rosAvailable = false;
          controlReady = false;
          currentLinearVelocity = 0.0;
          currentAngularVelocity = 0.0;
          agentMotionActive = false;
          agentMotionRemainingMs = 0;
          agentMotionNotifier.value = -1;
          _setActiveDeviceConnected(false);
          connectionMessage = '状态数据超时，控制已锁定';
        });
      });
      setState(() {
        _setActiveDeviceConnected(true);
        vehicleStatus = parsedVehicleStatus;
        rosAvailable = parsedVehicleStatus.rosAvailable;
        backendOnline = parsedVehicleStatus.online;
        if (!emergencyStopInProgress) {
          emergencyStopped = parsedVehicleStatus.emergencyStopped;
        }
        controlOwner = status['control_owner']?.toString();
        controlGranted = controlOwner == controlClientId;
        controlReady = parsedVehicleStatus.controlReady;
        agentMotionActive = status['agent_motion_active'] == true;
        agentMotionRemainingMs =
            (status['agent_motion_remaining_ms'] as num?)?.toInt() ?? 0;
        agentMotionNotifier.value = agentMotionActive
            ? agentMotionRemainingMs
            : -1;
        driveDeviceConnected = status['drive_device_connected'] == true;
        motorDriverReady = status['motor_driver_ready'] == true;
        driveTransport = status['drive_transport']?.toString() ?? 'socketcan';
        driveDevicePath = status['drive_device_path']?.toString() ?? 'can0';
        missionNodesReady = status['mission_nodes_ready'] == true;
        localizationValid = parsedVehicleStatus.localizationValid;
        localizationSource = parsedVehicleStatus.localizationSource;
        ln150Ready = status['ln150_ready'] == true;
        ln150Status = status['ln150_status']?.toString() ?? '';
        if (!ln150Ready && preferTotalStation) {
          preferTotalStation = false;
          showRelativeMap = false;
        }
        printerReady = status['printer_ready'] == true;
        linearVelocity = (status['linear_velocity'] as num?)?.toDouble();
        currentLinearVelocity = linearVelocity ?? 0.0;
        final imu = _asStringMap(status['imu']);
        final imuAngular = _asStringMap(imu['angular_velocity']);
        currentAngularVelocity =
            (imuAngular['z'] as num?)?.toDouble() ?? currentAngularVelocity;
        localizationAccuracyMm = (status['localization_accuracy_mm'] as num?)
            ?.toDouble();
        telemetryAgeMs = (status['telemetry_age_ms'] as num?)?.toInt();
        robotPose = retainJsonSnapshot(
          robotPose,
          _asStringMap(status['robot_pose']),
        );
        _appendLiveMapPoint();
        odometry = _asStringMap(status['odometry']);
        reflectorPosition = _asStringMap(status['reflector_position']);
        gridMap = retainJsonSnapshot(gridMap, _asStringMap(status['grid_map']));
        plannedPaths = retainJsonSnapshot(
          plannedPaths,
          _asMapList(status['planned_paths']),
        );
        pathAnnotations = retainJsonSnapshot(
          pathAnnotations,
          _asMapList(status['path_annotations']),
        );
        mapAgeMs = (status['map_age_ms'] as num?)?.toInt();
        pathsAgeMs = (status['paths_age_ms'] as num?)?.toInt();
        poseTrace = retainJsonSnapshot(
          poseTrace,
          _asPointList(status['pose_trace']),
        );
        final incomingPrinterStatus = _asStringMap(status['printer_status']);
        final completedPrinterRequests = <String>[];
        for (final entry in printerSprayPending.entries) {
          final key = 'printer_${entry.key}';
          final current = _asStringMap(incomingPrinterStatus[key]);
          final state = current['spray_state']?.toString() ?? '';
          final lifecycle = current['spray_state']?.toString() ?? '';
          final activeLifecycle =
              lifecycle == 'spraying' || lifecycle == 'triggered_unverified';
          final reachedTarget = entry.value
              ? current['spraying'] == true && activeLifecycle
              : current['spraying'] == false &&
                    lifecycle != 'starting' &&
                    lifecycle != 'stopping';
          if (reachedTarget || state == 'error' || state == 'disconnected') {
            completedPrinterRequests.add(entry.key);
          } else {
            incomingPrinterStatus[key] = {
              ...current,
              'spray_state': entry.value ? 'starting' : 'stopping',
            };
          }
        }
        for (final name in completedPrinterRequests) {
          printerSprayPending.remove(name);
          printerSprayTimeouts.remove(name)?.cancel();
        }
        printerStatus = incomingPrinterStatus;
        obstacleDistances = _asStringMap(status['obstacle_distances']);
        obstacleAgeMs = (status['obstacle_age_ms'] as num?)?.toInt();
        wheelSpeeds = _asStringMap(status['wheel_speeds']);
        motorStatus = _asStringMap(status['motor_status']);
        battery = (status['battery'] as num?)?.toInt();
        localizationCalibration =
            status['localization_calibration']?.toString() ?? 'idle';
        localizationCalibrationAvailable =
            status['localization_calibration_available'] == true;
        final center = _asStringMap(printerStatus['printer_center']);
        if (center['enabled'] is bool) {
          printerEnabled = center['enabled'] as bool;
        }
        final incomingMission = MissionStatus.fromStatus(status);
        final incomingMissionStage = incomingMission.stage;
        if (pendingMissionRequestId != null &&
            incomingMission.fileName == pendingMissionFile) {
          final reached = switch (pendingMissionAction) {
            'start' ||
            'resume' => incomingMission.active && !incomingMission.paused,
            'pause' => incomingMission.paused,
            'cancel' => incomingMission.stage == 'cancelled',
            _ => false,
          };
          if (reached || incomingMission.stage == 'failed')
            _clearMissionRequest();
        }
        final incomingMissionFile = incomingMission.fileName;
        final incomingGenerationIsCurrent = missionStatusIsCurrentGeneration(
          expectedGeneration: missionExpectedPlanGeneration,
          actualGeneration: incomingMission.planGeneration,
        );
        if (incomingGenerationIsCurrent) {
          missionStage = incomingMissionStage;
          missionRuntimeFile = incomingMissionFile;
          missionPaused = incomingMission.paused;
          missionCurrentId = incomingMission.currentSegment;
          missionCompleted = incomingMission.completedSegments;
          missionTotal = incomingMission.totalSegments;
          missionError = incomingMission.error;
          missionPlanGeneration = incomingMission.planGeneration;
          missionPrepared = incomingMission.prepared;
          missionPreparedFile = incomingMission.preparedFile;
          missionPreparedGeneration = incomingMission.preparedGeneration;
          lineRunning = incomingMission.active;
        }
        if (incomingGenerationIsCurrent &&
            incomingMissionFile.isNotEmpty &&
            incomingMission.active) {
          missionFile = incomingMissionFile;
          if (!missionFiles.contains(incomingMissionFile)) {
            missionFiles.add(incomingMissionFile);
          }
          // The active backend mission is authoritative. Do not let a stale
          // manually loaded preview hide its planned route on Home or Tasks.
          missionPreviewFile = null;
          missionPreviewPaths = const [];
        }
        // Routine telemetry is not an operator event; avoid rebuilding logs.
      });
    } catch (error) {
      setState(() => _addLog('invalid bridge message: $error'));
    }
  }

  Map<String, dynamic> _asStringMap(Object? value) {
    return value is Map ? Map<String, dynamic>.from(value) : const {};
  }

  List<Map<String, dynamic>> _asMapList(Object? value) {
    if (value is! List) return const [];
    return value.whereType<Map>().map(Map<String, dynamic>.from).toList();
  }

  List<List<double>> _asPointList(Object? value) {
    if (value is! List) return const [];
    return value
        .whereType<List>()
        .where(
          (point) => point.length >= 2 && point[0] is num && point[1] is num,
        )
        .map(
          (point) => [
            (point[0] as num).toDouble(),
            (point[1] as num).toDouble(),
          ],
        )
        .toList();
  }

  /// 连接成功后订阅 [AppConstants.coreTopics] 中的所有话题。
  void _subscribeCoreTopics() {
    for (final topic in AppConstants.coreTopics) {
      _sendBridge(RosMessages.subscribe(topic));
    }
  }

  /// 将线速度和角速度转成 `/cmd_vel` 指令。
  void _sendDriveCommand(double linear, double angular) {
    if (mounted) {
      setState(() {
        currentLinearVelocity = linear;
        currentAngularVelocity = angular;
      });
    }
    if (AppConstants.layoutPreviewMode) {
      setState(() => _addLog('preview blocked drive $linear $angular'));
      return;
    }
    if ((linear != 0 || angular != 0) && !controlGranted) {
      _showControlWarning('当前 App 尚未取得小车控制权');
      return;
    }
    if (emergencyStopped && (linear != 0 || angular != 0)) {
      _showControlWarning('急停已锁定，请确认安全后再解除');
      return;
    }
    if ((linear != 0 || angular != 0) && !controlReady) {
      _showControlWarning('CAN 接口或电机驱动尚未就绪');
      return;
    }
    // Keep the operator-facing signs all the way to ROS2:
    // linear.x > 0 is forward and angular.z > 0 is left.
    // The xline_ws3 driver already uses this standard convention, so do not
    // invert here. AI motion uses the same convention in the backend.
    _sendBridge(RosMessages.cmdVel(linear, angular));
  }

  void _stopAgentMotion() {
    if (AppConstants.layoutPreviewMode) {
      setState(() {
        agentMotionActive = false;
        agentMotionRemainingMs = 0;
        agentMotionNotifier.value = -1;
        _addLog('preview blocked stop agent motion');
      });
      return;
    }
    _sendBridge(RosMessages.stopAgentMotion());
    setState(() {
      agentMotionActive = false;
      agentMotionRemainingMs = 0;
      agentMotionNotifier.value = -1;
      _addLog('operator stopped AI motion');
    });
  }

  void _showControlWarning(String message) {
    final now = DateTime.now();
    if (lastControlWarningAt != null &&
        now.difference(lastControlWarningAt!) < const Duration(seconds: 2)) {
      return;
    }
    lastControlWarningAt = now;
    final messenger = ScaffoldMessenger.of(context);
    messenger.hideCurrentSnackBar();
    messenger.showSnackBar(
      SnackBar(content: Text(message), duration: const Duration(seconds: 2)),
    );
  }

  /// 调用喷码机指令，[action] 例如 `start_print` 或 `stop_print`。
  void _sendPrinterCommand(String printerName, String action) {
    if (bridgeState != BridgeState.connected || !carApiReady) {
      _showControlWarning('小车 API 尚未就绪，无法发送喷码机指令');
      return;
    }
    _showControlNotice(action == 'test_print' ? '正在发送喷码测试指令…' : '正在发送喷码机指令…');
    _sendBridge(RosMessages.printerCommand(action, printerName: printerName));
  }

  void _showControlNotice(String message) {
    final messenger = ScaffoldMessenger.of(context);
    messenger.hideCurrentSnackBar();
    messenger.showSnackBar(
      SnackBar(content: Text(message), duration: const Duration(seconds: 2)),
    );
  }

  void _setNamedPrinterActive(String printerName, bool active) {
    if (bridgeState != BridgeState.connected || !carApiReady) {
      _showControlWarning('小车 API 尚未就绪，无法切换喷墨');
      return;
    }
    setState(() {
      printerSprayPending[printerName] = active;
      final key = 'printer_$printerName';
      final current = _asStringMap(printerStatus[key]);
      printerStatus = {
        ...printerStatus,
        key: {
          ...current,
          'spray_state': active ? 'starting' : 'stopping',
          'spray_error': '',
        },
      };
    });
    printerSprayTimeouts.remove(printerName)?.cancel();
    printerSprayTimeouts[printerName] = Timer(const Duration(seconds: 30), () {
      if (!mounted || printerSprayPending[printerName] != active) return;
      setState(() {
        printerSprayPending.remove(printerName);
        printerSprayTimeouts.remove(printerName);
        final key = 'printer_$printerName';
        final current = _asStringMap(printerStatus[key]);
        printerStatus = {
          ...printerStatus,
          key: {
            ...current,
            'spraying': false,
            'spray_state': 'error',
            'spray_error': active ? '喷墨开启超时，请重试' : '喷墨停止超时，请重试',
          },
        };
      });
      if (active && bridgeState == BridgeState.connected) {
        _sendBridge(RosMessages.printerSpray(false, printerName: printerName));
      }
      _showControlWarning(active ? '喷墨开启超时，已发送停止保护' : '喷墨停止超时');
    });
    _sendBridge(RosMessages.printerSpray(active, printerName: printerName));
  }

  void _setNamedPrinterEnabled(String printerName, bool enabled) {
    _sendBridge(RosMessages.printerEnabled(enabled, printerName: printerName));
  }

  void _sendPrinterRawCommand(String printerName, String jsonData) {
    _sendBridge(
      RosMessages.printerRawCommand(jsonData, printerName: printerName),
    );
  }

  Timer? _lnTrackFollowUpTimer;

  /// 发送 LN150 命令类型，其数字含义须与小车端定义一致。
  /// 小车端 driver 初始化（type=1）成功后不会自动进入跟踪，必须再发
  /// type=2 才会开始持续上报反射片位置；这里在初始化成功后延迟补发
  /// 一次自动跟踪，避免用户只看到"未就绪/等待回执"。
  void _sendLnCommand(int commandType) {
    _sendBridge(RosMessages.lnCommand(commandType));
    if (commandType == 1) {
      _lnTrackFollowUpTimer?.cancel();
      _lnTrackFollowUpTimer = Timer(const Duration(seconds: 2), () {
        if (!mounted || bridgeState != BridgeState.connected) return;
        _sendBridge(RosMessages.lnCommand(2));
        _addLog('ln150: init acked, follow-up auto-track sent');
      });
    }
  }

  /// 启动或停止划线任务，并联动喷码机与底盘停车。
  /// 离线时会直接拦截，不会修改任务状态。
  void _clearMissionRequest() {
    missionCommandTimeout?.cancel();
    pendingMissionRequestId = null;
    pendingMissionAction = null;
    pendingMissionFile = null;
  }

  void _submitMissionCommand(String action, String fileName) {
    if (bridgeState != BridgeState.connected || !carApiReady) return;
    if (pendingMissionRequestId != null && action != 'cancel') return;
    final ticket = _connectionTicket;
    final requestId = 'mission-${DateTime.now().microsecondsSinceEpoch}';
    setState(() {
      _clearMissionRequest();
      pendingMissionRequestId = requestId;
      pendingMissionAction = action;
      pendingMissionFile = fileName;
    });
    _sendBridge({
      ...RosMessages.missionAction(action, fileName: fileName),
      'request_id': requestId,
    });
    missionCommandTimeout = Timer(const Duration(seconds: 8), () async {
      if (!_isCurrentConnection(ticket) || pendingMissionRequestId != requestId)
        return;
      try {
        final status = await BackendClient(ticket.baseUrl)
            .request('/api/status');
        if (!_isCurrentConnection(ticket) ||
            pendingMissionRequestId != requestId)
          return;
        _handleBridgeMessage({'op': 'status', 'msg': status});
      } catch (_) {
        /* An unknown command result must not be automatically retried. */
      }
      if (_isCurrentConnection(ticket) && pendingMissionRequestId == requestId)
        _showControlWarning('任务请求结果尚未确认，请重新连接并核对任务状态后再操作');
    });
  }

  void _executePreparedMission(String selectedFile) {
    if (AppConstants.layoutPreviewMode) {
      setState(() => _addLog('preview blocked prepared mission start'));
      ScaffoldMessenger.of(context)
          .showSnackBar(const SnackBar(content: Text('布局预览模式不会启动真实任务')));
      return;
    }
    if (bridgeState != BridgeState.connected || !carApiReady) {
      setState(() {
        connectionMessage = '小车 API 未就绪，无法执行任务';
        _addLog('prepared mission blocked: car API offline');
      });
      ScaffoldMessenger.of(context)
          .showSnackBar(const SnackBar(content: Text('请先连接并确认小车 API 已就绪')));
      return;
    }
    if (!missionReady) {
      ScaffoldMessenger.of(context)
          .showSnackBar(const SnackBar(content: Text('定位或喷码设备尚未上报，任务暂不可执行')));
      return;
    }
    if (missionFile != selectedFile) {
      ScaffoldMessenger.of(context)
          .showSnackBar(const SnackBar(content: Text('当前图纸已切换，请重新确认执行')));
      return;
    }

    final preparedForSelectedDrawing = missionIsPreparedForDrawing(
      selectedFile: selectedFile,
      missionFile: missionRuntimeFile,
      stage: missionStage,
      totalSegments: missionTotal,
      prepared: missionPrepared,
      preparedFile: missionPreparedFile,
      planGeneration: missionPlanGeneration,
      preparedGeneration: missionPreparedGeneration,
    );
    if (!preparedForSelectedDrawing) {
      _controlMission('start');
      return;
    }
    _submitMissionCommand('start', selectedFile);
    ScaffoldMessenger.of(context)
        .showSnackBar(const SnackBar(content: Text('已提交启动请求，等待小车确认')));
  }

  Future<void> _controlMission(String action) async {
    if (AppConstants.layoutPreviewMode) {
      setState(() => _addLog('preview blocked mission $action'));
      ScaffoldMessenger.of(context)
          .showSnackBar(const SnackBar(content: Text('布局预览模式不会启动真实任务')));
      return;
    }
    if (bridgeState != BridgeState.connected || !carApiReady) {
      setState(() {
        connectionMessage = '小车 API 未就绪，无法执行任务';
        _addLog('mission blocked: car API offline');
      });
      ScaffoldMessenger.of(context)
          .showSnackBar(const SnackBar(content: Text('请先连接并确认小车 API 已就绪')));
      return;
    }
    if ((action == 'start' || action == 'resume') && !missionReady) {
      ScaffoldMessenger.of(context)
          .showSnackBar(const SnackBar(content: Text('定位或喷码设备尚未上报，任务暂不可执行')));
      return;
    }
    if (action == 'start') {
      if (missionPlanStartInProgress) return;
      final preparedForSelectedDrawing = missionIsPreparedForDrawing(
        selectedFile: missionFile,
        missionFile: missionRuntimeFile,
        stage: missionStage,
        totalSegments: missionTotal,
        prepared: missionPrepared,
        preparedFile: missionPreparedFile,
        planGeneration: missionPlanGeneration,
        preparedGeneration: missionPreparedGeneration,
      );
      if (preparedForSelectedDrawing) {
        _submitMissionCommand('start', missionFile);
        ScaffoldMessenger.of(context)
            .showSnackBar(const SnackBar(content: Text('已提交启动请求，等待小车确认')));
        return;
      }
      setState(() => missionPlanStartInProgress = true);
      final selectedFile = missionFile;
      final ticket = _connectionTicket;
      final operation = ++missionPlanOperation;
      ScaffoldMessenger.of(context)
          .showSnackBar(const SnackBar(content: Text('正在生成可执行路径，请稍候…')));
      try {
        final decoded = await BackendClient(ticket.baseUrl).request(
          '/api/agent/plan-preview',
          method: 'POST',
          body: {'file_name': selectedFile},
          timeout: const Duration(seconds: 15),
        );
        if (!_isCurrentConnection(ticket) ||
            operation != missionPlanOperation ||
            missionFile != selectedFile)
          return;
        if (decoded['ok'] != true)
          throw StateError(decoded['message']?.toString() ?? '路径规划请求失败');
        final expectedGeneration =
            (decoded['plan_generation'] as num?)?.toInt() ?? 0;
        if (mounted && expectedGeneration > 0) {
          setState(() {
            missionExpectedPlanGeneration = expectedGeneration;
            missionStage = 'planning_preview';
            missionRuntimeFile = selectedFile;
            missionPrepared = false;
            missionPreparedFile = '';
            missionPreparedGeneration = 0;
            missionTotal = 0;
            missionError = '';
          });
        }

        final deadline = DateTime.now().add(const Duration(seconds: 90));
        while (mounted && DateTime.now().isBefore(deadline)) {
          if (!_isCurrentConnection(ticket) ||
              operation != missionPlanOperation ||
              !carApiReady ||
              bridgeState != BridgeState.connected)
            return;
          if (missionFile != selectedFile) {
            throw StateError('当前图纸已切换，已取消原图纸的执行');
          }
          if (!missionStatusIsCurrentGeneration(
            expectedGeneration: expectedGeneration,
            actualGeneration: missionPlanGeneration,
          )) {
            await Future<void>.delayed(const Duration(milliseconds: 500));
            continue;
          }
          final selectedStage = missionStageForDrawing(
            selectedFile: selectedFile,
            missionFile: missionRuntimeFile,
            stage: missionStage,
          );
          if (selectedStage == 'ready' && missionTotal > 0) break;
          if (selectedStage == 'failed' || selectedStage == 'cancelled') {
            throw StateError(missionError.isEmpty ? '路径规划未完成' : missionError);
          }
          await Future<void>.delayed(const Duration(milliseconds: 500));
        }
        if (!_isCurrentConnection(ticket) ||
            operation != missionPlanOperation ||
            missionFile != selectedFile)
          return;
        if (!missionIsPreparedForDrawing(
          selectedFile: selectedFile,
          missionFile: missionRuntimeFile,
          stage: missionStage,
          totalSegments: missionTotal,
          prepared: missionPrepared,
          preparedFile: missionPreparedFile,
          planGeneration: missionPlanGeneration,
          preparedGeneration: missionPreparedGeneration,
        )) {
          throw TimeoutException('等待 ROS2 返回可执行路径超时');
        }
        if (!carApiReady ||
            bridgeState != BridgeState.connected ||
            !missionReady)
          throw StateError('设备执行条件已变化，请重新确认');
        if (expectedGeneration > 0 &&
            missionPlanGeneration != expectedGeneration)
          throw StateError('规划已更新，请重新确认执行');
        _submitMissionCommand('start', selectedFile);
        ScaffoldMessenger.of(context)
            .showSnackBar(const SnackBar(content: Text('已提交启动请求，等待小车确认')));
        return;
      } catch (error) {
        if (!_isCurrentConnection(ticket) || operation != missionPlanOperation)
          return;
        final message = error
            .toString()
            .replaceFirst('Bad state: ', '')
            .replaceFirst('TimeoutException: ', '');
        setState(() {
          connectionMessage = '任务规划失败：$message';
          _addLog('mission planning failed: $message');
        });
        ScaffoldMessenger.of(context)
            .showSnackBar(SnackBar(content: Text(message)));
        return;
      } finally {
        if (_isCurrentConnection(ticket) && operation == missionPlanOperation) {
          setState(() {
            missionPlanStartInProgress = false;
            missionExpectedPlanGeneration = 0;
          });
        }
      }
    }
    _submitMissionCommand(action, missionFile);
    if (action == 'pause' || action == 'cancel') {
      _sendDriveCommand(0, 0);
    }
  }

  Future<void> _confirmCancelMission() async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('取消当前任务'),
        content: const Text('小车将立即停车，当前任务进度会保留在历史状态中。'),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('继续任务'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            style: FilledButton.styleFrom(
              backgroundColor: const Color(0xffdc2626),
            ),
            child: const Text('取消并停车'),
          ),
        ],
      ),
    );
    if (confirmed == true) {
      _controlMission('cancel');
    }
  }

  Future<void> _confirmRetryMission() async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('重新规划并执行'),
        content: const Text(
          '当前任务将从第一个分段重新规划并执行，已完成的喷码段可能再次执行。请确认现场安全，并确认无需断点恢复。',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('取消'),
          ),
          FilledButton.icon(
            onPressed: () => Navigator.pop(context, true),
            icon: const Icon(Icons.restart_alt_rounded),
            label: const Text('确认重新执行'),
          ),
        ],
      ),
    );
    if (confirmed == true) {
      _controlMission('start');
    }
  }

  void _startEmergencyStopTimeout() {
    emergencyStopTimeout?.cancel();
    emergencyStopTimeout = Timer(const Duration(seconds: 5), () {
      if (!mounted || !emergencyStopInProgress) return;
      setState(() {
        emergencyStopInProgress = false;
        // Keep the UI locked until the operator explicitly verifies the car.
        emergencyStopped = true;
        connectionMessage = '急停请求超时，请检查小车状态';
      });
      _showControlWarning('未收到急停确认，小车已保持锁定，请检查监控或重新连接');
    });
  }

  void _startEmergencyReleaseTimeout() {
    emergencyReleaseTimeout?.cancel();
    emergencyReleaseTimeout = Timer(const Duration(seconds: 5), () {
      if (!mounted || !emergencyReleaseInProgress) return;
      setState(() => emergencyReleaseInProgress = false);
      _showControlWarning('未收到解除急停确认，请检查控制权和小车状态');
    });
  }

  Future<void> _toggleEmergencyStop() async {
    if (bridgeState != BridgeState.connected || !carApiReady) {
      _showControlWarning('小车 API 未就绪，无法操作急停');
      return;
    }
    if (emergencyStopInProgress || emergencyReleaseInProgress) return;
    if (!emergencyStopped) {
      if (emergencyStopInProgress) return;
      setState(() {
        emergencyStopInProgress = true;
        // Lock the UI immediately; the backend response remains authoritative.
        emergencyStopped = true;
      });
      _sendBridge(RosMessages.cmdVel(0, 0));
      _sendBridge(RosMessages.emergencyStop(true));
      _startEmergencyStopTimeout();
      return;
    }
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('解除急停'),
        content: const Text('请确认小车周围安全，解除后仍需重新下达运动指令。'),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('取消'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text('确认解除'),
          ),
        ],
      ),
    );
    if (confirmed != true) return;
    if (!controlGranted) {
      releaseEmergencyAfterControlClaim = true;
      emergencyReleaseInProgress = true;
      _sendBridge(RosMessages.claimControl());
      _startEmergencyReleaseTimeout();
      _showControlWarning('正在取得小车控制权，成功后将自动解除急停');
      return;
    }
    emergencyReleaseInProgress = true;
    _sendBridge(RosMessages.emergencyStop(false));
    _startEmergencyReleaseTimeout();
  }

  /// 所有 ROS Bridge 指令的统一发送入口。
  /// 只有 WebSocket 已连接时才真正发送，否则只记录拦截日志。
  void _sendBridge(Map<String, Object?> payload) {
    final text = jsonEncode({...payload, 'client_id': controlClientId});
    if (AppConstants.layoutPreviewMode) {
      setState(() => _addLog('preview blocked $text'));
      return;
    }
    if (bridgeState == BridgeState.connected && carApiReady && socket != null) {
      socket!.add(text);
      // Joystick commands are sent at a high rate. Logging each one rebuilds
      // the whole page and adds visible input latency; failures still arrive
      // through the bridge response and are logged by the receiver.
      final isDriveCommand =
          payload['op'] == 'control_heartbeat' ||
          (payload['op'] == 'publish' && payload['topic'] == '/tablet_cmd_vel');
      if (!isDriveCommand) {
        setState(() => _addLog('send $text'));
      }
    } else {
      setState(() => _addLog('blocked while offline $text'));
    }
  }

  /// 插入一条带时间的界面日志，最多保留 30 条。
  void _addLog(String line) {
    final time = TimeOfDay.now().format(context);
    bridgeLogs.insert(0, '$time  $line');
    if (bridgeLogs.length > 30) bridgeLogs.removeLast();
  }
}
