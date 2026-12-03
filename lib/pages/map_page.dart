part of '../main.dart';

/// 地图与划线路径页，严格显示规划器发布的栅格、MarkerArray 和定位位姿。
class _MapPage extends StatelessWidget {
  const _MapPage({
    required this.connected,
    required this.lineRunning,
    required this.gridMap,
    required this.plannedPaths,
    required this.pathAnnotations,
    required this.robotPose,
    required this.poseTrace,
    required this.localizationValid,
    required this.localizationSource,
    required this.telemetryAgeMs,
    required this.mapAgeMs,
    required this.pathsAgeMs,
    required this.missionStage,
    required this.missionCurrentId,
    required this.missionCompleted,
    required this.missionTotal,
  });

  final bool connected;
  final bool lineRunning;
  final Map<String, dynamic> gridMap;
  final List<Map<String, dynamic>> plannedPaths;
  final List<Map<String, dynamic>> pathAnnotations;
  final Map<String, dynamic> robotPose;
  final List<List<double>> poseTrace;
  final bool localizationValid;
  final String localizationSource;
  final int? telemetryAgeMs;
  final int? mapAgeMs;
  final int? pathsAgeMs;
  final String missionStage;
  final int? missionCurrentId;
  final int missionCompleted;
  final int missionTotal;

  bool get isTotalStationMode => localizationSource == 'ln150_imu';
  bool get isRelativeMode => localizationSource == 'odom_imu_relative';

  String get mapModeTitle => isTotalStationMode
      ? '全局工程地图'
      : isRelativeMode
      ? '相对作业地图'
      : '定位模式未就绪';

  String get mapModeDetail => isTotalStationMode
      ? 'LN150 + IMU · 工程坐标'
      : isRelativeMode
      ? '里程计 + IMU · 本次相对原点'
      : '等待后端确认定位来源';

  Color get mapModeColor => isTotalStationMode
      ? const Color(0xff047857)
      : isRelativeMode
      ? const Color(0xffb45309)
      : const Color(0xff64748b);

  String? get referenceFrame {
    final mapFrame = gridMap['frame_id']?.toString();
    if (mapFrame != null && mapFrame.isNotEmpty) return mapFrame;
    for (final path in plannedPaths) {
      final frame = path['frame_id']?.toString();
      if (frame != null && frame.isNotEmpty) return frame;
    }
    return null;
  }

  bool get hasFramedPath => plannedPaths.any((path) {
    final frame = path['frame_id']?.toString();
    return frame != null && frame.isNotEmpty;
  });

  bool get isLocalPreview =>
      gridMap.isEmpty && plannedPaths.isNotEmpty && !hasFramedPath;

  bool get hasFrameConflict {
    final frame = referenceFrame;
    if (frame == null) return false;
    final poseFrame = robotPose['frame_id']?.toString();
    if (poseFrame != null && poseFrame.isNotEmpty && poseFrame != frame) {
      return true;
    }
    return plannedPaths.any((path) {
      final pathFrame = path['frame_id']?.toString();
      return pathFrame != null && pathFrame.isNotEmpty && pathFrame != frame;
    });
  }

  bool get framesAligned {
    final frame = referenceFrame;
    return frame != null && !hasFrameConflict;
  }

  String get mapStatusText {
    if (hasFrameConflict) {
      return '实时地图、规划路径与车体坐标系冲突，已隐藏车体和偏差';
    }
    if (isLocalPreview) {
      return '当前为本地图纸预览；完成真实路径规划后可叠加实时车体与转场路径';
    }
    if (referenceFrame == null) {
      return '尚未收到 ROS2 地图或规划路径，实时定位数据暂不叠加';
    }
    if (localizationFresh) {
      if (isTotalStationMode) {
        return '全局定位有效 · LN150 + IMU · ${telemetryAgeMs}ms';
      }
      if (isRelativeMode) {
        return '相对定位有效 · 里程计 + IMU · ${telemetryAgeMs}ms · 长距离存在累计漂移';
      }
      return '定位有效 · $localizationSource · ${telemetryAgeMs}ms';
    }
    return '定位无效或数据已过期，地图仅显示已发布的规划结果';
  }

  String get mapFrameLabel {
    if (gridMap['resolution'] is num) {
      return '${gridMap['frame_id'] ?? 'map'} · ${((gridMap['resolution'] as num).toDouble() * 1000).toStringAsFixed(0)}mm/格';
    }
    if (referenceFrame != null) return '$referenceFrame · 无栅格底图';
    if (isLocalPreview) return '本地图纸预览';
    return '等待 ROS2 路径';
  }

  bool get localizationFresh =>
      localizationValid && telemetryAgeMs != null && telemetryAgeMs! <= 750;

  int get waypointCount => plannedPaths.fold<int>(
    0,
    (total, path) => total + ((path['points'] as List?)?.length ?? 0),
  );

  double get pathLength {
    var total = 0.0;
    for (final path in plannedPaths) {
      final points = path['points'] as List? ?? const [];
      for (var index = 1; index < points.length; index++) {
        final a = points[index - 1] as List;
        final b = points[index] as List;
        final dx = (b[0] as num).toDouble() - (a[0] as num).toDouble();
        final dy = (b[1] as num).toDouble() - (a[1] as num).toDouble();
        total += Offset(dx, dy).distance;
      }
    }
    return total;
  }

  double get traveledLength {
    var total = 0.0;
    for (var index = 1; index < poseTrace.length; index++) {
      total += Offset(
        poseTrace[index][0] - poseTrace[index - 1][0],
        poseTrace[index][1] - poseTrace[index - 1][1],
      ).distance;
    }
    return total;
  }

