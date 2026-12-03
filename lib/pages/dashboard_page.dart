part of '../main.dart';

String connectionTargetName(RoverDevice device) =>
    device.name.trim().isEmpty ? '未命名小车' : device.name.trim();

String connectionTargetAddress(RoverDevice device) =>
    device.ip.trim().isEmpty ? '地址未配置' : '${device.ip.trim()}:${device.port}';

/// 首页概览：快捷入口、连接区、实时状态和当前任务。
/// 离线时隐藏所有遥测值，只显示连接引导。
class _DashboardPage extends StatelessWidget {
  const _DashboardPage({
    required this.device,
    required this.hasConfiguredDevice,
    required this.lineRunning,
    required this.bridgeState,
    required this.apiReady,
    required this.rosAvailable,
    required this.backendOnline,
    required this.controlGranted,
    required this.controlOwner,
    required this.controlReady,
    required this.driveDeviceConnected,
    required this.motorDriverReady,
    required this.driveTransport,
    required this.driveDevicePath,
    required this.linearVelocity,
    required this.localizationAccuracyMm,
    required this.telemetryAgeMs,
    required this.robotPose,
    required this.gridMap,
    required this.plannedPaths,
    required this.poseTrace,
    required this.obstacleDistances,
    required this.obstacleAgeMs,
    required this.wheelSpeeds,
    required this.motorStatus,
    required this.battery,
    required this.localizationReady,
    required this.localizationSource,
    required this.localizationCalibration,
    required this.localizationCalibrationAvailable,
    required this.ln150Ready,
    required this.ln150Status,
    required this.preferTotalStation,
    required this.showRelativeMap,
    required this.onLnCommand,
    required this.onTotalStationChanged,
    required this.onMapModeChanged,
    required this.onRefreshMap,
    required this.onCalibrateLocalization,
    required this.printerStatus,
    required this.printerStatusData,
    required this.onPrinterChanged,
    required this.onPrinterEnabledChanged,
    required this.onPrinterCommand,
    required this.onPrinterRawCommand,
    required this.linearSpeed,
    required this.angularSpeed,
    required this.currentLinearVelocity,
    required this.currentAngularVelocity,
    required this.onLinearSpeedChanged,
    required this.onAngularSpeedChanged,
    required this.onDriveCommand,
    required this.missionReady,
    required this.onStartMission,
    required this.onAddDevice,
    required this.onConnect,
    required this.onOpenMap,
    required this.onOpenControl,
    required this.controlOverlayVisible,
    required this.onToggleControlOverlay,
    required this.onOpenDrawingEditor,
    required this.onOpenDevices,
    required this.onOpenTasks,
    required this.onOpenMonitor,
    required this.emergencyStopped,
    required this.missionStage,
    required this.missionError,
  });

  final RoverDevice device;
  final bool hasConfiguredDevice;
  final bool lineRunning;
  final BridgeState bridgeState;
  final bool apiReady;
  final bool rosAvailable;
  final bool backendOnline;
  final bool controlGranted;
  final String? controlOwner;
  final bool controlReady;
  final bool driveDeviceConnected;
  final bool motorDriverReady;
  final String driveTransport;
  final String driveDevicePath;
  final double? linearVelocity;
  final double? localizationAccuracyMm;
  final int? telemetryAgeMs;
  final Map<String, dynamic> robotPose;
  final Map<String, dynamic> gridMap;
  final List<Map<String, dynamic>> plannedPaths;
  final List<List<double>> poseTrace;
  final Map<String, dynamic> obstacleDistances;
  final int? obstacleAgeMs;
  final Map<String, dynamic> wheelSpeeds;
  final Map<String, dynamic> motorStatus;
  final int? battery;
  final bool localizationReady;
  final String localizationSource;
  final String localizationCalibration;
  final bool localizationCalibrationAvailable;
  final bool ln150Ready;
  final String ln150Status;
  final bool preferTotalStation;
  final bool showRelativeMap;
  final ValueChanged<int> onLnCommand;
  final ValueChanged<bool> onTotalStationChanged;
  final ValueChanged<bool> onMapModeChanged;
  final VoidCallback onRefreshMap;
  final VoidCallback onCalibrateLocalization;
  final String printerStatus;
  final Map<String, dynamic> printerStatusData;
  final void Function(String printerName, bool active) onPrinterChanged;
  final void Function(String printerName, bool enabled) onPrinterEnabledChanged;
  final void Function(String printerName, String action) onPrinterCommand;
  final void Function(String printerName, String jsonData) onPrinterRawCommand;
  final double linearSpeed;
  final double angularSpeed;
  final double currentLinearVelocity;
  final double currentAngularVelocity;
  final ValueChanged<double> onLinearSpeedChanged;
  final ValueChanged<double> onAngularSpeedChanged;
  final void Function(double linear, double angular) onDriveCommand;
  final bool missionReady;
  final VoidCallback onStartMission;
  final VoidCallback onAddDevice;
  final VoidCallback onConnect;
  final VoidCallback onOpenMap;
  final VoidCallback onOpenControl;
  final bool controlOverlayVisible;
  final VoidCallback onToggleControlOverlay;
  final VoidCallback onOpenDrawingEditor;
  final VoidCallback onOpenDevices;
  final VoidCallback onOpenTasks;
  final VoidCallback onOpenMonitor;
  final bool emergencyStopped;
  final String missionStage;
  final String missionError;

