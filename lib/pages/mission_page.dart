part of '../main.dart';

List<Map<String, dynamic>> extractMissionLedger(Object? value) {
  if (value is! Map || value['ok'] != true || value['missions'] is! List) {
    return const [];
  }
  return (value['missions'] as List)
      .whereType<Map>()
      .map(Map<String, dynamic>.from)
      .toList();
}

/// 按图纸文件名过滤历史任务（匹配 file_name 或 drawing_version.file_name）。
List<Map<String, dynamic>> drawingResultMissionsForFile(
  Object? value,
  String fileName,
) {
  if (value is! List) return const [];
  final normalizedFile = fileName.trim().toLowerCase();
  return value
      .whereType<Map>()
      .map(Map<String, dynamic>.from)
      .where((mission) {
        final directFile = mission['file_name']
            ?.toString()
            .trim()
            .toLowerCase();
        if (directFile == normalizedFile) return true;
        final drawingVersion = mission['drawing_version'];
        if (drawingVersion is! Map) return false;
        final versionFile = drawingVersion['file_name']
            ?.toString()
            .trim()
            .toLowerCase();
        return versionFile == normalizedFile;
      })
      .toList(growable: false);
}

/// 任务页：展示划线步骤，控制任务并发送 LN150 指令。
class _JsonDrawingDialog extends StatefulWidget {
  const _JsonDrawingDialog({required this.device});

  final RoverDevice device;

  @override
  State<_JsonDrawingDialog> createState() => _JsonDrawingDialogState();
}

class _JsonDrawingDialogState extends State<_JsonDrawingDialog> {
  final nameController = TextEditingController(text: 'imported_drawing');
  final jsonController = TextEditingController(
    text: const JsonEncoder.withIndent('  ').convert({
      'layers': [
        {'layer_id': 1, 'name': 'app_json'},
      ],
      'lines': [
        {
          'id': 1,
          'type': 'line',
          'layer_id': 1,
          'start': {'x': 0, 'y': 0, 'z': 0},
          'end': {'x': 3000, 'y': 0, 'z': 0},
        },
      ],
    }),
  );
  String status = '';
  bool busy = false;

  @override
  void dispose() {
    nameController.dispose();
    jsonController.dispose();
    super.dispose();
  }

  void _formatJson() {
    try {
      final decoded = jsonDecode(jsonController.text);
      if (decoded is! Map) throw const FormatException();
      jsonController.text = const JsonEncoder.withIndent('  ').convert(decoded);
      setState(() => status = 'JSON 格式正确');
    } catch (_) {
      setState(() => status = 'JSON 必须是对象格式');
    }
  }