  double? get currentDeviation {
    if (!localizationFresh ||
        !framesAligned ||
        robotPose['x'] is! num ||
        robotPose['y'] is! num) {
      return null;
    }
    final rover = Offset(
      (robotPose['x'] as num).toDouble(),
      (robotPose['y'] as num).toDouble(),
    );
    double? nearest;
    for (final path in plannedPaths) {
      final points = path['points'] as List? ?? const [];
      for (var index = 1; index < points.length; index++) {
        final previous = points[index - 1];
        final current = points[index];
        if (previous is! List || current is! List) continue;
        final start = Offset(
          (previous[0] as num).toDouble(),
          (previous[1] as num).toDouble(),
        );
        final end = Offset(
          (current[0] as num).toDouble(),
          (current[1] as num).toDouble(),
        );
        final segment = end - start;
        final lengthSquared = segment.dx * segment.dx + segment.dy * segment.dy;
        final ratio = lengthSquared == 0
            ? 0.0
            : (((rover - start).dx * segment.dx +
                          (rover - start).dy * segment.dy) /
                      lengthSquared)
                  .clamp(0.0, 1.0);
        final distance = (rover - (start + segment * ratio)).distance;
        if (nearest == null || distance < nearest) nearest = distance;
      }
    }
    return nearest;
  }

  @override
  Widget build(BuildContext context) {
    return ListView(
      key: const ValueKey('map'),
      padding: const EdgeInsets.all(14),
      children: [
        Container(
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 11),
          decoration: BoxDecoration(
            color: isTotalStationMode
                ? const Color(0xffecfdf5)
                : isRelativeMode
                ? const Color(0xfffff7ed)
                : const Color(0xfff1f5f9),
            border: Border.all(color: mapModeColor),
            borderRadius: BorderRadius.circular(8),
          ),
          child: Row(
            children: [
              Icon(
                isTotalStationMode
                    ? Icons.public_rounded
                    : isRelativeMode
                    ? Icons.explore_rounded
                    : Icons.location_searching_rounded,
                color: mapModeColor,
              ),
              const SizedBox(width: 10),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      mapModeTitle,
                      style: const TextStyle(
                        fontWeight: FontWeight.w800,
                        fontSize: 14,
                      ),
                    ),
                    const SizedBox(height: 2),
                    Text(
                      mapModeDetail,
                      style: const TextStyle(
                        color: Color(0xff64748b),
                        fontSize: 12,
                      ),
                    ),
                  ],
                ),
              ),
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 9, vertical: 5),
                decoration: BoxDecoration(
                  color: mapModeColor,
                  borderRadius: BorderRadius.circular(6),
                ),
                child: Text(
                  isTotalStationMode
                      ? '全站仪'
                      : isRelativeMode
                      ? '相对定位'
                      : '未就绪',
                  style: const TextStyle(
                    color: Colors.white,
                    fontWeight: FontWeight.w700,
                    fontSize: 11,
                  ),
                ),
              ),
            ],
          ),
        ),
        const SizedBox(height: 10),
        Container(
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
          decoration: BoxDecoration(
            color: hasFrameConflict
                ? const Color(0xfffef2f2)
                : isLocalPreview || referenceFrame == null
                ? const Color(0xfffff7ed)
                : localizationFresh
                ? const Color(0xffecfdf5)
                : const Color(0xfffffbeb),
            border: Border.all(
              color: hasFrameConflict
                  ? const Color(0xfff87171)
                  : isLocalPreview || referenceFrame == null
                  ? const Color(0xfffb923c)
                  : localizationFresh
                  ? const Color(0xff86efac)
                  : const Color(0xfffcd34d),
            ),
            borderRadius: BorderRadius.circular(8),
          ),
          child: Row(
            children: [
              Icon(
                hasFrameConflict
                    ? Icons.layers_clear_rounded
                    : isLocalPreview || referenceFrame == null
                    ? Icons.layers_outlined
                    : localizationFresh
                    ? Icons.my_location_rounded
                    : Icons.location_disabled_rounded,
                size: 20,
              ),
              const SizedBox(width: 9),
              Expanded(
                child: Text(
                  mapStatusText,
                  style: const TextStyle(
                    fontWeight: FontWeight.w700,
                    fontSize: 12,
                  ),
                ),
              ),
              Text(
                missionTotal > 0
                    ? '$missionCompleted/$missionTotal${missionCurrentId == null ? '' : ' · #$missionCurrentId'}'
                    : missionStage,
                style: const TextStyle(color: Color(0xff475569), fontSize: 12),
              ),
            ],
          ),
        ),
        const SizedBox(height: 10),
        _Panel(
          title: isTotalStationMode ? '全局地图与划线路径' : '相对地图与划线路径',
          trailing: Text(
            mapFrameLabel,
            style: TextStyle(color: Color(0xff94a3b8), fontSize: 12),
          ),
          child: SizedBox(
            height: 480,
            child: !connected
                ? const _MapEmptyState(text: '连接小车后显示规划地图')
                : gridMap.isEmpty &&
                      plannedPaths.isEmpty &&
                      poseTrace.isEmpty &&
                      robotPose.isEmpty
                ? const _MapEmptyState(text: '等待路径规划器发布地图')
                : _EngineeringMapView(
                    lineRunning: lineRunning,
                    gridMap: gridMap,
                    plannedPaths: plannedPaths,
                    pathAnnotations: pathAnnotations,
                    robotPose: robotPose,
                    poseTrace: poseTrace,
                    showLivePose: localizationFresh && framesAligned,
                    relativeMode: isRelativeMode,
                  ),
          ),
        ),
        const SizedBox(height: 14),
        Row(
          children: [
            Expanded(
              child: _MetricCard(
                title: '航点',
                value: waypointCount == 0 ? '--' : '$waypointCount',
                note: isLocalPreview ? '图纸预览点' : '规划器轨迹点',
                icon: Icons.timeline_rounded,
              ),
            ),
            SizedBox(width: 12),
            Expanded(
              child: _MetricCard(
                title: '总长度',
                value: pathLength == 0
                    ? '--'
                    : '${pathLength.toStringAsFixed(2)}m',
                note: isLocalPreview ? '图纸预览长度' : '真实规划路径',
                icon: Icons.straighten_rounded,
              ),
            ),
          ],
        ),
        const SizedBox(height: 12),
        Row(
          children: [
            Expanded(
              child: _MetricCard(
                title: '实际里程',
                value: traveledLength == 0
                    ? '--'
                    : '${traveledLength.toStringAsFixed(2)}m',
                note: isRelativeMode ? '相对原点起累计' : '全局定位轨迹累计',
                icon: Icons.route_rounded,
              ),
            ),
            const SizedBox(width: 12),
            Expanded(
              child: _MetricCard(
                title: '路径偏差',
                value: currentDeviation == null
                    ? '--'
                    : '${(currentDeviation! * 1000).toStringAsFixed(0)}mm',
                note: isRelativeMode ? '相对坐标路径偏差' : '全局坐标路径偏差',
                icon: Icons.compare_arrows_rounded,
              ),
            ),
          ],
        ),
      ],
    );
  }
}