  @override
  Widget build(BuildContext context) {
    if (bridgeState != BridgeState.connected || !apiReady) {
      return _buildLegacy(context);
    }

    return LayoutBuilder(
      builder: (context, constraints) {
        final controlWidth = math.min(260.0, constraints.maxWidth * 0.24);
        final controlHeight = math.min(300.0, constraints.maxHeight * 0.42);
        return Stack(
          key: const ValueKey('fullscreen-map-dashboard'),
          fit: StackFit.expand,
          children: [
            ColoredBox(
              color: const Color(0xfff1f5f9),
              child: _HomeMapViewport(
                rosAvailable: rosAvailable,
                pose: robotPose,
                gridMap: gridMap,
                plannedPaths: plannedPaths,
                poseTrace: poseTrace,
                lineRunning: lineRunning,
                height: constraints.maxHeight,
                onMapTap: controlReady ? onToggleControlOverlay : null,
              ),
            ),
            Positioned(
              top: 18,
              right: 6,
              child: Row(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.center,
                children: [
                  _TransparentOverlay(
                    padding: const EdgeInsets.all(2),
                    child: Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        _MapOverlayAction(
                          icon: Icons.gamepad_rounded,
                          label: '控制',
                          onPressed: controlReady
                              ? onToggleControlOverlay
                              : null,
                          selected: controlOverlayVisible,
                        ),
                        _MapOverlayAction(
                          icon: Icons.devices_other_rounded,
                          label: '设备',
                          onPressed: onOpenDevices,
                        ),
                        _MapOverlayAction(
                          icon: Icons.design_services_rounded,
                          label: '图纸编辑器',
                          onPressed: onOpenDrawingEditor,
                        ),
                      ],
                    ),
                  ),
                  const SizedBox(width: 8),
                  ConstrainedBox(
                    constraints: BoxConstraints(
                      maxWidth: math.min(440, constraints.maxWidth * .44),
                    ),
                    child: FittedBox(
                      alignment: Alignment.centerRight,
                      fit: BoxFit.scaleDown,
                      child: _HomeStatusBar(
                        bridgeState: bridgeState,
                        apiReady: apiReady,
                        lineRunning: lineRunning,
                        localizationReady: localizationReady,
                        localizationSource: localizationSource,
                        localizationCalibration: localizationCalibration,
                        ln150Ready: ln150Ready,
                        ln150Status: ln150Status,
                        printerStatus: printerStatusData,
                        battery: battery,
                        emergencyStopped: emergencyStopped,
                        missionStage: missionStage,
                        missionError: missionError,
                        onOpenDevices: onOpenDevices,
                        onOpenMap: onOpenMap,
                        onOpenControl: onOpenControl,
                        onOpenTasks: onOpenTasks,
                        onOpenMonitor: onOpenMonitor,
                      ),
                    ),
                  ),
                ],
              ),
            ),
            Positioned(
              top: 62,
              right: 64,
              child: _HomeMapLegend(pathCount: plannedPaths.length),
            ),
            if (controlOverlayVisible) ...[
              Positioned(
                top: 14,
                left: 4,
                child: _TransparentOverlay(
                  width: math.min(258.0, constraints.maxWidth - 28),
                  padding: const EdgeInsets.symmetric(
                    horizontal: 8,
                    vertical: 5,
                  ),
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      _CompactPrinterControl(
                        status: printerStatusData,
                        onSprayChanged: onPrinterChanged,
                      ),
                      const SizedBox(height: 4),
                      _CompactLocalizationControl(
                        localizationReady: localizationReady,
                        localizationSource: localizationSource,
                        localizationCalibration: localizationCalibration,
                        localizationCalibrationAvailable:
                            localizationCalibrationAvailable,
                        ln150Ready: ln150Ready,
                        ln150Status: ln150Status,
                        preferTotalStation: preferTotalStation,
                        onTotalStationChanged: onTotalStationChanged,
                        onCalibrateLocalization: onCalibrateLocalization,
                        onOpenSettings: () =>
                            _showLocalizationSettings(context),
                      ),
                    ],
                  ),
                ),
              ),
              Positioned(
                right: 14,
                bottom: 14,
                child: Stack(
                  children: [
                    _TransparentOverlay(
                      width: controlWidth,
                      height: controlHeight,
                      padding: const EdgeInsets.all(4),
                      child: _ControlPage(
                        linearSpeed: linearSpeed,
                        angularSpeed: angularSpeed,
                        currentLinearVelocity: currentLinearVelocity,
                        currentAngularVelocity: currentAngularVelocity,
                        onLinearSpeedChanged: onLinearSpeedChanged,
                        onAngularSpeedChanged: onAngularSpeedChanged,
                        onDriveCommand: onDriveCommand,
                        printerStatus: printerStatusData,
                        onPrinterChanged: onPrinterChanged,
                        fixedLayout: true,
                        showPrinterPanel: false,
                        translucent: true,
                        showTopic: false,
                        showHeader: false,
                        showSettings: true,
                        showQuickSpeed: false,
                        showSpeedPanel: false,
                      ),
                    ),
                    Positioned(
                      top: 2,
                      right: 2,
                      child: IconButton(
                        onPressed: onToggleControlOverlay,
                        tooltip: '关闭控制',
                        icon: const Icon(Icons.close_rounded, size: 16),
                        color: const Color(0xff475569),
                        visualDensity: VisualDensity.compact,
                        padding: EdgeInsets.zero,
                        constraints: const BoxConstraints.tightFor(
                          width: 28,
                          height: 28,
                        ),
                      ),
                    ),
                  ],
                ),
              ),
            ],
          ],
        );
      },
    );
  }

  Future<void> _showLocalizationSettings(BuildContext context) async {
    await showDialog<void>(
      context: context,
      barrierDismissible: true,
      builder: (dialogContext) {
        void runAndClose(VoidCallback action) {
          Navigator.of(dialogContext).pop();
          action();
        }

        final maxHeight = MediaQuery.sizeOf(dialogContext).height * 0.82;
        return Dialog(
          insetPadding: const EdgeInsets.symmetric(
            horizontal: 24,
            vertical: 24,
          ),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(12),
          ),
          clipBehavior: Clip.antiAlias,
          child: ConstrainedBox(
            constraints: BoxConstraints(maxWidth: 560, maxHeight: maxHeight),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                Padding(
                  padding: const EdgeInsets.fromLTRB(18, 10, 8, 8),
                  child: Row(
                    children: [
                      const Icon(
                        Icons.settings_input_antenna_rounded,
                        color: Color(0xff1e3a8a),
                      ),
                      const SizedBox(width: 10),
                      const Expanded(
                        child: Text(
                          '全站仪设置',
                          style: TextStyle(
                            fontSize: 18,
                            fontWeight: FontWeight.w800,
                          ),
                        ),
                      ),
                      IconButton(
                        tooltip: '关闭',
                        onPressed: () => Navigator.of(dialogContext).pop(),
                        icon: const Icon(Icons.close_rounded),
                      ),
                    ],
                  ),
                ),
                const Divider(height: 1),
                Flexible(
                  child: SingleChildScrollView(
                    padding: const EdgeInsets.fromLTRB(18, 14, 18, 18),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        _HomeLocalizationPanel(
                          localizationReady: localizationReady,
                          localizationSource: localizationSource,
                          localizationCalibration: localizationCalibration,
                          localizationCalibrationAvailable:
                              localizationCalibrationAvailable,
                          ln150Ready: ln150Ready,
                          ln150Status: ln150Status,
                          preferTotalStation: preferTotalStation,
                          onLnCommand: (command) =>
                              runAndClose(() => onLnCommand(command)),
                          onTotalStationChanged: (enabled) =>
                              runAndClose(() => onTotalStationChanged(enabled)),
                          onCalibrateLocalization: () =>
                              runAndClose(onCalibrateLocalization),
                        ),
                        const SizedBox(height: 10),
                        const Text(
                          '提交后面板会自动关闭。设备执行结果会通过首页状态和提示消息更新。',
                          style: TextStyle(
                            color: Color(0xff64748b),
                            fontSize: 12,
                          ),
                        ),
                      ],
                    ),
                  ),
                ),
              ],
            ),
          ),
        );
      },
    );
  }

  Widget _buildLegacy(BuildContext context) {
    if (bridgeState != BridgeState.connected || !apiReady) {
      return ListView(
        key: const ValueKey('dashboard'),
        padding: const EdgeInsets.all(16),
        children: [
          _OfflinePanel(
            device: device,
            connecting: bridgeState == BridgeState.connecting,
            hasConfiguredDevice: hasConfiguredDevice,
            onConnect: onConnect,
            onManageDevices: onOpenDevices,
          ),
        ],
      );
    }

    final shortcuts = Row(
      children: [
        Expanded(
          child: _HomeShortcut(
            icon: Icons.map_rounded,
            label: '地图',
            onTap: onOpenMap,
            enabled: showRelativeMap || localizationReady,
          ),
        ),
        const SizedBox(width: 8),
        Expanded(
          child: _HomeShortcut(
            icon: Icons.gamepad_rounded,
            label: '控制',
            onTap: onOpenControl,
            enabled: controlReady,
          ),
        ),
        const SizedBox(width: 8),
        Expanded(
          child: _HomeShortcut(
            icon: Icons.devices_other_rounded,
            label: '设备',
            onTap: onOpenDevices,
          ),
        ),
      ],
    );

    Widget map({double? height}) => _Panel(
      title: showRelativeMap ? '相对地图' : '实时地图',
      trailing: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          SegmentedButton<bool>(
            segments: [
              ButtonSegment(
                value: true,
                label: const Text('相对'),
                enabled: ln150Ready && localizationSource == 'ln150_imu',
              ),
              const ButtonSegment(value: false, label: Text('实时')),
            ],
            selected: {showRelativeMap},
            showSelectedIcon: false,
            onSelectionChanged: (selection) =>
                onMapModeChanged(selection.first),
          ),
          IconButton(
            tooltip: '刷新并以当前位置为原点',
            onPressed: showRelativeMap || localizationReady
                ? onRefreshMap
                : null,
            icon: const Icon(Icons.refresh_rounded, size: 21),
          ),
          IconButton(
            tooltip: '打开完整地图',
            onPressed: onOpenMap,
            icon: const Icon(Icons.open_in_full_rounded, size: 20),
          ),
        ],
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          if (showRelativeMap)
            Padding(
              padding: const EdgeInsets.only(bottom: 8),
              child: Text(
                '相对位置  X ${(robotPose['x'] as num? ?? 0).toStringAsFixed(2)} m  ·  Y ${(robotPose['y'] as num? ?? 0).toStringAsFixed(2)} m',
                style: const TextStyle(
                  color: Color(0xff16a66a),
                  fontWeight: FontWeight.w700,
                ),
              ),
            )
          else
            Padding(
              padding: const EdgeInsets.only(bottom: 8),
              child: Text(
                '当前位置  X ${(robotPose['x'] as num? ?? 0).toStringAsFixed(2)} m  ·  Y ${(robotPose['y'] as num? ?? 0).toStringAsFixed(2)} m',
                style: const TextStyle(
                  color: Color(0xff2563eb),
                  fontWeight: FontWeight.w700,
                ),
              ),
            ),
          _RealtimeRobotView(
            rosAvailable: rosAvailable,
            pose: robotPose,
            gridMap: gridMap,
            plannedPaths: plannedPaths,
            poseTrace: poseTrace,
            lineRunning: lineRunning,
            onTap: onOpenMap,
            height: height,
          ),
        ],
      ),
    );
    final printer = _PrinterControlPanel(
      enabled: printerStatus == 'Ready' || printerStatus == 'ready',
      status: printerStatusData,
      onPrinterChanged: onPrinterChanged,
      onPrinterEnabledChanged: onPrinterEnabledChanged,
      onPrinterCommand: onPrinterCommand,
      onPrinterRawCommand: onPrinterRawCommand,
    );
    final localization = _HomeLocalizationPanel(
      localizationReady: localizationReady,
      localizationSource: localizationSource,
      localizationCalibration: localizationCalibration,
      localizationCalibrationAvailable: localizationCalibrationAvailable,
      ln150Ready: ln150Ready,
      ln150Status: ln150Status,
      preferTotalStation: preferTotalStation,
      onLnCommand: onLnCommand,
      onTotalStationChanged: onTotalStationChanged,
      onCalibrateLocalization: onCalibrateLocalization,
    );
    final diagnostics = Column(
      children: [
        _RobotTelemetryPanel(
          obstacles: obstacleDistances,
          obstacleAgeMs: obstacleAgeMs,
          wheelSpeeds: wheelSpeeds,
          motorStatus: motorStatus,
          battery: battery,
        ),
        const SizedBox(height: 12),
        _CollapsiblePanel(
          title: '连接链路',
          statusText: backendOnline && rosAvailable && controlReady
              ? '全部正常'
              : '需要检查',
          statusColor: backendOnline && rosAvailable && controlReady
              ? const Color(0xff16a66a)
              : const Color(0xfff59e0b),
          child: Column(
            children: [
              _ConnectionLayerRow(
                label: 'App 后端',
                detail: 'WebSocket / FastAPI',
                ready: backendOnline,
              ),
              _ConnectionLayerRow(
                label: 'ROS2 系统',
                detail: telemetryAgeMs == null
                    ? '等待定位遥测'
                    : '遥测 ${(telemetryAgeMs! / 1000).toStringAsFixed(1)}s',
                ready:
                    rosAvailable &&
                    telemetryAgeMs != null &&
                    telemetryAgeMs! < 3000,
              ),
              _ConnectionLayerRow(
                label: '小车底盘',
                detail: '$driveTransport 电机驱动',
                ready: controlReady,
              ),
              _ConnectionLayerRow(
                label: '控制权限',
                detail: controlGranted
                    ? '当前 App 已获得'
                    : (controlOwner == null ? '正在申请' : '其他客户端占用'),
                ready: controlGranted,
                last: true,
              ),
            ],
          ),
        ),
        const SizedBox(height: 12),
        _CollapsiblePanel(
          title: '底盘驱动',
          statusText: controlReady ? '可控制' : '未就绪',
          statusColor: controlReady
              ? const Color(0xff16a66a)
              : const Color(0xfff59e0b),
          child: Column(
            children: [
              _ConfigRow('通信方式', driveTransport.toUpperCase()),
              const _ConfigRow('电机型号', 'M1505'),
              _ConfigRow(
                driveTransport == 'socketcan' ? 'CAN 接口' : 'USB2CAN',
                '$driveDevicePath · ${driveDeviceConnected ? '已启用' : '未启用'}',
              ),
              _ConfigRow('电机节点', motorDriverReady ? '运行中' : '未运行'),
            ],
          ),
        ),
      ],
    );

    return LayoutBuilder(
      builder: (context, constraints) {
        final wide = constraints.maxWidth >= 840;
        if (!wide) {
          return ListView(
            key: const ValueKey('dashboard'),
            padding: const EdgeInsets.all(14),
            children: [
              shortcuts,
              const SizedBox(height: 12),
              localization,
              const SizedBox(height: 12),
              printer,
              const SizedBox(height: 12),
              map(),
              const SizedBox(height: 12),
              diagnostics,
            ],
          );
        }
        return Row(
          key: const ValueKey('dashboard-wide'),
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Expanded(
              flex: 36,
              child: SingleChildScrollView(
                padding: const EdgeInsets.fromLTRB(16, 16, 8, 16),
                child: Column(
                  children: [
                    shortcuts,
                    const SizedBox(height: 12),
                    localization,
                    const SizedBox(height: 12),
                    printer,
                    const SizedBox(height: 12),
                    diagnostics,
                  ],
                ),
              ),
            ),
            const SizedBox(width: 8),
            Expanded(
              flex: 62,
              child: Padding(
                padding: const EdgeInsets.fromLTRB(8, 16, 16, 16),
                child: map(
                  height: constraints.hasBoundedHeight
                      ? math.max(260, constraints.maxHeight - 32)
                      : null,
                ),
              ),
            ),
          ],
        );
      },
    );
  }
}

