part of '../main.dart';

enum _DrawingTool { select, line, rectangle, circle, freehand }

const _printingPathColor = Color(0xff60a5fa);
const _travelPathColor = Color(0xfff97316);
const _selectedPathColor = Color(0xffeab308);
const _draftPathColor = Color(0xff22c55e);
const _warningPathColor = Color(0xffa855f7);
const _errorPathColor = Color(0xffef4444);

@visibleForTesting
List<Map<String, dynamic>> drawingVersionsForFile(
  Object? value,
  String fileName,
) {
  if (value is! List) return const [];
  final versions = value
      .whereType<Map>()
      .map(Map<String, dynamic>.from)
      .toList(growable: false);
  final current = versions.cast<Map<String, dynamic>?>().firstWhere(
    (item) => item?['file_name']?.toString() == fileName,
    orElse: () => null,
  );
  final drawingId = current?['drawing_id']?.toString();
  if (drawingId == null || drawingId.isEmpty) return const [];
  return versions
      .where((item) => item['drawing_id']?.toString() == drawingId)
      .toList(growable: false);
}

@visibleForTesting
String drawingVersionDiffLabel(Map<String, dynamic> version) {
  final diff = version['geometry_diff'];
  final counts = diff is Map ? diff['counts'] : null;
  if (counts is! Map) return '无结构化差异记录';
  return '新增 ${counts['added'] ?? 0} · 修改 ${counts['modified'] ?? 0} · 删除 ${counts['removed'] ?? 0}';
}

@visibleForTesting
String drawingVersionAffectedLabel(Map<String, dynamic> version) {
  final diff = version['geometry_diff'];
  if (diff is! Map) return '';
  List<String> ids(Object? value, {bool modified = false}) {
    if (value is! List) return const [];
    return [
      for (final item in value.whereType<Map>())
        if ((modified && item['after'] is Map
                ? (item['after'] as Map)['id']
                : item['id'])
            case final id?)
          '#$id',
    ];
  }

  final added = ids(diff['added']);
  final changed = ids(diff['modified'], modified: true);
  final removed = ids(diff['removed']);
  return [
    if (added.isNotEmpty) '新增 ${added.join('、')}',
    if (changed.isNotEmpty) '修改 ${changed.join('、')}',
    if (removed.isNotEmpty) '删除 ${removed.join('、')}',
  ].join('；');
}

@visibleForTesting
String drawingResultArtifactLabel(Map<String, dynamic> mission) {
  int listLength(String key) {
    final value = mission[key];
    return value is List ? value.length : 0;
  }

  final plannedPaths = listLength('planned_paths');
  final plannedSegments = listLength('planned_segments');
  final actualTrace = listLength('actual_trace');
  return '规划路径 $plannedPaths 条 · 执行分段 $plannedSegments 段 · 实际轨迹 $actualTrace 点';
}

class _SketchPath {
  _SketchPath(
    this.points, {
    this.groupId,
    this.entityId,
    this.nativeGeometry,
    this.nativePoints,
  });

  List<Offset> points;
  final int? groupId;
  final int? entityId;
  final Map<String, dynamic>? nativeGeometry;
  final List<Offset>? nativePoints;

  _SketchPath copy() => _SketchPath(
    List<Offset>.from(points),
    groupId: groupId,
    entityId: entityId,
    nativeGeometry: nativeGeometry,
    nativePoints: nativePoints,
  );
}

class _DrawingEditorPage extends StatefulWidget {
  const _DrawingEditorPage({
    required this.device,
    required this.apiReady,
    required this.previewMode,
    required this.localizationSource,
    this.initialFileName,
    this.existingFileNames = const [],
  });

  final RoverDevice device;
  final bool apiReady;
  final bool previewMode;
  final String localizationSource;
  final String? initialFileName;
  final List<String> existingFileNames;

  @override
  State<_DrawingEditorPage> createState() => _DrawingEditorPageState();
}

class _DrawingEditorPageState extends State<_DrawingEditorPage> {
  double pixelsPerMeter = 42;
  final List<_SketchPath> paths = [];
  final List<List<_SketchPath>> undoStack = [];
  final List<List<_SketchPath>> redoStack = [];
  final TransformationController viewController = TransformationController();
  _DrawingTool tool = _DrawingTool.select;
  _SketchPath? draft;
  Offset dragStart = Offset.zero;
  Offset cursorWorld = Offset.zero;
  Size canvasSize = Size.zero;
  int? selectedIndex;
  bool wholeShapeSelected = false;
  Offset? doubleTapPosition;
  Map<int, List<Offset>>? selectionGroupStartPoints;
  int _templateInsertCount = 0;
  int _nextShapeGroupId = 0;
  bool busy = false;
  bool snapEnabled = true;
  double snapStep = 0.1;
  bool selectionDragRecorded = false;
  String status = '单位：米 · 保存前请核对尺寸';
  bool transformingView = false;
  bool transformingSelection = false;
  Matrix4 gestureBaseTransform = Matrix4.identity();
  Offset gestureStartFocal = Offset.zero;
  Offset selectionGestureCenter = Offset.zero;
  List<Offset>? selectionStartPoints;
  String? editingFileName;
  bool templateLibraryExpanded = true;
  bool _hasUnsavedChanges = false;
  Map<String, dynamic>? _liveCheckCache;
  int _liveCheckRevision = 0;
  int _computedLiveCheckRevision = -1;
  final List<String> _availableFileNames = [];
  List<Map<String, dynamic>> _retainedGeometries = [];

  bool get _editingExistingDrawing => editingFileName != null;

  String get _editableBaseName {
    final fileName = editingFileName!;
    return fileName.toLowerCase().endsWith('.json')
        ? fileName.substring(0, fileName.length - 5)
        : fileName;
  }

  @override
  void initState() {
    super.initState();
    editingFileName = widget.initialFileName;
    _availableFileNames.addAll(widget.existingFileNames);
    if (editingFileName case final fileName?
        when !_availableFileNames.contains(fileName)) {
      _availableFileNames.add(fileName);
    }
    if (_editingExistingDrawing) {
      unawaited(_loadExistingDrawing());
    }
  }

  @override
  void dispose() {
    viewController.dispose();
    super.dispose();
  }

  @override
  void didUpdateWidget(covariant _DrawingEditorPage oldWidget) {
    super.didUpdateWidget(oldWidget);
    for (final fileName in widget.existingFileNames) {
      if (!_availableFileNames.contains(fileName)) {
        _availableFileNames.add(fileName);
      }
    }
  }

  Offset _toWorld(Offset local) => Offset(
    (viewController.toScene(local).dx - canvasSize.width / 2) / pixelsPerMeter,
    (canvasSize.height / 2 - viewController.toScene(local).dy) / pixelsPerMeter,
  );

  void _fitDrawingToCanvas() {
    if (paths.isEmpty || canvasSize.width <= 0 || canvasSize.height <= 0) {
      setState(() {
        pixelsPerMeter = 42;
        viewController.value = Matrix4.identity();
      });
      return;
    }
    final points = [for (final path in paths) ...path.points];
    if (points.isEmpty) return;
    final minX = points.map((point) => point.dx).reduce(math.min);
    final maxX = points.map((point) => point.dx).reduce(math.max);
    final minY = points.map((point) => point.dy).reduce(math.min);
    final maxY = points.map((point) => point.dy).reduce(math.max);
    final width = math.max(maxX - minX, 0.1);
    final height = math.max(maxY - minY, 0.1);
    final availableWidth = math.max(canvasSize.width - 72, 80);
    final availableHeight = math.max(canvasSize.height - 72, 80);
    final fittedScale = math
        .min(availableWidth / width, availableHeight / height)
        .clamp(20.0, 96.0);
    setState(() {
      pixelsPerMeter = fittedScale;
      viewController.value = Matrix4.identity();
      selectedIndex = null;
      cursorWorld = Offset.zero;
    });
  }

  void _gestureStart(ScaleStartDetails details) {
    final selected = selectedIndex;
    final hit = _nearestPath(_toWorld(details.localFocalPoint));
    final pinchOnSelection =
        details.pointerCount > 1 &&
        tool == _DrawingTool.select &&
        selected != null &&
        hit != null &&
        _selectionContains(hit);
    transformingSelection = pinchOnSelection;
    transformingView = details.pointerCount > 1 && !pinchOnSelection;
    gestureBaseTransform = viewController.value.clone();
    gestureStartFocal = details.localFocalPoint;
    if (transformingSelection) {
      draft = null;
      selectionDragRecorded = false;
      selectionGroupStartPoints = {
        for (final index in _selectionIndices())
          index: List<Offset>.from(paths[index].points),
      };
      final points = selectionGroupStartPoints!.values.expand((value) => value);
      final minX = points.map((point) => point.dx).reduce(math.min);
      final maxX = points.map((point) => point.dx).reduce(math.max);
      final minY = points.map((point) => point.dy).reduce(math.min);
      final maxY = points.map((point) => point.dy).reduce(math.max);
      selectionGestureCenter = Offset((minX + maxX) / 2, (minY + maxY) / 2);
      setState(() => status = '双指捏合可直接缩放选中图形');
      return;
    }
    if (transformingView) {
      draft = null;
      selectionDragRecorded = false;
      selectionStartPoints = null;
      selectionGroupStartPoints = null;
      setState(() {});
      return;
    }
    _start(
      DragStartDetails(
        localPosition: details.localFocalPoint,
        globalPosition: details.focalPoint,
      ),
    );
  }

  void _gestureUpdate(ScaleUpdateDetails details) {
    if (transformingSelection) {
      if (!selectionDragRecorded) {
        _recordChange();
        selectionDragRecorded = true;
      }
      final factor = details.scale.clamp(0.05, 20.0).toDouble();
      for (final entry in selectionGroupStartPoints!.entries) {
        paths[entry.key].points = entry.value
            .map(
              (point) =>
                  selectionGestureCenter +
                  (point - selectionGestureCenter) * factor,
            )
            .toList();
      }
      setState(
        () => status = '正在按 ${(factor * 100).toStringAsFixed(0)}% 缩放选中图形',
      );
      return;
    }
    if (details.pointerCount > 1 || transformingView) {
      if (!transformingView) {
        transformingView = true;
        draft = null;
        selectionDragRecorded = false;
        gestureBaseTransform = viewController.value.clone();
        gestureStartFocal = details.localFocalPoint;
        selectionStartPoints = null;
        selectionGroupStartPoints = null;
      }
      final focal = details.localFocalPoint;
      final next = Matrix4.identity()
        ..translateByDouble(focal.dx, focal.dy, 0, 1)
        ..rotateZ(details.rotation)
        ..scaleByDouble(details.scale, details.scale, 1, 1)
        ..translateByDouble(-gestureStartFocal.dx, -gestureStartFocal.dy, 0, 1)
        ..multiply(gestureBaseTransform);
      viewController.value = next;
      setState(() {});
      return;
    }
    _update(
      DragUpdateDetails(
        localPosition: details.localFocalPoint,
        globalPosition: details.focalPoint,
      ),
    );
  }

  void _gestureEnd(ScaleEndDetails details) {
    if (transformingSelection) {
      transformingSelection = false;
      draft = null;
      selectionDragRecorded = false;
      selectionGroupStartPoints = null;
      _invalidateLiveCheck();
      setState(() => status = '图形缩放完成');
      return;
    }
    if (transformingView) {
      transformingView = false;
      draft = null;
      selectionStartPoints = null;
      selectionGroupStartPoints = null;
      setState(() {});
      return;
    }
    _end(
      DragEndDetails(
        primaryVelocity: details.velocity.pixelsPerSecond.distance,
      ),
    );
  }

  List<_SketchPath> _snapshot() => paths.map((path) => path.copy()).toList();

  void _recordChange() {
    undoStack.add(_snapshot());
    if (undoStack.length > 50) undoStack.removeAt(0);
    redoStack.clear();
    _hasUnsavedChanges = true;
    _invalidateLiveCheck();
  }

  void _restore(List<_SketchPath> snapshot) {
    paths
      ..clear()
      ..addAll(snapshot.map((path) => path.copy()));
    _clearSelectionState();
    _invalidateLiveCheck();
  }

  void _invalidateLiveCheck() {
    _liveCheckRevision++;
  }

  void _clearSelectionState() {
    selectedIndex = null;
    wholeShapeSelected = false;
    selectionStartPoints = null;
    selectionGroupStartPoints = null;
    selectionDragRecorded = false;
  }

  void _clearSelection({String message = '已取消选中'}) {
    if (selectedIndex == null && !wholeShapeSelected) return;
    setState(() {
      _clearSelectionState();
      status = message;
    });
  }