  Future<void> _import() async {
    final name = nameController.text.trim();
    dynamic payload;
    try {
      payload = jsonDecode(jsonController.text);
    } catch (_) {
      setState(() => status = 'JSON 格式不正确');
      return;
    }
    if (name.isEmpty || payload is! Map) {
      setState(() => status = '请输入图纸名称和 JSON 对象');
      return;
    }

    setState(() {
      busy = true;
      status = '正在发送 JSON 到小车…';
    });
    final client = HttpClient()..connectionTimeout = const Duration(seconds: 4);
    try {
      final request = await client.postUrl(
        Uri.parse(
          'http://${widget.device.ip}:${widget.device.port}/api/drawings/import-json',
        ),
      );
      request.headers.contentType = ContentType.json;
      request.write(jsonEncode({'name': name, 'payload': payload}));
      final response = await request.close().timeout(
        const Duration(seconds: 10),
      );
      final result = jsonDecode(await BackendClient.readText(response));
      if (!mounted) return;
      if (response.statusCode == 200 && result is Map && result['ok'] == true) {
        Navigator.pop(context, result['file_name']?.toString());
      } else {
        setState(
          () => status = result is Map
              ? result['message']?.toString() ?? '导入被拒绝'
              : '导入被拒绝',
        );
      }
    } catch (error) {
      if (mounted) setState(() => status = '无法连接小车服务，请检查连接后重试');
    } finally {
      client.close(force: true);
      if (mounted) setState(() => busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: const Text('导入 JSON 图纸'),
    content: SizedBox(
      width: 640,
      height: MediaQuery.sizeOf(context).height * .62,
      child: Column(
        children: [
          TextField(
            controller: nameController,
            decoration: const InputDecoration(
              labelText: '图纸名称',
              prefixIcon: Icon(Icons.description_outlined),
            ),
          ),
          const SizedBox(height: 12),
          Expanded(
            child: TextField(
              controller: jsonController,
              expands: true,
              maxLines: null,
              minLines: null,
              keyboardType: TextInputType.multiline,
              textAlignVertical: TextAlignVertical.top,
              style: const TextStyle(fontFamily: 'monospace', fontSize: 12),
              decoration: const InputDecoration(
                labelText: 'CAD JSON（坐标单位：毫米）',
                alignLabelWithHint: true,
                border: OutlineInputBorder(),
              ),
            ),
          ),
          const SizedBox(height: 8),
          SizedBox(
            height: 20,
            child: Align(
              alignment: Alignment.centerLeft,
              child: Text(status, maxLines: 1, overflow: TextOverflow.ellipsis),
            ),
          ),
        ],
      ),
    ),
    actions: [
      IconButton(
        tooltip: '格式化并校验 JSON',
        onPressed: busy ? null : _formatJson,
        icon: const Icon(Icons.auto_fix_high_rounded),
      ),
      TextButton(
        onPressed: busy ? null : () => Navigator.pop(context),
        child: const Text('取消'),
      ),
      FilledButton.icon(
        onPressed: busy ? null : _import,
        icon: busy
            ? const SizedBox(
                width: 16,
                height: 16,
                child: CircularProgressIndicator(strokeWidth: 2),
              )
            : const Icon(Icons.upload_file_rounded),
        label: const Text('导入'),
      ),
    ],
  );
}

class _MissionPage extends StatelessWidget {
  const _MissionPage({
    required this.device,
    this.operationPending = false,
    required this.previewMode,
    required this.lineRunning,
    required this.missionPaused,
    required this.emergencyStopped,
    required this.missionStage,
    required this.missionFile,
    required this.missionCurrentId,
    required this.completed,
    required this.total,
    required this.error,
    required this.missionFiles,
    required this.missionFilesLoading,
    required this.gridMap,
    required this.plannedPaths,
    required this.pathAnnotations,
    required this.robotPose,
    required this.poseTrace,
    required this.showLivePose,
    required this.onFileChanged,
    required this.onCreateDrawing,
    required this.onImportJson,
    required this.onImportCad,
    required this.onRefreshFiles,
    required this.onDeleteFile,
    required this.onStart,
    required this.onExecutePrepared,
    required this.onRetry,
    required this.onPause,
    required this.onResume,
    required this.onCancel,
    required this.localizationSource,
    required this.localizationValid,
  });

  final RoverDevice device;
  final bool previewMode;
  final bool lineRunning;
  final bool operationPending;
  final bool missionPaused;
  final bool emergencyStopped;
  final String missionStage;
  final String missionFile;
  final int? missionCurrentId;
  final int completed;
  final int total;
  final String error;
  final List<String> missionFiles;
  final bool missionFilesLoading;
  final Map<String, dynamic> gridMap;
  final List<Map<String, dynamic>> plannedPaths;
  final List<Map<String, dynamic>> pathAnnotations;
  final Map<String, dynamic> robotPose;
  final List<List<double>> poseTrace;
  final bool showLivePose;
  final ValueChanged<String> onFileChanged;
  final VoidCallback onCreateDrawing;
  final VoidCallback onImportJson;
  final VoidCallback onImportCad;
  final VoidCallback onRefreshFiles;
  final ValueChanged<String> onDeleteFile;
  final VoidCallback onStart;
  final VoidCallback onExecutePrepared;
  final VoidCallback onRetry;
  final VoidCallback onPause;
  final VoidCallback onResume;
  final VoidCallback onCancel;
  final String localizationSource;
  final bool localizationValid;

  @override
  Widget build(BuildContext context) {
    final wide = MediaQuery.sizeOf(context).width >= 840;
    final missionActive = missionExecutionIsActive(missionStage, lineRunning);
    final primaryAction = missionPrimaryActionFor(
      stage: missionStage,
      totalSegments: total,
    );
    final retry = primaryAction == MissionPrimaryAction.retry;
    final hasDrawing = missionFiles.contains(missionFile);
    final canDelete = !const {
      'test_pattern.json',
      'huanong_skeleton.json',
      'square_image.json',
    }.contains(missionFile);
    final drawingPanel = _Panel(
      title: '任务图纸',
      expandChild: wide,
      trailing: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          IconButton(
            tooltip: '同步图纸',
            onPressed: missionFilesLoading ? null : onRefreshFiles,
            icon: missionFilesLoading
                ? const SizedBox(
                    width: 18,
                    height: 18,
                    child: CircularProgressIndicator(strokeWidth: 2),
                  )
                : const Icon(Icons.sync_rounded),
          ),
          PopupMenuButton<String>(
            tooltip: '图纸操作',
            enabled: !missionActive,
            onSelected: (value) {
              switch (value) {
                case 'create':
                  onCreateDrawing();
                case 'cad':
                  onImportCad();
                case 'json':
                  onImportJson();
              }
            },
            itemBuilder: (context) => const [
              PopupMenuItem(
                value: 'create',
                child: ListTile(
                  contentPadding: EdgeInsets.zero,
                  leading: Icon(Icons.edit_note_rounded, size: 19),
                  title: Text('创建或修改图纸'),
                ),
              ),
              PopupMenuItem(
                value: 'cad',
                child: ListTile(
                  contentPadding: EdgeInsets.zero,
                  leading: Icon(Icons.upload_file_rounded, size: 19),
                  title: Text('导入 CAD/DXF'),
                ),
              ),
              PopupMenuItem(
                value: 'json',
                child: ListTile(
                  contentPadding: EdgeInsets.zero,
                  leading: Icon(Icons.data_object_rounded, size: 19),
                  title: Text('导入 JSON 图纸'),
                ),
              ),
            ],
            icon: const Icon(Icons.more_horiz_rounded),
          ),
        ],
      ),
      child: !hasDrawing
          ? _MissionDrawingEmptyState(
              onCreateDrawing: onCreateDrawing,
              onRefresh: onRefreshFiles,
              onImportCad: onImportCad,
            )
          : LayoutBuilder(
              builder: (context, panelConstraints) {
                final mapHeight = panelConstraints.maxHeight.isFinite
                    ? math.max(300.0, panelConstraints.maxHeight - 235)
                    : 300.0;
                return Column(
                  children: [
                    InputDecorator(
                      decoration: _inputDecoration(
                        '选择 CAD 图纸',
                        Icons.folder_open_rounded,
                      ),
                      child: DropdownButtonHideUnderline(
                        child: DropdownButton<String>(
                          value: missionFile,
                          isExpanded: true,
                          items: missionFiles
                              .map(
                                (file) => DropdownMenuItem(
                                  value: file,
                                  child: Text(
                                    file,
                                    overflow: TextOverflow.ellipsis,
                                  ),
                                ),
                              )
                              .toList(),
                          onChanged: missionActive
                              ? null
                              : (value) {
                                  if (value != null) onFileChanged(value);
                                },
                        ),
                      ),
                    ),
                    const SizedBox(height: 12),
                    Container(
                      height: mapHeight,
                      decoration: BoxDecoration(
                        color: const Color(0xfff8fafc),
                        borderRadius: BorderRadius.circular(8),
                        border: Border.all(color: const Color(0xffdce3ea)),
                      ),
                      clipBehavior: Clip.antiAlias,
                      child: plannedPaths.isEmpty
                          ? const _MapEmptyState(text: '正在等待图纸预览')
                          : _EngineeringMapView(
                              lineRunning: missionActive,
                              gridMap: gridMap,
                              plannedPaths: plannedPaths,
                              pathAnnotations: pathAnnotations,
                              robotPose: robotPose,
                              poseTrace: poseTrace,
                              showLivePose: showLivePose,
                              relativeMode:
                                  localizationSource == 'odom_imu_relative',
                            ),
                    ),
                    const SizedBox(height: 10),
                    Row(
                      children: [
                        const Icon(
                          Icons.description_outlined,
                          size: 18,
                          color: Color(0xff16a66a),
                        ),
                        const SizedBox(width: 8),
                        Expanded(
                          child: Text(
                            missionFile,
                            overflow: TextOverflow.ellipsis,
                            style: const TextStyle(fontWeight: FontWeight.w700),
                          ),
                        ),
                        Text(
                          '${plannedPaths.length} 条路径',
                          style: const TextStyle(
                            color: Color(0xff64748b),
                            fontSize: 12,
                          ),
                        ),
                        if (canDelete) ...[
                          const SizedBox(width: 6),
                          IconButton(
                            tooltip: '删除当前图纸',
                            onPressed: missionActive
                                ? null
                                : () => onDeleteFile(missionFile),
                            icon: const Icon(
                              Icons.delete_outline_rounded,
                              color: Color(0xffdc2626),
                            ),
                          ),
                        ],
                      ],
                    ),
                    const SizedBox(height: 8),
                    _MissionDrawingSummary(
                      file: missionFile,
                      pathCount: plannedPaths.length,
                      total: total,
                      localizationValid: localizationValid,
                    ),
                  ],
                );
              },
            ),
    );
    final executionContent = Column(
      children: [
        _MissionStageBanner(
          stage: missionStage,
          lineRunning: missionActive,
          paused: missionPaused,
          completed: completed,
          total: total,
        ),
        const SizedBox(height: 8),
        _MissionReadinessPanel(
          hasDrawing: hasDrawing,
          localizationValid: localizationValid,
          emergencyStopped: emergencyStopped,
          total: total,
        ),
        const SizedBox(height: 12),
        _MissionLocalizationModeCard(
          totalStationMode: localizationSource == 'ln150_imu',
          relativeMode: localizationSource == 'odom_imu_relative',
          localizationValid: localizationValid,
        ),
        const SizedBox(height: 12),
        _MissionExecutionTimeline(
          stage: missionStage,
          completed: completed,
          total: total,
          localizationValid: localizationValid,
        ),
        const SizedBox(height: 10),
        _MissionProgressSummary(
          stage: missionStage,
          completed: completed,
          total: total,
          currentId: missionCurrentId,
        ),
        if (missionStage == 'failed' && error.isNotEmpty) ...[
          const SizedBox(height: 8),
          _MissionFailureNotice(error: error),
        ],
        const SizedBox(height: 12),
        if (!missionActive)
          SizedBox(
            width: double.infinity,
            child: FilledButton.icon(
              onPressed:
                  operationPending ||
                      emergencyStopped ||
                      !hasDrawing ||
                      localizationSource == 'unavailable' ||
                      !localizationValid
                  ? null
                  : retry
                  ? onRetry
                  : primaryAction == MissionPrimaryAction.execute
                  ? onExecutePrepared
                  : onStart,
              icon: Icon(
                retry ? Icons.restart_alt_rounded : Icons.play_arrow_rounded,
              ),
              label: Text(
                operationPending
                    ? '请求处理中…'
                    : emergencyStopped
                    ? '急停锁定中'
                    : localizationSource == 'unavailable'
                    ? '等待定位模式'
                    : !localizationValid
                    ? '等待有效定位'
                    : retry
                    ? '重新规划并执行'
                    : primaryAction == MissionPrimaryAction.execute
                    ? '执行任务'
                    : '规划并执行',
              ),
            ),
          )
        else
          Row(
            children: [
              Expanded(
                child: FilledButton.icon(
                  onPressed: emergencyStopped || operationPending
                      ? null
                      : (missionPaused ? onResume : onPause),
                  icon: Icon(
                    missionPaused
                        ? Icons.play_arrow_rounded
                        : Icons.pause_rounded,
                  ),
                  label: Text(missionPaused ? '继续任务' : '暂停任务'),
                ),
              ),
              const SizedBox(width: 8),
              Expanded(
                child: OutlinedButton.icon(
                  onPressed: onCancel,
                  style: OutlinedButton.styleFrom(
                    foregroundColor: const Color(0xffb91c1c),
                    side: const BorderSide(color: Color(0xfffca5a5)),
                  ),
                  icon: const Icon(Icons.cancel_outlined),
                  label: const Text('取消任务'),
                ),
              ),
            ],
          ),
      ],
    );
    final executionPanel = _Panel(
      title: localizationSource == 'ln150_imu'
          ? '全站仪任务执行'
          : localizationSource == 'odom_imu_relative'
          ? '相对定位任务执行'
          : '任务执行（定位未就绪）',
      trailing: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          IconButton(
            tooltip: '任务历史与验收报告',
            visualDensity: VisualDensity.compact,
            onPressed: () => Navigator.of(context).push(
              MaterialPageRoute<void>(
                builder: (_) => _MissionHistoryPage(
                  device: device,
                  previewMode: previewMode,
                  currentFileName: missionFile,
                ),
              ),
            ),
            icon: const Icon(Icons.history_rounded, size: 20),
          ),
          _StatusChip(
            text: _missionStageLabel(missionStage),
            color: missionStage == 'failed'
                ? const Color(0xffdc2626)
                : missionActive
                ? const Color(0xfff59e0b)
                : const Color(0xff16a66a),
          ),
        ],
      ),
      expandChild: wide,
      child: wide
          ? SingleChildScrollView(child: executionContent)
          : executionContent,
    );
    return LayoutBuilder(
      builder: (context, constraints) {
        if (constraints.maxWidth < 840) {
          return ListView(
            key: const ValueKey('mission'),
            padding: const EdgeInsets.all(16),
            children: [
              drawingPanel,
              const SizedBox(height: 12),
              executionPanel,
            ],
          );
        }
        return SizedBox(
          key: const ValueKey('mission-wide'),
          height: constraints.maxHeight,
          child: Padding(
            padding: const EdgeInsets.all(16),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Expanded(
                  flex: 62,
                  child: SizedBox(
                    height: constraints.maxHeight - 32,
                    child: drawingPanel,
                  ),
                ),
                const SizedBox(width: 16),
                Expanded(
                  flex: 38,
                  child: SizedBox(
                    height: constraints.maxHeight - 32,
                    child: executionPanel,
                  ),
                ),
              ],
            ),
          ),
        );
      },
    );
  }

  static String _missionStageLabel(String stage) {
    const labels = {
      'idle': '待启动',
      'planning': '规划中',
      'executing': '执行中',
      'paused': '已暂停',
      'completed': '已完成',
      'cancelled': '已取消',
      'failed': '失败',
    };
    return labels[stage] ?? stage;
  }
}