class _HomeMapViewport extends StatefulWidget {
  const _HomeMapViewport({
    required this.rosAvailable,
    required this.pose,
    required this.gridMap,
    required this.plannedPaths,
    required this.poseTrace,
    required this.lineRunning,
    required this.height,
    required this.onMapTap,
  });

  final bool rosAvailable;
  final Map<String, dynamic> pose;
  final Map<String, dynamic> gridMap;
  final List<Map<String, dynamic>> plannedPaths;
  final List<List<double>> poseTrace;
  final bool lineRunning;
  final double height;
  final VoidCallback? onMapTap;

  @override
  State<_HomeMapViewport> createState() => _HomeMapViewportState();
}

class _HomeMapViewportState extends State<_HomeMapViewport> {
  double zoom = 1;
  Offset pan = Offset.zero;
  double baseZoom = 1;
  Offset basePan = Offset.zero;
  Offset startFocal = Offset.zero;
  bool transforming = false;
  // Keep the home page consistent with the mission preview: the initial
  // camera fits the complete engineering drawing. Robot following is an
  // explicit viewing mode because centering on the live pose makes the same
  // world coordinates appear shifted between pages.
  bool followRobot = false;

  @override
  void dispose() {
    super.dispose();
  }

  void _onScaleStart(ScaleStartDetails details) {
    transforming = details.pointerCount > 1;
    if (transforming) {
      followRobot = false;
      baseZoom = zoom;
      basePan = pan;
      startFocal = details.localFocalPoint;
    }
  }