  void _deleteSelected() {
    final indices = _selectionIndices().toList()
      ..sort((a, b) => b.compareTo(a));
    if (indices.isEmpty) return;
    _recordChange();
    setState(() {
      for (final index in indices) {
        paths.removeAt(index);
      }
      _clearSelectionState();
      status = indices.length > 1 ? '已删除整个图形' : '已删除选中线段';
    });
  }

  void _undo() {
    if (undoStack.isEmpty) return;
    redoStack.add(_snapshot());
    setState(() => _restore(undoStack.removeLast()));
  }

  void _redo() {
    if (redoStack.isEmpty) return;
    undoStack.add(_snapshot());
    setState(() => _restore(redoStack.removeLast()));
  }

  Offset _snap(Offset point) {
    if (!snapEnabled) return point;
    var snapped = Offset(
      (point.dx / snapStep).round() * snapStep,
      (point.dy / snapStep).round() * snapStep,
    );
    final threshold = math.max(0.08, 8 / pixelsPerMeter);
    for (final path in paths) {
      for (final candidate in path.points) {
        if ((candidate - point).distance <= threshold) return candidate;
      }
    }
    return snapped;
  }

  void _start(DragStartDetails details) {
    final rawWorld = _toWorld(details.localPosition);
    cursorWorld = rawWorld;
    if (tool == _DrawingTool.select) {
      dragStart = rawWorld;
      final hit = _nearestPath(rawWorld);
      final keepWholeSelection =
          wholeShapeSelected &&
          hit != null &&
          selectedIndex != null &&
          _selectionContains(hit);
      wholeShapeSelected = keepWholeSelection;
      selectedIndex = hit;
      selectionStartPoints = selectedIndex == null
          ? null
          : List<Offset>.from(paths[selectedIndex!].points);
      selectionGroupStartPoints = selectedIndex == null
          ? null
          : {
              for (final index in _selectionIndices())
                index: List<Offset>.from(paths[index].points),
            };
      selectionDragRecorded = false;
      setState(() {});
      return;
    }
    final world = _snap(rawWorld);
    dragStart = world;
    draft = _SketchPath([world, world]);
    setState(() {});
  }

  void _update(DragUpdateDetails details) {
    final rawWorld = _toWorld(details.localPosition);
    cursorWorld = rawWorld;
    if (tool == _DrawingTool.select && selectedIndex != null) {
      if (!selectionDragRecorded) {
        _recordChange();
        selectionDragRecorded = true;
      }
      var delta = rawWorld - dragStart;
      if (snapEnabled) {
        delta = Offset(
          (delta.dx / snapStep).round() * snapStep,
          (delta.dy / snapStep).round() * snapStep,
        );
      }
      final groupOriginal = selectionGroupStartPoints;
      if (groupOriginal != null) {
        for (final entry in groupOriginal.entries) {
          paths[entry.key].points = entry.value
              .map((point) => point + delta)
              .toList();
        }
      } else {
        final selected = paths[selectedIndex!];
        final original = selectionStartPoints ?? selected.points;
        selected.points = original.map((point) => point + delta).toList();
      }
      setState(() {});
      return;
    }
    final world = _snap(rawWorld);
    if (draft == null) return;
    switch (tool) {
      case _DrawingTool.line:
        draft!.points = [dragStart, world];
      case _DrawingTool.rectangle:
        draft!.points = [
          dragStart,
          Offset(world.dx, dragStart.dy),
          world,
          Offset(dragStart.dx, world.dy),
          dragStart,
        ];
      case _DrawingTool.circle:
        final radius = (world - dragStart).distance;
        draft!.points = [
          for (var index = 0; index <= 48; index++)
            dragStart +
                Offset(
                  radius * math.cos(index * math.pi * 2 / 48),
                  radius * math.sin(index * math.pi * 2 / 48),
                ),
        ];
      case _DrawingTool.freehand:
        if ((world - draft!.points.last).distance > 0.08) {
          draft!.points.add(world);
        }
      case _DrawingTool.select:
        break;
    }
    setState(() {});
  }

  void _end(DragEndDetails details) {
    if (draft != null && draft!.points.length > 1) {
      final length = draft!.points
          .asMap()
          .entries
          .skip(1)
          .fold<double>(
            0,
            (sum, entry) =>
                sum + (entry.value - draft!.points[entry.key - 1]).distance,
          );
      if (length > 0.02) {
        _recordChange();
        paths.addAll(_groupLoadedSegments([draft!.points]));
      }
    }
    draft = null;
    selectionDragRecorded = false;
    selectionStartPoints = null;
    selectionGroupStartPoints = null;
    setState(() {});
  }

  int? _nearestPath(Offset world) {
    final values = viewController.value.storage;
    final viewScale = math.sqrt(values[0] * values[0] + values[1] * values[1]);
    var bestDistance = (18 / (pixelsPerMeter * math.max(viewScale, 0.01)))
        .clamp(0.08, 0.5)
        .toDouble();
    int? best;
    for (var index = 0; index < paths.length; index++) {
      final points = paths[index].points;
      for (var pointIndex = 0; pointIndex < points.length; pointIndex++) {
        final distance = pointIndex == 0
            ? (points.first - world).distance
            : _distanceToSegment(
                world,
                points[pointIndex - 1],
                points[pointIndex],
              );
        if (distance < bestDistance) {
          bestDistance = distance;
          best = index;
        }
      }
    }
    return best;
  }

  bool _selectionContains(int index) {
    if (selectedIndex == null) return false;
    if (!wholeShapeSelected) return index == selectedIndex;
    final groupId = paths[selectedIndex!].groupId;
    return groupId == null
        ? index == selectedIndex
        : paths[index].groupId == groupId;
  }

  List<int> _selectionIndices() {
    final selected = selectedIndex;
    if (selected == null) return const [];
    if (!wholeShapeSelected) return [selected];
    final groupId = paths[selected].groupId;
    if (groupId == null) return [selected];
    return [
      for (var index = 0; index < paths.length; index++)
        if (paths[index].groupId == groupId) index,
    ];
  }

  Future<void> _reloadDrawingVersion(String fileName) async {
    if (!mounted) return;
    setState(() {
      editingFileName = fileName;
      if (!_availableFileNames.contains(fileName)) {
        _availableFileNames.add(fileName);
      }
      paths.clear();
      undoStack.clear();
      redoStack.clear();
      selectedIndex = null;
      wholeShapeSelected = false;
      selectionGroupStartPoints = null;
      selectionStartPoints = null;
      _hasUnsavedChanges = false;
      status = '正在载入图纸版本...';
    });
    await _loadExistingDrawing();
    if (mounted && paths.isNotEmpty) {
      setState(() {
        status = '已载入图纸版本，可以继续手动编辑';
      });
    }
  }