class _MissionHistoryPage extends StatefulWidget {
  const _MissionHistoryPage({
    required this.device,
    required this.previewMode,
    this.currentFileName,
  });

  final RoverDevice device;
  final bool previewMode;
  final String? currentFileName;

  @override
  State<_MissionHistoryPage> createState() => _MissionHistoryPageState();
}

class _MissionHistoryPageState extends State<_MissionHistoryPage> {
  bool loading = true;
  bool detailLoading = false;
  String? error;
  List<Map<String, dynamic>> missions = const [];
  Map<String, dynamic>? selectedMission;
  Map<String, dynamic>? selectedReport;
  bool onlyCurrentFile = false;

  List<Map<String, dynamic>> get _filteredMissions {
    final target = widget.currentFileName?.trim() ?? '';
    if (target.isEmpty || !onlyCurrentFile) return missions;
    return drawingResultMissionsForFile(missions, target);
  }

  @override
  void initState() {
    super.initState();
    _loadMissions();
  }

  Future<Map<String, dynamic>> _get(String path) async {
    final client = HttpClient()..connectionTimeout = const Duration(seconds: 6);
    try {
      final response = await (await client.getUrl(
        Uri.parse('http://${widget.device.ip}:${widget.device.port}$path'),
      )).close().timeout(const Duration(seconds: 12));
      final decoded = jsonDecode(await BackendClient.readText(response));
      if (decoded is! Map) throw const FormatException('后端响应格式错误');
      if (response.statusCode >= 400) {
        throw HttpException('HTTP ${response.statusCode}');
      }
      return Map<String, dynamic>.from(decoded);
    } finally {
      client.close(force: true);
    }
  }