  void _onScaleUpdate(ScaleUpdateDetails details) {
    if (!transforming && details.pointerCount > 1) {
      transforming = true;
      followRobot = false;
      baseZoom = zoom;
      basePan = pan;
      startFocal = details.localFocalPoint;
    }
    if (!transforming) return;
    setState(() {
      zoom = (baseZoom * details.scale).clamp(0.05, 100000.0).toDouble();
      pan = basePan + (details.localFocalPoint - startFocal);
    });
  }

  void _onScaleEnd(ScaleEndDetails details) {
    transforming = false;
  }

  void _resetView() {
    setState(() {
      zoom = 1;
      pan = Offset.zero;
      followRobot = false;
    });
  }

  double get _zoomPercent => zoom * 100;

  @override
  Widget build(BuildContext context) {
    return GestureDetector(
      behavior: HitTestBehavior.opaque,
      onScaleStart: _onScaleStart,
      onScaleUpdate: _onScaleUpdate,
      onScaleEnd: _onScaleEnd,
      child: Stack(
        fit: StackFit.expand,
        children: [
          ClipRect(
            child: _RealtimeRobotView(
              rosAvailable: widget.rosAvailable,
              pose: widget.pose,
              gridMap: widget.gridMap,
              plannedPaths: widget.plannedPaths,
              poseTrace: widget.poseTrace,
              lineRunning: widget.lineRunning,
              onTap: widget.onMapTap ?? () {},
              height: widget.height,
              showPoseOverlay: false,
              cameraZoom: zoom,
              cameraPan: pan,
              followRobot: followRobot,
              northOffset: const Offset(26, 160),
            ),
          ),
          Positioned(
            left: 10,
            bottom: 10,
            child: Material(
              color: Colors.white.withValues(alpha: 0.16),
              shape: const StadiumBorder(),
              child: Padding(
                padding: const EdgeInsets.symmetric(horizontal: 4),
                child: Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Tooltip(
                      message: followRobot ? '已跟随小车' : '跟随小车',
                      child: IconButton(
                        onPressed: () =>
                            setState(() => followRobot = !followRobot),
                        icon: Icon(
                          followRobot
                              ? Icons.gps_fixed_rounded
                              : Icons.gps_not_fixed_rounded,
                          size: 16,
                        ),
                        color: const Color(0xff475569),
                        visualDensity: VisualDensity.compact,
                        padding: EdgeInsets.zero,
                        constraints: const BoxConstraints.tightFor(
                          width: 29,
                          height: 27,
                        ),
                      ),
                    ),
                    Tooltip(
                      message: '适配完整图纸',
                      child: IconButton(
                        onPressed: _resetView,
                        icon: const Icon(
                          Icons.center_focus_strong_rounded,
                          size: 16,
                        ),
                        color: const Color(0xff475569),
                        visualDensity: VisualDensity.compact,
                        padding: EdgeInsets.zero,
                        constraints: const BoxConstraints.tightFor(
                          width: 29,
                          height: 27,
                        ),
                      ),
                    ),
                    AnimatedSwitcher(
                      duration: const Duration(milliseconds: 100),
                      child: Text(
                        '${_zoomPercent.round()}%',
                        key: ValueKey(_zoomPercent.round()),
                        style: const TextStyle(
                          fontSize: 10,
                          fontWeight: FontWeight.w700,
                          color: Color(0xff475569),
                        ),
                      ),
                    ),
                    const SizedBox(width: 4),
                    const Text(
                      '双指',
                      style: TextStyle(fontSize: 10, color: Color(0xff64748b)),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _HomeStatusBar extends StatelessWidget {
  const _HomeStatusBar({
    required this.bridgeState,
    required this.apiReady,
    required this.lineRunning,
    required this.localizationReady,
    required this.localizationSource,
    required this.localizationCalibration,
    required this.ln150Ready,
    required this.ln150Status,
    required this.printerStatus,
    required this.battery,
    required this.emergencyStopped,
    required this.missionStage,
    required this.missionError,
    required this.onOpenDevices,
    required this.onOpenMap,
    required this.onOpenControl,
    required this.onOpenTasks,
    required this.onOpenMonitor,
  });

  final BridgeState bridgeState;
  final bool apiReady;
  final bool lineRunning, localizationReady;
  final String localizationSource;
  final String localizationCalibration;
  final bool ln150Ready;
  final String ln150Status;
  final Map<String, dynamic> printerStatus;
  final int? battery;
  final bool emergencyStopped;
  final String missionStage;
  final String missionError;
  final VoidCallback onOpenDevices;
  final VoidCallback onOpenMap;
  final VoidCallback onOpenControl;
  final VoidCallback onOpenTasks;
  final VoidCallback onOpenMonitor;

  @override
  Widget build(BuildContext context) {
    final printer = printerStatus['printer_center'] is Map
        ? Map<String, dynamic>.from(printerStatus['printer_center'] as Map)
        : const <String, dynamic>{};
    final sprayState = printer['spray_state']?.toString() ?? 'idle';
    final spraying = printer['spraying'] == true || sprayState == 'spraying';
    final printerText = switch (sprayState) {
      'starting' => '喷码开启中',
      'stopping' => '喷码关闭中',
      'spraying' => '喷墨中',
      'error' => '喷码异常',
      _ => printer['connected'] == true ? '喷码待机' : '喷码离线',
    };
    final printerColor = sprayState == 'error'
        ? const Color(0xffdc2626)
        : spraying
        ? const Color(0xff16a66a)
        : const Color(0xff64748b);
    final localizationText = localizationReady
        ? localizationSource == 'ln150_imu'
              ? '全站仪定位'
              : '相对定位'
        : ln150Status.contains('连接中断')
        ? '全站仪连接中断'
        : localizationCalibration == 'sampling'
        ? '定位采样中'
        : ln150Ready && localizationSource == 'ln150_imu'
        ? '全站仪待校准'
        : '定位未就绪';
    final missionFailed = missionStage == 'failed' || missionError.isNotEmpty;
    final missionText = missionFailed
        ? '任务异常'
        : lineRunning
        ? '任务执行中'
        : missionStage == 'paused'
        ? '任务已暂停'
        : '任务待命';
    final missionColor = missionFailed
        ? const Color(0xffdc2626)
        : lineRunning
        ? const Color(0xffd97706)
        : missionStage == 'paused'
        ? const Color(0xffb45309)
        : const Color(0xff64748b);
    final lowBattery = battery != null && battery! <= 20;
    final bridgeConnected = bridgeState == BridgeState.connected;
    final apiConnected = bridgeConnected && apiReady;
    final alert = !bridgeConnected
        ? _HomeStatusAlert(
            '连接已断开',
            Icons.link_off_rounded,
            const Color(0xffdc2626),
            onOpenDevices,
          )
        : !apiReady
        ? _HomeStatusAlert(
            '小车 API 未就绪',
            Icons.cloud_off_rounded,
            const Color(0xffdc2626),
            onOpenDevices,
          )
        : emergencyStopped
        ? _HomeStatusAlert(
            '急停已触发',
            Icons.stop_circle_rounded,
            const Color(0xffdc2626),
            onOpenControl,
          )
        : missionFailed
        ? _HomeStatusAlert(
            '任务异常',
            Icons.error_outline_rounded,
            const Color(0xffdc2626),
            onOpenTasks,
          )
        : !localizationReady
        ? _HomeStatusAlert(
            localizationText,
            Icons.gps_off_rounded,
            const Color(0xffb45309),
            onOpenMap,
          )
        : sprayState == 'error'
        ? _HomeStatusAlert(
            '喷码异常',
            Icons.print_disabled_rounded,
            const Color(0xffdc2626),
            onOpenControl,
          )
        : lowBattery
        ? _HomeStatusAlert(
            '电量偏低',
            Icons.battery_alert_rounded,
            const Color(0xffb45309),
            onOpenMonitor,
          )
        : null;
    return Material(
      color: const Color(0xeefeffff),
      borderRadius: BorderRadius.circular(8),
      child: Container(
        padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 5),
        decoration: BoxDecoration(
          borderRadius: BorderRadius.circular(8),
          border: Border.all(color: const Color(0xffdbe4ec)),
          boxShadow: const [
            BoxShadow(
              color: Color(0x140f172a),
              blurRadius: 8,
              offset: Offset(0, 2),
            ),
          ],
        ),
        child: Wrap(
          spacing: 6,
          runSpacing: 4,
          crossAxisAlignment: WrapCrossAlignment.center,
          children: [
            _HomeStatusItem(
              icon: Icons.link_rounded,
              text: !bridgeConnected
                  ? '未连接'
                  : apiReady
                  ? '已连接'
                  : 'API未就绪',
              color: apiConnected
                  ? const Color(0xff16a66a)
                  : const Color(0xffdc2626),
              onTap: onOpenDevices,
            ),
            const _HomeStatusDivider(),
            _HomeStatusItem(
              icon: Icons.gps_fixed_rounded,
              text: localizationText,
              color: localizationReady
                  ? const Color(0xff2563eb)
                  : const Color(0xffb45309),
              onTap: onOpenMap,
            ),
            const _HomeStatusDivider(),
            _HomeStatusItem(
              icon: Icons.print_rounded,
              text: printerText,
              color: printerColor,
              onTap: onOpenControl,
            ),
            const _HomeStatusDivider(),
            _HomeStatusItem(
              icon: Icons.route_rounded,
              text: missionText,
              color: missionColor,
              onTap: onOpenTasks,
            ),
            const _HomeStatusDivider(),
            _HomeStatusItem(
              icon: Icons.battery_std_rounded,
              text: battery == null ? '电量未上报' : '$battery%',
              color: battery == null
                  ? const Color(0xff64748b)
                  : lowBattery
                  ? const Color(0xffdc2626)
                  : const Color(0xff16a66a),
              onTap: onOpenMonitor,
            ),
            if (alert != null) ...[
              const _HomeStatusDivider(),
              _HomeStatusItem(
                icon: alert.icon,
                text: alert.text,
                color: alert.color,
                onTap: alert.onTap,
              ),
            ],
          ],
        ),
      ),
    );
  }
}

class _HomeStatusItem extends StatelessWidget {
  const _HomeStatusItem({
    required this.icon,
    required this.text,
    required this.color,
    required this.onTap,
  });
  final IconData icon;
  final String text;
  final Color color;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => Tooltip(
    message: text,
    child: InkWell(
      onTap: onTap,
      borderRadius: BorderRadius.circular(5),
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 2, vertical: 2),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(icon, size: 14, color: color),
            const SizedBox(width: 3),
            Text(
              text,
              style: TextStyle(
                fontSize: 10,
                color: color,
                fontWeight: FontWeight.w700,
              ),
            ),
          ],
        ),
      ),
    ),
  );
}

class _HomeStatusAlert {
  const _HomeStatusAlert(this.text, this.icon, this.color, this.onTap);

  final String text;
  final IconData icon;
  final Color color;
  final VoidCallback onTap;
}

class _HomeStatusDivider extends StatelessWidget {
  const _HomeStatusDivider();
  @override
  Widget build(BuildContext context) => Container(
    width: 1,
    height: 14,
    margin: const EdgeInsets.symmetric(horizontal: 6),
    color: const Color(0xffdbe4ec),
  );
}

class _HomeMapLegend extends StatelessWidget {
  const _HomeMapLegend({required this.pathCount});
  final int pathCount;

  @override
  Widget build(BuildContext context) => Material(
    color: const Color(0xeefeffff),
    borderRadius: BorderRadius.circular(8),
    child: Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 7),
      decoration: BoxDecoration(
        borderRadius: BorderRadius.circular(8),
        border: Border.all(color: const Color(0xffdbe4ec)),
        boxShadow: const [
          BoxShadow(
            color: Color(0x140f172a),
            blurRadius: 8,
            offset: Offset(0, 2),
          ),
        ],
      ),
      child: Wrap(
        spacing: 8,
        runSpacing: 5,
        crossAxisAlignment: WrapCrossAlignment.center,
        children: [
          const _HomeLegendItem('划线路径', Color(0xff2563eb)),
          const _HomeLegendItem('转场路径', Color(0xffd97706)),
          const _HomeLegendItem('轨迹', Color(0xffea580c)),
          const _HomeLegendItem('车体', Color(0xff16a34a)),
          _HomeLegendItem(
            pathCount == 0 ? '暂无路径' : '$pathCount 条路径',
            const Color(0xff64748b),
          ),
        ],
      ),
    ),
  );
}

class _HomeLegendItem extends StatelessWidget {
  const _HomeLegendItem(this.label, this.color);
  final String label;
  final Color color;

  @override
  Widget build(BuildContext context) => Row(
    mainAxisSize: MainAxisSize.min,
    children: [
      Container(
        width: 8,
        height: 8,
        decoration: BoxDecoration(color: color, shape: BoxShape.circle),
      ),
      const SizedBox(width: 4),
      Text(
        label,
        style: const TextStyle(fontSize: 10, fontWeight: FontWeight.w700),
      ),
    ],
  );
}

class _CompactPrinterControl extends StatelessWidget {
  const _CompactPrinterControl({
    required this.status,
    required this.onSprayChanged,
  });

  final Map<String, dynamic> status;
  final void Function(String printerName, bool spraying) onSprayChanged;

  @override
  Widget build(BuildContext context) {
    final printers =
        status.keys
            .where((key) => key.startsWith('printer_') && status[key] is Map)
            .toList()
          ..sort();
    if (printers.isEmpty) {
      return const _CompactOverlayRow(
        icon: Icons.print_disabled_rounded,
        label: '喷码机',
        detail: '未检测到',
      );
    }
    final key = printers.first;
    final name = key.substring('printer_'.length);
    final item = Map<String, dynamic>.from(status[key] as Map);
    final connected = item['connected'] == true;
    final spraying = connected && item['spraying'] == true;
    final state = item['spray_state']?.toString() ?? 'idle';
    final busy = state == 'starting' || state == 'stopping';
    final inkLevel = item['ink_level'];
    final label = switch (state) {
      'starting' => '开启中',
      'stopping' => '关闭中',
      'spraying' => '喷墨中',
      'triggered_unverified' => '待确认',
      'error' => '失败',
      _ => '待机',
    };
    final stateColor = state == 'error'
        ? const Color(0xffdc2626)
        : state == 'triggered_unverified'
        ? const Color(0xffb45309)
        : spraying
        ? const Color(0xff16a66a)
        : const Color(0xff64748b);
    return SizedBox(
      height: 28,
      child: Row(
        children: [
          const SizedBox(
            width: 20,
            child: Icon(
              Icons.print_rounded,
              size: 17,
              color: Color(0xff16a66a),
            ),
          ),
          const SizedBox(width: 6),
          Expanded(
            child: Row(
              children: [
                Flexible(
                  child: Text(
                    name.toUpperCase(),
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(
                      fontSize: 12,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                ),
                const SizedBox(width: 5),
                _StatusChip(
                  text: connected ? '已连接' : '离线',
                  color: connected
                      ? const Color(0xff16a66a)
                      : const Color(0xff94a3b8),
                ),
                const SizedBox(width: 5),
                Text(label, style: TextStyle(fontSize: 10, color: stateColor)),
                if (busy)
                  const Padding(
                    padding: EdgeInsets.only(left: 4),
                    child: SizedBox(
                      width: 11,
                      height: 11,
                      child: CircularProgressIndicator(strokeWidth: 1.6),
                    ),
                  ),
              ],
            ),
          ),
          Tooltip(
            message: inkLevel is num
                ? '喷墨余量 ${inkLevel.toStringAsFixed(0)}%'
                : spraying
                ? '关闭喷墨'
                : '开启喷墨',
            child: SizedBox(
              width: 42,
              height: 28,
              child: FittedBox(
                fit: BoxFit.contain,
                child: Switch(
                  value: spraying || state == 'starting',
                  onChanged: connected && !busy
                      ? (value) => onSprayChanged(name, value)
                      : null,
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _CompactLocalizationControl extends StatelessWidget {
  const _CompactLocalizationControl({
    required this.localizationReady,
    required this.localizationSource,
    required this.localizationCalibration,
    required this.localizationCalibrationAvailable,
    required this.ln150Ready,
    required this.ln150Status,
    required this.preferTotalStation,
    required this.onTotalStationChanged,
    required this.onCalibrateLocalization,
    required this.onOpenSettings,
  });

  final bool localizationReady;
  final String localizationSource;
  final String localizationCalibration;
  final bool localizationCalibrationAvailable;
  final bool ln150Ready;
  final String ln150Status;
  final bool preferTotalStation;
  final ValueChanged<bool> onTotalStationChanged;
  final VoidCallback onCalibrateLocalization;
  final VoidCallback onOpenSettings;

  @override
  Widget build(BuildContext context) {
    final usingTotalStation = preferTotalStation && ln150Ready;
    final mode = usingTotalStation ? '全站仪' : '相对定位';
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        SizedBox(
          height: 28,
          child: Row(
            children: [
              const SizedBox(
                width: 20,
                child: Icon(
                  Icons.gps_fixed_rounded,
                  size: 17,
                  color: Color(0xff2563eb),
                ),
              ),
              const SizedBox(width: 6),
              Expanded(
                child: Row(
                  children: [
                    Flexible(
                      child: Text(
                        mode,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(
                          fontSize: 12,
                          fontWeight: FontWeight.w700,
                        ),
                      ),
                    ),
                    const SizedBox(width: 6),
                    _StatusChip(
                      text: localizationReady ? '就绪' : '未就绪',
                      color: localizationReady
                          ? const Color(0xff16a66a)
                          : const Color(0xfff59e0b),
                    ),
                  ],
                ),
              ),
              Tooltip(
                message: ln150Status.isNotEmpty
                    ? ln150Status
                    : ln150Ready
                    ? '切换全站仪模式'
                    : '未检测到全站仪',
                child: SizedBox(
                  width: 42,
                  height: 28,
                  child: FittedBox(
                    fit: BoxFit.contain,
                    child: Switch(
                      value: preferTotalStation,
                      onChanged: ln150Ready ? onTotalStationChanged : null,
                    ),
                  ),
                ),
              ),
            ],
          ),
        ),
        if (usingTotalStation || localizationCalibrationAvailable)
          Padding(
            padding: const EdgeInsets.only(left: 26, top: 2),
            child: Row(
              children: [
                OutlinedButton.icon(
                  onPressed: onOpenSettings,
                  icon: const Icon(Icons.settings_rounded, size: 15),
                  label: Text(ln150Ready ? '全站仪设置' : '定位设置'),
                  style: OutlinedButton.styleFrom(
                    minimumSize: const Size(0, 28),
                    padding: const EdgeInsets.symmetric(horizontal: 8),
                    visualDensity: VisualDensity.compact,
                    foregroundColor: const Color(0xff1e3a8a),
                    side: const BorderSide(color: Color(0xffcbd5e1)),
                    shape: RoundedRectangleBorder(
                      borderRadius: BorderRadius.circular(7),
                    ),
                    textStyle: const TextStyle(
                      fontSize: 11,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                ),
                const SizedBox(width: 4),
                IconButton(
                  tooltip: switch (localizationCalibration) {
                    'preparing' => '正在开始采样',
                    'sampling' => '完成定位校准',
                    'finalizing' => '正在计算标定',
                    _ => '开始定位校准',
                  },
                  onPressed:
                      localizationCalibrationAvailable &&
                          localizationCalibration != 'preparing' &&
                          localizationCalibration != 'finalizing'
                      ? onCalibrateLocalization
                      : null,
                  icon: const Icon(Icons.my_location_rounded, size: 17),
                  visualDensity: VisualDensity.compact,
                  padding: EdgeInsets.zero,
                  constraints: const BoxConstraints.tightFor(
                    width: 32,
                    height: 28,
                  ),
                ),
              ],
            ),
          ),
      ],
    );
  }
}

class _CompactOverlayRow extends StatelessWidget {
  const _CompactOverlayRow({
    required this.icon,
    required this.label,
    required this.detail,
  });

  final IconData icon;
  final String label;
  final String detail;

  @override
  Widget build(BuildContext context) => Row(
    mainAxisSize: MainAxisSize.min,
    children: [
      Icon(icon, size: 17, color: const Color(0xff64748b)),
      const SizedBox(width: 6),
      Text(
        label,
        style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w700),
      ),
      const SizedBox(width: 6),
      Text(
        detail,
        style: const TextStyle(fontSize: 11, color: Color(0xff64748b)),
      ),
    ],
  );
}

class _TransparentOverlay extends StatelessWidget {
  const _TransparentOverlay({
    required this.child,
    this.width,
    this.height,
    this.padding = const EdgeInsets.all(12),
  });

  final Widget child;
  final double? width;
  final double? height;
  final EdgeInsets padding;

  @override
  Widget build(BuildContext context) {
    return Listener(
      behavior: HitTestBehavior.opaque,
      onPointerDown: (_) {},
      child: Material(
        color: Colors.white.withValues(alpha: 0.06),
        elevation: 1,
        shadowColor: const Color(0x220f172a),
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(7),
          side: const BorderSide(color: Color(0x227c8da6)),
        ),
        clipBehavior: Clip.antiAlias,
        child: SizedBox(
          width: width,
          height: height,
          child: Padding(padding: padding, child: child),
        ),
      ),
    );
  }
}

class _MapOverlayAction extends StatelessWidget {
  const _MapOverlayAction({
    required this.icon,
    required this.label,
    required this.onPressed,
    this.selected = false,
  });

  final IconData icon;
  final String label;
  final VoidCallback? onPressed;
  final bool selected;

  @override
  Widget build(BuildContext context) {
    return IconButton(
      onPressed: onPressed,
      tooltip: label,
      visualDensity: VisualDensity.compact,
      constraints: const BoxConstraints.tightFor(width: 30, height: 30),
      padding: EdgeInsets.zero,
      style: IconButton.styleFrom(
        backgroundColor: selected
            ? const Color(0x553b82f6)
            : Colors.transparent,
        shape: const CircleBorder(),
      ),
      icon: Icon(icon, size: 18),
      color: const Color(0xff1e3a8a),
    );
  }
}

class _HomeLocalizationPanel extends StatelessWidget {
  const _HomeLocalizationPanel({
    required this.localizationReady,
    required this.localizationSource,
    required this.localizationCalibration,
    required this.localizationCalibrationAvailable,
    required this.ln150Ready,
    required this.ln150Status,
    required this.preferTotalStation,
    required this.onLnCommand,
    required this.onTotalStationChanged,
    required this.onCalibrateLocalization,
  });

  final bool localizationReady;
  final String localizationSource;
  final String localizationCalibration;
  final bool localizationCalibrationAvailable;
  final bool ln150Ready;
  final String ln150Status;
  final bool preferTotalStation;
  final ValueChanged<int> onLnCommand;
  final ValueChanged<bool> onTotalStationChanged;
  final VoidCallback onCalibrateLocalization;

  @override
  Widget build(BuildContext context) {
    final relative = localizationSource == 'odom_imu_relative';
    final totalStation = localizationSource == 'ln150_imu';
    return _Panel(
      title: totalStation
          ? '全站仪定位准备'
          : relative
          ? '相对定位准备'
          : '定位准备',
      trailing: _StatusChip(
        text: localizationReady ? '已就绪' : '未就绪',
        color: localizationReady
            ? const Color(0xff16a66a)
            : const Color(0xfff59e0b),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          SwitchListTile.adaptive(
            contentPadding: EdgeInsets.zero,
            value: preferTotalStation,
            onChanged: onTotalStationChanged,
            title: const Text('全站仪模式'),
            subtitle: Text(
              ln150Status.isNotEmpty
                  ? 'LN-150：$ln150Status'
                  : ln150Ready
                  ? '已检测到 LN-150 节点，仍需初始化、跟踪和定位校准'
                  : '没有全站仪时默认关闭，使用相对地图与里程计定位',
            ),
          ),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              if (ln150Ready && totalStation) ...[
                _CommandButton(
                  label: 'LN150 初始化',
                  icon: Icons.power_settings_new_rounded,
                  onPressed: () => onLnCommand(1),
                ),
                _CommandButton(
                  label: '自动追踪',
                  icon: Icons.gps_fixed_rounded,
                  onPressed: () => onLnCommand(2),
                ),
                _CommandButton(
                  label: '自动调平',
                  icon: Icons.balance_rounded,
                  onPressed: () => onLnCommand(3),
                ),
              ],
              _CommandButton(
                label: switch (localizationCalibration) {
                  'preparing' => '正在开始采样',
                  'sampling' => '完成定位校准',
                  'finalizing' => '正在计算标定',
                  _ => relative ? '重置相对原点' : '开始定位校准',
                },
                icon: Icons.my_location_rounded,
                onPressed:
                    localizationCalibrationAvailable &&
                        localizationCalibration != 'preparing' &&
                        localizationCalibration != 'finalizing'
                    ? onCalibrateLocalization
                    : null,
              ),
              if (totalStation && localizationCalibration == 'sampling')
                const Padding(
                  padding: EdgeInsets.symmetric(vertical: 10),
                  child: Text(
                    '请沿直线移动至少 0.5 米并持续 3 秒，停车后点击“完成定位校准”。',
                    style: TextStyle(color: Color(0xff475569), fontSize: 12),
                  ),
                ),
              if (!localizationCalibrationAvailable)
                const Padding(
                  padding: EdgeInsets.symmetric(vertical: 10),
                  child: Text(
                    '当前定位模式未提供校准或原点重置服务',
                    style: TextStyle(color: Color(0xff94a3b8), fontSize: 12),
                  ),
                ),
            ],
          ),
        ],
      ),
    );
  }
}

/// 离线空状态：解释功能不可用的原因，并提供重连和设备管理入口。
class _OfflinePanel extends StatelessWidget {
  const _OfflinePanel({
    required this.device,
    required this.connecting,
    required this.hasConfiguredDevice,
    required this.onConnect,
    required this.onManageDevices,
  });

  final RoverDevice device;
  final bool connecting;
  final bool hasConfiguredDevice;
  final VoidCallback onConnect;
  final VoidCallback onManageDevices;

  @override
  Widget build(BuildContext context) {
    final deviceName = connectionTargetName(device);
    final targetAddress = connectionTargetAddress(device);
    return _Panel(
      title: '等待连接',
      child: Padding(
        padding: const EdgeInsets.only(top: 4),
        child: Column(
          children: [
            Row(
              children: [
                Container(
                  width: 44,
                  height: 44,
                  decoration: BoxDecoration(
                    color: const Color(0xff172554),
                    borderRadius: BorderRadius.circular(10),
                  ),
                  child: Icon(
                    connecting ? Icons.sync_rounded : Icons.sensors_off_rounded,
                    size: 22,
                    color: const Color(0xff60a5fa),
                  ),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        connecting
                            ? '正在连接 $deviceName'
                            : hasConfiguredDevice
                            ? '$deviceName 已添加，但当前未连接'
                            : '尚未添加小车',
                        style: const TextStyle(
                          fontSize: 16,
                          fontWeight: FontWeight.w800,
                        ),
                      ),
                      const SizedBox(height: 3),
                      Text(
                        connecting
                            ? '目标设备 · $targetAddress，正在建立连接'
                            : hasConfiguredDevice
                            ? '目标设备 · $targetAddress；连接后显示实时状态、地图和任务'
                            : '请先添加并配置小车，之后才能连接和使用功能',
                        style: TextStyle(
                          color: Color(0xff94a3b8),
                          fontSize: 12,
                        ),
                      ),
                    ],
                  ),
                ),
              ],
            ),
            const SizedBox(height: 14),
            Row(
              children: [
                Expanded(
                  child: FilledButton.icon(
                    onPressed: connecting
                        ? null
                        : hasConfiguredDevice
                        ? onConnect
                        : onManageDevices,
                    icon: connecting
                        ? const SizedBox(
                            width: 18,
                            height: 18,
                            child: CircularProgressIndicator(strokeWidth: 2),
                          )
                        : const Icon(Icons.link_rounded),
                    label: Text(
                      connecting
                          ? '连接中'
                          : hasConfiguredDevice
                          ? '重新连接 $deviceName'
                          : '添加小车',
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                    ),
                  ),
                ),
                const SizedBox(width: 10),
                Expanded(
                  child: OutlinedButton.icon(
                    onPressed: onManageDevices,
                    icon: const Icon(Icons.settings_ethernet_rounded),
                    label: const Text('设备管理'),
                  ),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

/// 未连接时替代任务页的安全拦截页。
class _ConnectionRequiredPage extends StatelessWidget {
  const _ConnectionRequiredPage({
    required this.device,
    required this.connecting,
    required this.onConnect,
    required this.onManageDevices,
    required this.hasConfiguredDevice,
  });

  final RoverDevice device;
  final bool connecting;
  final VoidCallback onConnect;
  final VoidCallback onManageDevices;
  final bool hasConfiguredDevice;

  @override
  Widget build(BuildContext context) {
    return ListView(
      key: const ValueKey('connection-required'),
      padding: const EdgeInsets.all(12),
      children: [
        _OfflinePanel(
          device: device,
          connecting: connecting,
          hasConfiguredDevice: hasConfiguredDevice,
          onConnect: onConnect,
          onManageDevices: onManageDevices,
        ),
      ],
    );
  }
}

/// 首页子模块的统一外壳，提供标题和“返回首页”按钮。
class _HomeModulePage extends StatelessWidget {
  const _HomeModulePage({
    required this.title,
    required this.onBack,
    required this.child,
  });

  final String title;
  final VoidCallback onBack;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    return Column(
      key: ValueKey('home-$title'),
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(8, 4, 14, 0),
          child: Row(
            children: [
              IconButton(
                tooltip: '返回首页',
                onPressed: onBack,
                icon: const Icon(Icons.arrow_back_rounded),
              ),
              const SizedBox(width: 4),
              Text(
                title,
                style: const TextStyle(
                  fontSize: 18,
                  fontWeight: FontWeight.w800,
                ),
              ),
            ],
          ),
        ),
        Expanded(child: child),
      ],
    );
  }
}

/// 首页功能入口，支持离线禁用样式。
class _HomeShortcut extends StatelessWidget {
  const _HomeShortcut({
    required this.icon,
    required this.label,
    required this.onTap,
    this.enabled = true,
  });

  final IconData icon;
  final String label;
  final VoidCallback onTap;
  final bool enabled;

  @override
  Widget build(BuildContext context) {
    return InkWell(
      onTap: enabled ? onTap : null,
      borderRadius: BorderRadius.circular(8),
      child: Container(
        height: 64,
        decoration: BoxDecoration(
          color: Colors.white,
          borderRadius: BorderRadius.circular(8),
          border: Border.all(color: const Color(0xffdce3ea)),
        ),
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            Icon(
              icon,
              size: 22,
              color: enabled
                  ? const Color(0xff16a66a)
                  : const Color(0xff94a3b8),
            ),
            const SizedBox(height: 4),
            Text(
              label,
              style: TextStyle(
                color: enabled ? null : const Color(0xff64748b),
                fontWeight: FontWeight.w700,
                fontSize: 13,
              ),
            ),
          ],
        ),
      ),
    );
  }
}