  Future<void> _showVersionHistory() async {
    final currentFile = editingFileName;
    if (currentFile == null || busy) return;
    if (_hasUnsavedChanges) {
      setState(() => status = '当前图纸有未保存修改，请先保存后再查看或回退版本');
      return;
    }
    if (widget.previewMode || !widget.apiReady) {
      setState(() => status = '后端服务就绪后才能读取和回退图纸版本');
      return;
    }
    setState(() {
      busy = true;
      status = '正在读取图纸版本...';
    });
    try {
      final result = await _get('/api/drawings/versions');
      final versions = drawingVersionsForFile(result['versions'], currentFile);
      if (!mounted) return;
      setState(() => busy = false);
      final selected = await showDialog<Map<String, dynamic>>(
        context: context,
        builder: (context) => AlertDialog(
          title: const Text('图纸版本与差异'),
          content: SizedBox(
            width: 520,
            child: versions.isEmpty
                ? const Text('当前图纸没有可用的版本记录。')
                : ListView.separated(
                    shrinkWrap: true,
                    itemCount: versions.length,
                    separatorBuilder: (_, _) => const Divider(height: 1),
                    itemBuilder: (context, index) {
                      final version = versions[index];
                      final fileName = version['file_name']?.toString() ?? '';
                      final isCurrent = fileName == currentFile;
                      final affected = drawingVersionAffectedLabel(version);
                      final pathImpact = version['path_impact'];
                      final requiresReplan =
                          pathImpact is Map &&
                          pathImpact['requires_replan'] == true;
                      return ExpansionTile(
                        tilePadding: EdgeInsets.zero,
                        childrenPadding: const EdgeInsets.only(bottom: 8),
                        title: Text(
                          'V${version['version'] ?? '-'} · ${isCurrent ? '当前版本' : fileName}',
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                        ),
                        subtitle: Text(
                          drawingVersionDiffLabel(version),
                          style: const TextStyle(fontSize: 12),
                        ),
                        children: [
                          Align(
                            alignment: Alignment.centerLeft,
                            child: Text(
                              version['change_summary']
                                          ?.toString()
                                          .trim()
                                          .isNotEmpty ==
                                      true
                                  ? version['change_summary'].toString()
                                  : '此版本没有修改说明',
                              style: const TextStyle(
                                color: Color(0xff64748b),
                                fontSize: 12,
                              ),
                            ),
                          ),
                          if (affected.isNotEmpty) ...[
                            const SizedBox(height: 5),
                            Align(
                              alignment: Alignment.centerLeft,
                              child: Text(
                                affected,
                                style: const TextStyle(
                                  color: Color(0xff334155),
                                  fontSize: 12,
                                  fontWeight: FontWeight.w600,
                                ),
                              ),
                            ),
                          ],
                          if (requiresReplan) ...[
                            const SizedBox(height: 5),
                            const Align(
                              alignment: Alignment.centerLeft,
                              child: Text(
                                '此版本修改了喷印路径，执行前需要重新规划',
                                style: TextStyle(
                                  color: Color(0xffb45309),
                                  fontSize: 12,
                                ),
                              ),
                            ),
                          ],
                          const SizedBox(height: 8),
                          Align(
                            alignment: Alignment.centerRight,
                            child: FilledButton.tonalIcon(
                              onPressed: isCurrent
                                  ? null
                                  : () => Navigator.of(context).pop(version),
                              icon: const Icon(Icons.restore_rounded, size: 18),
                              label: Text(isCurrent ? '正在编辑' : '回退到此版本'),
                            ),
                          ),
                        ],
                      );
                    },
                  ),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.of(context).pop(),
              child: const Text('关闭'),
            ),
          ],
        ),
      );
      if (selected == null || !mounted) return;
      final selectedFile = selected['file_name']?.toString() ?? '';
      final confirmed = await showDialog<bool>(
        context: context,
        builder: (context) => AlertDialog(
          title: const Text('创建回退版本？'),
          content: Text('将基于 $selectedFile 创建一个新版本，现有版本和历史记录都会保留。'),
          actions: [
            TextButton(
              onPressed: () => Navigator.of(context).pop(false),
              child: const Text('取消'),
            ),
            FilledButton(
              onPressed: () => Navigator.of(context).pop(true),
              child: const Text('创建回退版本'),
            ),
          ],
        ),
      );
      if (confirmed != true || !mounted) return;
      setState(() {
        busy = true;
        status = '正在创建回退版本...';
      });
      final rollback = await _post(
        '/api/drawings/versions/${Uri.encodeComponent(selectedFile)}/rollback',
        const <String, dynamic>{},
      );
      if (rollback['ok'] != true) {
        if (mounted) {
          setState(
            () => status = rollback['message']?.toString() ?? '图纸版本回退失败',
          );
        }
        return;
      }
      final version = rollback['version'];
      final restoredFile = version is Map
          ? version['file_name']?.toString()
          : null;
      if (restoredFile == null || restoredFile.isEmpty) {
        if (mounted) setState(() => status = '后端没有返回回退后的图纸版本');
        return;
      }
      await _reloadDrawingVersion(restoredFile);
      if (mounted) {
        setState(() => status = '已创建并载入回退版本，原版本仍保留在历史中');
      }
    } catch (_) {
      if (mounted) {
        setState(() => status = '读取或回退图纸版本失败，请检查后端连接');
      }
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  void _selectWholeShape() {
    final position = doubleTapPosition;
    if (position == null || tool != _DrawingTool.select) return;
    final hit = _nearestPath(_toWorld(position));
    if (hit == null) return;
    setState(() {
      selectedIndex = hit;
      wholeShapeSelected = true;
      status = '已选中整个图形，拖动或捏合可整体编辑';
    });
  }

  double _distanceToSegment(Offset point, Offset start, Offset end) {
    final segment = end - start;
    final lengthSquared = segment.dx * segment.dx + segment.dy * segment.dy;
    if (lengthSquared <= 0.0000001) return (point - start).distance;
    final relative = point - start;
    final factor =
        ((relative.dx * segment.dx + relative.dy * segment.dy) / lengthSquared)
            .clamp(0.0, 1.0)
            .toDouble();
    return (point - (start + segment * factor)).distance;
  }

  double? _number(TextEditingController controller) =>
      double.tryParse(controller.text.trim());

  Future<void> _showPreciseCreateDialog() async {
    var preciseTool = switch (tool) {
      _DrawingTool.rectangle => _DrawingTool.rectangle,
      _DrawingTool.circle => _DrawingTool.circle,
      _ => _DrawingTool.line,
    };
    final first = TextEditingController(text: '0');
    final second = TextEditingController(text: '0');
    final third = TextEditingController(
      text: preciseTool == _DrawingTool.line ? '1' : '2',
    );
    final fourth = TextEditingController(
      text: preciseTool == _DrawingTool.rectangle ? '1' : '0',
    );
    final created = await showDialog<_SketchPath>(
      context: context,
      builder: (context) => StatefulBuilder(
        builder: (context, setDialogState) {
          final labels = switch (preciseTool) {
            _DrawingTool.rectangle => const ['X', 'Y', '宽度', '高度'],
            _DrawingTool.circle => const ['圆心 X', '圆心 Y', '半径', ''],
            _ => const ['起点 X', '起点 Y', '终点 X', '终点 Y'],
          };
          return AlertDialog(
            title: const Text('精确绘制'),
            content: SizedBox(
              width: 360,
              child: Column(
                mainAxisSize: MainAxisSize.min,
                children: [
                  SegmentedButton<_DrawingTool>(
                    segments: const [
                      ButtonSegment(
                        value: _DrawingTool.line,
                        icon: Icon(Icons.horizontal_rule_rounded),
                        label: Text('直线'),
                      ),
                      ButtonSegment(
                        value: _DrawingTool.rectangle,
                        icon: Icon(Icons.rectangle_outlined),
                        label: Text('矩形'),
                      ),
                      ButtonSegment(
                        value: _DrawingTool.circle,
                        icon: Icon(Icons.circle_outlined),
                        label: Text('圆'),
                      ),
                    ],
                    selected: {preciseTool},
                    onSelectionChanged: (value) =>
                        setDialogState(() => preciseTool = value.first),
                  ),
                  const SizedBox(height: 14),
                  for (
                    var index = 0;
                    index < (preciseTool == _DrawingTool.circle ? 3 : 4);
                    index++
                  ) ...[
                    TextField(
                      controller: [first, second, third, fourth][index],
                      keyboardType: const TextInputType.numberWithOptions(
                        decimal: true,
                        signed: true,
                      ),
                      decoration: InputDecoration(
                        labelText: '${labels[index]}（m）',
                      ),
                    ),
                    if (index < 3) const SizedBox(height: 8),
                  ],
                ],
              ),
            ),
            actions: [
              TextButton(
                onPressed: () => Navigator.pop(context),
                child: const Text('取消'),
              ),
              FilledButton(
                onPressed: () {
                  final values = [
                    first,
                    second,
                    third,
                    fourth,
                  ].map(_number).toList();
                  if (values
                      .take(preciseTool == _DrawingTool.circle ? 3 : 4)
                      .any((value) => value == null)) {
                    return;
                  }
                  final x = values[0]!;
                  final y = values[1]!;
                  _SketchPath? path;
                  if (preciseTool == _DrawingTool.line) {
                    path = _SketchPath([
                      Offset(x, y),
                      Offset(values[2]!, values[3]!),
                    ]);
                  } else if (preciseTool == _DrawingTool.rectangle &&
                      values[2]! > 0 &&
                      values[3]! > 0) {
                    final width = values[2]!;
                    final height = values[3]!;
                    path = _SketchPath([
                      Offset(x, y),
                      Offset(x + width, y),
                      Offset(x + width, y + height),
                      Offset(x, y + height),
                      Offset(x, y),
                    ]);
                  } else if (preciseTool == _DrawingTool.circle &&
                      values[2]! > 0) {
                    final radius = values[2]!;
                    path = _SketchPath([
                      for (var index = 0; index <= 64; index++)
                        Offset(x, y) +
                            Offset(
                              radius * math.cos(index * math.pi * 2 / 64),
                              radius * math.sin(index * math.pi * 2 / 64),
                            ),
                    ]);
                  }
                  if (path != null) Navigator.pop(context, path);
                },
                child: const Text('添加'),
              ),
            ],
          );
        },
      ),
    );
    first.dispose();
    second.dispose();
    third.dispose();
    fourth.dispose();
    if (!mounted || created == null) return;
    _recordChange();
    setState(() {
      final createdPaths = _groupLoadedSegments([created.points]);
      paths.addAll(createdPaths);
      selectedIndex = paths.length - 1;
      tool = _DrawingTool.select;
      status = '已按精确尺寸添加图形';
    });
  }

  Future<void> _editSelected() async {
    final index = selectedIndex;
    if (index == null) return;
    final indices = _selectionIndices();
    final selectedPoints = indices
        .expand((item) => paths[item].points)
        .toList();
    if (selectedPoints.isEmpty) return;
    final minX = selectedPoints.map((point) => point.dx).reduce(math.min);
    final maxX = selectedPoints.map((point) => point.dx).reduce(math.max);
    final minY = selectedPoints.map((point) => point.dy).reduce(math.min);
    final maxY = selectedPoints.map((point) => point.dy).reduce(math.max);
    final controllers = [minX, minY, maxX - minX, maxY - minY]
        .map((value) => TextEditingController(text: value.toStringAsFixed(3)))
        .toList();
    final values = await showDialog<List<double>>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('对象属性'),
        content: SizedBox(
          width: 340,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              for (var i = 0; i < 4; i++) ...[
                TextField(
                  controller: controllers[i],
                  keyboardType: const TextInputType.numberWithOptions(
                    decimal: true,
                    signed: true,
                  ),
                  decoration: InputDecoration(
                    labelText: '${const ['X', 'Y', '宽度', '高度'][i]}（m）',
                  ),
                ),
                if (i < 3) const SizedBox(height: 8),
              ],
            ],
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('取消'),
          ),
          FilledButton(
            onPressed: () {
              final parsed = controllers.map(_number).toList();
              if (parsed.any((value) => value == null) ||
                  parsed[2]! < 0 ||
                  parsed[3]! < 0 ||
                  (parsed[2] == 0 && parsed[3] == 0)) {
                return;
              }
              Navigator.pop(context, parsed.cast<double>());
            },
            child: const Text('应用'),
          ),
        ],
      ),
    );
    for (final controller in controllers) {
      controller.dispose();
    }
    if (!mounted || values == null) return;
    _recordChange();
    final oldWidth = maxX - minX;
    final oldHeight = maxY - minY;
    setState(() {
      for (final item in indices) {
        paths[item].points = paths[item].points
            .map(
              (point) => Offset(
                oldWidth == 0
                    ? values[0]
                    : values[0] + (point.dx - minX) / oldWidth * values[2],
                oldHeight == 0
                    ? values[1]
                    : values[1] + (point.dy - minY) / oldHeight * values[3],
              ),
            )
            .toList();
      }
      status = indices.length > 1 ? '整体图形尺寸已更新' : '对象尺寸已更新';
    });
  }

  Future<void> _scaleSelected() async {
    final index = selectedIndex;
    if (index == null || index < 0 || index >= paths.length) return;
    final indices = _selectionIndices();
    final points = indices.expand((item) => paths[item].points).toList();
    if (points.length < 2) return;
    final minX = points.map((point) => point.dx).reduce(math.min);
    final maxX = points.map((point) => point.dx).reduce(math.max);
    final minY = points.map((point) => point.dy).reduce(math.min);
    final maxY = points.map((point) => point.dy).reduce(math.max);
    final center = Offset((minX + maxX) / 2, (minY + maxY) / 2);
    final controller = TextEditingController(text: '100');
    final percentage = await showDialog<double>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('缩放选中图形'),
        content: TextField(
          controller: controller,
          autofocus: true,
          keyboardType: const TextInputType.numberWithOptions(decimal: true),
          decoration: const InputDecoration(
            labelText: '缩放比例（%）',
            hintText: '例如 150 或 50',
            suffixText: '%',
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('取消'),
          ),
          FilledButton(
            onPressed: () {
              final value = double.tryParse(controller.text.trim());
              if (value == null || !value.isFinite || value <= 0) return;
              Navigator.pop(context, value);
            },
            child: const Text('应用'),
          ),
        ],
      ),
    );
    controller.dispose();
    if (!mounted || percentage == null || percentage == 100) return;
    _recordChange();
    final factor = percentage / 100;
    setState(() {
      for (final item in indices) {
        paths[item].points = paths[item].points
            .map((point) => center + (point - center) * factor)
            .toList();
      }
      status = wholeShapeSelected
          ? '已按 ${percentage.toStringAsFixed(1)}% 缩放整个图形'
          : '已按 ${percentage.toStringAsFixed(1)}% 缩放选中线段';
    });
  }

  Future<Map<String, dynamic>> _post(String endpoint, Object body) async {
    if (widget.previewMode) {
      throw StateError('布局预览模式不会发送后端请求');
    }
    if (!widget.apiReady) {
      throw StateError('后端服务尚未就绪，请稍后重试');
    }
    final client = HttpClient()..connectionTimeout = const Duration(seconds: 5);
    try {
      final request = await client.postUrl(
        Uri.parse('http://${widget.device.ip}:${widget.device.port}$endpoint'),
      );
      request.headers.contentType = ContentType.json;
      request.write(jsonEncode(body));
      final response = await request.close().timeout(
        const Duration(seconds: 20),
      );
      final decoded = jsonDecode(await BackendClient.readText(response));
      if (decoded is! Map) throw const FormatException('响应格式无效');
      return Map<String, dynamic>.from(decoded);
    } finally {
      client.close(force: true);
    }
  }

  Future<Map<String, dynamic>> _get(String endpoint) async {
    if (widget.previewMode) {
      throw StateError('布局预览模式不会读取小车图纸');
    }
    if (!widget.apiReady) {
      throw StateError('后端服务尚未就绪，请稍后重试');
    }
    final client = HttpClient()..connectionTimeout = const Duration(seconds: 5);
    try {
      final request = await client.getUrl(
        Uri.parse('http://${widget.device.ip}:${widget.device.port}$endpoint'),
      );
      final response = await request.close().timeout(
        const Duration(seconds: 12),
      );
      final decoded = jsonDecode(await BackendClient.readText(response));
      if (decoded is! Map) throw const FormatException('响应格式无效');
      return Map<String, dynamic>.from(decoded);
    } finally {
      client.close(force: true);
    }
  }

  Future<void> _exportCad(String extension) async {
    final format = extension.toUpperCase();
    final fileName = editingFileName;
    if (fileName == null || fileName.isEmpty || _hasUnsavedChanges) {
      setState(() => status = '请先保存当前图纸，再导出最新 $format');
      return;
    }
    if (widget.previewMode || !widget.apiReady) {
      setState(() => status = '后端服务就绪后才能导出 $format');
      return;
    }
    setState(() {
      busy = true;
      status = '正在生成 $format...';
    });
    final client = HttpClient()..connectionTimeout = const Duration(seconds: 5);
    try {
      final request = await client.getUrl(
        Uri.parse(
          'http://${widget.device.ip}:${widget.device.port}/api/drawings/'
          '${Uri.encodeComponent(fileName)}/export-$extension',
        ),
      );
      final response = await request.close().timeout(
        const Duration(seconds: 120),
      );
      final bytes = await BackendClient.readBytes(response);
      if (response.statusCode != HttpStatus.ok || bytes.isEmpty) {
        var message = '$format 导出失败';
        try {
          final decoded = jsonDecode(utf8.decode(bytes));
          if (decoded is Map && decoded['message'] != null) {
            message = decoded['message'].toString();
          }
        } catch (_) {}
        throw StateError(message);
      }
      final targetName =
          '${fileName.replaceFirst(RegExp(r'\.json$'), '')}.$extension';
      final saved = await FilePicker.platform.saveFile(
        dialogTitle: '导出 $format 图纸',
        fileName: targetName,
        type: FileType.custom,
        allowedExtensions: [extension],
        bytes: Uint8List.fromList(bytes),
      );
      if (!mounted) return;
      setState(() {
        status = saved == null ? '已取消导出' : '$format 已导出：$targetName';
      });
    } catch (error) {
      if (mounted) {
        final detail = error.toString().replaceFirst('Bad state: ', '');
        setState(
          () => status = detail.contains('导出失败')
              ? detail
              : '$format 导出失败，请检查后端和图纸格式',
        );
      }
    } finally {
      client.close(force: true);
      if (mounted) setState(() => busy = false);
    }
  }

  Offset? _pointFromRaw(Object? raw) {
    if (raw is List && raw.length >= 2 && raw[0] is num && raw[1] is num) {
      return Offset((raw[0] as num).toDouble(), (raw[1] as num).toDouble());
    }
    if (raw is Map) {
      final value = Map<String, dynamic>.from(raw);
      final x = value['x'] ?? value['position_x'];
      final y = value['y'] ?? value['position_y'];
      if (x is num && y is num) return Offset(x.toDouble(), y.toDouble());
    }
    return null;
  }

  List<_SketchPath> _pathsFromDrawing(Map<String, dynamic> payload) {
    final native = payload['geometries'];
    final previews = payload['geometry_paths'];
    if (native is List && native.isNotEmpty && previews is List) {
      final byId = {
        for (final g in native.whereType<Map>())
          g['id']: Map<String, dynamic>.from(g),
      };
      final restored = <_SketchPath>[];
      final shown = <Object?>{};
      for (final preview in previews.whereType<Map>()) {
        final id = preview['geometry_id'];
        final geometry = byId[id];
        if (geometry == null) continue;
        final points = (preview['points'] as List? ?? [])
            .map(_pointFromRaw)
            .whereType<Offset>()
            .toList();
        if (points.length < 2) continue;
        shown.add(id);
        restored.add(
          _SketchPath(
            points,
            entityId: id as int,
            nativeGeometry: geometry,
            nativePoints: List<Offset>.unmodifiable(points),
          ),
        );
      }
      _retainedGeometries = [
        for (final e in byId.entries)
          if (!shown.contains(e.key)) e.value,
      ];
      return restored;
    }
    final canonical = payload['geometries'];
    if (canonical is List) {
      if (canonical.any(
        (g) => g is Map && g['type'] != 'line' && g['type'] != 'polyline',
      )) {
        throw StateError('当前后端缺少带身份的精确曲线预览，请更新后端后再编辑');
      }
      final restored = _pathsFromCanonicalGeometries(canonical);
      if (restored.isNotEmpty) return restored;
    }
    final pointPaths = <List<Offset>>[];
    final rawSegments = payload['segments'];
    if (rawSegments is List) {
      for (final raw in rawSegments) {
        if (raw is! Map) continue;
        final segment = Map<String, dynamic>.from(raw);
        final startX = segment['start_x'];
        final startY = segment['start_y'];
        final endX = segment['end_x'];
        final endY = segment['end_y'];
        if (startX is num && startY is num && endX is num && endY is num) {
          pointPaths.add([
            Offset(startX.toDouble(), startY.toDouble()),
            Offset(endX.toDouble(), endY.toDouble()),
          ]);
        }
      }
      if (pointPaths.isNotEmpty) {
        final metadata = payload['path_metadata'];
        if (metadata is List) {
          final restored = _pathsFromSegmentMetadata(pointPaths, metadata);
          if (restored.isNotEmpty) return restored;
        }
        return _groupLoadedSegments(pointPaths);
      }
    }

    final rawPaths = payload['planned_paths'] ?? payload['paths'];
    if (rawPaths is! List) return const [];
    for (final raw in rawPaths) {
      if (raw is! Map) continue;
      final path = Map<String, dynamic>.from(raw);
      if (path['route_type'] == 'transition') continue;
      final points = (path['points'] as List? ?? const [])
          .map(_pointFromRaw)
          .whereType<Offset>()
          .toList();
      if (points.length > 1) pointPaths.add(points);
    }
    return _groupLoadedSegments(pointPaths);
  }

  List<_SketchPath> _pathsFromCanonicalGeometries(List rawGeometries) {
    final pointPaths = <List<Offset>>[];
    final geometryIds = <int?>[];
    Offset? point(Object? raw) {
      if (raw is! Map) return null;
      final value = Map<String, dynamic>.from(raw);
      final x = value['x'];
      final y = value['y'];
      if (x is! num || y is! num) return null;
      return Offset(x.toDouble() / 1000, y.toDouble() / 1000);
    }

    void addPath(
      List<Offset?> rawPoints,
      int? geometryId, {
      bool close = false,
    }) {
      final points = rawPoints.whereType<Offset>().toList();
      if (points.length < 2) return;
      if (close && (points.first - points.last).distance > 0.000001) {
        points.add(points.first);
      }
      pointPaths.add(points);
      for (var index = 1; index < points.length; index++) {
        geometryIds.add(geometryId);
      }
    }

    for (final raw in rawGeometries) {
      if (raw is! Map) continue;
      final geometry = Map<String, dynamic>.from(raw);
      final geometryId = (geometry['id'] as num?)?.toInt();
      switch (geometry['type']?.toString().toLowerCase()) {
        case 'line':
          addPath([
            point(geometry['start']),
            point(geometry['end']),
          ], geometryId);
        case 'polyline':
          addPath(
            (geometry['vertices'] as List? ?? const []).map(point).toList(),
            geometryId,
            close: geometry['closed'] == true,
          );
        case 'spline':
          addPath(
            (geometry['control_points'] as List? ?? const [])
                .map(point)
                .toList(),
            geometryId,
            close: geometry['closed'] == true,
          );
        case 'circle':
          final center = point(geometry['center']);
          final radius = (geometry['radius'] as num?)?.toDouble();
          if (center != null && radius != null && radius > 0) {
            addPath([
              for (var index = 0; index <= 48; index++)
                center +
                    Offset(
                          math.cos(index * 2 * math.pi / 48),
                          math.sin(index * 2 * math.pi / 48),
                        ) *
                        (radius / 1000),
            ], geometryId);
          }
        case 'arc':
          final center = point(geometry['center']);
          final radius = (geometry['radius'] as num?)?.toDouble();
          final start = (geometry['start_angle'] as num?)?.toDouble();
          final end = (geometry['end_angle'] as num?)?.toDouble();
          if (center != null &&
              radius != null &&
              start != null &&
              end != null) {
            final sweep = end >= start ? end - start : end + 360 - start;
            final steps = math.max(8, (sweep / 8).ceil());
            addPath([
              for (var index = 0; index <= steps; index++)
                center +
                    Offset(
                          math.cos(
                            (start + sweep * index / steps) * math.pi / 180,
                          ),
                          math.sin(
                            (start + sweep * index / steps) * math.pi / 180,
                          ),
                        ) *
                        (radius / 1000),
            ], geometryId);
          }
      }
    }
    final grouped = _groupLoadedSegments(pointPaths);
    if (grouped.length != geometryIds.length) return const [];
    return [
      for (var index = 0; index < grouped.length; index++)
        _SketchPath(
          grouped[index].points,
          groupId: grouped[index].groupId,
          entityId: geometryIds[index],
        ),
    ];
  }

  List<_SketchPath> _pathsFromSegmentMetadata(
    List<List<Offset>> segments,
    List metadata,
  ) {
    final restored = <_SketchPath>[];
    for (final raw in metadata) {
      if (raw is! Map) continue;
      final item = Map<String, dynamic>.from(raw);
      final start = (item['segment_start'] as num?)?.toInt();
      final count = (item['segment_count'] as num?)?.toInt();
      if (start == null ||
          count == null ||
          start < 0 ||
          count <= 0 ||
          start + count > segments.length) {
        continue;
      }
      final groupId = _nextShapeGroupId++;
      for (var index = start; index < start + count; index++) {
        restored.add(
          _SketchPath(List<Offset>.from(segments[index]), groupId: groupId),
        );
      }
    }
    return restored.length == segments.length ? restored : const [];
  }

  List<_SketchPath> _groupLoadedSegments(
    List<List<Offset>> pointPaths, {
    bool keepTogether = false,
  }) {
    final segments = <List<Offset>>[];
    for (var group = 0; group < pointPaths.length; group++) {
      final points = pointPaths[group];
      for (var index = 1; index < points.length; index++) {
        if ((points[index] - points[index - 1]).distance > 0.000001) {
          segments.add([points[index - 1], points[index]]);
        }
      }
    }
    if (segments.isEmpty) return const [];
    if (keepTogether) {
      final groupId = _nextShapeGroupId++;
      return [
        for (final segment in segments) _SketchPath(segment, groupId: groupId),
      ];
    }
    final parent = List<int>.generate(segments.length, (index) => index);
    int root(int value) {
      while (parent[value] != value) {
        parent[value] = parent[parent[value]];
        value = parent[value];
      }
      return value;
    }

    void join(int left, int right) {
      final a = root(left);
      final b = root(right);
      if (a != b) parent[b] = a;
    }

    for (var left = 0; left < segments.length; left++) {
      for (var right = left + 1; right < segments.length; right++) {
        final touches = segments[left].any(
          (a) => segments[right].any((b) => (a - b).distance <= 0.000001),
        );
        if (touches) join(left, right);
      }
    }

    // Old saved drawings do not carry template group ids.  Treat components
    // enclosed by an outline as part of that outline, such as court markings.
    Map<int, List<Offset>> componentPoints() {
      final result = <int, List<Offset>>{};
      for (var index = 0; index < segments.length; index++) {
        result.putIfAbsent(root(index), () => []).addAll(segments[index]);
      }
      return result;
    }

    bool encloses(List<Offset> outer, List<Offset> inner) {
      const tolerance = 0.0001;
      final outerMinX = outer.map((point) => point.dx).reduce(math.min);
      final outerMaxX = outer.map((point) => point.dx).reduce(math.max);
      final outerMinY = outer.map((point) => point.dy).reduce(math.min);
      final outerMaxY = outer.map((point) => point.dy).reduce(math.max);
      final innerMinX = inner.map((point) => point.dx).reduce(math.min);
      final innerMaxX = inner.map((point) => point.dx).reduce(math.max);
      final innerMinY = inner.map((point) => point.dy).reduce(math.min);
      final innerMaxY = inner.map((point) => point.dy).reduce(math.max);
      return outerMinX <= innerMinX + tolerance &&
          outerMaxX >= innerMaxX - tolerance &&
          outerMinY <= innerMinY + tolerance &&
          outerMaxY >= innerMaxY - tolerance;
    }

    final components = componentPoints();
    final componentRoots = components.keys.toList();
    for (var left = 0; left < componentRoots.length; left++) {
      for (var right = left + 1; right < componentRoots.length; right++) {
        final leftRoot = componentRoots[left];
        final rightRoot = componentRoots[right];
        if (encloses(components[leftRoot]!, components[rightRoot]!) ||
            encloses(components[rightRoot]!, components[leftRoot]!)) {
          join(leftRoot, rightRoot);
        }
      }
    }
    final groupIds = <int, int>{};
    return [
      for (var index = 0; index < segments.length; index++)
        _SketchPath(
          segments[index],
          groupId: groupIds.putIfAbsent(root(index), () => _nextShapeGroupId++),
        ),
    ];
  }

  Future<void> _loadExistingDrawing() async {
    final fileName = editingFileName!;
    if (widget.previewMode) {
      setState(() => status = '预览模式不能读取小车上的已有图纸');
      return;
    }
    if (!widget.apiReady) {
      setState(() => status = '后端服务尚未就绪，暂时不能读取已有图纸');
      return;
    }
    setState(() {
      busy = true;
      status = '正在读取 $fileName...';
    });
    try {
      final result = await _get(
        '/api/drawings/${Uri.encodeComponent(fileName)}',
      );
      final loaded = result['ok'] == true
          ? _pathsFromDrawing(result)
          : const <_SketchPath>[];
      if (!mounted) return;
      if (loaded.isEmpty) {
        setState(() {
          status =
              result['message']?.toString() ??
              '图纸不包含可编辑图元；后端需返回 segments 或 planned_paths';
        });
        return;
      }
      setState(() {
        paths
          ..clear()
          ..addAll(loaded);
        undoStack.clear();
        redoStack.clear();
        _invalidateLiveCheck();
        status = '已载入 ${loaded.length} 个可编辑路径，修改后可覆盖保存';
      });
    } catch (_) {
      if (mounted) {
        setState(() => status = '读取图纸失败，请检查小车连接与图纸读取接口');
      }
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  Future<void> _chooseExistingDrawing(String? fileName) async {
    if (fileName == null || fileName == editingFileName) return;
    if (busy) return;
    setState(() {
      editingFileName = fileName;
      paths.clear();
      undoStack.clear();
      redoStack.clear();
      selectedIndex = null;
      wholeShapeSelected = false;
      _invalidateLiveCheck();
    });
    await _loadExistingDrawing();
  }

  List<Map<String, Object?>> _pathMetadata() {
    var segmentStart = 0;
    final result = <Map<String, Object?>>[];
    for (var index = 0; index < paths.length; index++) {
      final path = paths[index];
      final count = math.max(0, path.points.length - 1);
      result.add({
        'path_index': index,
        'segment_start': segmentStart,
        'segment_count': count,
        'closed':
            path.points.length > 2 &&
            (path.points.first - path.points.last).distance < 0.001,
        if (path.groupId != null) 'group_id': path.groupId,
      });
      segmentStart += count;
    }
    return result;
  }

  List<_SketchPath> get _travelPreview {
    final result = <_SketchPath>[];
    for (var index = 1; index < paths.length; index++) {
      final previous = paths[index - 1];
      final current = paths[index];
      if (previous.points.isEmpty || current.points.isEmpty) continue;
      if ((previous.points.last - current.points.first).distance > 0.001) {
        result.add(_SketchPath([previous.points.last, current.points.first]));
      }
    }
    return result;
  }

  Map<String, dynamic> _preflight({bool includeIntersections = true}) {
    final errors = <String>[];
    final warnings = <String>[];
    final errorSegments = <String>{};
    final warningSegments = <String>{};
    final seen = <String>{};
    var printingLength = 0.0;
    for (var pathIndex = 0; pathIndex < paths.length; pathIndex++) {
      final path = paths[pathIndex];
      if (path.points.length < 2) {
        errors.add('图形 ${pathIndex + 1} 没有有效线段');
        continue;
      }
      for (var index = 1; index < path.points.length; index++) {
        final start = path.points[index - 1];
        final end = path.points[index];
        final length = (end - start).distance;
        printingLength += length;
        if (length < 0.001) errors.add('图形 ${pathIndex + 1} 包含零长度线段');
        if (length < 0.001) errorSegments.add('$pathIndex:$index');
        if (length < 0.02) {
          warnings.add('图形 ${pathIndex + 1} 包含短于 20 mm 的线段');
          warningSegments.add('$pathIndex:$index');
        }
        if ([
          start.dx,
          start.dy,
          end.dx,
          end.dy,
        ].any((value) => !value.isFinite || value.abs() > 100)) {
          errors.add('图形 ${pathIndex + 1} 超出 ±100 m 坐标范围');
        }
        String pointKey(Offset point) =>
            '${point.dx.toStringAsFixed(4)},${point.dy.toStringAsFixed(4)}';
        final ends = [pointKey(start), pointKey(end)]..sort();
        if (!seen.add(ends.join('|'))) {
          warnings.add('检测到重复喷墨线段');
          warningSegments.add('$pathIndex:$index');
        }
      }
      for (var index = 1; index < path.points.length - 1; index++) {
        final incoming = path.points[index - 1] - path.points[index];
        final outgoing = path.points[index + 1] - path.points[index];
        if (incoming.distance == 0 || outgoing.distance == 0) continue;
        final cosine =
            (incoming.dx * outgoing.dx + incoming.dy * outgoing.dy) /
            (incoming.distance * outgoing.distance);
        final angle = math.acos(cosine.clamp(-1.0, 1.0)) * 180 / math.pi;
        if (angle < 55) {
          warnings.add('图形 ${pathIndex + 1} 存在急转角');
          warningSegments.add('$pathIndex:$index');
          warningSegments.add('$pathIndex:${index + 1}');
        }
      }
      if (path.points.length > 8 &&
          (path.points.first - path.points.last).distance < 0.001) {
        final minX = path.points.map((point) => point.dx).reduce(math.min);
        final maxX = path.points.map((point) => point.dx).reduce(math.max);
        final minY = path.points.map((point) => point.dy).reduce(math.min);
        final maxY = path.points.map((point) => point.dy).reduce(math.max);
        if (math.min(maxX - minX, maxY - minY) / 2 < 0.25) {
          warnings.add('图形 ${pathIndex + 1} 半径较小，需检查实车转向结果');
          for (var index = 1; index < path.points.length; index++) {
            warningSegments.add('$pathIndex:$index');
          }
        }
      }
    }
    bool intersects(Offset a, Offset b, Offset c, Offset d) {
      double cross(Offset p, Offset q, Offset r) =>
          (q.dx - p.dx) * (r.dy - p.dy) - (q.dy - p.dy) * (r.dx - p.dx);
      final abC = cross(a, b, c);
      final abD = cross(a, b, d);
      final cdA = cross(c, d, a);
      final cdB = cross(c, d, b);
      return abC * abD < 0 && cdA * cdB < 0;
    }

    final segments = <(int, int, Offset, Offset)>[];
    for (var pathIndex = 0; pathIndex < paths.length; pathIndex++) {
      for (var index = 1; index < paths[pathIndex].points.length; index++) {
        segments.add((
          pathIndex,
          index,
          paths[pathIndex].points[index - 1],
          paths[pathIndex].points[index],
        ));
      }
    }
    if (includeIntersections) {
      // Pairwise intersection checking is quadratic; cap it so large CAD files
      // cannot monopolize the Flutter UI isolate during save-time validation.
      if (segments.length <= 1200) {
        for (var left = 0; left < segments.length; left++) {
          for (var right = left + 1; right < segments.length; right++) {
            final a = segments[left];
            final b = segments[right];
            if (a.$1 == b.$1 && (a.$2 - b.$2).abs() <= 1) continue;
            if (intersects(a.$3, a.$4, b.$3, b.$4)) {
              warnings.add('检测到路径自交');
              warningSegments.add('${a.$1}:${a.$2}');
              warningSegments.add('${b.$1}:${b.$2}');
            }
          }
        }
      } else {
        warnings.add('图纸较大，已跳过本地全量自交检查，将由后端复核');
      }
    }
    final travelLength = _travelPreview.fold<double>(
      0,
      (total, path) => total + (path.points.last - path.points.first).distance,
    );
    return {
      'ok': errors.isEmpty,
      'errors': errors.toSet().toList(),
      'warnings': warnings.toSet().toList(),
      'printing_length_m': printingLength,
      'travel_length_m': travelLength,
      'printing_paths': paths.length,
      'travel_paths': _travelPreview.length,
      'error_segments': errorSegments,
      'warning_segments': warningSegments,
    };
  }

  Map<String, dynamic> _liveCheck() {
    if (_liveCheckCache == null ||
        _computedLiveCheckRevision != _liveCheckRevision) {
      _liveCheckCache = _preflight(includeIntersections: false);
      _computedLiveCheckRevision = _liveCheckRevision;
    }
    return _liveCheckCache!;
  }

  List<Map<String, dynamic>> _nativeSaveGeometries() {
    final result = [
      for (final g in _retainedGeometries) Map<String, dynamic>.from(g),
    ];
    final used = result.map((g) => g['id']).toSet();
    var nextId =
        [
          0,
          ...paths.map((p) => p.entityId ?? 0),
          ...result.map((g) => (g['id'] as num).toInt()),
        ].reduce(math.max) +
        1;
    for (final path in paths) {
      Map<String, dynamic> geometry;
      if (path.nativeGeometry != null) {
        geometry = transformNativeGeometry(
          path.nativeGeometry!,
          path.nativePoints!,
          path.points,
        );
      } else {
        final closed =
            path.points.length > 2 &&
            (path.points.first - path.points.last).distance < 1e-8;
        final points = closed
            ? path.points.sublist(0, path.points.length - 1)
            : path.points;
        geometry = {
          'type': 'polyline',
          'layer_id': 1,
          'closed': closed,
          'vertices': [
            for (final p in points) {'x': p.dx * 1000, 'y': p.dy * 1000},
          ],
        };
      }
      if (geometry['id'] == null || used.contains(geometry['id']))
        geometry['id'] = nextId++;
      used.add(geometry['id']);
      result.add(geometry);
    }
    return result;
  }

  Future<void> _save() async {
    if (paths.isEmpty) {
      setState(() => status = '请先绘制或生成图形');
      return;
    }
    final check = _preflight();
    final errors = (check['errors'] as List).cast<String>();
    final warnings = (check['warnings'] as List).cast<String>();
    final proceed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(errors.isEmpty ? '保存前检查' : '图纸不能保存'),
        content: SizedBox(
          width: 380,
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                '喷墨 ${(check['printing_length_m'] as double).toStringAsFixed(2)} m · '
                '预计转场 ${(check['travel_length_m'] as double).toStringAsFixed(2)} m',
              ),
              const SizedBox(height: 10),
              if (errors.isNotEmpty)
                for (final error in errors)
                  Text(
                    '错误：$error',
                    style: const TextStyle(color: Color(0xffdc2626)),
                  ),
              if (warnings.isNotEmpty)
                for (final warning in warnings)
                  Text(
                    '提醒：$warning',
                    style: const TextStyle(color: Color(0xffb45309)),
                  ),
              if (errors.isEmpty && warnings.isEmpty)
                const Text('几何、坐标和重复路径检查通过。'),
            ],
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('返回编辑'),
          ),
          if (errors.isEmpty)
            FilledButton(
              onPressed: () => Navigator.pop(context, true),
              child: const Text('继续保存'),
            ),
        ],
      ),
    );
    if (!mounted || proceed != true) return;
    String? name;
    if (_editingExistingDrawing) {
      final overwrite = await showDialog<bool>(
        context: context,
        builder: (context) => AlertDialog(
          title: const Text('保存图纸新版本'),
          content: Text('将使用修改后的图元生成 $editingFileName 的新版本，原版本保留。'),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(context, false),
              child: const Text('取消'),
            ),
            FilledButton(
              onPressed: () => Navigator.pop(context, true),
              child: const Text('保存新版本'),
            ),
          ],
        ),
      );
      if (overwrite == true) name = _editableBaseName;
    } else {
      final nameController = TextEditingController(
        text: 'app_drawing_${DateTime.now().millisecondsSinceEpoch}',
      );
      name = await showDialog<String>(
        context: context,
        builder: (context) => AlertDialog(
          title: const Text('保存任务图纸'),
          content: TextField(
            controller: nameController,
            autofocus: true,
            decoration: const InputDecoration(labelText: '文件名称'),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(context),
              child: const Text('取消'),
            ),
            FilledButton(
              onPressed: () =>
                  Navigator.pop(context, nameController.text.trim()),
              child: const Text('保存'),
            ),
          ],
        ),
      );
      nameController.dispose();
    }
    // 等待弹窗退出动画完成，避免与画图页退出同时修改 Navigator Overlay。
    await Future<void>.delayed(const Duration(milliseconds: 300));
    if (!mounted || name == null || name.isEmpty) return;
    setState(() {
      busy = true;
      status = '正在转换任务文件...';
    });
    try {
      final result = await _post('/api/drawings/save', {
        'name': name,
        'geometries': _nativeSaveGeometries(),
        'path_metadata': _pathMetadata(),
        if (_editingExistingDrawing) ...{
          'overwrite': true,
          'file_name': editingFileName,
        },
      });
      if (!mounted) return;
      if (result['ok'] == true) {
        await Future<void>.delayed(const Duration(milliseconds: 80));
        if (!mounted) return;
        final savedFile = result['file_name']?.toString();
        _hasUnsavedChanges = false;
        Navigator.pop(
          context,
          savedFile?.isNotEmpty == true ? savedFile : editingFileName ?? name,
        );
      } else {
        setState(() => status = result['message']?.toString() ?? '保存失败');
      }
    } catch (_) {
      setState(() => status = '保存失败，请检查小车后端');
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }

  List<_SketchPath> _templatePaths(String template) {
    _SketchPath rectangle(
      double width,
      double height, [
      Offset origin = Offset.zero,
    ]) {
      final left = origin.dx - width / 2;
      final right = origin.dx + width / 2;
      final bottom = origin.dy - height / 2;
      final top = origin.dy + height / 2;
      return _SketchPath([
        Offset(left, bottom),
        Offset(right, bottom),
        Offset(right, top),
        Offset(left, top),
        Offset(left, bottom),
      ]);
    }

    _SketchPath circle(double radius, [Offset center = Offset.zero]) =>
        _SketchPath([
          for (var index = 0; index <= 48; index++)
            center +
                Offset(
                  radius * math.cos(index * math.pi * 2 / 48),
                  radius * math.sin(index * math.pi * 2 / 48),
                ),
        ]);

    return switch (template) {
      'room' => [rectangle(6, 4)],
      'two_rooms' => [
        rectangle(8, 6),
        _SketchPath([const Offset(0, -3), const Offset(0, 3)]),
      ],
      'parking' => [rectangle(2.5, 5)],
      'basketball' => [
        rectangle(28, 15),
        _SketchPath([const Offset(0, -7.5), const Offset(0, 7.5)]),
        circle(1.8),
      ],
      'grid' => [
        for (var value = -2; value <= 2; value++)
          _SketchPath([
            Offset(value.toDouble(), -2),
            Offset(value.toDouble(), 2),
          ]),
        for (var value = -2; value <= 2; value++)
          _SketchPath([
            Offset(-2, value.toDouble()),
            Offset(2, value.toDouble()),
          ]),
      ],
      'foundation' => [circle(3)],
      'corridor' => [rectangle(12, 2)],
      'warehouse' => [
        rectangle(20, 12),
        for (var x = -8; x <= 8; x += 4)
          _SketchPath([Offset(x.toDouble(), -6), Offset(x.toDouble(), 6)]),
      ],
      'badminton' => [
        rectangle(13.4, 6.1),
        _SketchPath([const Offset(0, -3.05), const Offset(0, 3.05)]),
        _SketchPath([const Offset(-2.1, -3.05), const Offset(-2.1, 3.05)]),
        _SketchPath([const Offset(2.1, -3.05), const Offset(2.1, 3.05)]),
      ],
      'parking_lot' => [
        rectangle(12, 6),
        for (var x = -5; x <= 5; x += 2)
          _SketchPath([Offset(x.toDouble(), -3), Offset(x.toDouble(), 3)]),
      ],
      _ => const [],
    };
  }

  void _applyTemplate(String template, String label) {
    final groupId = _templateInsertCount++;
    final offset = Offset((groupId % 4) * 1.2, -(groupId ~/ 4) * 1.2);
    final generated = _templatePaths(template)
        .map(
          (path) =>
              _SketchPath(path.points.map((point) => point + offset).toList()),
        )
        .toList();
    if (generated.isEmpty) return;
    _recordChange();
    setState(() {
      final generatedSegments = _groupLoadedSegments(
        generated.map((path) => path.points).toList(),
        keepTogether: true,
      );
      paths.addAll(generatedSegments);
      selectedIndex = paths.length - 1;
      tool = _DrawingTool.select;
      status = '已添加$label，可继续添加模板或拖动整体图形';
    });
  }

  @override
  Widget build(BuildContext context) {
    final liveCheck = _liveCheck();
    final liveErrors = (liveCheck['errors'] as List).length;
    final liveWarnings = (liveCheck['warnings'] as List).length;
    final appBar = AppBar(
      title: Text(_editingExistingDrawing ? '编辑 $editingFileName' : '图纸编辑器'),
      actions: [
        if (widget.existingFileNames.isNotEmpty)
          ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 280, minWidth: 180),
            child: DropdownButtonHideUnderline(
              child: DropdownButton<String>(
                value: widget.existingFileNames.contains(editingFileName)
                    ? editingFileName
                    : null,
                isExpanded: true,
                isDense: true,
                icon: const Icon(Icons.keyboard_arrow_down_rounded),
                hint: const Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Icon(Icons.folder_open_rounded, size: 18),
                    SizedBox(width: 6),
                    Text('选择图纸'),
                  ],
                ),
                selectedItemBuilder: (context) => widget.existingFileNames
                    .map(
                      (file) => Align(
                        alignment: Alignment.centerLeft,
                        child: Text(
                          file,
                          overflow: TextOverflow.ellipsis,
                          style: const TextStyle(fontSize: 13),
                        ),
                      ),
                    )
                    .toList(),
                items: _availableFileNames
                    .map(
                      (file) => DropdownMenuItem<String>(
                        value: file,
                        child: Text(file, overflow: TextOverflow.ellipsis),
                      ),
                    )
                    .toList(),
                onChanged: busy ? null : _chooseExistingDrawing,
              ),
            ),
          ),
        IconButton(
          tooltip: '版本与回退',
          onPressed: editingFileName == null || busy
              ? null
              : _showVersionHistory,
          icon: const Icon(Icons.history_rounded),
        ),
        IconButton(
          tooltip: '撤销',
          onPressed: undoStack.isEmpty ? null : _undo,
          icon: const Icon(Icons.undo_rounded),
        ),
        IconButton(
          tooltip: '重做',
          onPressed: redoStack.isEmpty ? null : _redo,
          icon: const Icon(Icons.redo_rounded),
        ),
        IconButton(
          tooltip: '精确绘制',
          onPressed: busy ? null : _showPreciseCreateDialog,
          icon: const Icon(Icons.square_foot_rounded),
        ),
        if (selectedIndex != null)
          IconButton(
            tooltip: '取消选中',
            onPressed: busy ? null : _clearSelection,
            icon: const Icon(Icons.close_rounded),
          ),
        IconButton(
          tooltip: '编辑选中对象',
          onPressed: selectedIndex == null ? null : _editSelected,
          icon: const Icon(Icons.tune_rounded),
        ),
        IconButton(
          tooltip: '缩放选中图形',
          onPressed: selectedIndex == null || busy ? null : _scaleSelected,
          icon: const Icon(Icons.zoom_out_map_rounded),
        ),
        IconButton(
          tooltip: wholeShapeSelected ? '删除整个图形' : '删除选中线段',
          color: const Color(0xffdc2626),
          onPressed: selectedIndex == null || busy ? null : _deleteSelected,
          icon: Icon(
            wholeShapeSelected
                ? Icons.delete_sweep_outlined
                : Icons.delete_outline_rounded,
          ),
        ),
        IconButton(
          tooltip: '保存任务',
          onPressed: busy ? null : _save,
          icon: const Icon(Icons.save_rounded),
        ),
        PopupMenuButton<String>(
          tooltip: '导出图纸',
          enabled: !busy && _editingExistingDrawing,
          onSelected: (value) => _exportCad(value),
          itemBuilder: (context) => const [
            PopupMenuItem(
              value: 'dxf',
              child: ListTile(
                contentPadding: EdgeInsets.zero,
                leading: Icon(Icons.download_rounded, size: 19),
                title: Text('导出 DXF'),
              ),
            ),
            PopupMenuItem(
              value: 'dwg',
              child: ListTile(
                contentPadding: EdgeInsets.zero,
                leading: Icon(Icons.file_download_outlined, size: 19),
                title: Text('导出 DWG'),
              ),
            ),
          ],
          icon: const Icon(Icons.file_download_outlined),
        ),
      ],
    );
    final toolBar = Container(
      height: 50,
      decoration: BoxDecoration(
        color: Colors.white.withValues(alpha: 0.96),
        borderRadius: BorderRadius.circular(8),
        border: Border.all(color: const Color(0xffdce3ea)),
        boxShadow: const [
          BoxShadow(
            color: Color(0x180f172a),
            blurRadius: 12,
            offset: Offset(0, 4),
          ),
        ],
      ),
      child: ListView(
        scrollDirection: Axis.horizontal,
        padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 4),
        children: [
          Padding(
            padding: const EdgeInsets.only(right: 6),
            child: FilterChip(
              selected: snapEnabled,
              onSelected: (value) => setState(() => snapEnabled = value),
              avatar: const Icon(Icons.grid_4x4_rounded, size: 17),
              label: Text('吸附 ${(snapStep * 1000).round()}mm'),
              showCheckmark: false,
            ),
          ),
          _DrawingToolButton(
            tool: _DrawingTool.select,
            selected: tool,
            icon: Icons.near_me_rounded,
            label: '选择',
            onTap: _setTool,
          ),
          _DrawingToolButton(
            tool: _DrawingTool.line,
            selected: tool,
            icon: Icons.horizontal_rule_rounded,
            label: '直线',
            onTap: _setTool,
          ),
          _DrawingToolButton(
            tool: _DrawingTool.rectangle,
            selected: tool,
            icon: Icons.rectangle_outlined,
            label: '矩形',
            onTap: _setTool,
          ),
          _DrawingToolButton(
            tool: _DrawingTool.circle,
            selected: tool,
            icon: Icons.circle_outlined,
            label: '圆',
            onTap: _setTool,
          ),
          _DrawingToolButton(
            tool: _DrawingTool.freehand,
            selected: tool,
            icon: Icons.gesture_rounded,
            label: '折线',
            onTap: _setTool,
          ),
        ],
      ),
    );
    final editorContent = Column(
      children: [
        Container(
          width: double.infinity,
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 8),
          alignment: Alignment.center,
          child: Text(
            _toolHint,
            style: const TextStyle(color: Color(0xff94a3b8), fontSize: 12),
          ),
        ),
        Expanded(
          child: LayoutBuilder(
            builder: (context, constraints) {
              canvasSize = Size(constraints.maxWidth, constraints.maxHeight);
              final drawingLayer = Stack(
                fit: StackFit.expand,
                children: [
                  CustomPaint(
                    painter: _DrawingCanvasPainter(
                      paths: paths,
                      travelPaths: _travelPreview,
                      draft: draft,
                      selectedIndices: _selectionIndices().toSet(),
                      pixelsPerMeter: pixelsPerMeter,
                      relativeMode:
                          widget.localizationSource == 'odom_imu_relative',
                      errorSegments: liveCheck['error_segments'] as Set<String>,
                      warningSegments:
                          liveCheck['warning_segments'] as Set<String>,
                      drawGrid: false,
                    ),
                  ),
                  if (paths.isEmpty && draft == null)
                    const IgnorePointer(
                      child: Center(
                        child: Column(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            Icon(
                              Icons.draw_outlined,
                              color: Color(0xff64748b),
                              size: 34,
                            ),
                            SizedBox(height: 8),
                            Text(
                              '画布为空',
                              style: TextStyle(
                                color: Color(0xff94a3b8),
                                fontWeight: FontWeight.w700,
                              ),
                            ),
                            SizedBox(height: 3),
                            Text(
                              '选择工具后单指绘制，双指调整画布',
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
              );
              final canvas = Stack(
                fit: StackFit.expand,
                children: [
                  Positioned.fill(
                    child: CustomPaint(
                      painter: _InfiniteGridPainter(
                        transform: viewController.value,
                        pixelsPerMeter: pixelsPerMeter,
                        relativeMode:
                            widget.localizationSource == 'odom_imu_relative',
                      ),
                    ),
                  ),
                  Positioned.fill(
                    child: GestureDetector(
                      behavior: HitTestBehavior.opaque,
                      onDoubleTapDown: (details) =>
                          doubleTapPosition = details.localPosition,
                      onDoubleTap: _selectWholeShape,
                      onScaleStart: _gestureStart,
                      onScaleUpdate: _gestureUpdate,
                      onScaleEnd: _gestureEnd,
                      child: Transform(
                        alignment: Alignment.topLeft,
                        transform: viewController.value,
                        child: SizedBox(
                          width: canvasSize.width,
                          height: canvasSize.height,
                          child: drawingLayer,
                        ),
                      ),
                    ),
                  ),
                  const Positioned(
                    left: 12,
                    right: 12,
                    top: 10,
                    child: Align(
                      alignment: Alignment.centerLeft,
                      child: DrawingColorLegend(),
                    ),
                  ),
                  Positioned(
                    left: 12,
                    right: 12,
                    bottom: 12,
                    child: Center(
                      child: ConstrainedBox(
                        constraints: const BoxConstraints(maxWidth: 560),
                        child: toolBar,
                      ),
                    ),
                  ),
                  Positioned(
                    left: 12,
                    bottom: 72,
                    child: Container(
                      padding: const EdgeInsets.symmetric(
                        horizontal: 9,
                        vertical: 5,
                      ),
                      decoration: BoxDecoration(
                        color: Colors.white,
                        borderRadius: BorderRadius.circular(6),
                        border: Border.all(color: const Color(0xffdce3ea)),
                      ),
                      child: Text(
                        '${cursorWorld.dx.toStringAsFixed(2)}, '
                        '${cursorWorld.dy.toStringAsFixed(2)} m',
                        style: const TextStyle(
                          color: Color(0xffcbd5e1),
                          fontSize: 11,
                        ),
                      ),
                    ),
                  ),
                  Positioned(
                    right: 10,
                    bottom: 70,
                    child: Row(
                      children: [
                        _CanvasViewButton(
                          tooltip: '缩小',
                          icon: Icons.remove_rounded,
                          onPressed: () => setState(
                            () => pixelsPerMeter = math.max(
                              20,
                              pixelsPerMeter - 6,
                            ),
                          ),
                        ),
                        const SizedBox(width: 6),
                        _CanvasViewButton(
                          tooltip: '放大',
                          icon: Icons.add_rounded,
                          onPressed: () => setState(
                            () => pixelsPerMeter = math.min(
                              96,
                              pixelsPerMeter + 6,
                            ),
                          ),
                        ),
                        const SizedBox(width: 6),
                        _CanvasViewButton(
                          tooltip: '图形适配画布',
                          icon: Icons.fit_screen_rounded,
                          onPressed: _fitDrawingToCanvas,
                        ),
                        const SizedBox(width: 6),
                        _CanvasViewButton(
                          tooltip: '重置视图',
                          icon: Icons.center_focus_strong_rounded,
                          onPressed: () => setState(() {
                            pixelsPerMeter = 42;
                            viewController.value = Matrix4.identity();
                            selectedIndex = null;
                            cursorWorld = Offset.zero;
                          }),
                        ),
                      ],
                    ),
                  ),
                ],
              );
              return canvas;
            },
          ),
        ),
        Container(
          width: double.infinity,
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
          decoration: const BoxDecoration(
            color: Colors.white,
            border: Border(top: BorderSide(color: Color(0xffdce3ea))),
          ),
          child: SafeArea(
            top: false,
            child: Row(
              children: [
                Expanded(
                  child: Text(
                    '草稿 · 喷墨 ${(liveCheck['printing_length_m'] as double).toStringAsFixed(2)}m · '
                    '预计转场 ${(liveCheck['travel_length_m'] as double).toStringAsFixed(2)}m · '
                    '错误 $liveErrors · 警告 $liveWarnings',
                    style: TextStyle(
                      color: liveErrors > 0
                          ? const Color(0xfff87171)
                          : liveWarnings > 0
                          ? const Color(0xfffbbf24)
                          : const Color(0xff15803d),
                      fontSize: 11,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                ),
                const SizedBox(width: 12),
                Flexible(
                  child: Text(
                    status,
                    textAlign: TextAlign.right,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(
                      color: Color(0xff64748b),
                      fontSize: 11,
                    ),
                  ),
                ),
              ],
            ),
          ),
        ),
      ],
    );
    final content = LayoutBuilder(
      builder: (context, constraints) {
        if (constraints.maxWidth < 900) return editorContent;
        return Row(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            SizedBox(
              width: templateLibraryExpanded ? 310 : 52,
              child: _DrawingTemplateLibrary(
                expanded: templateLibraryExpanded,
                onToggle: () => setState(
                  () => templateLibraryExpanded = !templateLibraryExpanded,
                ),
                onSelected: _applyTemplate,
              ),
            ),
            const VerticalDivider(width: 1, color: Color(0xffdce3ea)),
            Expanded(child: editorContent),
          ],
        );
      },
    );
    return PopScope<bool>(
      canPop: !_hasUnsavedChanges && !busy,
      onPopInvokedWithResult: (didPop, result) async {
        if (didPop || busy || !_hasUnsavedChanges || !mounted) return;
        final discard = await showDialog<bool>(
          context: context,
          builder: (context) => AlertDialog(
            title: const Text('放弃未保存修改？'),
            content: const Text('当前图纸有尚未保存的编辑内容。确定要退出吗？'),
            actions: [
              TextButton(
                onPressed: () => Navigator.pop(context, false),
                child: const Text('继续编辑'),
              ),
              FilledButton(
                onPressed: () => Navigator.pop(context, true),
                child: const Text('放弃并退出'),
              ),
            ],
          ),
        );
        if (discard == true && mounted) {
          Navigator.of(this.context).pop();
        }
      },
      child: Scaffold(appBar: appBar, body: content),
    );
  }

  void _setTool(_DrawingTool value) => setState(() {
    tool = value;
    selectedIndex = null;
  });

  String get _toolHint {
    final singleFingerHint = switch (tool) {
      _DrawingTool.select => '单指点按线条并拖动整个图形',
      _DrawingTool.line => '单指拖动绘制直线',
      _DrawingTool.rectangle => '单指从一个角拖动到对角绘制矩形',
      _DrawingTool.circle => '单指从圆心向外拖动绘制圆形',
      _DrawingTool.freehand => '单指拖动绘制连续路径',
    };
    return '双指平移、缩放和旋转画布 · $singleFingerHint';
  }
}

class DrawingColorLegend extends StatelessWidget {
  const DrawingColorLegend({super.key});

  @override
  Widget build(BuildContext context) => ConstrainedBox(
    constraints: const BoxConstraints(maxWidth: 590),
    child: DecoratedBox(
      decoration: BoxDecoration(
        color: Colors.white.withValues(alpha: 0.9),
        borderRadius: BorderRadius.circular(6),
        border: Border.all(color: const Color(0xffdce3ea)),
        boxShadow: const [
          BoxShadow(
            color: Color(0x120f172a),
            blurRadius: 8,
            offset: Offset(0, 2),
          ),
        ],
      ),
      child: SingleChildScrollView(
        scrollDirection: Axis.horizontal,
        padding: const EdgeInsets.symmetric(horizontal: 9, vertical: 7),
        child: const Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Text(
              '颜色图例',
              style: TextStyle(
                color: Color(0xff334155),
                fontSize: 11,
                fontWeight: FontWeight.w700,
              ),
            ),
            SizedBox(width: 10),
            _DrawingLegendItem('喷墨路径', _printingPathColor),
            _DrawingLegendItem('转场路径', _travelPathColor),
            _DrawingLegendItem('当前选中', _selectedPathColor),
            _DrawingLegendItem('正在绘制', _draftPathColor),
            _DrawingLegendItem('警告', _warningPathColor),
            _DrawingLegendItem('错误', _errorPathColor, trailingSpace: false),
          ],
        ),
      ),
    ),
  );
}

class _DrawingLegendItem extends StatelessWidget {
  const _DrawingLegendItem(this.label, this.color, {this.trailingSpace = true});

  final String label;
  final Color color;
  final bool trailingSpace;

  @override
  Widget build(BuildContext context) => Padding(
    padding: EdgeInsets.only(right: trailingSpace ? 10 : 0),
    child: Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        Container(
          width: 17,
          height: 3,
          decoration: BoxDecoration(
            color: color,
            borderRadius: BorderRadius.circular(2),
          ),
        ),
        const SizedBox(width: 4),
        Text(
          label,
          style: const TextStyle(color: Color(0xff475569), fontSize: 11),
        ),
      ],
    ),
  );
}