  Future<void> _loadMissions() async {
    if (widget.previewMode) {
      setState(() {
        loading = false;
        error = '布局预览模式不会读取小车任务历史';
      });
      return;
    }
    setState(() {
      loading = true;
      error = null;
    });
    try {
      final result = await _get('/api/missions/ledger?limit=100');
      final loaded = extractMissionLedger(result);
      if (!mounted) return;
      setState(() {
        missions = loaded;
        loading = false;
      });
      if (loaded.isNotEmpty) await _selectMission(loaded.first);
    } catch (exception) {
      if (!mounted) return;
      setState(() {
        loading = false;
        error = '任务历史读取失败：$exception';
      });
    }
  }

  Future<void> _selectMission(Map<String, dynamic> summary) async {
    final id = summary['id']?.toString();
    if (id == null || id.isEmpty) return;
    setState(() {
      selectedMission = summary;
      selectedReport = summary['report'] is Map
          ? Map<String, dynamic>.from(summary['report'] as Map)
          : null;
      detailLoading = true;
      error = null;
    });
    try {
      final responses = await Future.wait([
        _get('/api/missions/ledger/$id'),
        _get('/api/missions/reports/$id'),
      ]);
      if (!mounted || selectedMission?['id']?.toString() != id) return;
      final rawMission = responses[0]['mission'];
      final rawReport = responses[1]['report'];
      setState(() {
        if (rawMission is Map) {
          selectedMission = Map<String, dynamic>.from(rawMission);
        }
        selectedReport = rawReport is Map
            ? Map<String, dynamic>.from(rawReport)
            : selectedReport;
        detailLoading = false;
      });
    } catch (exception) {
      if (!mounted || selectedMission?['id']?.toString() != id) return;
      setState(() {
        detailLoading = false;
        error = '任务详情读取失败：$exception';
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final hasCurrentFile = widget.currentFileName?.trim().isNotEmpty == true;
    final filtered = _filteredMissions;
    return Scaffold(
      appBar: AppBar(
        title: const Text('任务历史与验收报告'),
        actions: [
          IconButton(
            tooltip: '刷新',
            onPressed: loading ? null : _loadMissions,
            icon: const Icon(Icons.refresh_rounded),
          ),
        ],
      ),
      body: Column(
        children: [
          if (hasCurrentFile)
            Padding(
              padding: const EdgeInsets.fromLTRB(12, 8, 12, 4),
              child: Row(
                children: [
                  Flexible(
                    child: FilterChip(
                      label: Text(
                        onlyCurrentFile
                            ? '只看当前：${widget.currentFileName}'
                            : '只看当前图纸',
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                      ),
                      selected: onlyCurrentFile,
                      onSelected: loading
                          ? null
                          : (value) => setState(() => onlyCurrentFile = value),
                    ),
                  ),
                  const SizedBox(width: 8),
                  Text(
                    onlyCurrentFile
                        ? '${filtered.length} 条历史'
                        : '共 ${missions.length} 条历史',
                    style: const TextStyle(
                      fontSize: 12,
                      color: Color(0xff64748b),
                    ),
                  ),
                ],
              ),
            ),
          Expanded(
            child: loading
                ? const Center(child: CircularProgressIndicator())
                : error != null && missions.isEmpty
                ? _MissionHistoryMessage(
                    icon: Icons.cloud_off_rounded,
                    title: '暂时无法读取任务历史',
                    detail: error!,
                    onRetry: widget.previewMode ? null : _loadMissions,
                  )
                : filtered.isEmpty
                ? _MissionHistoryMessage(
                    icon: Icons.history_toggle_off_rounded,
                    title: onlyCurrentFile ? '当前图纸还没有历史任务' : '还没有历史任务',
                    detail: onlyCurrentFile
                        ? '切换到"全部任务"查看其他图纸的执行记录。'
                        : '小车完成首次任务后，执行分段和验收报告会保存在这里。',
                  )
                : LayoutBuilder(
                    builder: (context, constraints) {
                      final list = _MissionHistoryList(
                        missions: filtered,
                        selectedId: selectedMission?['id']?.toString(),
                        onSelected: _selectMission,
                      );
                      final detail = _MissionHistoryDetail(
                        mission: selectedMission,
                        report: selectedReport,
                        loading: detailLoading,
                        error: error,
                      );
                      if (constraints.maxWidth < 760) {
                        return Column(
                          children: [
                            SizedBox(height: 190, child: list),
                            const Divider(),
                            Expanded(child: detail),
                          ],
                        );
                      }
                      return Row(
                        children: [
                          SizedBox(width: 300, child: list),
                          const VerticalDivider(width: 1),
                          Expanded(child: detail),
                        ],
                      );
                    },
                  ),
          ),
        ],
      ),
    );
  }
}

class _MissionHistoryList extends StatelessWidget {
  const _MissionHistoryList({
    required this.missions,
    required this.selectedId,
    required this.onSelected,
  });

  final List<Map<String, dynamic>> missions;
  final String? selectedId;
  final ValueChanged<Map<String, dynamic>> onSelected;

  @override
  Widget build(BuildContext context) => ListView.separated(
    padding: const EdgeInsets.all(10),
    itemCount: missions.length,
    separatorBuilder: (_, _) => const Divider(),
    itemBuilder: (context, index) {
      final mission = missions[index];
      final selected = mission['id']?.toString() == selectedId;
      final state = mission['state']?.toString() ?? 'unknown';
      final virtual = mission['execution_mode']?.toString() == 'virtual_sim';
      return ListTile(
        selected: selected,
        selectedTileColor: const Color(0xffecfdf5),
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(7)),
        leading: Icon(
          _missionHistoryIcon(state),
          color: _missionHistoryColor(state),
        ),
        title: Text(
          mission['file_name']?.toString() ?? '未命名任务',
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
        ),
        subtitle: Text(
          '${virtual ? '虚拟演示' : '真实小车'} · ${_missionHistoryStateLabel(state)} · ${_missionHistoryTime(mission['created_at'])}',
          maxLines: 1,
          overflow: TextOverflow.ellipsis,
        ),
        onTap: () => onSelected(mission),
      );
    },
  );
}

class _MissionHistoryDetail extends StatelessWidget {
  const _MissionHistoryDetail({
    required this.mission,
    required this.report,
    required this.loading,
    required this.error,
  });

  final Map<String, dynamic>? mission;
  final Map<String, dynamic>? report;
  final bool loading;
  final String? error;

  @override
  Widget build(BuildContext context) {
    final current = mission;
    if (current == null) return const Center(child: Text('请选择任务'));
    final segments = current['segments'] is List
        ? (current['segments'] as List)
              .whereType<Map>()
              .map(Map<String, dynamic>.from)
              .toList()
        : const <Map<String, dynamic>>[];
    final counts = report?['segment_counts'] is Map
        ? Map<String, dynamic>.from(report!['segment_counts'] as Map)
        : const <String, dynamic>{};
    final endpoint = report?['endpoint_error_m'] is Map
        ? Map<String, dynamic>.from(report!['endpoint_error_m'] as Map)
        : const <String, dynamic>{};
    final warnings = report?['warnings'] is List
        ? (report!['warnings'] as List).map((item) => item.toString()).toList()
        : const <String>[];
    final quality = current['quality'] is Map
        ? Map<String, dynamic>.from(current['quality'] as Map)
        : const <String, dynamic>{};
    final reportDiagnostics = report?['construction_diagnostics'];
    final qualityDiagnostics = quality['construction_diagnostics'];
    final constructionDiagnostics = reportDiagnostics is Map
        ? Map<String, dynamic>.from(reportDiagnostics)
        : qualityDiagnostics is Map
        ? Map<String, dynamic>.from(qualityDiagnostics)
        : const <String, dynamic>{};
    return Stack(
      children: [
        ListView(
          padding: const EdgeInsets.all(16),
          children: [
            Row(
              children: [
                Expanded(
                  child: Text(
                    current['file_name']?.toString() ?? '未命名任务',
                    style: const TextStyle(
                      fontSize: 18,
                      fontWeight: FontWeight.w800,
                    ),
                  ),
                ),
                _StatusChip(
                  text: _missionHistoryStateLabel(
                    current['state']?.toString() ?? '',
                  ),
                  color: _missionHistoryColor(
                    current['state']?.toString() ?? '',
                  ),
                ),
              ],
            ),
            const SizedBox(height: 8),
            Align(
              alignment: Alignment.centerLeft,
              child: _StatusChip(
                text: current['execution_mode']?.toString() == 'virtual_sim'
                    ? '虚拟演示记录'
                    : '真实小车记录',
                color: current['execution_mode']?.toString() == 'virtual_sim'
                    ? const Color(0xff2563eb)
                    : const Color(0xff059669),
              ),
            ),
            const SizedBox(height: 12),
            _MissionReportSummary(
              report: report,
              counts: counts,
              endpoint: endpoint,
              segmentCount: segments.length,
            ),
            if (constructionDiagnostics.isNotEmpty) ...[
              const SizedBox(height: 12),
              _ConstructionDiagnosticsCard(
                diagnostics: constructionDiagnostics,
                virtual: current['execution_mode']?.toString() == 'virtual_sim',
              ),
            ],
            if (error != null) ...[
              const SizedBox(height: 10),
              Text(error!, style: const TextStyle(color: Color(0xffb45309))),
            ],
            const SizedBox(height: 18),
            const Text('分段执行结果', style: TextStyle(fontWeight: FontWeight.w800)),
            const SizedBox(height: 7),
            if (segments.isEmpty)
              const Text('没有分段执行数据', style: TextStyle(color: Color(0xff64748b)))
            else
              for (final segment in segments)
                _MissionSegmentHistoryItem(segment: segment),
            if (warnings.isNotEmpty) ...[
              const SizedBox(height: 14),
              const Text('验收提醒', style: TextStyle(fontWeight: FontWeight.w800)),
              const SizedBox(height: 6),
              for (final warning in warnings)
                Padding(
                  padding: const EdgeInsets.only(bottom: 4),
                  child: Text('• $warning'),
                ),
            ],
          ],
        ),
        if (loading) const LinearProgressIndicator(minHeight: 2),
      ],
    );
  }
}

class _ConstructionDiagnosticsCard extends StatelessWidget {
  const _ConstructionDiagnosticsCard({
    required this.diagnostics,
    required this.virtual,
  });

  final Map<String, dynamic> diagnostics;
  final bool virtual;

  Map<String, dynamic> _section(String name) {
    final value = diagnostics[name];
    return value is Map
        ? Map<String, dynamic>.from(value)
        : const <String, dynamic>{};
  }

  @override
  Widget build(BuildContext context) {
    final curvature = _section('curvature');
    final turns = _section('turns');
    final junctions = _section('junctions');
    final nozzle = _section('nozzle_offset');
    final ink = _section('ink_quality');
    final maximumCurvature = curvature['maximum_per_m'];
    final maximumTurn = turns['maximum_heading_jump_deg'];
    final maximumGap = junctions['maximum_gap_m'];
    final risk = ink['predicted_risk_score'];
    final nozzleConfigured = nozzle['configured'] == true;
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: const Color(0xfff8fafc),
        border: Border.all(color: const Color(0xffdce3ea)),
        borderRadius: BorderRadius.circular(7),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Row(
            children: [
              Icon(Icons.analytics_outlined, size: 18),
              SizedBox(width: 7),
              Text('施工质量诊断', style: TextStyle(fontWeight: FontWeight.w800)),
            ],
          ),
          const SizedBox(height: 9),
          Wrap(
            spacing: 22,
            runSpacing: 10,
            children: [
              _SummaryItem(
                Icons.show_chart_rounded,
                '最大曲率',
                maximumCurvature is num
                    ? '${maximumCurvature.toStringAsFixed(3)} /m'
                    : '未提供',
              ),
              _SummaryItem(
                Icons.turn_sharp_right_rounded,
                '最大转角',
                maximumTurn is num
                    ? '${maximumTurn.toStringAsFixed(1)}°'
                    : '未提供',
              ),
              _SummaryItem(
                Icons.join_inner_rounded,
                '最大接缝间隙',
                maximumGap is num
                    ? '${maximumGap.toStringAsFixed(3)} m'
                    : '未提供',
              ),
              _SummaryItem(
                Icons.my_location_rounded,
                '喷头偏移',
                nozzleConfigured ? '已配置' : '待标定',
              ),
              _SummaryItem(
                Icons.opacity_rounded,
                '墨迹风险',
                risk is num ? '${risk.toInt()}/100' : '未提供',
              ),
            ],
          ),
          const SizedBox(height: 9),
          Text(
            virtual
                ? '当前为虚拟演示：以上是规划几何诊断，不代表真实施工精度。'
                : '曲率、转角和接缝来自规划路径；真实墨迹线宽、覆盖率和偏差仍需视觉或测量数据。',
            style: const TextStyle(fontSize: 12, color: Color(0xff64748b)),
          ),
        ],
      ),
    );
  }
}