class _EngineeringMapView extends StatefulWidget {
  const _EngineeringMapView({
    required this.lineRunning,
    required this.gridMap,
    required this.plannedPaths,
    required this.pathAnnotations,
    required this.robotPose,
    required this.poseTrace,
    required this.showLivePose,
    required this.relativeMode,
    this.showExecutionLayers = true,
    this.previewContext = const {},
    this.drawingSelection,
    this.onDrawingSelectionChanged,
  });

  final bool lineRunning;
  final Map<String, dynamic> gridMap;
  final List<Map<String, dynamic>> plannedPaths;
  final List<Map<String, dynamic>> pathAnnotations;
  final Map<String, dynamic> robotPose;
  final List<List<double>> poseTrace;
  final bool showLivePose;
  final bool relativeMode;
  final bool showExecutionLayers;
  final Map<String, dynamic> previewContext;
  final Map<String, dynamic>? drawingSelection;
  final ValueChanged<Map<String, dynamic>?>? onDrawingSelectionChanged;

  @override
  State<_EngineeringMapView> createState() => _EngineeringMapViewState();
}

class _EngineeringMapViewState extends State<_EngineeringMapView> {
  final TransformationController controller = TransformationController();
  bool showDrawing = true;
  bool showPlan = true;
  bool showTrace = true;
  bool showRobot = true;
  String? selectedObjectId;
  Set<int> selectedGeometryIds = const {};
  late String _selectionMode;

  String get effectiveSelectionMode => _selectionMode;

  @override
  void initState() {
    super.initState();
    _selectionMode = 'logical_object';
  }

  bool get hasDiffPreview => widget.plannedPaths.any(
    (item) => (item['diff_kind']?.toString() ?? '').isNotEmpty,
  );

  bool get hasPrintingPaths =>
      widget.plannedPaths.any((item) => previewPathRole(item) == 'printing');