class _CanvasViewButton extends StatelessWidget {
  const _CanvasViewButton({
    required this.tooltip,
    required this.icon,
    required this.onPressed,
  });

  final String tooltip;
  final IconData icon;
  final VoidCallback? onPressed;

  @override
  Widget build(BuildContext context) => IconButton(
    tooltip: tooltip,
    onPressed: onPressed,
    style: IconButton.styleFrom(
      backgroundColor: Colors.white,
      foregroundColor: const Color(0xff475569),
      side: const BorderSide(color: Color(0xffcbd5e1)),
      minimumSize: const Size(36, 36),
      maximumSize: const Size(36, 36),
      padding: EdgeInsets.zero,
    ),
    icon: Icon(icon, size: 18),
  );
}

class _DrawingTemplateLibrary extends StatefulWidget {
  const _DrawingTemplateLibrary({
    required this.expanded,
    required this.onToggle,
    required this.onSelected,
  });

  final bool expanded;
  final VoidCallback onToggle;
  final void Function(String template, String label) onSelected;

  @override
  State<_DrawingTemplateLibrary> createState() =>
      _DrawingTemplateLibraryState();
}

class _DrawingTemplateLibraryState extends State<_DrawingTemplateLibrary> {
  String category = '全部';

  static const templates = [
    ('room', '矩形房间', '6 x 4 m', Icons.crop_square_rounded, '建筑'),
    ('two_rooms', '两室布局', '8 x 6 m · 含隔墙', Icons.view_week_outlined, '建筑'),
    ('corridor', '长走廊', '12 x 2 m', Icons.horizontal_rule_rounded, '建筑'),
    ('parking', '标准车位', '2.5 x 5 m', Icons.local_parking_rounded, '场地'),
    ('parking_lot', '停车场', '12 x 6 m · 车位线', Icons.local_parking, '场地'),
    ('basketball', '篮球场', '28 x 15 m', Icons.sports_basketball_rounded, '场地'),
    ('badminton', '羽毛球场', '13.4 x 6.1 m', Icons.sports_tennis_rounded, '场地'),
    ('warehouse', '仓库网格', '20 x 12 m', Icons.warehouse_outlined, '施工'),
    ('grid', '施工轴网', '5 x 5 网格', Icons.grid_on_rounded, '施工'),
    ('foundation', '圆形基础', '半径 3 m', Icons.circle_outlined, '施工'),
  ];