class _MissionReportSummary extends StatelessWidget {
  const _MissionReportSummary({
    required this.report,
    required this.counts,
    required this.endpoint,
    required this.segmentCount,
  });

  final Map<String, dynamic>? report;
  final Map<String, dynamic> counts;
  final Map<String, dynamic> endpoint;
  final int segmentCount;

  @override
  Widget build(BuildContext context) {
    final verdict = report?['verdict']?.toString();
    final maximum = endpoint['maximum'];
    final average = endpoint['average'];
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: const Color(0xfff8fafc),
        border: Border.all(color: const Color(0xffdce3ea)),
        borderRadius: BorderRadius.circular(7),
      ),
      child: Wrap(
        spacing: 24,
        runSpacing: 10,
        children: [
          _SummaryItem(
            Icons.fact_check_outlined,
            '验收结论',
            _missionVerdictLabel(verdict),
          ),
          _SummaryItem(
            Icons.segment_rounded,
            '完成分段',
            '${counts['completed'] ?? 0}/${counts['total'] ?? segmentCount}',
          ),
          _SummaryItem(
            Icons.straighten_rounded,
            '最大终点误差',
            maximum is num ? '${maximum.toStringAsFixed(3)} m' : '未提供',
          ),
          _SummaryItem(
            Icons.analytics_outlined,
            '平均终点误差',
            average is num ? '${average.toStringAsFixed(3)} m' : '未提供',
          ),
        ],
      ),
    );
  }
}