  @override
  void dispose() {
    controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => ClipRRect(
    borderRadius: BorderRadius.circular(8),
    child: Stack(
      children: [
        Positioned.fill(
          child: InteractiveViewer(
            transformationController: controller,
            minScale: 0.7,
            maxScale: 10,
            boundaryMargin: const EdgeInsets.all(160),
            child: LayoutBuilder(
              builder: (context, constraints) {
                // Keep the hit-test viewport identical to the painter's
                // viewport. A hard-coded size made taps drift after the
                // preview was resized or embedded in a different panel.
                final canvasSize = Size(
                  math.max(
                    1,
                    constraints.maxWidth.isFinite ? constraints.maxWidth : 760,
                  ),
                  math.max(
                    1,
                    constraints.maxHeight.isFinite
                        ? constraints.maxHeight
                        : 760,
                  ),
                );
                return GestureDetector(
                  behavior: HitTestBehavior.opaque,
                  onTapUp: widget.onDrawingSelectionChanged == null
                      ? null
                      : (details) => _selectPreviewObject(
                          details.localPosition,
                          canvasSize,
                        ),
                  child: RepaintBoundary(
                    child: CustomPaint(
                      size: canvasSize,
                      painter: _MapPainter(
                        lineRunning: widget.lineRunning,
                        gridMap: widget.gridMap,
                        plannedPaths: widget.plannedPaths,
                        pathAnnotations: widget.pathAnnotations,
                        robotPose: widget.robotPose,
                        poseTrace: widget.poseTrace,
                        showLivePose: widget.showLivePose,
                        showDrawing: showDrawing,
                        showPlan: widget.showExecutionLayers && showPlan,
                        showTrace: widget.showExecutionLayers && showTrace,
                        showRobot: widget.showExecutionLayers && showRobot,
                        selectedGeometryIds: selectedGeometryIds,
                      ),
                    ),
                  ),
                );
              },
            ),
          ),
        ),
        Positioned(
          left: 10,
          top: 10,
          child: widget.onDrawingSelectionChanged == null
              ? const SizedBox.shrink()
              : _SelectionModeControl(
                  mode: effectiveSelectionMode,
                  onChanged: (mode) {
                    if (mode == effectiveSelectionMode) return;
                    setState(() {
                      _selectionMode = mode;
                      selectedObjectId = null;
                      selectedGeometryIds = const {};
                    });
                    widget.onDrawingSelectionChanged?.call(null);
                    // The parent owns the selected scope. This callback is
                    // intentionally not sent as a drawing selection payload;
                    // the control remains local until the next tap.
                  },
                ),
        ),
        Positioned(
          left: 10,
          bottom: 48,
          child: Wrap(
            spacing: 6,
            runSpacing: 6,
            children: [
              if (hasPrintingPaths)
                _MapLayerChip(
                  '划线路径',
                  const Color(0xff2563eb),
                  showDrawing,
                  () => setState(() => showDrawing = !showDrawing),
                ),
              if (widget.showExecutionLayers) ...[
                _MapLayerChip(
                  '转场路径',
                  const Color(0xffd97706),
                  showPlan,
                  () => setState(() => showPlan = !showPlan),
                ),
                _MapLayerChip(
                  '轨迹',
                  const Color(0xffea580c),
                  showTrace,
                  () => setState(() => showTrace = !showTrace),
                ),
                _MapLayerChip(
                  '车体',
                  const Color(0xff16a34a),
                  showRobot,
                  () => setState(() => showRobot = !showRobot),
                ),
              ],
            ],
          ),
        ),
        if (hasDiffPreview)
          Positioned(
            left: 10,
            top: widget.onDrawingSelectionChanged == null ? 10 : 52,
            child: const _MapDiffLegend(),
          ),
        Positioned(
          left: 10,
          bottom: 10,
          child: Container(
            padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 6),
            decoration: BoxDecoration(
              color: const Color(0xe6ffffff),
              border: Border.all(color: const Color(0xffcbd5e1)),
              borderRadius: BorderRadius.circular(6),
            ),
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                Icon(
                  widget.relativeMode
                      ? Icons.trip_origin_rounded
                      : Icons.language_rounded,
                  size: 15,
                  color: widget.relativeMode
                      ? const Color(0xffb45309)
                      : const Color(0xff047857),
                ),
                const SizedBox(width: 5),
                Text(
                  widget.relativeMode ? '相对原点 0,0' : '工程坐标系',
                  style: const TextStyle(
                    fontWeight: FontWeight.w700,
                    fontSize: 11,
                  ),
                ),
              ],
            ),
          ),
        ),
        Positioned(
          right: 10,
          bottom: 10,
          child: IconButton.filledTonal(
            tooltip: '自动缩放',
            onPressed: () => controller.value = Matrix4.identity(),
            icon: const Icon(Icons.fit_screen_rounded),
          ),
        ),
      ],
    ),
  );

  @override
  void didUpdateWidget(covariant _EngineeringMapView oldWidget) {
    super.didUpdateWidget(oldWidget);
    final selection = widget.drawingSelection;
    if (selection != null) {
      // The parent owns the durable selection. Always restore it after a map
      // rebuild so polling, preview enrichment or a transient empty context
      // cannot make the highlight disappear.
      selectedObjectId = selection['object_id']?.toString();
      selectedGeometryIds = (selection['geometry_ids'] as List? ?? const [])
          .whereType<num>()
          .map((value) => value.toInt())
          .toSet();
    } else {
      selectedObjectId = null;
      selectedGeometryIds = const {};
    }
  }

  Future<void> _selectPreviewObject(Offset position, Size canvasSize) async {
    final hits = mapPreviewHitCandidates(
      widget.plannedPaths,
      widget.gridMap,
      position,
      canvasSize,
    );
    if (hits.isEmpty) {
      // Empty taps are common after a pan/zoom. Do not silently cancel an
      // intentional target; the parent exposes an explicit cancel action.
      return;
    }
    final candidates = drawingSelectionCandidates(
      hits: hits,
      logicalObjects: widget.previewContext['logical_objects'],
      previewPaths: widget.plannedPaths,
      selectionMode: effectiveSelectionMode,
    );
    if (candidates.isEmpty) return;
    final previousObjectId = selectedObjectId;
    final previousGeometryIds = selectedGeometryIds;
    Map<String, dynamic>? candidate;
    if (candidates.length == 1) {
      candidate = candidates.single;
    } else {
      candidate = await _chooseOverlappingTarget(candidates);
      if (!mounted) return;
      if (candidate == null) {
        setState(() {
          selectedObjectId = previousObjectId;
          selectedGeometryIds = previousGeometryIds;
        });
        return;
      }
    }
    final objectId = candidate['object_id']?.toString();
    final geometryIds = (candidate['geometry_ids'] as List? ?? const [])
        .whereType<num>()
        .map((value) => value.toInt())
        .toSet();
    final sameSelection = objectId != null && objectId.isNotEmpty
        ? previousObjectId == objectId
        : previousObjectId == null &&
              geometryIds.length == previousGeometryIds.length &&
              previousGeometryIds.containsAll(geometryIds);
    if (sameSelection) {
      // Repeated taps keep the target stable. Clearing is an explicit action,
      // so a small finger movement or a delayed tap cannot lose the selection.
      return;
    }
    setState(() {
      selectedObjectId = objectId?.isNotEmpty == true ? objectId : null;
      selectedGeometryIds = geometryIds;
    });
    final rawObject = candidate['object'];
    final selection = objectId?.isNotEmpty == true && rawObject is Map
        ? logicalObjectDrawingSelection(
            object: Map<String, dynamic>.from(rawObject),
            projectId: widget.previewContext['project_id']?.toString() ?? '',
            variantId: widget.previewContext['variant_id']?.toString() ?? '',
          )
        : {
            'scope': candidate['scope']?.toString() == 'group'
                ? 'group'
                : 'geometry',
            'geometry_ids': geometryIds.toList(growable: false),
            'instance_id': (candidate['instance_id'] as num?)?.toInt(),
            'label': candidate['label']?.toString() ?? '所选图元',
            'project_id': widget.previewContext['project_id']?.toString() ?? '',
            'variant_id': widget.previewContext['variant_id']?.toString() ?? '',
          };
    widget.onDrawingSelectionChanged?.call(selection);
  }

  Future<Map<String, dynamic>?> _chooseOverlappingTarget(
    List<Map<String, dynamic>> candidates,
  ) async {
    var activeIndex = 0;
    setState(() {
      selectedObjectId = candidates.first['object_id']?.toString();
      selectedGeometryIds =
          (candidates.first['geometry_ids'] as List? ?? const [])
              .whereType<num>()
              .map((value) => value.toInt())
              .toSet();
    });
    return showModalBottomSheet<Map<String, dynamic>>(
      context: context,
      isScrollControlled: true,
      showDragHandle: true,
      constraints: const BoxConstraints(maxWidth: 520),
      builder: (sheetContext) => StatefulBuilder(
        builder: (context, setSheetState) => SafeArea(
          child: Padding(
            padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                const Text(
                  '请选择要修改的图形',
                  style: TextStyle(fontSize: 16, fontWeight: FontWeight.w700),
                ),
                const SizedBox(height: 4),
                const Text(
                  '该位置有多个重叠对象，点击名称可在图纸中预览。',
                  style: TextStyle(fontSize: 12, color: Color(0xff64748b)),
                ),
                const SizedBox(height: 10),
                ConstrainedBox(
                  constraints: const BoxConstraints(maxHeight: 260),
                  child: ListView.separated(
                    shrinkWrap: true,
                    itemCount: candidates.length,
                    separatorBuilder: (_, _) => const Divider(height: 1),
                    itemBuilder: (context, index) {
                      final candidate = candidates[index];
                      final geometryCount =
                          (candidate['geometry_ids'] as List? ?? const [])
                              .length;
                      final positionLabel = candidate['position_label']
                          ?.toString();
                      final selected = activeIndex == index;
                      return ListTile(
                        dense: true,
                        contentPadding: const EdgeInsets.symmetric(
                          horizontal: 4,
                        ),
                        leading: Icon(
                          selected
                              ? Icons.radio_button_checked_rounded
                              : Icons.radio_button_unchecked_rounded,
                          color: selected
                              ? const Color(0xff2563eb)
                              : const Color(0xff94a3b8),
                        ),
                        title: Text(
                          candidate['label']?.toString() ?? '未命名图形',
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                        ),
                        subtitle: Text(
                          [
                            if (positionLabel?.isNotEmpty == true)
                              positionLabel!,
                            geometryCount > 1
                                ? '完整图形 · $geometryCount 条线'
                                : '单条图元',
                          ].join(' · '),
                          style: const TextStyle(fontSize: 11),
                        ),
                        selected: selected,
                        selectedTileColor: const Color(0xffeff6ff),
                        shape: RoundedRectangleBorder(
                          borderRadius: BorderRadius.circular(6),
                        ),
                        onTap: () {
                          setSheetState(() => activeIndex = index);
                          final selected = candidates[index];
                          setState(() {
                            selectedObjectId = selected['object_id']
                                ?.toString();
                            selectedGeometryIds =
                                (selected['geometry_ids'] as List? ?? const [])
                                    .whereType<num>()
                                    .map((item) => item.toInt())
                                    .toSet();
                          });
                        },
                      );
                    },
                  ),
                ),
                const SizedBox(height: 12),
                Row(
                  mainAxisAlignment: MainAxisAlignment.end,
                  children: [
                    TextButton(
                      onPressed: () => Navigator.pop(sheetContext),
                      child: const Text('取消'),
                    ),
                    const SizedBox(width: 8),
                    FilledButton(
                      onPressed: () =>
                          Navigator.pop(sheetContext, candidates[activeIndex]),
                      child: const Text('确认选择'),
                    ),
                  ],
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

@visibleForTesting
List<Map<String, dynamic>> mapPreviewHitCandidates(
  List<Map<String, dynamic>> paths,
  Map<String, dynamic> gridMap,
  Offset position,
  Size size,
) {
  final points = paths
      .where((path) => path['points'] is List && path['geometry_id'] is num)
      .map(
        (path) => (
          id: (path['geometry_id'] as num).toInt(),
          points: (path['points'] as List)
              .whereType<List>()
              .where(
                (point) =>
                    point.length >= 2 && point[0] is num && point[1] is num,
              )
              .map(
                (point) => Offset(
                  (point[0] as num).toDouble(),
                  (point[1] as num).toDouble(),
                ),
              )
              .toList(),
        ),
      )
      .where((item) => item.points.isNotEmpty)
      .toList();
  if (points.isEmpty) return const [];
  final all = points.expand((item) => item.points).toList();
  final width = (gridMap['width'] as num?)?.toInt() ?? 0;
  final height = (gridMap['height'] as num?)?.toInt() ?? 0;
  final resolution = (gridMap['resolution'] as num?)?.toDouble() ?? 0;
  final originX = (gridMap['origin_x'] as num?)?.toDouble() ?? 0;
  final originY = (gridMap['origin_y'] as num?)?.toDouble() ?? 0;
  if (width > 0 && height > 0 && resolution > 0) {
    all.addAll([
      Offset(originX, originY),
      Offset(originX + width * resolution, originY + height * resolution),
    ]);
  }
  var minX = all.map((point) => point.dx).reduce(math.min);
  var maxX = all.map((point) => point.dx).reduce(math.max);
  var minY = all.map((point) => point.dy).reduce(math.min);
  var maxY = all.map((point) => point.dy).reduce(math.max);
  if (maxX - minX < 2) {
    minX -= 1;
    maxX += 1;
  }
  if (maxY - minY < 2) {
    minY -= 1;
    maxY += 1;
  }
  final paddingX = (maxX - minX) * .1;
  final paddingY = (maxY - minY) * .1;
  minX -= paddingX;
  maxX += paddingX;
  minY -= paddingY;
  maxY += paddingY;
  const margin = 42.0;
  var spanX = maxX - minX;
  var spanY = maxY - minY;
  final viewportWidth = math.max(1.0, size.width - margin * 2);
  final viewportHeight = math.max(1.0, size.height - margin * 2);
  final viewportAspect = viewportWidth / viewportHeight;
  final worldAspect = spanX / spanY;
  if (worldAspect < viewportAspect) {
    final extra = (spanY * viewportAspect - spanX) / 2;
    minX -= extra;
    maxX += extra;
    spanX = maxX - minX;
  } else if (worldAspect > viewportAspect) {
    final extra = (spanX / viewportAspect - spanY) / 2;
    minY -= extra;
    maxY += extra;
    spanY = maxY - minY;
  }
  final scale = math.min(viewportWidth / spanX, viewportHeight / spanY);
  Offset screen(Offset point) => Offset(
    margin + (point.dx - minX) * scale,
    margin + viewportHeight - (point.dy - minY) * scale,
  );
  // This is a screen-space tolerance. It stays usable for thin CAD lines at
  // both zoomed-out and zoomed-in levels instead of becoming an almost
  // impossible world-space hit target.
  const hitTolerance = 26.0;
  final hits = <int, Map<String, dynamic>>{};
  for (final item in points) {
    var closest = double.infinity;
    // Consecutive segments are always point[i - 1] -> point[i]. The closing
    // edge is handled separately below, so never include point[n] here.
    final segmentCount = math.max(0, item.points.length - 1);
    for (var index = 1; index <= segmentCount; index++) {
      final a = screen(item.points[index - 1]);
      final b = screen(item.points[index]);
      final delta = b - a;
      final t = delta.distanceSquared == 0
          ? 0.0
          : ((position - a).dx * delta.dx + (position - a).dy * delta.dy) /
                delta.distanceSquared;
      final distance = (position - (a + delta * t.clamp(0.0, 1.0))).distance;
      closest = math.min(closest, distance);
    }
    // Closed polygons are often encoded without repeating their first point.
    // Test the closing edge explicitly, otherwise the most useful edge can be
    // completely unselectable.
    if (item.points.length >= 3 &&
        (item.points.first - item.points.last).distance >= 0.001) {
      final a = screen(item.points.last);
      final b = screen(item.points.first);
      final delta = b - a;
      final t = delta.distanceSquared == 0
          ? 0.0
          : ((position - a).dx * delta.dx + (position - a).dy * delta.dy) /
                delta.distanceSquared;
      closest = math.min(
        closest,
        (position - (a + delta * t.clamp(0.0, 1.0))).distance,
      );
    }
    if (item.points.length == 1) {
      closest = (position - screen(item.points.single)).distance;
    }
    if (closest <= hitTolerance) {
      final existing = hits[item.id];
      if (existing == null || closest < (existing['distance'] as double)) {
        hits[item.id] = {'geometry_id': item.id, 'distance': closest};
      }
    }
  }
  final result = hits.values.toList(growable: false);
  result.sort(
    (left, right) =>
        (left['distance'] as double).compareTo(right['distance'] as double),
  );
  return result;
}

@visibleForTesting
List<Map<String, dynamic>> drawingSelectionCandidates({
  required List<Map<String, dynamic>> hits,
  required Object? logicalObjects,
  List<Map<String, dynamic>> previewPaths = const [],
  String selectionMode = 'logical_object',
}) {
  final objects = (logicalObjects as List? ?? const [])
      .whereType<Map>()
      .map(Map<String, dynamic>.from)
      .toList(growable: false);
  final byObjectId = <String, Map<String, dynamic>>{};
  final byPreviewGroup = <String, Map<String, dynamic>>{};
  final unowned = <int, Map<String, dynamic>>{};
  final entityMode = selectionMode == 'geometry';
  for (final hit in hits) {
    final geometryId = (hit['geometry_id'] as num?)?.toInt();
    if (geometryId == null) continue;
    final distance = (hit['distance'] as num?)?.toDouble() ?? double.infinity;
    if (entityMode) {
      final existing = unowned[geometryId];
      if (existing == null || distance < (existing['distance'] as double)) {
        unowned[geometryId] = {
          'label': '图元 $geometryId',
          'geometry_ids': [geometryId],
          'distance': distance,
          'scope': 'entity',
        };
      }
      continue;
    }
    final owners = logicalObjectsForGeometry(objects, geometryId);
    if (owners.isEmpty) {
      final hitPath = previewPaths.cast<Map<String, dynamic>?>().firstWhere(
        (path) => (path?['geometry_id'] as num?)?.toInt() == geometryId,
        orElse: () => null,
      );
      final objectId = hitPath?['logical_object_id']?.toString().trim() ?? '';
      final instance = (hitPath?['template_instance'] as num?)?.toInt();
      final groupKey = objectId.isNotEmpty
          ? 'object:$objectId'
          : instance != null && instance > 0
          ? 'instance:$instance'
          : '';
      if (groupKey.isNotEmpty) {
        final groupedIds =
            previewPaths
                .where((path) {
                  if (objectId.isNotEmpty) {
                    return path['logical_object_id']?.toString() == objectId;
                  }
                  return (path['template_instance'] as num?)?.toInt() ==
                      instance;
                })
                .map((path) => (path['geometry_id'] as num?)?.toInt())
                .whereType<int>()
                .toSet()
                .toList(growable: false)
              ..sort();
        final existing = byPreviewGroup[groupKey];
        if (existing == null || distance < (existing['distance'] as double)) {
          final templateType = hitPath?['template_type']?.toString().trim();
          byPreviewGroup[groupKey] = {
            'object_id': objectId.isNotEmpty ? objectId : groupKey,
            'instance_id': instance != null && instance > 0 ? instance : null,
            'label': hitPath?['label']?.toString().trim().isNotEmpty == true
                ? hitPath!['label'].toString().trim()
                : templateType?.isNotEmpty == true
                ? '$templateType ${instance ?? ''}'.trim()
                : '完整图形 ${instance ?? ''}'.trim(),
            'geometry_ids': groupedIds,
            'distance': distance,
            'scope': 'group',
            'fallback_group': true,
          };
        }
        continue;
      }
      unowned[geometryId] = {
        'label': '图元 $geometryId',
        'geometry_ids': [geometryId],
        'distance': distance,
      };
      continue;
    }
    for (final object in owners) {
      final objectId = object['object_id']?.toString() ?? '';
      if (objectId.isEmpty) continue;
      final existing = byObjectId[objectId];
      if (existing != null && (existing['distance'] as double) <= distance) {
        continue;
      }
      final geometryIds = (object['geometry_refs'] as List? ?? const [])
          .whereType<num>()
          .map((value) => value.toInt())
          .toList(growable: false);
      byObjectId[objectId] = {
        'object_id': objectId,
        'label': object['label']?.toString().trim().isNotEmpty == true
            ? object['label'].toString().trim()
            : '未命名图形',
        'geometry_ids': geometryIds,
        'distance': distance,
        'object': object,
        'position_label': _logicalObjectPositionLabel(
          geometryIds,
          previewPaths,
        ),
      };
    }
  }
  final result = [
    ...byObjectId.values,
    ...byPreviewGroup.values,
    ...unowned.values,
  ];
  result.sort((left, right) {
    final distance = (left['distance'] as double).compareTo(
      right['distance'] as double,
    );
    if (distance != 0) return distance;
    final leftCount = (left['geometry_ids'] as List).length;
    final rightCount = (right['geometry_ids'] as List).length;
    return leftCount.compareTo(rightCount);
  });
  return result;
}

class _SelectionModeControl extends StatelessWidget {
  const _SelectionModeControl({required this.mode, required this.onChanged});

  final String mode;
  final ValueChanged<String> onChanged;

  @override
  Widget build(BuildContext context) => DecoratedBox(
    decoration: BoxDecoration(
      color: const Color(0xe6ffffff),
      border: Border.all(color: const Color(0xffcbd5e1)),
      borderRadius: BorderRadius.circular(7),
    ),
    child: Padding(
      padding: const EdgeInsets.all(3),
      child: SegmentedButton<String>(
        segments: const [
          ButtonSegment<String>(
            value: 'logical_object',
            label: Text('完整图形'),
            icon: Icon(Icons.select_all_rounded, size: 15),
          ),
          ButtonSegment<String>(
            value: 'geometry',
            label: Text('单条线段'),
            icon: Icon(Icons.timeline_rounded, size: 15),
          ),
        ],
        selected: {mode},
        showSelectedIcon: false,
        style: ButtonStyle(
          visualDensity: VisualDensity.compact,
          textStyle: const WidgetStatePropertyAll(
            TextStyle(fontSize: 11, fontWeight: FontWeight.w700),
          ),
        ),
        onSelectionChanged: (values) {
          if (values.isNotEmpty) onChanged(values.first);
        },
      ),
    ),
  );
}

String? _logicalObjectPositionLabel(
  List<int> geometryIds,
  List<Map<String, dynamic>> previewPaths,
) {
  final selected = geometryIds.toSet();
  final points = <Offset>[];
  for (final path in previewPaths) {
    final geometryId = (path['geometry_id'] as num?)?.toInt();
    if (geometryId == null || !selected.contains(geometryId)) continue;
    for (final raw in path['points'] as List? ?? const []) {
      if (raw is List && raw.length >= 2 && raw[0] is num && raw[1] is num) {
        points.add(
          Offset((raw[0] as num).toDouble(), (raw[1] as num).toDouble()),
        );
      }
    }
  }
  if (points.isEmpty) return null;
  final minX = points.map((point) => point.dx).reduce(math.min);
  final maxX = points.map((point) => point.dx).reduce(math.max);
  final minY = points.map((point) => point.dy).reduce(math.min);
  final maxY = points.map((point) => point.dy).reduce(math.max);
  final centerX = (minX + maxX) / 2;
  final centerY = (minY + maxY) / 2;
  return '中心 ${centerX.toStringAsFixed(1)}, ${centerY.toStringAsFixed(1)} m';
}

class _MapDiffLegend extends StatelessWidget {
  const _MapDiffLegend();

  @override
  Widget build(BuildContext context) => Container(
    padding: const EdgeInsets.symmetric(horizontal: 9, vertical: 7),
    decoration: BoxDecoration(
      color: const Color(0xf2ffffff),
      border: Border.all(color: const Color(0xffcbd5e1)),
      borderRadius: BorderRadius.circular(6),
    ),
    child: const Wrap(
      spacing: 10,
      runSpacing: 5,
      children: [
        _MapDiffLegendItem('新增', Color(0xff2563eb)),
        _MapDiffLegendItem('删除', Color(0xffdc2626), dashed: true),
        _MapDiffLegendItem('修改后', Color(0xffd97706)),
        _MapDiffLegendItem('修改前', Color(0xfff59e0b), dashed: true),
        _MapDiffLegendItem('未变化', Color(0xff94a3b8)),
      ],
    ),
  );
}

class _MapDiffLegendItem extends StatelessWidget {
  const _MapDiffLegendItem(this.label, this.color, {this.dashed = false});

  final String label;
  final Color color;
  final bool dashed;

  @override
  Widget build(BuildContext context) => Row(
    mainAxisSize: MainAxisSize.min,
    children: [
      Container(
        width: 18,
        height: 3,
        decoration: BoxDecoration(
          color: dashed ? Colors.transparent : color,
          border: dashed ? Border.all(color: color, width: 1.5) : null,
        ),
      ),
      const SizedBox(width: 4),
      Text(
        label,
        style: const TextStyle(fontSize: 10, fontWeight: FontWeight.w700),
      ),
    ],
  );
}

class _MapLayerChip extends StatelessWidget {
  const _MapLayerChip(this.label, this.color, this.selected, this.onTap);

  final String label;
  final Color color;
  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) => FilterChip(
    selected: selected,
    onSelected: (_) => onTap(),
    showCheckmark: false,
    avatar: Container(
      width: 9,
      height: 9,
      decoration: BoxDecoration(color: color, shape: BoxShape.circle),
    ),
    label: Text(label),
    visualDensity: VisualDensity.compact,
    backgroundColor: const Color(0xe6ffffff),
    selectedColor: const Color(0xffffffff),
    side: const BorderSide(color: Color(0xffcbd5e1)),
    labelStyle: TextStyle(
      color: selected ? const Color(0xff0f172a) : const Color(0xff94a3b8),
      fontWeight: FontWeight.w700,
      fontSize: 12,
    ),
  );
}

class _RobotTelemetryPanel extends StatelessWidget {
  const _RobotTelemetryPanel({
    required this.obstacles,
    required this.obstacleAgeMs,
    required this.wheelSpeeds,
    required this.motorStatus,
    required this.battery,
  });

  final Map<String, dynamic> obstacles;
  final int? obstacleAgeMs;
  final Map<String, dynamic> wheelSpeeds;
  final Map<String, dynamic> motorStatus;
  final int? battery;

  String distance(String key) {
    final value = obstacles[key];
    return value is num ? '${value.toStringAsFixed(2)} m' : '--';
  }

  String speed(String key) {
    final value = wheelSpeeds[key];
    return value is num ? '${value.toStringAsFixed(2)} m/s' : '--';
  }

  @override
  Widget build(BuildContext context) => _CollapsiblePanel(
    title: '车辆遥测',
    statusText: obstacleAgeMs == null || obstacleAgeMs! > 1500
        ? '避障未接入'
        : (motorStatus['ready'] == true ? '遥测正常' : '电机待检'),
    statusColor:
        obstacleAgeMs != null &&
            obstacleAgeMs! <= 1500 &&
            motorStatus['ready'] == true
        ? const Color(0xff22c55e)
        : const Color(0xfff59e0b),
    child: Column(
      children: [
        Row(
          children: [
            Expanded(child: _TelemetryValue('前障碍', distance('front'))),
            Expanded(child: _TelemetryValue('后障碍', distance('back'))),
            Expanded(child: _TelemetryValue('左障碍', distance('left'))),
            Expanded(child: _TelemetryValue('右障碍', distance('right'))),
          ],
        ),
        const Divider(height: 18),
        Row(
          children: [
            Expanded(child: _TelemetryValue('左轮', speed('left_mps'))),
            Expanded(child: _TelemetryValue('右轮', speed('right_mps'))),
            Expanded(
              child: _TelemetryValue(
                'LN150 电池',
                battery == null ? '--' : '$battery%',
              ),
            ),
          ],
        ),
        if ((motorStatus['error']?.toString() ?? '').isNotEmpty) ...[
          const SizedBox(height: 10),
          Text(
            motorStatus['error'].toString(),
            style: const TextStyle(color: Color(0xfff87171), fontSize: 12),
          ),
        ],
      ],
    ),
  );
}

class _TelemetryValue extends StatelessWidget {
  const _TelemetryValue(this.label, this.value);
  final String label;
  final String value;

  @override
  Widget build(BuildContext context) => Column(
    children: [
      Text(
        label,
        style: const TextStyle(color: Color(0xffa8b4c7), fontSize: 11),
      ),
      const SizedBox(height: 3),
      Text(
        value,
        style: const TextStyle(fontWeight: FontWeight.w700, fontSize: 13),
      ),
    ],
  );
}

class _MapEmptyState extends StatelessWidget {
  const _MapEmptyState({required this.text});
  final String text;

  @override
  Widget build(BuildContext context) => Center(
    child: Column(
      mainAxisSize: MainAxisSize.min,
      children: [
        const Icon(Icons.map_outlined, size: 42, color: Color(0xff64748b)),
        const SizedBox(height: 12),
        Text(text, style: const TextStyle(color: Color(0xff94a3b8))),
      ],
    ),
  );
}