  @override
  Widget build(BuildContext context) => ColoredBox(
    color: const Color(0xfff8fafc),
    child: widget.expanded
        ? Padding(
            padding: const EdgeInsets.all(14),
            child: _buildExpanded(context),
          )
        : Center(
            child: Tooltip(
              message: '展开图纸模板',
              child: IconButton(
                onPressed: widget.onToggle,
                icon: const Icon(Icons.chevron_right_rounded),
              ),
            ),
          ),
  );

  Widget _buildExpanded(BuildContext context) => Padding(
    padding: EdgeInsets.zero,
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Row(
          children: [
            const Icon(Icons.dashboard_customize_outlined, size: 20),
            const SizedBox(width: 8),
            const Expanded(
              child: Text(
                '图纸模板',
                style: TextStyle(fontSize: 17, fontWeight: FontWeight.w800),
              ),
            ),
            Tooltip(
              message: '收起图纸模板',
              child: IconButton(
                onPressed: widget.onToggle,
                icon: const Icon(Icons.chevron_left_rounded),
                constraints: const BoxConstraints.tightFor(
                  width: 36,
                  height: 36,
                ),
                padding: EdgeInsets.zero,
              ),
            ),
          ],
        ),
        const SizedBox(height: 4),
        const Text(
          '选择常用结构后可继续精确编辑',
          style: TextStyle(color: Color(0xff64748b), fontSize: 12),
        ),
        const SizedBox(height: 14),
        Container(
          padding: const EdgeInsets.all(3),
          decoration: BoxDecoration(
            color: const Color(0xffe8edf5),
            borderRadius: BorderRadius.circular(7),
          ),
          child: Row(
            children: [
              for (final label in const ['全部', '建筑', '场地', '施工'])
                Expanded(
                  child: GestureDetector(
                    onTap: () => setState(() => category = label),
                    child: _DrawingCategoryLabel(
                      label,
                      selected: category == label,
                    ),
                  ),
                ),
            ],
          ),
        ),
        const SizedBox(height: 12),
        Expanded(
          child: GridView.builder(
            padding: EdgeInsets.zero,
            gridDelegate: const SliverGridDelegateWithFixedCrossAxisCount(
              crossAxisCount: 2,
              crossAxisSpacing: 12,
              mainAxisSpacing: 12,
              childAspectRatio: 0.86,
            ),
            itemCount: templates
                .where((item) => category == '全部' || item.$5 == category)
                .length,
            itemBuilder: (context, index) {
              final filtered = templates
                  .where((item) => category == '全部' || item.$5 == category)
                  .toList();
              final item = filtered[index];
              return InkWell(
                onTap: () => widget.onSelected(item.$1, item.$2),
                borderRadius: BorderRadius.circular(8),
                child: Ink(
                  padding: const EdgeInsets.all(9),
                  decoration: BoxDecoration(
                    color: Colors.white,
                    borderRadius: BorderRadius.circular(8),
                    border: Border.all(color: const Color(0xffdce3ea)),
                  ),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Expanded(
                        child: Container(
                          width: double.infinity,
                          decoration: BoxDecoration(
                            color: const Color(0xffeef3f9),
                            borderRadius: BorderRadius.circular(6),
                          ),
                          child: Icon(
                            item.$4,
                            color: const Color(0xff64809f),
                            size: 34,
                          ),
                        ),
                      ),
                      const SizedBox(height: 8),
                      Text(
                        item.$2,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(fontWeight: FontWeight.w700),
                      ),
                      Text(
                        item.$3,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(
                          color: Color(0xff64748b),
                          fontSize: 10,
                        ),
                      ),
                    ],
                  ),
                ),
              );
            },
          ),
        ),
      ],
    ),
  );
}