class _MissionSegmentHistoryItem extends StatelessWidget {
  const _MissionSegmentHistoryItem({required this.segment});

  final Map<String, dynamic> segment;

  @override
  Widget build(BuildContext context) {
    final state = segment['state']?.toString() ?? 'pending';
    final verification = segment['verification'] is Map
        ? Map<String, dynamic>.from(segment['verification'] as Map)
        : segment['postcheck'] is Map
        ? Map<String, dynamic>.from(segment['postcheck'] as Map)
        : const <String, dynamic>{};
    final errors = verification['errors'] is List
        ? (verification['errors'] as List)
              .map((item) => item.toString())
              .toList()
        : const <String>[];
    final warnings = verification['warnings'] is List
        ? (verification['warnings'] as List)
              .map((item) => item.toString())
              .toList()
        : const <String>[];
    final detail = [
      if (verification['endpoint_error_m'] is num)
        '终点误差 ${(verification['endpoint_error_m'] as num).toStringAsFixed(3)} m',
      ...errors,
      ...warnings,
    ].join('；');
    return Padding(
      padding: const EdgeInsets.only(bottom: 7),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Padding(
            padding: const EdgeInsets.only(top: 2),
            child: Icon(
              _missionHistoryIcon(state),
              size: 18,
              color: _missionHistoryColor(state),
            ),
          ),
          const SizedBox(width: 8),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  '分段 ${((segment['index'] as num?)?.toInt() ?? 0) + 1} · ${segment['kind'] ?? '路径'} · ${_missionHistoryStateLabel(state)}',
                  style: const TextStyle(fontWeight: FontWeight.w700),
                ),
                if (detail.isNotEmpty)
                  Text(
                    detail,
                    style: const TextStyle(
                      fontSize: 12,
                      color: Color(0xff64748b),
                    ),
                  ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _MissionHistoryMessage extends StatelessWidget {
  const _MissionHistoryMessage({
    required this.icon,
    required this.title,
    required this.detail,
    this.onRetry,
  });

  final IconData icon;
  final String title;
  final String detail;
  final VoidCallback? onRetry;

  @override
  Widget build(BuildContext context) => Center(
    child: ConstrainedBox(
      constraints: const BoxConstraints(maxWidth: 420),
      child: Padding(
        padding: const EdgeInsets.all(24),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(icon, size: 40, color: const Color(0xff64748b)),
            const SizedBox(height: 10),
            Text(
              title,
              style: const TextStyle(fontSize: 17, fontWeight: FontWeight.w800),
            ),
            const SizedBox(height: 5),
            Text(
              detail,
              textAlign: TextAlign.center,
              style: const TextStyle(color: Color(0xff64748b)),
            ),
            if (onRetry != null) ...[
              const SizedBox(height: 12),
              FilledButton.icon(
                onPressed: onRetry,
                icon: const Icon(Icons.refresh_rounded),
                label: const Text('重新加载'),
              ),
            ],
          ],
        ),
      ),
    ),
  );
}

String _missionHistoryStateLabel(String state) => switch (state) {
  'ready' => '待执行',
  'executing' => '执行中',
  'paused' => '已暂停',
  'completed' => '已完成',
  'failed' => '失败',
  'cancelled' => '已取消',
  'interrupted' => '已中断',
  'pending' => '等待执行',
  _ => state.isEmpty ? '未知状态' : state,
};

Color _missionHistoryColor(String state) => switch (state) {
  'completed' => const Color(0xff16a66a),
  'failed' || 'interrupted' => const Color(0xffdc2626),
  'executing' => const Color(0xff2563eb),
  'paused' => const Color(0xfff59e0b),
  _ => const Color(0xff64748b),
};

IconData _missionHistoryIcon(String state) => switch (state) {
  'completed' => Icons.check_circle_outline_rounded,
  'failed' || 'interrupted' => Icons.error_outline_rounded,
  'executing' => Icons.play_circle_outline_rounded,
  'paused' => Icons.pause_circle_outline_rounded,
  'cancelled' => Icons.cancel_outlined,
  _ => Icons.schedule_rounded,
};

String _missionVerdictLabel(String? verdict) => switch (verdict) {
  'accepted' => '通过',
  'accepted_with_warnings' => '通过，有提醒',
  'failed' => '未通过',
  'incomplete' => '未完成',
  _ => '尚未生成',
};

String _missionHistoryTime(Object? value) {
  final time = DateTime.tryParse(value?.toString() ?? '')?.toLocal();
  if (time == null) return '时间未知';
  return '${time.month}/${time.day} ${time.hour.toString().padLeft(2, '0')}:${time.minute.toString().padLeft(2, '0')}';
}

class _MissionDrawingSummary extends StatelessWidget {
  const _MissionDrawingSummary({
    required this.file,
    required this.pathCount,
    required this.total,
    required this.localizationValid,
  });
  final String file;
  final int pathCount, total;
  final bool localizationValid;

  @override
  Widget build(BuildContext context) => _MissionInlineSection(
    title: '图纸摘要',
    child: Wrap(
      spacing: 24,
      runSpacing: 10,
      children: [
        _SummaryItem(Icons.description_outlined, '当前图纸', file),
        _SummaryItem(Icons.route_rounded, '路径数量', '$pathCount 条'),
        _SummaryItem(
          Icons.segment_rounded,
          '任务分段',
          total == 0 ? '未生成' : '$total 段',
        ),
        _SummaryItem(
          Icons.gps_fixed_rounded,
          '定位状态',
          localizationValid ? '有效' : '未就绪',
        ),
      ],
    ),
  );
}

class _MissionReadinessPanel extends StatelessWidget {
  const _MissionReadinessPanel({
    required this.hasDrawing,
    required this.localizationValid,
    required this.emergencyStopped,
    required this.total,
  });
  final bool hasDrawing, localizationValid, emergencyStopped;
  final int total;