class _DrawingCategoryLabel extends StatelessWidget {
  const _DrawingCategoryLabel(this.label, {this.selected = false});

  final String label;
  final bool selected;

  @override
  Widget build(BuildContext context) => Container(
    alignment: Alignment.center,
    decoration: selected
        ? BoxDecoration(
            color: Colors.white,
            borderRadius: BorderRadius.circular(5),
            boxShadow: const [
              BoxShadow(color: Color(0x160f172a), blurRadius: 4),
            ],
          )
        : null,
    child: Text(
      label,
      style: TextStyle(
        color: selected ? const Color(0xff1e293b) : const Color(0xff64748b),
        fontSize: 11,
        fontWeight: selected ? FontWeight.w700 : FontWeight.w500,
      ),
    ),
  );
}

class _DrawingToolButton extends StatelessWidget {
  const _DrawingToolButton({
    required this.tool,
    required this.selected,
    required this.icon,
    required this.label,
    required this.onTap,
  });

  final _DrawingTool tool;
  final _DrawingTool selected;
  final IconData icon;
  final String label;
  final ValueChanged<_DrawingTool> onTap;

  @override
  Widget build(BuildContext context) {
    final active = tool == selected;
    return Padding(
      padding: const EdgeInsets.only(right: 6),
      child: Tooltip(
        message: label,
        child: IconButton(
          onPressed: () => onTap(tool),
          style: IconButton.styleFrom(
            backgroundColor: active
                ? const Color(0xff16a66a)
                : const Color(0xfff1f5f9),
            foregroundColor: active ? Colors.white : const Color(0xff64748b),
          ),
          icon: Icon(icon),
        ),
      ),
    );
  }
}

class _InfiniteGridPainter extends CustomPainter {
  _InfiniteGridPainter({
    required this.transform,
    required this.pixelsPerMeter,
    required this.relativeMode,
  });

  final Matrix4 transform;
  final double pixelsPerMeter;
  final bool relativeMode;

  Offset _transformPoint(Offset point) {
    final values = transform.storage;
    return Offset(
      values[0] * point.dx + values[4] * point.dy + values[12],
      values[1] * point.dx + values[5] * point.dy + values[13],
    );
  }

  @override
  void paint(Canvas canvas, Size size) {
    canvas.drawRect(
      Offset.zero & size,
      Paint()..color = const Color(0xfff8fbff),
    );

    final sceneCorners = [
      Offset.zero,
      Offset(size.width, 0),
      Offset(0, size.height),
      Offset(size.width, size.height),
    ].map((point) => _scenePoint(point)).toList();
    final minSceneX = sceneCorners.map((point) => point.dx).reduce(math.min);
    final maxSceneX = sceneCorners.map((point) => point.dx).reduce(math.max);
    final minSceneY = sceneCorners.map((point) => point.dy).reduce(math.min);
    final maxSceneY = sceneCorners.map((point) => point.dy).reduce(math.max);
    final center = Offset(size.width / 2, size.height / 2);
    final minWorldX = ((minSceneX - center.dx) / pixelsPerMeter).floor() - 1;
    final maxWorldX = ((maxSceneX - center.dx) / pixelsPerMeter).ceil() + 1;
    final minWorldY = ((center.dy - maxSceneY) / pixelsPerMeter).floor() - 1;
    final maxWorldY = ((center.dy - minSceneY) / pixelsPerMeter).ceil() + 1;
    final grid = Paint()..strokeWidth = 1;

    Offset scene(double x, double y) =>
        Offset(center.dx + x * pixelsPerMeter, center.dy - y * pixelsPerMeter);

    for (var value = minWorldX; value <= maxWorldX; value++) {
      final major = value % 5 == 0;
      grid.color = major ? const Color(0xffc7d5e5) : const Color(0xffe6edf5);
      canvas.drawLine(
        _transformPoint(scene(value.toDouble(), minWorldY.toDouble())),
        _transformPoint(scene(value.toDouble(), maxWorldY.toDouble())),
        grid,
      );
    }
    for (var value = minWorldY; value <= maxWorldY; value++) {
      final major = value % 5 == 0;
      grid.color = major ? const Color(0xffc7d5e5) : const Color(0xffe6edf5);
      canvas.drawLine(
        _transformPoint(scene(minWorldX.toDouble(), value.toDouble())),
        _transformPoint(scene(maxWorldX.toDouble(), value.toDouble())),
        grid,
      );
    }

    final axis = Paint()..color = const Color(0xff7ea6d2);
    canvas.drawLine(
      _transformPoint(scene(0, minWorldY.toDouble())),
      _transformPoint(scene(0, maxWorldY.toDouble())),
      axis,
    );
    canvas.drawLine(
      _transformPoint(scene(minWorldX.toDouble(), 0)),
      _transformPoint(scene(maxWorldX.toDouble(), 0)),
      axis,
    );

    void label(String text, Offset point) {
      final painter = TextPainter(
        text: TextSpan(
          text: text,
          style: const TextStyle(color: Color(0xff64748b), fontSize: 10),
        ),
        textDirection: TextDirection.ltr,
      )..layout();
      final position = _transformPoint(point);
      if (position.dx > -40 &&
          position.dx < size.width + 10 &&
          position.dy > -20 &&
          position.dy < size.height + 10) {
        painter.paint(canvas, position + const Offset(3, 3));
      }
    }

    for (var value = minWorldX; value <= maxWorldX; value++) {
      label('${value}m', scene(value.toDouble(), 0));
    }
    for (var value = minWorldY; value <= maxWorldY; value++) {
      label('${value}m', scene(0, value.toDouble()));
    }
  }