  @override
  Widget build(BuildContext context) {
    final checks = [
      ('图纸已选择', hasDrawing),
      ('定位有效', localizationValid),
      ('急停已解除', !emergencyStopped),
      ('路径已生成', total > 0),
    ];
    final passed = checks.where((check) => check.$2).length;
    return _CollapsiblePanel(
      title: '执行前检查',
      statusText: '$passed/${checks.length} 通过',
      statusColor: passed == checks.length
          ? const Color(0xff16a66a)
          : const Color(0xffb45309),
      child: Column(
        children: [
          for (final check in checks)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 5),
              child: Row(
                children: [
                  Icon(
                    check.$2
                        ? Icons.check_circle_rounded
                        : Icons.warning_amber_rounded,
                    size: 18,
                    color: check.$2
                        ? const Color(0xff16a66a)
                        : const Color(0xfff59e0b),
                  ),
                  const SizedBox(width: 8),
                  Expanded(child: Text(check.$1)),
                  Text(
                    check.$2 ? '通过' : '待处理',
                    style: TextStyle(
                      fontSize: 12,
                      color: check.$2
                          ? const Color(0xff15803d)
                          : const Color(0xffb45309),
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                ],
              ),
            ),
        ],
      ),
    );
  }
}

class _SummaryItem extends StatelessWidget {
  const _SummaryItem(this.icon, this.label, this.value);
  final IconData icon;
  final String label, value;

  @override
  Widget build(BuildContext context) => Row(
    mainAxisSize: MainAxisSize.min,
    children: [
      Icon(icon, size: 18, color: const Color(0xff64748b)),
      const SizedBox(width: 6),
      Text('$label：', style: const TextStyle(color: Color(0xff64748b))),
      Text(value, style: const TextStyle(fontWeight: FontWeight.w700)),
    ],
  );
}

class _MissionInlineSection extends StatelessWidget {
  const _MissionInlineSection({required this.title, required this.child});
  final String title;
  final Widget child;

  @override
  Widget build(BuildContext context) => Container(
    width: double.infinity,
    padding: const EdgeInsets.fromLTRB(2, 8, 2, 12),
    decoration: const BoxDecoration(
      border: Border(bottom: BorderSide(color: Color(0xffe2e8f0))),
    ),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          title,
          style: const TextStyle(fontSize: 15, fontWeight: FontWeight.w800),
        ),
        const SizedBox(height: 8),
        child,
      ],
    ),
  );
}

class _MissionStageBanner extends StatelessWidget {
  const _MissionStageBanner({
    required this.stage,
    required this.lineRunning,
    required this.paused,
    required this.completed,
    required this.total,
  });

  final String stage;
  final bool lineRunning, paused;
  final int completed, total;

  @override
  Widget build(BuildContext context) {
    final progress = total > 0 ? (completed / total).clamp(0.0, 1.0) : 0.0;
    final isError = stage == 'failed';
    final isDone = stage == 'completed';
    final color = isError
        ? const Color(0xffdc2626)
        : isDone
        ? const Color(0xff16a66a)
        : paused
        ? const Color(0xffb45309)
        : const Color(0xff2563eb);
    final title = isError
        ? '任务执行异常'
        : isDone
        ? '任务已完成'
        : paused
        ? '任务已暂停'
        : lineRunning
        ? '任务执行中'
        : stage == 'planning'
        ? '正在规划路径'
        : '任务待启动';
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.fromLTRB(12, 10, 12, 9),
      decoration: BoxDecoration(
        color: color.withValues(alpha: .08),
        border: Border.all(color: color.withValues(alpha: .28)),
        borderRadius: BorderRadius.circular(8),
      ),
      child: Row(
        children: [
          Icon(
            isError
                ? Icons.error_rounded
                : isDone
                ? Icons.check_circle_rounded
                : paused
                ? Icons.pause_circle_filled_rounded
                : Icons.play_circle_fill_rounded,
            color: color,
            size: 22,
          ),
          const SizedBox(width: 9),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  title,
                  style: TextStyle(color: color, fontWeight: FontWeight.w800),
                ),
                const SizedBox(height: 5),
                ClipRRect(
                  borderRadius: BorderRadius.circular(3),
                  child: LinearProgressIndicator(
                    value: total > 0 ? progress : null,
                    minHeight: 5,
                    color: color,
                    backgroundColor: color.withValues(alpha: .16),
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(width: 10),
          Text(
            total > 0 ? '$completed/$total' : '--',
            style: TextStyle(color: color, fontWeight: FontWeight.w800),
          ),
        ],
      ),
    );
  }
}

class _MissionExecutionTimeline extends StatelessWidget {
  const _MissionExecutionTimeline({
    required this.stage,
    required this.completed,
    required this.total,
    required this.localizationValid,
  });

  final String stage;
  final int completed;
  final int total;
  final bool localizationValid;

  @override
  Widget build(BuildContext context) {
    final active = switch (stage) {
      'planning' || 'planning_preview' => 1,
      'ready' || 'pending_execution' => 2,
      'executing' || 'paused' || 'completed' || 'cancelled' => 3,
      'failed' => -1,
      _ => 0,
    };
    const labels = ['准备', '路径规划', '执行确认', '分段执行', '验收'];
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.fromLTRB(12, 12, 12, 10),
      decoration: BoxDecoration(
        color: const Color(0xfff8fafc),
        border: Border.all(color: const Color(0xffdbe4ec)),
        borderRadius: BorderRadius.circular(8),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Text('任务执行阶段', style: TextStyle(fontWeight: FontWeight.w800)),
          const SizedBox(height: 10),
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              for (var i = 0; i < labels.length; i++) ...[
                Expanded(
                  child: _StageDot(
                    label: labels[i],
                    state: active < 0
                        ? 'error'
                        : i < active
                        ? 'done'
                        : i == active
                        ? 'active'
                        : 'pending',
                  ),
                ),
                if (i != labels.length - 1)
                  Expanded(
                    child: Container(
                      height: 2,
                      margin: const EdgeInsets.only(top: 10),
                      color: i < active
                          ? const Color(0xff16a66a)
                          : const Color(0xffdbe4ec),
                    ),
                  ),
              ],
            ],
          ),
          const SizedBox(height: 8),
          if (stage == 'completed')
            const Text(
              '任务已完成，已进入验收阶段',
              style: TextStyle(color: Color(0xff15803d), fontSize: 12),
            ),
          if (stage == 'failed')
            const Text(
              '任务失败，请检查原因后重新规划或恢复',
              style: TextStyle(color: Color(0xffdc2626), fontSize: 12),
            ),
          if (stage == 'completed' || stage == 'failed')
            const SizedBox(height: 4),
          Text(
            total > 0 ? '已完成 $completed / $total 个分段' : '等待路径分段结果',
            style: const TextStyle(color: Color(0xff64748b), fontSize: 12),
          ),
          if (!localizationValid)
            const Padding(
              padding: EdgeInsets.only(top: 5),
              child: Text(
                '定位未有效，执行阶段将保持锁定',
                style: TextStyle(color: Color(0xffb45309), fontSize: 12),
              ),
            ),
        ],
      ),
    );
  }
}

class _MissionProgressSummary extends StatelessWidget {
  const _MissionProgressSummary({
    required this.stage,
    required this.completed,
    required this.total,
    required this.currentId,
  });
  final String stage;
  final int completed, total;
  final int? currentId;