  Offset _scenePoint(Offset viewportPoint) {
    final values = transform.storage;
    final a = values[0];
    final b = values[1];
    final c = values[4];
    final d = values[5];
    final tx = viewportPoint.dx - values[12];
    final ty = viewportPoint.dy - values[13];
    final determinant = a * d - b * c;
    if (determinant.abs() < 0.000001) return viewportPoint;
    return Offset(
      (d * tx - c * ty) / determinant,
      (-b * tx + a * ty) / determinant,
    );
  }

  @override
  bool shouldRepaint(covariant _InfiniteGridPainter oldDelegate) =>
      oldDelegate.transform != transform ||
      oldDelegate.pixelsPerMeter != pixelsPerMeter ||
      oldDelegate.relativeMode != relativeMode;
}

class _DrawingCanvasPainter extends CustomPainter {
  _DrawingCanvasPainter({
    required this.paths,
    required this.travelPaths,
    required this.draft,
    required this.selectedIndices,
    required this.pixelsPerMeter,
    required this.relativeMode,
    required this.errorSegments,
    required this.warningSegments,
    this.drawGrid = true,
  });

  final List<_SketchPath> paths;
  final List<_SketchPath> travelPaths;
  final _SketchPath? draft;
  final Set<int> selectedIndices;
  final double pixelsPerMeter;
  final bool relativeMode;
  final Set<String> errorSegments;
  final Set<String> warningSegments;
  final bool drawGrid;

  @override
  void paint(Canvas canvas, Size size) {
    if (!drawGrid) {
      _drawContent(canvas, size);
      return;
    }
    _drawContent(canvas, size);
  }

  void _drawContent(Canvas canvas, Size size) {
    final center = Offset(size.width / 2, size.height / 2);
    if (drawGrid) {
      canvas.drawRect(
        Offset.zero & size,
        Paint()..color = const Color(0xfff8fbff),
      );
      final grid = Paint()..strokeWidth = 1;
      for (
        var x = center.dx % pixelsPerMeter;
        x < size.width;
        x += pixelsPerMeter
      ) {
        final major = ((x - center.dx) / pixelsPerMeter).round() % 5 == 0;
        grid.color = major ? const Color(0xffc7d5e5) : const Color(0xffe6edf5);
        canvas.drawLine(Offset(x, 0), Offset(x, size.height), grid);
      }
      for (
        var x = center.dx % pixelsPerMeter - pixelsPerMeter;
        x >= 0;
        x -= pixelsPerMeter
      ) {
        final major = ((x - center.dx) / pixelsPerMeter).round() % 5 == 0;
        grid.color = major ? const Color(0xffc7d5e5) : const Color(0xffe6edf5);
        canvas.drawLine(Offset(x, 0), Offset(x, size.height), grid);
      }
      for (
        var y = center.dy % pixelsPerMeter;
        y < size.height;
        y += pixelsPerMeter
      ) {
        final major = ((y - center.dy) / pixelsPerMeter).round() % 5 == 0;
        grid.color = major ? const Color(0xffc7d5e5) : const Color(0xffe6edf5);
        canvas.drawLine(Offset(0, y), Offset(size.width, y), grid);
      }
      for (
        var y = center.dy % pixelsPerMeter - pixelsPerMeter;
        y >= 0;
        y -= pixelsPerMeter
      ) {
        final major = ((y - center.dy) / pixelsPerMeter).round() % 5 == 0;
        grid.color = major ? const Color(0xffc7d5e5) : const Color(0xffe6edf5);
        canvas.drawLine(Offset(0, y), Offset(size.width, y), grid);
      }
      canvas.drawLine(
        Offset(0, center.dy),
        Offset(size.width, center.dy),
        Paint()..color = const Color(0xff7ea6d2),
      );
      canvas.drawLine(
        Offset(center.dx, 0),
        Offset(center.dx, size.height),
        Paint()..color = const Color(0xff7ea6d2),
      );

      // Keep coordinate labels attached to the visible viewport so the whole
      // workspace remains readable when the tablet canvas gets wider.
      void drawAxisLabel(String text, Offset position) {
        final painter = TextPainter(
          text: TextSpan(
            text: text,
            style: const TextStyle(color: Color(0xff64748b), fontSize: 10),
          ),
          textDirection: TextDirection.ltr,
        )..layout();
        painter.paint(canvas, position);
      }

      final minX = (-center.dx / pixelsPerMeter).floor();
      final maxX = ((size.width - center.dx) / pixelsPerMeter).ceil();
      for (var value = minX; value <= maxX; value++) {
        final x = center.dx + value * pixelsPerMeter;
        drawAxisLabel('${value}m', Offset(x + 3, center.dy + 7));
      }
      final minY = ((center.dy - size.height) / pixelsPerMeter).floor();
      final maxY = (center.dy / pixelsPerMeter).ceil();
      for (var value = minY; value <= maxY; value++) {
        final y = center.dy - value * pixelsPerMeter;
        drawAxisLabel('${value}m', Offset(5, y - 14));
      }
    }

    final roverWidth = 0.55 * pixelsPerMeter;
    final roverLength = 0.75 * pixelsPerMeter;
    final roverRect = Rect.fromCenter(
      center: center,
      width: roverWidth,
      height: roverLength,
    );
    canvas.drawRRect(
      RRect.fromRectAndRadius(roverRect, const Radius.circular(5)),
      Paint()
        ..color = const Color(0x3322c55e)
        ..style = PaintingStyle.fill,
    );
    canvas.drawRRect(
      RRect.fromRectAndRadius(roverRect, const Radius.circular(5)),
      Paint()
        ..color = const Color(0xff22c55e)
        ..style = PaintingStyle.stroke
        ..strokeWidth = 1.5,
    );
    canvas.drawLine(
      center,
      center.translate(0, -roverLength * 0.7),
      Paint()
        ..color = const Color(0xff22c55e)
        ..strokeWidth = 2.5,
    );
    final label = TextPainter(
      text: TextSpan(
        text: relativeMode ? '相对原点 · 初始车头' : '工程原点 · 初始车头',
        style: const TextStyle(color: Color(0xff86efac), fontSize: 10),
      ),
      textDirection: TextDirection.ltr,
    )..layout();
    label.paint(canvas, center.translate(10, 10));

    Offset screen(Offset world) => Offset(
      center.dx + world.dx * pixelsPerMeter,
      center.dy - world.dy * pixelsPerMeter,
    );

    void drawPath(_SketchPath path, Color color, double width) {
      if (path.points.length < 2) return;
      final drawing = Path()
        ..moveTo(screen(path.points.first).dx, screen(path.points.first).dy);
      for (final point in path.points.skip(1)) {
        final offset = screen(point);
        drawing.lineTo(offset.dx, offset.dy);
      }
      canvas.drawPath(
        drawing,
        Paint()
          ..color = color
          ..style = PaintingStyle.stroke
          ..strokeWidth = width
          ..strokeCap = StrokeCap.round
          ..strokeJoin = StrokeJoin.round,
      );
    }

    for (final path in travelPaths) {
      drawPath(path, _travelPathColor, 2);
    }
    for (var index = 0; index < paths.length; index++) {
      drawPath(
        paths[index],
        selectedIndices.contains(index)
            ? _selectedPathColor
            : _printingPathColor,
        selectedIndices.contains(index) ? 4 : 3,
      );
    }
    for (var pathIndex = 0; pathIndex < paths.length; pathIndex++) {
      final path = paths[pathIndex];
      for (var index = 1; index < path.points.length; index++) {
        final key = '$pathIndex:$index';
        final color = errorSegments.contains(key)
            ? _errorPathColor
            : warningSegments.contains(key)
            ? _warningPathColor
            : null;
        if (color == null) continue;
        canvas.drawLine(
          screen(path.points[index - 1]),
          screen(path.points[index]),
          Paint()
            ..color = color
            ..strokeWidth = 5
            ..strokeCap = StrokeCap.round,
        );
      }
    }
    if (draft != null) drawPath(draft!, _draftPathColor, 3);
  }

  @override
  bool shouldRepaint(covariant _DrawingCanvasPainter oldDelegate) => true;
}