  @override
  Widget build(BuildContext context) {
    final progress = total > 0 ? (completed / total).clamp(0.0, 1.0) : 0.0;
    final label = switch (stage) {
      'planning' || 'planning_preview' => '正在生成可执行路径',
      'ready' || 'pending_execution' => '路径已就绪，等待开始',
      'executing' => '小车正在执行当前路径',
      'paused' => '任务已暂停，可继续执行',
      'completed' => '全部路径已执行完成',
      'cancelled' => '任务已取消',
      'failed' => '任务执行失败',
      _ => '等待任务操作',
    };
    return Container(
      padding: const EdgeInsets.fromLTRB(12, 10, 12, 10),
      decoration: BoxDecoration(
        color: const Color(0xfff8fafc),
        borderRadius: BorderRadius.circular(8),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Expanded(
                child: Text(
                  label,
                  style: const TextStyle(fontWeight: FontWeight.w700),
                ),
              ),
              Text(
                total > 0 ? '${(progress * 100).round()}%' : '--',
                style: const TextStyle(
                  color: Color(0xff2563eb),
                  fontWeight: FontWeight.w800,
                ),
              ),
            ],
          ),
          const SizedBox(height: 8),
          LinearProgressIndicator(
            value: total > 0 ? progress : null,
            minHeight: 6,
          ),
          const SizedBox(height: 6),
          Text(
            total > 0
                ? '分段 $completed / $total · 当前 ${currentId ?? '--'}'
                : '尚未收到任务分段数据',
            style: const TextStyle(fontSize: 12, color: Color(0xff64748b)),
          ),
        ],
      ),
    );
  }
}

class _MissionFailureNotice extends StatelessWidget {
  const _MissionFailureNotice({required this.error});

  final String error;

  @override
  Widget build(BuildContext context) => Container(
    width: double.infinity,
    padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
    decoration: BoxDecoration(
      color: const Color(0xfffff1f2),
      border: Border.all(color: const Color(0xfffecdd3)),
      borderRadius: BorderRadius.circular(8),
    ),
    child: Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const Icon(
          Icons.error_outline_rounded,
          size: 18,
          color: Color(0xffdc2626),
        ),
        const SizedBox(width: 8),
        Expanded(
          child: Text(
            '失败原因：$error',
            maxLines: 4,
            overflow: TextOverflow.ellipsis,
            style: const TextStyle(
              color: Color(0xffb91c1c),
              fontSize: 12,
              height: 1.35,
            ),
          ),
        ),
      ],
    ),
  );
}

class _StageDot extends StatelessWidget {
  const _StageDot({required this.label, required this.state});
  final String label;
  final String state;

  @override
  Widget build(BuildContext context) {
    final color = switch (state) {
      'done' => const Color(0xff16a66a),
      'active' => const Color(0xff2563eb),
      'error' => const Color(0xffdc2626),
      _ => const Color(0xff94a3b8),
    };
    return Column(
      children: [
        Icon(
          state == 'done'
              ? Icons.check_circle_rounded
              : state == 'error'
              ? Icons.error_rounded
              : state == 'active'
              ? Icons.radio_button_checked_rounded
              : Icons.radio_button_unchecked_rounded,
          color: color,
          size: 22,
        ),
        const SizedBox(height: 4),
        Text(
          label,
          textAlign: TextAlign.center,
          style: TextStyle(
            color: color,
            fontSize: 11,
            fontWeight: FontWeight.w700,
          ),
        ),
      ],
    );
  }
}

class _MissionLocalizationModeCard extends StatelessWidget {
  const _MissionLocalizationModeCard({
    required this.totalStationMode,
    required this.relativeMode,
    required this.localizationValid,
  });

  final bool totalStationMode;
  final bool relativeMode;
  final bool localizationValid;

  @override
  Widget build(BuildContext context) {
    final Color color;
    final IconData icon;
    final String title;
    final String detail;
    final String state;
    if (totalStationMode) {
      color = const Color(0xff047857);
      icon = Icons.public_rounded;
      title = '全站仪任务执行';
      detail = '使用 LN150 + IMU 工程坐标闭环，路径按全局坐标规划与执行';
      state = localizationValid ? '全局定位有效' : '等待全局定位';
    } else if (relativeMode) {
      color = const Color(0xffb45309);
      icon = Icons.trip_origin_rounded;
      title = '相对定位任务执行';
      detail = '小车运行环境启动时的位置为原点 0,0、车头为 0°；规划读取当前相对位姿，适合短距离任务';
      state = localizationValid ? '相对定位有效' : '等待相对定位';
    } else {
      color = const Color(0xff64748b);
      icon = Icons.location_disabled_rounded;
      title = '定位模式未就绪';
      detail = '后端尚未确认全站仪或相对定位来源，任务执行已锁定';
      state = '不可执行';
    }

    return Container(
      width: double.infinity,
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: color.withValues(alpha: 0.07),
        border: Border.all(color: color.withValues(alpha: 0.55)),
        borderRadius: BorderRadius.circular(8),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(icon, color: color, size: 24),
          const SizedBox(width: 10),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    Expanded(
                      child: Text(
                        title,
                        style: const TextStyle(fontWeight: FontWeight.w800),
                      ),
                    ),
                    Text(
                      state,
                      style: TextStyle(
                        color: color,
                        fontSize: 12,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 5),
                Text(
                  detail,
                  style: const TextStyle(
                    color: Color(0xff475569),
                    fontSize: 12,
                    height: 1.35,
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _MissionDrawingEmptyState extends StatelessWidget {
  const _MissionDrawingEmptyState({
    required this.onCreateDrawing,
    required this.onRefresh,
    required this.onImportCad,
  });

  final VoidCallback onCreateDrawing;
  final VoidCallback onRefresh;
  final VoidCallback onImportCad;

  @override
  Widget build(BuildContext context) => SizedBox(
    height: 300,
    child: Center(
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          const Icon(
            Icons.folder_open_rounded,
            size: 54,
            color: Color(0xff94a3b8),
          ),
          const SizedBox(height: 12),
          const Text(
            '暂无 CAD 图纸',
            style: TextStyle(fontSize: 18, fontWeight: FontWeight.w800),
          ),
          const SizedBox(height: 6),
          const Text(
            '同步小车图纸，或在 App 中创建一张新图纸',
            style: TextStyle(color: Color(0xff64748b)),
          ),
          const SizedBox(height: 16),
          Wrap(
            spacing: 8,
            children: [
              OutlinedButton.icon(
                onPressed: onRefresh,
                icon: const Icon(Icons.sync_rounded),
                label: const Text('同步图纸'),
              ),
              OutlinedButton.icon(
                onPressed: onImportCad,
                icon: const Icon(Icons.upload_file_rounded),
                label: const Text('导入 CAD'),
              ),
              FilledButton.icon(
                onPressed: onCreateDrawing,
                icon: const Icon(Icons.draw_rounded),
                label: const Text('创建图纸'),
              ),
            ],
          ),
        ],
      ),
    ),
  );
}
