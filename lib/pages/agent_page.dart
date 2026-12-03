part of '../main.dart';

/// Normalize the optional drawing-review contract while keeping older Agent
/// responses compatible with the current chat model.
Map<String, dynamic>? extractDrawingReview(Object? value) {
  if (value is! Map || value['review'] is! Map) return null;
  return Map<String, dynamic>.from(value['review'] as Map);
}

@visibleForTesting
List<Map<String, dynamic>> logicalObjectsForGeometry(
  Object? value,
  int geometryId,
) => (value as List? ?? const [])
    .whereType<Map>()
    .map(Map<String, dynamic>.from)
    .where(
      (item) => (item['geometry_refs'] as List? ?? const []).any(
        (id) => (id as num?)?.toInt() == geometryId,
      ),
    )
    .toList(growable: false);

@visibleForTesting
Set<int> logicalObjectGeometryIds(Object? value, String objectId) {
  for (final raw in (value as List? ?? const []).whereType<Map>()) {
    if (raw['object_id']?.toString() != objectId) continue;
    return (raw['geometry_refs'] as List? ?? const [])
        .whereType<num>()
        .map((id) => id.toInt())
        .toSet();
  }
  return const {};
}

@visibleForTesting
Map<String, dynamic> logicalObjectDrawingSelection({
  required Map<String, dynamic> object,
  required String projectId,
  required String variantId,
}) => {
  'scope': 'logical_object',
  'object_id': object['object_id'].toString(),
  'geometry_ids': (object['geometry_refs'] as List? ?? const [])
      .whereType<num>()
      .map((id) => id.toInt())
      .toList(growable: false),
  'label': object['label']?.toString().trim().isNotEmpty == true
      ? object['label'].toString().trim()
      : '所选图形',
  'project_id': projectId,
  'variant_id': variantId,
};

@visibleForTesting
Map<String, dynamic>? agentDrawingSelectionPayload(
  Map<String, dynamic>? selection,
  String? fallbackSourceFileName,
) {
  if (selection == null) return null;
  final geometryIds = (selection['geometry_ids'] as List? ?? const [])
      .whereType<num>()
      .map((value) => value.toInt())
      .toList(growable: false);
  final sourceFileName =
      selection['source_file_name']?.toString().trim() ??
      fallbackSourceFileName?.trim();
  final projectId = selection['project_id']?.toString().trim() ?? '';
  final variantId = selection['variant_id']?.toString().trim() ?? '';
  final hasSourceFile =
      sourceFileName != null && sourceFileName.endsWith('.json');
  final hasCandidate = projectId.isNotEmpty && variantId.isNotEmpty;
  if (geometryIds.isEmpty || (!hasSourceFile && !hasCandidate)) {
    return null;
  }
  final rawScope = selection['scope']?.toString();
  final scope =
      rawScope == 'logical_object' ||
          rawScope == 'group' ||
          geometryIds.length > 1
      ? 'group'
      : 'entity';
  final objectId = selection['object_id']?.toString().trim();
  final instanceId = (selection['instance_id'] as num?)?.toInt();
  return {
    if (hasSourceFile) 'source_file_name': sourceFileName,
    if (hasCandidate) 'project_id': projectId,
    if (hasCandidate) 'variant_id': variantId,
    'scope': scope,
    'geometry_ids': geometryIds,
    if (objectId != null && objectId.isNotEmpty) 'object_id': objectId,
    if (instanceId != null && instanceId > 0) 'instance_id': instanceId,
  };
}

@visibleForTesting
List<Map<String, dynamic>> cadTargetChoiceOptions(Object? value) {
  if (value is! Map || value['schema'] != 'cad.target-clarification.v1') {
    return const [];
  }
  final originalRequest = value['original_request']?.toString().trim() ?? '';
  return (value['options'] as List? ?? const [])
      .whereType<Map>()
      .map((item) => Map<String, dynamic>.from(item))
      .where((item) {
        final geometryIds = (item['geometry_ids'] as List? ?? const [])
            .whereType<num>()
            .map((id) => id.toInt())
            .toList();
        final targetSelection = item['target_selection'];
        final previews = item['preview_paths'];
        final validPreviews = previews == null || previews is List;
        return geometryIds.isNotEmpty &&
            targetSelection is Map &&
            validPreviews;
      })
      .map((item) {
        item['original_request'] = originalRequest;
        final preview = item['preview_paths'];
        if (preview is List) {
          item['preview_paths'] = _normalizeCadChoicePreviewPaths(preview);
        }
        return item;
      })
      .toList(growable: false);
}

@visibleForTesting
List<Map<String, dynamic>> cadTargetClarificationPreviewPaths(Object? value) {
  if (value is! Map || value['schema'] != 'cad.target-clarification.v1') {
    return const [];
  }
  final preview = value['preview_paths'];
  if (preview is! List) return const [];
  return preview
      .whereType<Map>()
      .map((raw) {
        final path = Map<String, dynamic>.from(raw);
        path['selection_state'] =
            path['selection_state']?.toString() == 'candidate'
            ? 'candidate'
            : 'context';
        path['route_type'] =
            path['route_type']?.toString().trim().isNotEmpty == true
            ? path['route_type'].toString()
            : 'drawing';
        return path;
      })
      .where((path) => path['points'] is List)
      .toList(growable: false);
}

List<Map<String, dynamic>> _normalizeCadChoicePreviewPaths(List value) => value
    .whereType<Map>()
    .map((raw) {
      final path = Map<String, dynamic>.from(raw);
      final selectionState = path['selection_state']?.toString();
      path['selection_state'] = selectionState == 'candidate'
          ? 'candidate'
          : 'context';
      path['route_type'] = selectionState == 'candidate'
          ? 'drawing'
          : 'reference';
      return path;
    })
    .where((path) => path['points'] is List)
    .toList(growable: false);

@visibleForTesting
bool agentPendingActionReady(Map<String, dynamic> action) {
  if (action['retryable_preflight'] == true) return true;
  final preflight = action['preflight'];
  return preflight is! Map || preflight['ready'] == true;
}

@visibleForTesting
Map<String, dynamic>? agentRetryPendingAction(Object? value) =>
    value is Map ? Map<String, dynamic>.from(value) : null;

@visibleForTesting
String agentPendingActionPrimaryLabel(Map<String, dynamic> action) =>
    const {
      'modify_drawing',
      'apply_cad_candidate_edit',
    }.contains(action['name']?.toString())
    ? '应用修改'
    : '确认执行';

@visibleForTesting
Object? agentConfirmationPreviewSource(
  Map<String, dynamic> action,
  bool approved,
) => approved
    ? action['preview_paths']
    : action['cancel_preview_paths'] ?? action['preview_paths'];

@visibleForTesting
String? agentAppliedDrawingFile(
  Map<String, dynamic> action,
  Map<String, dynamic> result,
  bool approved,
) {
  if (!approved ||
      action['name']?.toString() != 'modify_drawing' ||
      result['ok'] != true) {
    return null;
  }
  final fileName = result['file_name']?.toString().trim() ?? '';
  return fileName.isEmpty ? null : fileName;
}

/// Unwrap the durable task returned by `/api/agent/tasks/{task_id}`.
Map<String, dynamic>? extractAgentTask(Object? value) {
  if (value is! Map || value['ok'] != true || value['task'] is! Map) {
    return null;
  }
  return Map<String, dynamic>.from(value['task'] as Map);
}

List<Map<String, dynamic>> extractAgentAuditEvents(Object? value) {
  if (value is! Map || value['ok'] != true || value['events'] is! List) {
    return const [];
  }
  return (value['events'] as List)
      .whereType<Map>()
      .map(Map<String, dynamic>.from)
      .toList();
}

@visibleForTesting
List<Map<String, dynamic>> preferredAgentPreviewPaths(
  List<Map<String, dynamic>> savedPreview,
  List<List<Map<String, dynamic>>> messagePreviews,
) {
  if (savedPreview.isNotEmpty) {
    return savedPreview.map(Map<String, dynamic>.from).toList(growable: false);
  }
  for (var index = messagePreviews.length - 1; index >= 0; index--) {
    if (messagePreviews[index].isNotEmpty) {
      return messagePreviews[index]
          .map(Map<String, dynamic>.from)
          .toList(growable: false);
    }
  }
  return const [];
}

bool agentPreviewContainsMotionPath(List<Map<String, dynamic>> paths) =>
    paths.any((path) => previewPathRole(path) == 'transition');

@visibleForTesting
double agentCandidatePanelMaxHeight(double viewportHeight) =>
    (viewportHeight * 0.18).clamp(112.0, 156.0).toDouble();

@visibleForTesting
bool isProjectDetailsChatRole(String role) => role == 'project_details';

@visibleForTesting
Map<String, dynamic>? latestProjectDetails(
  String role,
  String projectId,
  List<Map<String, dynamic>> projects,
) {
  if (!isProjectDetailsChatRole(role)) return null;
  for (final project in projects) {
    if (project['id']?.toString() == projectId) return project;
  }
  return null;
}

class CadRevisionSummary extends StatelessWidget {
  const CadRevisionSummary({super.key, required this.variant});

  final Map<String, dynamic> variant;

  int _count(Map<String, dynamic> counts, String key) =>
      (counts[key] as num?)?.toInt() ?? 0;

  @override
  Widget build(BuildContext context) {
    final revision = agentCadRevision(variant);
    final diff = agentCadRevisionDiff(variant);
    final counts = diff['counts'] is Map
        ? Map<String, dynamic>.from(diff['counts'] as Map)
        : const <String, dynamic>{};
    final pathImpact = agentCadRevisionPathImpact(variant);
    final hasRevision = revision.isNotEmpty;
    if (!hasRevision && diff['available'] != true) {
      return const SizedBox.shrink();
    }
    final verified = revision['status'] == 'verified';
    final affectedPaths =
        (pathImpact['affected_path_count'] as num?)?.toInt() ?? 0;
    final requiresReplan =
        pathImpact['requires_replan'] == true ||
        (revision['diff'] is Map &&
            (revision['diff'] as Map)['requires_replan'] == true);
    return Wrap(
      spacing: 7,
      runSpacing: 3,
      crossAxisAlignment: WrapCrossAlignment.center,
      children: [
        if (hasRevision)
          Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              Icon(
                verified ? Icons.verified_outlined : Icons.error_outline,
                size: 14,
                color: verified
                    ? const Color(0xff15803d)
                    : const Color(0xffdc2626),
              ),
              const SizedBox(width: 3),
              Text(
                verified ? '修改前后已验证' : '修改验证未通过',
                style: TextStyle(
                  fontSize: 11,
                  fontWeight: FontWeight.w600,
                  color: verified
                      ? const Color(0xff15803d)
                      : const Color(0xffdc2626),
                ),
              ),
            ],
          ),
        Text(
          '新增 ${_count(counts, 'added')} · 删除 ${_count(counts, 'removed')} · 修改 ${_count(counts, 'modified')}',
          style: const TextStyle(fontSize: 11, color: Color(0xff64748b)),
        ),
        if (affectedPaths > 0 || requiresReplan)
          Text(
            requiresReplan
                ? '影响 $affectedPaths 条路径，需重新规划'
                : '影响 $affectedPaths 条路径',
            style: TextStyle(
              fontSize: 11,
              color: requiresReplan
                  ? const Color(0xffb45309)
                  : const Color(0xff64748b),
            ),
          ),
      ],
    );
  }
}

/// 设置页：查看当前设备并调整划线宽度等 App 参数。
class _AgentPage extends StatefulWidget {
  const _AgentPage({
    required this.device,
    required this.bridgeConnected,
    required this.apiReady,
    required this.drawingImportActivity,
    required this.previewMode,
    required this.agentMotionNotifier,
    required this.onStopAgentMotion,
    required this.clientId,
    required this.onPreviewPathsChanged,
    required this.onRoutePathsChanged,
    this.routePreviewRequest,
    required this.onPreviewContextChanged,
    required this.onDrawingSelectionChanged,
    required this.onImportImageDrawing,
    required this.onImportCad,
    this.preferredCadFileName,
    this.onPreferredCadConsumed,
    this.projectActivationRequest,
    required this.onOpenDrawingEditor,
    required this.printerStatus,
    required this.onPrinterSprayChanged,
    this.drawingSelection,
    this.onDrawingApplied,
    this.onDrawingSaved,
    this.onUseSavedDrawing,
  });

  final RoverDevice device;
  final bool bridgeConnected;
  final bool apiReady;
  final _DrawingImportActivity? drawingImportActivity;
  final bool previewMode;
  final ValueListenable<int> agentMotionNotifier;
  final VoidCallback onStopAgentMotion;
  final String clientId;
  final ValueChanged<List<Map<String, dynamic>>> onPreviewPathsChanged;
  final ValueChanged<List<Map<String, dynamic>>> onRoutePathsChanged;
  final ValueListenable<int>? routePreviewRequest;
  final ValueChanged<Map<String, dynamic>?> onPreviewContextChanged;
  final ValueChanged<Map<String, dynamic>?> onDrawingSelectionChanged;
  final Future<String?> Function() onImportImageDrawing;
  final Future<String?> Function() onImportCad;
  final String? preferredCadFileName;
  final VoidCallback? onPreferredCadConsumed;
  final ValueNotifier<String?>? projectActivationRequest;
  final Future<void> Function({String? fileName}) onOpenDrawingEditor;
  final Map<String, dynamic> printerStatus;
  final void Function(String printerName, bool spraying) onPrinterSprayChanged;
  final Map<String, dynamic>? drawingSelection;
  final Future<void> Function(String fileName)? onDrawingApplied;
  final Future<void> Function(String fileName)? onDrawingSaved;
  final Future<void> Function(String fileName)? onUseSavedDrawing;

  @override
  State<_AgentPage> createState() => _AgentPageState();
}

class _AgentPageState extends State<_AgentPage> with WidgetsBindingObserver {
  bool _foreground = true;
  DateTime? _lastSaveError;
  final _streamRefresh = RefreshBatcher(const Duration(milliseconds: 80));
  late final _historyWriter = LatestValueWriter<List<Map<String, dynamic>>>(
    write: (snapshot) async => AgentChatPreferences.save(
      await compute(encodeHistorySnapshot, snapshot),
    ),
    onError: (error) {
      if (!mounted ||
          (_lastSaveError != null &&
              DateTime.now().difference(_lastSaveError!).inSeconds < 30))
        return;
      _lastSaveError = DateTime.now();
      if (mounted)
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('聊天记录未保存，请检查存储空间；下次保存时会重试。')),
        );
    },
  );
  static const int _maxConversations = 20;
  static const int _maxMessages = 200;
  static const int _maxRequestHistory = 4;
  static const _welcomeMessage = _AgentChatItem(
    role: 'assistant',
    content: '我可以检查设备状态、解释故障、规划操作，并在你确认后调用机器人工具。',
  );
  final TextEditingController _controller = TextEditingController();
  final FocusNode _inputFocusNode = FocusNode();
  final OfflineSpeechService _speech = OfflineSpeechService();
  bool _speechStarting = false;
  bool _listening = false;
  String _speechPrefix = '';
  String? _speechMessage;
  bool _speechMessageIsError = false;
  bool _attachmentBusy = false;
  final List<_AgentAttachment> _pendingAttachments = [];
  Timer? _speechTimer;

  Map<String, dynamic> get _centerPrinter {
    final value = widget.printerStatus['printer_center'];
    return value is Map ? Map<String, dynamic>.from(value) : const {};
  }

  bool get _printerConnected => _centerPrinter['connected'] == true;

  bool get _printerSpraying =>
      _printerConnected && _centerPrinter['spraying'] == true;

  String get _printerSprayState =>
      _centerPrinter['spray_state']?.toString() ??
      (_printerSpraying ? 'spraying' : 'idle');

  bool get _printerSprayBusy =>
      _printerSprayState == 'starting' || _printerSprayState == 'stopping';

  bool get _printerSprayRequested =>
      _printerSprayState == 'starting' || _printerSpraying;

  String get _printerSprayLabel => switch (_printerSprayState) {
    'starting' => '正在开启',
    'stopping' => '正在关闭',
    'spraying' => '喷墨中',
    'triggered_unverified' => '已触发·待确认',
    'error' => '操作失败',
    _ => '喷墨',
  };
  final ScrollController _scrollController = ScrollController();
  final List<_AgentConversation> _conversations = [];
  List<_AgentChatItem> _messages = [_welcomeMessage];
  String? _conversationId;
  bool _sending = false;
  int _requestGeneration = 0;
  bool _historyLoaded = false;
  String? _historyLoadError;
  String _agentMode = 'base';
  bool _projectsLoading = false;
  bool _candidatePanelExpanded = false;
  bool _memoryBusy = false;
  Map<String, dynamic> _memoryContext = const {};
  List<Map<String, dynamic>> _projects = const [];
  String? _selectedProjectId;
  int _projectSelectionEpoch = 0;
  Timer? _projectTimer;
  String? _activeTaskId;
  String? _taskTrackingError;
  String? _taskProgressText;
  bool _taskTracking = false;
  int _taskWatchGeneration = 0;
  List<Map<String, dynamic>> _activePreviewPaths = const [];
  String? _previewedVariantId;
  bool _keepNewConversationUnselected = false;
  int _inputTokens = 0;
  int _outputTokens = 0;
  Map<String, dynamic>? _drawingSelection;
  bool _routePreviewInFlight = false;

  String get _deviceKey => '${widget.device.ip}:${widget.device.port}';
  String _serverConversationId(String id) => '$_deviceKey:$id';

  @override
  void initState() {
    super.initState();
    _drawingSelection = widget.drawingSelection == null
        ? null
        : Map<String, dynamic>.from(widget.drawingSelection!);
    if (_drawingSelection != null) _agentMode = 'advanced';
    WidgetsBinding.instance.addObserver(this);
    _inputFocusNode.addListener(_handleInputFocusChanged);
    widget.routePreviewRequest?.addListener(_handleRoutePreviewRequest);
    widget.projectActivationRequest?.addListener(_handleProjectActivation);
    unawaited(_loadHistory());
    if (widget.apiReady && _agentMode == 'advanced') {
      unawaited(_loadProjects());
    }
    _projectTimer = Timer.periodic(const Duration(seconds: 2), (_) {
      if (_foreground) unawaited(_restoreChatRun());
      if (_foreground &&
          widget.apiReady &&
          _agentMode == 'advanced' &&
          !_projectsLoading) {
        unawaited(_loadProjects(silent: true));
      }
    });
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    _foreground = state == AppLifecycleState.resumed;
    if (!_foreground) {
      _streamRefresh.flush();
      unawaited(_historyWriter.flush());
    } else {
      unawaited(_loadProjects(silent: true));
    }
  }

  void _handleInputFocusChanged() {
    if (_inputFocusNode.hasFocus) _scrollToBottom();
  }

  @override
  void didChangeMetrics() {
    super.didChangeMetrics();
    if (_inputFocusNode.hasFocus) _scrollToBottom();
  }

  @override
  void didUpdateWidget(covariant _AgentPage oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (!identical(oldWidget.drawingSelection, widget.drawingSelection)) {
      _drawingSelection = widget.drawingSelection == null
          ? null
          : Map<String, dynamic>.from(widget.drawingSelection!);
    }
    if (widget.apiReady &&
        _agentMode == 'advanced' &&
        (!oldWidget.apiReady || oldWidget.device != widget.device)) {
      unawaited(_loadProjects());
    }
    if ((!widget.apiReady || _agentMode != 'advanced') &&
        _projects.isNotEmpty) {
      setState(() {
        _projectSelectionEpoch++;
        _projects = const [];
        _selectedProjectId = null;
      });
    }
    if (widget.apiReady && !oldWidget.apiReady && _activeTaskId != null) {
      unawaited(_watchAgentTask(_activeTaskId!, restart: true));
    }
    if (oldWidget.projectActivationRequest != widget.projectActivationRequest) {
      oldWidget.projectActivationRequest?.removeListener(
        _handleProjectActivation,
      );
      widget.projectActivationRequest?.addListener(_handleProjectActivation);
    }
  }

  @override
  void dispose() {
    _taskWatchGeneration++;
    widget.routePreviewRequest?.removeListener(_handleRoutePreviewRequest);
    widget.projectActivationRequest?.removeListener(_handleProjectActivation);
    WidgetsBinding.instance.removeObserver(this);
    _inputFocusNode.removeListener(_handleInputFocusChanged);
    _inputFocusNode.dispose();
    _streamRefresh.cancel();
    if (_historyLoaded) {
      _syncActiveConversation();
      _historyWriter.schedule(
        _conversations.map((item) => item.toJson()).toList(),
      );
      unawaited(_historyWriter.flush());
    }
    _projectTimer?.cancel();
    _speechTimer?.cancel();
    unawaited(_speech.dispose());
    _controller.dispose();
    _scrollController.dispose();
    super.dispose();
  }

  void _handleProjectActivation() {
    if (!mounted ||
        _agentMode != 'advanced' ||
        widget.projectActivationRequest?.value?.isNotEmpty != true) {
      return;
    }
    // CAD import has already proven that the HTTP backend is reachable. A
    // temporary car-readiness change must not prevent the current AI sheet
    // from adopting the newly imported project.
    unawaited(_loadProjects(silent: true, allowWhenNotReady: true));
  }

  void _handleRoutePreviewRequest() {
    if (!mounted || _routePreviewInFlight) return;
    unawaited(_prepareCurrentVariantRoutePreview());
  }

  Future<void> _prepareCurrentVariantRoutePreview() async {
    final projectId = _selectedProjectId;
    final variantId = _previewedVariantId;
    if (projectId == null ||
        projectId.isEmpty ||
        variantId == null ||
        variantId.isEmpty) {
      widget.onRoutePathsChanged(const []);
      return;
    }
    _routePreviewInFlight = true;
    widget.onRoutePathsChanged(const []);
    try {
      final accepted = await _post(
        '/api/agent/projects/$projectId/variants/$variantId/plan-preview',
        const <String, dynamic>{},
      );
      if (accepted['ok'] != true) return;
      final fileName = accepted['file_name']?.toString();
      if (fileName == null || fileName.isEmpty) return;
      for (var attempt = 0; attempt < 60; attempt++) {
        await Future<void>.delayed(const Duration(milliseconds: 500));
        final status = await _get('/api/status');
        if (!mounted || _previewedVariantId != variantId) return;
        if (status['mission_file']?.toString() != fileName) continue;
        final stage = status['mission_stage']?.toString();
        if (stage == 'failed') return;
        if (stage != 'ready') continue;
        widget.onRoutePathsChanged(_agentPreviewPaths(status['planned_paths']));
        return;
      }
    } finally {
      _routePreviewInFlight = false;
    }
  }

  Future<void> _toggleSpeechInput() async {
    if (_listening) {
      _speechTimer?.cancel();
      setState(() {
        _listening = false;
        _speechStarting = true;
        _speechMessage = '录音结束，正在本地转换为文字…';
        _speechMessageIsError = false;
      });
      try {
        final spoken = await _speech.stopAndRecognize();
        if (!mounted) return;
        final text = _speechPrefix.isEmpty
            ? spoken
            : spoken.isEmpty
            ? _speechPrefix
            : '$_speechPrefix $spoken';
        setState(() {
          _controller.value = TextEditingValue(
            text: text,
            selection: TextSelection.collapsed(offset: text.length),
          );
          _speechStarting = false;
          _speechMessage = spoken.isEmpty
              ? '没有识别到语音，请靠近平板麦克风后重试'
              : '高精度语音已在本机转换为文字，可以修改后发送';
          _speechMessageIsError = spoken.isEmpty;
        });
      } catch (error) {
        if (!mounted) return;
        setState(() {
          _speechStarting = false;
          _speechMessage = _friendlySpeechException(error);
          _speechMessageIsError = true;
        });
      }
      return;
    }

    setState(() {
      _speechStarting = true;
      _speechMessage = '正在加载高精度离线中文模型并检查麦克风权限…';
      _speechMessageIsError = false;
    });
    try {
      _speechPrefix = _controller.text.trimRight();
      await _speech.start();
      if (!mounted) {
        await _speech.cancel();
        return;
      }
      setState(() {
        _listening = true;
        _speechStarting = false;
        _speechMessage = '正在录音，再次点击麦克风结束并转成文字';
        _speechMessageIsError = false;
      });
      _speechTimer?.cancel();
      _speechTimer = Timer(const Duration(seconds: 60), () {
        if (mounted && _listening) unawaited(_toggleSpeechInput());
      });
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _listening = false;
        _speechStarting = false;
        _speechMessage = _friendlySpeechException(error);
        _speechMessageIsError = true;
      });
    }
  }

  String _friendlySpeechException(Object error) {
    if (error is OfflineSpeechException) return error.message;
    final value = error.toString();
    if (value.toLowerCase().contains('permission')) {
      return '麦克风权限未开启，请在系统设置中允许 Dashes 使用麦克风';
    }
    return '离线语音识别失败：$value';
  }

  Map<String, dynamic>? get _selectedProject {
    if (_selectedProjectId == null || _selectedProjectId!.isEmpty) return null;
    for (final project in _projects) {
      if (project['id']?.toString() == _selectedProjectId) return project;
    }
    return null;
  }

  Map<String, dynamic>? _resolvePreviewVariant(String? requestedVariantId) {
    return resolveAgentPreviewVariant(_selectedProject, requestedVariantId);
  }

  Map<String, dynamic> _previewContextFor(
    Map<String, dynamic> variant,
    String variantId,
  ) {
    final source = _selectedProject?['source_drawing'];
    final sourceDrawing = source is Map
        ? Map<String, dynamic>.from(source)
        : const <String, dynamic>{};
    final analysis = sourceDrawing['cad_analysis'];
    return {
      'project_id': _selectedProject?['id']?.toString() ?? '',
      'variant_id': variantId,
      'logical_objects': List<dynamic>.from(
        variant['logical_objects'] as List? ?? const [],
      ),
      'source_file_name': sourceDrawing['file_name']?.toString() ?? '',
      'source_format': sourceDrawing['source_format']?.toString() ?? '',
      'cad_analysis': analysis is Map
          ? Map<String, dynamic>.from(analysis)
          : const <String, dynamic>{},
    };
  }

  Future<void> _loadProjects({
    bool silent = false,
    String? preferredProjectId,
    bool allowWhenNotReady = false,
  }) async {
    if ((!widget.apiReady && !allowWhenNotReady) ||
        _agentMode != 'advanced' ||
        _projectsLoading) {
      return;
    }
    final selectionEpochAtStart = _projectSelectionEpoch;
    _projectsLoading = true;
    if (!silent && mounted) setState(() {});
    try {
      final result = await _get(
        '/api/agent/projects?limit=20',
        allowWhenNotReady: allowWhenNotReady,
      );
      final raw = result['projects'] as List? ?? const [];
      final projects = raw
          .whereType<Map>()
          .map((item) => Map<String, dynamic>.from(item))
          .toList();
      String? importedProjectId;
      final preferredCadFileName = widget.preferredCadFileName;
      if (preferredCadFileName?.isNotEmpty == true) {
        for (final project in projects) {
          final source = project['source_drawing'];
          if (source is Map &&
              source['file_name']?.toString() == preferredCadFileName) {
            importedProjectId = project['id']?.toString();
            break;
          }
        }
      }
      final requestedProjectId = preferredProjectId?.isNotEmpty == true
          ? preferredProjectId
          : (widget.projectActivationRequest?.value?.isNotEmpty == true
                ? widget.projectActivationRequest!.value
                : importedProjectId);
      // The list endpoint is intentionally lightweight. Refresh the selected
      // project detail as well so planning/execution/report fields are not
      // left one polling cycle behind the backend lifecycle.
      final selectedId = requestedProjectId?.isNotEmpty == true
          ? requestedProjectId
          : _selectedProjectId;
      if (selectedId != null &&
          projects.any((item) => item['id']?.toString() == selectedId)) {
        try {
          final detail = await _get(
            '/api/agent/projects/$selectedId',
            allowWhenNotReady: allowWhenNotReady,
          );
          final value = detail['project'];
          if (value is Map) {
            final updated = Map<String, dynamic>.from(value);
            final index = projects.indexWhere(
              (item) => item['id']?.toString() == selectedId,
            );
            if (index >= 0) projects[index] = updated;
          }
        } catch (_) {
          // Keep the list response usable during a transient detail failure.
        }
      }
      if (!mounted) return;
      final selectionChangedDuringLoad =
          selectionEpochAtStart != _projectSelectionEpoch;
      final latestSelectedProjectId = _selectedProjectId;
      if (selectionChangedDuringLoad &&
          latestSelectedProjectId?.isNotEmpty == true &&
          !projects.any(
            (item) => item['id']?.toString() == latestSelectedProjectId,
          )) {
        final activeProject = _projects.where(
          (item) => item['id']?.toString() == latestSelectedProjectId,
        );
        if (activeProject.isNotEmpty) {
          // This response may have been captured before a CAD import
          // completed. Keep the newly activated project until the next
          // authoritative refresh instead of replacing it with stale data.
          projects.insert(0, activeProject.first);
        }
      }
      final effectiveSelectedId = requestedProjectId?.isNotEmpty == true
          ? requestedProjectId
          : latestSelectedProjectId;
      final selectedProjectWasRemoved =
          !selectionChangedDuringLoad &&
          effectiveSelectedId != null &&
          !projects.any(
            (item) => item['id']?.toString() == effectiveSelectedId,
          );
      setState(() {
        _projects = projects;
        if (requestedProjectId?.isNotEmpty == true &&
            projects.any(
              (item) => item['id']?.toString() == requestedProjectId,
            )) {
          _selectedProjectId = requestedProjectId;
          _keepNewConversationUnselected = false;
        } else if (selectedProjectWasRemoved) {
          // A deleted project must not leave its last drawing visible or let
          // the next request inherit a binding that no longer exists.
          _selectedProjectId = null;
          _previewedVariantId = null;
          _activePreviewPaths = const [];
          _drawingSelection = null;
          _keepNewConversationUnselected = true;
        } else if (projects.isEmpty) {
          _selectedProjectId = null;
        } else if (!_keepNewConversationUnselected &&
            !projects.any(
              (item) => item['id']?.toString() == _selectedProjectId,
            )) {
          _selectedProjectId = projects.first['id']?.toString();
        }
      });
      if (selectedProjectWasRemoved) {
        widget.onPreviewPathsChanged(const []);
        widget.onPreviewContextChanged(null);
        widget.onDrawingSelectionChanged(null);
        _saveHistory();
      }
      _refreshActivePreviewFromProjects();
      _publishPreviewContext();
      if (importedProjectId?.isNotEmpty == true &&
          _selectedProjectId == importedProjectId) {
        widget.onPreferredCadConsumed?.call();
        _saveHistory();
      }
      final activationId = widget.projectActivationRequest?.value;
      if (activationId?.isNotEmpty == true &&
          _selectedProjectId == activationId) {
        widget.projectActivationRequest!.value = null;
        await _restoreSelectedProjectPreview();
      }
    } catch (_) {
      if (!silent && mounted) {
        ScaffoldMessenger.of(context)
            .showSnackBar(const SnackBar(content: Text('无法读取 Agent 项目')));
      }
    } finally {
      _projectsLoading = false;
      if (!silent && mounted) setState(() {});
    }
  }

  Future<void> _runProjectAction(
    String suffix, {
    String method = 'post',
    Map<String, Object?> body = const {},
  }) async {
    final project = _selectedProject;
    final id = project?['id']?.toString();
    if (id == null || _sending) return;
    setState(() => _sending = true);
    try {
      final path = '/api/agent/projects/$id/$suffix';
      var result = method == 'get' ? await _get(path) : await _post(path, body);
      if (suffix == 'request-execution' &&
          result['code'] == 'project_plan_rechecking') {
        for (var attempt = 0; attempt < 40; attempt++) {
          await Future<void>.delayed(const Duration(milliseconds: 250));
          final planResult = await _get('/api/agent/projects/$id/plan');
          final planning = planResult['planning'];
          if (planning is Map && planning['ready_for_confirmation'] == true) {
            result = await _post(path, body);
            break;
          }
          final stage = planning is Map ? planning['stage']?.toString() : null;
          if (planResult['ok'] != true ||
              stage == 'failed' ||
              stage == 'planning_failed') {
            result = planResult;
            break;
          }
          if (attempt == 39) {
            result = <String, dynamic>{
              'ok': false,
              'code': 'project_plan_recheck_timeout',
              'message': '路径检查仍在进行，请稍后再次点击“检查并执行”。',
            };
          }
        }
      }
      final pending = result['pending_action'] is Map
          ? Map<String, dynamic>.from(result['pending_action'] as Map)
          : null;
      final report = result['report'];
      final actionPreview = _agentPreviewPaths(result['preview_paths']);
      if (!mounted) return;
      final projectMissing = projectActionReportsMissing(result);
      setState(() {
        if (projectMissing) {
          _clearMissingProjectState(id);
        }
        _messages.add(
          _AgentChatItem(
            role: 'assistant',
            content:
                result['message']?.toString() ??
                _projectResultText(suffix, result, method),
            pendingAction: pending,
            review: extractDrawingReview(result),
            previewPaths: actionPreview,
            jsonText: report is Map
                ? const JsonEncoder.withIndent('  ').convert(report)
                : null,
            isError: result['ok'] != true,
          ),
        );
      });
      if (projectMissing) {
        widget.onPreviewPathsChanged(const []);
        widget.onPreviewContextChanged(null);
        widget.onDrawingSelectionChanged(null);
      }
      final actionVariant = result['variant'];
      if (actionPreview.isNotEmpty) {
        _showPreviewPaths(
          actionPreview,
          variantId: actionVariant is Map
              ? actionVariant['id']?.toString()
              : null,
          variant: actionVariant is Map
              ? Map<String, dynamic>.from(actionVariant)
              : null,
        );
      }
      await _loadProjects(silent: true);
    } catch (error) {
      final projectMissing = projectActionErrorReportsMissing(error);
      if (mounted) {
        setState(() {
          if (projectMissing) {
            _clearMissingProjectState(id);
          }
          _messages.add(
            _AgentChatItem(
              role: 'assistant',
              content: friendlyAgentError(error, action: '项目操作'),
              isError: true,
            ),
          );
        });
        if (projectMissing) {
          widget.onPreviewPathsChanged(const []);
          widget.onPreviewContextChanged(null);
          widget.onDrawingSelectionChanged(null);
        }
      }
    } finally {
      if (mounted) {
        setState(() => _sending = false);
        unawaited(_loadProjects(silent: true));
        _saveHistory();
        _scrollToBottom();
      }
    }
  }

  void _clearMissingProjectState(String id) {
    _projects = _projects
        .where((item) => item['id']?.toString() != id)
        .toList(growable: false);
    _projectSelectionEpoch++;
    _selectedProjectId = null;
    _keepNewConversationUnselected = true;
    _candidatePanelExpanded = false;
    _previewedVariantId = null;
    _activePreviewPaths = const [];
    _drawingSelection = null;
  }

  Future<void> _selectProjectVariant(String variantId) async {
    final id = _selectedProject?['id']?.toString();
    if (id == null || _sending) return;
    setState(() => _sending = true);
    try {
      final result = await _post('/api/agent/projects/$id/select-variant', {
        'variant_id': variantId,
      });
      if (result['ok'] != true) throw StateError('候选方案无法选择');
      final variant = (_selectedProject?['variants'] as List? ?? const [])
          .whereType<Map>()
          .cast<Map>()
          .firstWhere(
            (item) => item['id']?.toString() == variantId,
            orElse: () => const <String, dynamic>{},
          );
      final paths = _variantPreviewPaths(variant['preview_paths']);
      if (paths.isNotEmpty) {
        _showPreviewPaths(
          paths,
          variantId: variantId,
          variant: Map<String, dynamic>.from(variant),
        );
      }
      await _loadProjects(silent: true);
      if (mounted) setState(() => _candidatePanelExpanded = false);
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  Future<void> _continueFromVariant(Map<String, dynamic> variant) async {
    final projectId = _selectedProject?['id']?.toString();
    final variantId = variant['id']?.toString();
    if (projectId == null || variantId == null || _sending) return;
    final name = variant['name']?.toString() ?? '当前方案';
    setState(() => _sending = true);
    try {
      final result = await _post(
        '/api/agent/projects/$projectId/start-iteration',
        {'parent_variant_id': variantId},
      );
      if (result['ok'] != true || result['project'] is! Map) {
        throw StateError(result['message']?.toString() ?? '该方案当前不能继续优化');
      }
      if (!mounted) return;
      final updated = Map<String, dynamic>.from(result['project'] as Map);
      // The visible variant ID is sent separately as the authoritative edit
      // base. Do not copy the old candidate title into the next instruction:
      // titles often contain previous operations and can be parsed as a new
      // command (for example an old 2x scale overriding a local radius edit).
      const prompt = '修改当前右侧方案。\n修改目标：';
      setState(() {
        final index = _projects.indexWhere(
          (item) => item['id']?.toString() == projectId,
        );
        if (index >= 0) {
          _projects = List<Map<String, dynamic>>.from(_projects)
            ..[index] = updated;
        }
        _controller.value = TextEditingValue(
          text: prompt,
          selection: TextSelection.collapsed(offset: prompt.length),
        );
      });
      ScaffoldMessenger.of(context)
          .showSnackBar(SnackBar(content: Text('已将“$name”设为优化基准，请补充修改目标后发送')));
      unawaited(_loadProjects(silent: true));
    } catch (error) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text(friendlyAgentError(error, action: '开始方案优化'))),
        );
      }
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  Future<void> _confirmExitCurrentPlan() async {
    if (_sending) return;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('退出当前规划？'),
        content: const Text('将取消当前 ROS2 路线预览，保留候选图纸并返回修改状态。小车不会执行本次规划。'),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(context).pop(false),
            child: const Text('继续查看'),
          ),
          FilledButton.icon(
            onPressed: () => Navigator.of(context).pop(true),
            icon: const Icon(Icons.edit_outlined, size: 17),
            label: const Text('退出并修改'),
          ),
        ],
      ),
    );
    if (confirmed == true && mounted) {
      await _runProjectAction('exit-plan');
    }
  }

  Future<void> _confirmCadInstanceGroups(Map<String, dynamic> project) async {
    final projectId = project['id']?.toString();
    final source = project['source_drawing'] is Map
        ? Map<String, dynamic>.from(project['source_drawing'] as Map)
        : const <String, dynamic>{};
    final geometries = source['geometries'] as List? ?? const [];
    final analysis = source['cad_analysis'] is Map
        ? Map<String, dynamic>.from(source['cad_analysis'] as Map)
        : const <String, dynamic>{};
    final suggestedGroups =
        analysis['instance_group_candidates'] as List? ?? const [];
    final ids = geometries
        .whereType<Map>()
        .map((item) => item['id']?.toString())
        .whereType<String>()
        .toList();
    if (projectId == null || ids.isEmpty || _sending) return;
    final grouping = await showDialog<List<List<int>>>(
      context: context,
      builder: (context) => _CadGroupingDialog(
        geometries: geometries,
        suggestedGroups: suggestedGroups,
      ),
    );
    if (grouping == null || grouping.isEmpty || !mounted) return;
    setState(() => _sending = true);
    try {
      final result = await _post(
        '/api/agent/projects/$projectId/confirm-instance-groups',
        {
          'groups': [
            for (var index = 0; index < grouping.length; index++)
              {
                'instance_id': index + 1,
                'label': '实例 ${index + 1}',
                'geometry_ids': grouping[index],
              },
          ],
        },
      );
      if (result['ok'] != true) {
        throw StateError(result['message']?.toString() ?? 'CAD 实例分组确认失败');
      }
      await _loadProjects(silent: true);
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(result['message']?.toString() ?? 'CAD 实例分组已确认'),
          ),
        );
      }
    } catch (error) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(friendlyAgentError(error, action: '确认 CAD 分组')),
          ),
        );
      }
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  Future<void> _createProjectFromDrawing() async {
    if (_sending || !widget.apiReady) return;
    setState(() => _sending = true);
    try {
      final response = await _get('/api/drawings');
      final files = (response['files'] as List? ?? const [])
          .map((value) => value.toString())
          .where((value) => value.endsWith('.json'))
          .toList();
      if (!mounted) return;
      if (files.isEmpty) {
        ScaffoldMessenger.of(context)
            .showSnackBar(const SnackBar(content: Text('还没有可用于优化的已导入图纸')));
        return;
      }
      final selected = await showDialog<String>(
        context: context,
        builder: (context) => SimpleDialog(
          title: const Text('选择要优化的图纸'),
          children: [
            for (final file in files)
              SimpleDialogOption(
                onPressed: () => Navigator.pop(context, file),
                child: Text(file, overflow: TextOverflow.ellipsis),
              ),
          ],
        ),
      );
      if (selected == null || !mounted) return;
      final baseName = selected
          .replaceFirst(RegExp(r'_v\d{3}\.json$'), '')
          .replaceFirst('.json', '');
      final result = await _post('/api/agent/projects', {
        'name': '$baseName 优化',
        'original_prompt': '对已导入图纸 $selected 生成可比较的二维优化方案。',
        'source_file_name': selected,
      });
      if (result['ok'] != true) {
        throw StateError(result['message']?.toString() ?? '无法创建优化项目');
      }
      final createdProject = result['project'];
      final projectId = createdProject is Map
          ? createdProject['id']?.toString() ?? ''
          : '';
      if (projectId.isEmpty) {
        throw StateError('导入图纸项目缺少项目编号');
      }
      // Keep the project-rail entry point consistent with the CAD attachment
      // entry point: creating a project is not enough to make its drawing
      // visible or editable. Materialize the first candidate immediately.
      final generated = await _post(
        '/api/agent/projects/$projectId/generate-candidate',
        const {},
      );
      if (generated['ok'] != true || generated['variant'] is! Map) {
        throw StateError(generated['message']?.toString() ?? '无法建立导入图纸的初始候选方案');
      }
      final variant = Map<String, dynamic>.from(generated['variant'] as Map);
      final variantId = variant['id']?.toString();
      if (variantId == null || variantId.isEmpty) {
        throw StateError('导入图纸候选方案缺少方案编号');
      }
      final generatedProject = generated['project'] is Map
          ? Map<String, dynamic>.from(generated['project'] as Map)
          : (createdProject is Map
                ? Map<String, dynamic>.from(createdProject)
                : <String, dynamic>{});
      final paths = _agentPreviewPaths(
        generated['preview_paths'] ?? variant['preview_paths'],
      );
      if (!mounted) return;
      setState(() {
        _projectSelectionEpoch++;
        _selectedProjectId = projectId;
        _keepNewConversationUnselected = false;
        _projects = [
          generatedProject,
          ..._projects.where((item) => item['id']?.toString() != projectId),
        ];
        _messages.add(
          _AgentChatItem(
            role: 'assistant',
            content:
                '已将 $selected 导入并绑定为当前修改项目，右侧已显示可继续编辑的图纸。请说明要优化的目标，例如移动、缩放、旋转或增加标线。',
            previewPaths: paths,
          ),
        );
      });
      if (paths.isNotEmpty) {
        _showPreviewPaths(paths, variantId: variantId, variant: variant);
      }
      _saveHistory();
      while (_projectsLoading && mounted) {
        await Future<void>.delayed(const Duration(milliseconds: 50));
      }
      if (!mounted) return;
      await _loadProjects(silent: true, preferredProjectId: projectId);
      if (!mounted) return;
      setState(() {
        _projectSelectionEpoch++;
        _selectedProjectId = projectId;
        _keepNewConversationUnselected = false;
      });
      await _restoreSelectedProjectPreview();
      _saveHistory();
      _scrollToBottom();
    } catch (error) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text(friendlyAgentError(error, action: '创建图纸项目'))),
        );
      }
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  static String _projectResultText(
    String action,
    Map<String, dynamic> result,
    String method,
  ) {
    if (action == 'report') {
      final report = result['report'] is Map
          ? Map<String, dynamic>.from(result['report'] as Map)
          : const <String, dynamic>{};
      return '项目验收结论：${report['verdict'] ?? '未生成'}。';
    }
    if (action == 'request-execution') return '执行请求已生成，请检查后确认。';
    if (action == 'exit-plan') {
      return result['ok'] == true
          ? '已退出当前 ROS2 规划，候选图纸已保留，可以继续修改。'
          : (result['message']?.toString() ?? '当前规划未能退出。');
    }
    if (action == 'resume-execution') {
      return result['ok'] == true
          ? '已继续当前任务，执行进度会在项目卡片中实时更新。'
          : (result['message']?.toString() ?? '当前任务暂时不能继续。');
    }
    if (action == 'recovery') {
      if (method == 'get') {
        final recovery = result['recovery'] is Map
            ? Map<String, dynamic>.from(result['recovery'] as Map)
            : const <String, dynamic>{};
        if (recovery['can_resume_current_mission'] == true) {
          return '恢复评估：急停、控制权、定位和任务状态已通过检查。请确认现场安全后点击“继续当前任务”。';
        }
        final reasons = (recovery['reasons'] as List? ?? const [])
            .map((item) => item.toString())
            .where((item) => item.isNotEmpty)
            .join('；');
        return reasons.isEmpty
            ? '恢复评估已更新，当前仍需按恢复建议处理。'
            : '恢复评估：$reasons。处理后可再次评估。';
      }
      return result['ok'] == true
          ? (result['message']?.toString() ?? '恢复规划已提交，等待 ROS2 返回。')
          : (result['message']?.toString() ?? '恢复规划未完成，请检查原因后重试。');
    }
    if (action == 'plan') return '项目规划已提交，等待 ROS2 返回。';
    return result['ok'] == true ? '项目状态已刷新。' : '项目操作未完成。';
  }

  Future<void> _loadHistory() async {
    try {
      final raw = await AgentChatPreferences.load();
      final decoded = raw == null || raw.isEmpty ? null : jsonDecode(raw);
      if (decoded is List) {
        _conversations.addAll(
          decoded
              .whereType<Map>()
              .map(
                (item) => _AgentConversation.fromJson(
                  Map<String, dynamic>.from(item),
                ),
              )
              .where((item) => item.messages.isNotEmpty),
        );
      }
    } catch (error) {
      if (mounted)
        setState(() => _historyLoadError = '聊天记录无法读取，请检查本地存储后重试；原记录未被覆盖。');
      return;
    }
    if (!mounted) return;
    final matching =
        _conversations
            .where(
              (item) => item.deviceKey == _deviceKey && item.mode == _agentMode,
            )
            .toList()
          ..sort((a, b) => b.updatedAt.compareTo(a.updatedAt));
    setState(() {
      _historyLoadError = null;
      _historyLoaded = true;
      if (matching.isEmpty) {
        _startNewConversation(notify: false);
      } else {
        _activateConversation(matching.first, notify: false);
      }
    });
    _resumeActiveTaskTracking();
    unawaited(_restoreChatRun());
    _scrollToBottom();
  }

  void _startNewConversation({bool notify = true}) {
    final now = DateTime.now();
    final conversation = _AgentConversation(
      id: now.microsecondsSinceEpoch.toString(),
      deviceKey: _deviceKey,
      mode: _agentMode,
      title: '新会话',
      createdAt: now,
      updatedAt: now,
      messages: [_welcomeMessage],
      activeTaskId: null,
    );
    _conversations.insert(0, conversation);
    _memoryContext = const {};
    _projects = const [];
    _projectSelectionEpoch++;
    _selectedProjectId = null;
    _keepNewConversationUnselected = true;
    _previewedVariantId = null;
    _activePreviewPaths = const [];
    _requestGeneration++;
    widget.onPreviewPathsChanged(const []);
    widget.onPreviewContextChanged(null);
    widget.onDrawingSelectionChanged(null);
    _activateConversation(conversation, notify: false);
    _saveHistory();
    if (notify && mounted) setState(() {});
  }

  void _switchAgentMode(String mode) {
    if (mode == _agentMode) return;
    _syncActiveConversation();
    _agentMode = mode;
    final matching =
        _conversations
            .where((item) => item.deviceKey == _deviceKey && item.mode == mode)
            .toList()
          ..sort((a, b) => b.updatedAt.compareTo(a.updatedAt));
    if (matching.isEmpty) {
      _startNewConversation(notify: false);
    } else {
      _activateConversation(matching.first, notify: false);
    }
    if (mode == 'base') {
      _projects = const [];
      _projectSelectionEpoch++;
      _selectedProjectId = null;
    } else if (widget.apiReady) {
      unawaited(_loadProjects());
    }
    if (mounted) setState(() {});
    _saveHistory();
    _resumeActiveTaskTracking();
    unawaited(_restoreChatRun());
    _scrollToBottom();
  }

  void _activateConversation(
    _AgentConversation conversation, {
    bool notify = true,
  }) {
    if (_conversationId != null && _conversationId != conversation.id) {
      _syncActiveConversation();
    }
    _streamRefresh.cancel();
    _taskWatchGeneration++;
    _requestGeneration++;
    _sending = false;
    _recoveringChat = false;
    _conversationId = conversation.id;
    _messages = List<_AgentChatItem>.from(conversation.messages);
    _recoveringChat =
        _messages.isNotEmpty &&
        _messages.last.role == 'assistant' &&
        (_messages.last.content == '正在分析...' ||
            _messages.last.content == '正在后台处理中...');
    _sending = _recoveringChat;
    _inputTokens = conversation.inputTokens;
    _outputTokens = conversation.outputTokens;
    _activeTaskId = conversation.activeTaskId;
    _taskTracking = false;
    _taskTrackingError = null;
    _memoryContext = const {};
    _projects = const [];
    _projectSelectionEpoch++;
    _selectedProjectId = conversation.projectId;
    _keepNewConversationUnselected =
        conversation.projectId == null && conversation.messages.length <= 1;
    _activePreviewPaths = preferredAgentPreviewPaths(
      conversation.activePreviewPaths,
      _messages.map((item) => item.previewPaths).toList(),
    );
    _previewedVariantId = conversation.activePreviewVariantId;
    widget.onPreviewPathsChanged(_activePreviewPaths);
    _publishPreviewContext();
    if (notify && mounted) {
      setState(() {});
      _scrollToBottom();
    }
    if (notify) Future<void>.microtask(_resumeActiveTaskTracking);
    if (widget.apiReady) unawaited(_loadRequirementMemory());
    if (widget.apiReady && _agentMode == 'advanced') {
      unawaited(_loadProjects(silent: true));
    }
  }

  Future<void> _loadRequirementMemory() async {
    final id = _conversationId;
    if (id == null || widget.previewMode || !widget.apiReady) return;
    try {
      final encoded = Uri.encodeComponent(_serverConversationId(id));
      final result = await _get('/api/agent/memory/$encoded');
      final memory = result['memory'];
      if (!mounted || id != _conversationId || memory is! Map) return;
      setState(() => _memoryContext = Map<String, dynamic>.from(memory));
    } catch (_) {
      // Memory loading must never block the conversation.
    }
  }

  Future<void> _decideRequirements(bool accepted) async {
    final id = _conversationId;
    if (id == null || _memoryBusy) return;
    setState(() => _memoryBusy = true);
    try {
      final encoded = Uri.encodeComponent(_serverConversationId(id));
      final result = await _post('/api/agent/memory/$encoded/requirements', {
        'accepted': accepted,
      });
      final memory = result['memory'];
      if (!mounted || id != _conversationId) return;
      if (result['ok'] != true || memory is! Map) {
        throw StateError(result['message']?.toString() ?? '需求更新失败');
      }
      setState(() {
        _memoryContext = Map<String, dynamic>.from(memory);
        if (!accepted) {
          const prompt = '请将需求修改为：';
          _controller.value = const TextEditingValue(
            text: prompt,
            selection: TextSelection.collapsed(offset: prompt.length),
          );
        }
      });
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(result['message']?.toString() ?? '需求已更新')),
      );
      if (accepted) {
        await _loadProjects(silent: true);
        if (!mounted || id != _conversationId) return;
        if (shouldAutoGenerateCandidate(_selectedProject)) {
          await _send('确认生成候选方案');
        }
      }
    } catch (error) {
      if (mounted && id == _conversationId) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text(friendlyAgentError(error, action: '更新需求'))),
        );
      }
    } finally {
      if (mounted) setState(() => _memoryBusy = false);
    }
  }

  Future<void> _showRequirementProfile() async {
    if (_memoryContext.isEmpty && widget.apiReady) {
      await _loadRequirementMemory();
    }
    if (!mounted) return;
    final rawProfile = _memoryContext['requirement_profile'];
    final profile = rawProfile is Map
        ? Map<String, dynamic>.from(rawProfile)
        : const <String, dynamic>{};
    final confirmed = profile['confirmed'] is Map
        ? Map<String, dynamic>.from(profile['confirmed'] as Map)
        : const <String, dynamic>{};
    final pending = profile['pending'] is Map
        ? Map<String, dynamic>.from(profile['pending'] as Map)
        : const <String, dynamic>{};
    await showDialog<void>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: const Text('当前需求档案'),
        content: SizedBox(
          width: 420,
          child: confirmed.isEmpty && pending.isEmpty
              ? const Text('当前会话还没有已保存的设计要求。')
              : Column(
                  mainAxisSize: MainAxisSize.min,
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    if (confirmed.isNotEmpty) ...[
                      Text(
                        '已确认 · 第 ${profile['version'] ?? 0} 版',
                        style: const TextStyle(fontWeight: FontWeight.w700),
                      ),
                      const SizedBox(height: 6),
                      for (final item in confirmed.entries)
                        Padding(
                          padding: const EdgeInsets.only(bottom: 4),
                          child: Text(
                            '• ${requirementDisplay(item.key, item.value)}',
                          ),
                        ),
                    ],
                    if (pending.isNotEmpty) ...[
                      if (confirmed.isNotEmpty) const Divider(height: 20),
                      const Text(
                        '等待确认',
                        style: TextStyle(
                          fontWeight: FontWeight.w700,
                          color: Color(0xffb45309),
                        ),
                      ),
                      const SizedBox(height: 6),
                      for (final item in pending.entries)
                        Padding(
                          padding: const EdgeInsets.only(bottom: 4),
                          child: Text(
                            '• ${requirementDisplay(item.key, item.value)}',
                          ),
                        ),
                    ],
                  ],
                ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(dialogContext),
            child: const Text('关闭'),
          ),
        ],
      ),
    );
  }

  void _resumeActiveTaskTracking() {
    final taskId = _activeTaskId;
    if (taskId == null || taskId.isEmpty || !widget.apiReady || _taskTracking) {
      return;
    }
    unawaited(_watchAgentTask(taskId, restart: true));
  }

  Future<void> _manageConversations() async {
    final current =
        _conversations.where((item) => item.deviceKey == _deviceKey).toList()
          ..sort((a, b) => b.updatedAt.compareTo(a.updatedAt));
    if (current.isEmpty || !_historyLoaded || _sending) return;
    final selected = await showDialog<String>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('最近会话'),
        content: SizedBox(
          width: 360,
          child: ListView(
            shrinkWrap: true,
            children: [
              for (final conversation in current)
                Material(
                  color: Colors.transparent,
                  child: ListTile(
                    dense: true,
                    title: Text(
                      conversation.title,
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                    ),
                    subtitle: Text(
                      '${conversation.messages.length} 条消息',
                      style: const TextStyle(fontSize: 12),
                    ),
                    trailing: IconButton(
                      tooltip: '删除会话',
                      icon: const Icon(
                        Icons.delete_outline,
                        color: Color(0xffdc2626),
                      ),
                      onPressed: () => Navigator.pop(context, conversation.id),
                    ),
                    onTap: () {
                      Navigator.pop(context);
                      _activateConversation(conversation);
                    },
                  ),
                ),
              const Divider(),
              Material(
                color: Colors.transparent,
                child: ListTile(
                  dense: true,
                  leading: const Icon(
                    Icons.delete_sweep_outlined,
                    color: Color(0xffdc2626),
                  ),
                  title: const Text('清空当前设备的全部会话'),
                  onTap: () => Navigator.pop(context, '__clear__'),
                ),
              ),
            ],
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('关闭'),
          ),
        ],
      ),
    );
    if (!mounted || selected == null) return;
    if (selected == '__clear__') {
      final confirmed = await _confirmConversationAction(
        '清空会话',
        '将删除当前设备的全部本地聊天记录，不会影响小车任务、项目、图纸和审计记录。',
      );
      if (confirmed) await _clearDeviceConversations();
      return;
    }
    final conversation = _conversationById(selected);
    if (conversation == null) return;
    final confirmed = await _confirmConversationAction(
      '删除会话',
      '将删除本地聊天记录和该会话的 AI 上下文，不会删除项目、图纸、任务和审计记录。',
    );
    if (confirmed) await _deleteConversation(selected);
  }

  Future<bool> _confirmConversationAction(String title, String message) async {
    return await showDialog<bool>(
          context: context,
          builder: (context) => AlertDialog(
            title: Text(title),
            content: Text(message),
            actions: [
              TextButton(
                onPressed: () => Navigator.pop(context, false),
                child: const Text('取消'),
              ),
              FilledButton(
                style: FilledButton.styleFrom(
                  backgroundColor: const Color(0xffdc2626),
                ),
                onPressed: () => Navigator.pop(context, true),
                child: const Text('确认删除'),
              ),
            ],
          ),
        ) ??
        false;
  }

  Future<void> _deleteConversation(String id) async {
    final serverDeleted = await _deleteServerConversationMemory(id);
    _conversations.removeWhere(
      (item) => item.id == id && item.deviceKey == _deviceKey,
    );
    if (_conversationId == id) {
      _requestGeneration++;
      _conversationId = null;
      _messages = [_welcomeMessage];
      _inputTokens = 0;
      _outputTokens = 0;
      _startNewConversation(notify: false);
    }
    _saveHistory();
    if (mounted) setState(() {});
    if (!serverDeleted && mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('本地会话已删除，但 AI 上下文清理失败，请稍后重试。')),
      );
    }
  }

  Future<void> _clearDeviceConversations() async {
    final ids = _conversations
        .where((item) => item.deviceKey == _deviceKey)
        .map((item) => item.id)
        .toList();
    final results = await Future.wait(ids.map(_deleteServerConversationMemory));
    _conversations.removeWhere((item) => item.deviceKey == _deviceKey);
    _requestGeneration++;
    _conversationId = null;
    _messages = [_welcomeMessage];
    _inputTokens = 0;
    _outputTokens = 0;
    _startNewConversation(notify: false);
    _saveHistory();
    if (mounted) setState(() {});
    if (results.any((deleted) => !deleted) && mounted) {
      ScaffoldMessenger.of(
        context,
      ).showSnackBar(const SnackBar(content: Text('本地会话已清空，但部分 AI 上下文清理失败。')));
    }
  }

  _AgentConversation? _conversationById(String id) {
    for (final conversation in _conversations) {
      if (conversation.id == id) return conversation;
    }
    return null;
  }

  Future<bool> _deleteServerConversationMemory(String id) async {
    if (widget.previewMode || !widget.apiReady) return true;
    final encoded = Uri.encodeComponent(_serverConversationId(id));
    try {
      final result = await _delete('/api/agent/memory/$encoded');
      return result['ok'] != false;
    } catch (_) {
      return false;
    }
  }

  String _conversationTitle(String text) {
    final normalized = text.replaceAll(RegExp(r'\s+'), ' ').trim();
    return normalized.length <= 18
        ? normalized
        : '${normalized.substring(0, 18)}…';
  }

  void _syncActiveConversation() {
    final index = _conversations.indexWhere(
      (item) => item.id == _conversationId,
    );
    if (index < 0) return;
    final current = _conversations[index];
    final historyMessages = List<_AgentChatItem>.from(_messages);
    if (_sending &&
        historyMessages.isNotEmpty &&
        historyMessages.last.role == 'assistant') {
      historyMessages[historyMessages.length - 1] = historyMessages.last
          .copyWith(content: '正在后台处理中...');
    }
    final userMessages = _messages
        .where((item) => item.role == 'user')
        .toList();
    _conversations[index] = current.copyWith(
      title: userMessages.isEmpty
          ? current.title
          : _conversationTitle(userMessages.first.content),
      updatedAt: DateTime.now(),
      messages: historyMessages.length <= _maxMessages
          ? historyMessages
          : historyMessages.sublist(historyMessages.length - _maxMessages),
      inputTokens: _inputTokens,
      outputTokens: _outputTokens,
      activeTaskId: _activeTaskId,
      projectId: _selectedProjectId,
      activePreviewPaths: _activePreviewPaths,
      activePreviewVariantId: _previewedVariantId,
    );
  }

  void _showPreviewPaths(
    List<Map<String, dynamic>> paths, {
    String? variantId,
    Map<String, dynamic>? variant,
  }) {
    final previousVariantId = _previewedVariantId;
    final resolvedVariant =
        variant ?? _resolvePreviewVariant(variantId ?? previousVariantId);
    final nextVariantId =
        variantId ?? resolvedVariant?['id']?.toString() ?? previousVariantId;
    final enrichedPaths = enrichVariantPreviewPaths(paths, resolvedVariant);
    // The displayed paths may be a compact/diff response. Validate against
    // the durable variant geometry catalog instead of treating a partial
    // preview as authoritative and dropping the user's selection.
    final selectionStillValid = agentPreviewSelectionIsValid(
      selection: _drawingSelection,
      nextVariantId: nextVariantId,
      variant: resolvedVariant,
    );
    if (_drawingSelection != null && !selectionStillValid) {
      _drawingSelection = null;
      widget.onDrawingSelectionChanged(null);
    }
    final normalized = enrichedPaths
        .map((item) => Map<String, dynamic>.from(item))
        .toList(growable: false);
    _activePreviewPaths = List<Map<String, dynamic>>.unmodifiable(normalized);
    _previewedVariantId = nextVariantId;
    widget.onPreviewPathsChanged(_activePreviewPaths);
    if (resolvedVariant != null) {
      widget.onPreviewContextChanged(
        _previewContextFor(resolvedVariant, nextVariantId ?? ''),
      );
    } else if (nextVariantId == null) {
      widget.onPreviewContextChanged(null);
    }
    _saveHistory();
    if (mounted) setState(() {});
  }

  void _publishPreviewContext() {
    final resolvedVariant = _resolvePreviewVariant(_previewedVariantId);
    final variantId = _previewedVariantId ?? resolvedVariant?['id']?.toString();
    if (variantId == null || resolvedVariant == null) {
      widget.onPreviewContextChanged(null);
      return;
    }
    _previewedVariantId = variantId;
    widget.onPreviewContextChanged(
      _previewContextFor(resolvedVariant, variantId),
    );
  }

  List<Map<String, dynamic>> _activePreviewLogicalObjects() {
    final variant = _resolvePreviewVariant(_previewedVariantId);
    return (variant?['logical_objects'] as List? ?? const [])
        .whereType<Map>()
        .map(Map<String, dynamic>.from)
        .toList(growable: false);
  }

  void _togglePreviewGeometry(Map<String, dynamic> path) {
    final geometryId = (path['geometry_id'] as num?)?.toInt();
    final projectId = _selectedProject?['id']?.toString() ?? '';
    final variantId = _previewedVariantId ?? '';
    if (geometryId == null ||
        geometryId <= 0 ||
        projectId.isEmpty ||
        variantId.isEmpty) {
      return;
    }
    final logicalObjects = _activePreviewLogicalObjects();
    Map<String, dynamic>? object;
    for (final candidate in logicalObjects) {
      final refs = (candidate['geometry_refs'] as List? ?? const [])
          .whereType<num>()
          .map((value) => value.toInt())
          .toSet();
      if (refs.contains(geometryId)) {
        object = candidate;
        break;
      }
    }
    final currentIds = (_drawingSelection?['geometry_ids'] as List? ?? const [])
        .whereType<num>()
        .map((value) => value.toInt())
        .toSet();
    final currentObjectId = _drawingSelection?['object_id']?.toString();
    final objectId = object?['object_id']?.toString();
    final sameSelection = object != null
        ? currentObjectId == objectId
        : currentIds.length == 1 && currentIds.contains(geometryId);
    if (sameSelection) return;
    final next = object != null
        ? logicalObjectDrawingSelection(
            object: object,
            projectId: projectId,
            variantId: variantId,
          )
        : {
            'scope': 'geometry',
            'geometry_ids': [geometryId],
            'label': path['label']?.toString().trim().isNotEmpty == true
                ? path['label'].toString().trim()
                : '所选图元',
            'project_id': projectId,
            'variant_id': variantId,
          };
    setState(() => _drawingSelection = next);
    widget.onDrawingSelectionChanged(next);
  }

  void _refreshActivePreviewFromProjects() {
    final variant = _resolvePreviewVariant(_previewedVariantId);
    if (variant == null) return;
    final variantId = variant['id']?.toString();
    if (variantId == null || variantId.isEmpty) return;
    final paths = enrichVariantPreviewPaths(
      _variantPreviewPaths(variant['preview_paths']),
      variant,
    );
    if (paths.isEmpty) return;
    _previewedVariantId = variantId;
    _activePreviewPaths = List<Map<String, dynamic>>.unmodifiable(paths);
    widget.onPreviewPathsChanged(_activePreviewPaths);
    widget.onPreviewContextChanged(_previewContextFor(variant, variantId));
  }

  Future<void> _switchProject(String projectId) async {
    if (projectId.isEmpty || projectId == _selectedProjectId) return;
    setState(() {
      _projectSelectionEpoch++;
      _selectedProjectId = projectId;
      _keepNewConversationUnselected = false;
      _previewedVariantId = null;
      _activePreviewPaths = const [];
      _drawingSelection = null;
    });
    // Clear the old project's visual state immediately. The new project is
    // loaded below, so the right panel cannot display a stale drawing while
    // the request is in flight.
    widget.onPreviewPathsChanged(const []);
    widget.onPreviewContextChanged(null);
    widget.onDrawingSelectionChanged(null);
    _saveHistory();
    await _loadProjects(silent: true);
    if (!mounted || _selectedProjectId != projectId) return;
    await _restoreSelectedProjectPreview();
  }

  Future<void> _restoreSelectedProjectPreview() async {
    final variant = _resolvePreviewVariant(_previewedVariantId);
    final variantId = variant?['id']?.toString();
    if (variant == null || variantId == null || variantId.isEmpty) return;
    final paths = _variantPreviewPaths(variant['preview_paths']);
    if (paths.isNotEmpty) {
      _showPreviewPaths(paths, variantId: variantId, variant: variant);
    }
  }

  String? _activePreviewFileName() {
    final variantId = _previewedVariantId;
    if (variantId == null || variantId.isEmpty) return null;
    for (final project in _projects) {
      for (final raw in (project['variants'] as List? ?? const [])) {
        if (raw is! Map || raw['id']?.toString() != variantId) continue;
        final fileName = raw['file_name']?.toString().trim();
        if (fileName != null && fileName.endsWith('.json')) return fileName;
      }
    }
    final source = _selectedProject?['source_drawing'];
    if (source is Map) {
      final fileName = source['file_name']?.toString().trim();
      if (fileName != null && fileName.endsWith('.json')) return fileName;
    }
    return null;
  }

  Map<String, dynamic>? _drawingSelectionRequestPayload() {
    return agentDrawingSelectionPayload(
      _drawingSelection,
      _activePreviewFileName(),
    );
  }

  void _selectCadTargetOption(Map<String, dynamic> option) {
    final originalRequest = option['original_request']?.toString().trim() ?? '';
    final rawSelection = option['target_selection'];
    if (originalRequest.isEmpty || rawSelection is! Map) return;
    final selection = Map<String, dynamic>.from(rawSelection);
    final geometryIds = (selection['geometry_ids'] as List? ?? const [])
        .whereType<num>()
        .map((value) => value.toInt())
        .toList(growable: false);
    if (geometryIds.isEmpty) return;
    final preview = option['preview_paths'];
    if (preview is List) {
      _showPreviewPaths(
        _normalizeCadChoicePreviewPaths(preview),
        variantId: _previewedVariantId,
      );
    }
    final next = {
      ...selection,
      'geometry_ids': geometryIds,
      'source_file_name': _activePreviewFileName(),
      'label': option['label']?.toString() ?? '所选图形',
      'project_id': _selectedProject?['id']?.toString() ?? '',
      'variant_id': _previewedVariantId ?? '',
    };
    setState(() => _drawingSelection = next);
    widget.onDrawingSelectionChanged(next);
    unawaited(_send(originalRequest, '选择：${option['label'] ?? '修改目标'}'));
  }

  void _sendProjectDetailsToChat() {
    final project = _selectedProject;
    final projectId = project?['id']?.toString();
    if (project == null || projectId == null || projectId.isEmpty) return;
    setState(() {
      _messages.add(
        _AgentChatItem(role: 'project_details', content: projectId),
      );
    });
    _saveHistory();
    _scrollToBottom();
  }

  Map<String, dynamic>? _projectForDetailsMessage(_AgentChatItem message) {
    return latestProjectDetails(message.role, message.content, _projects);
  }

  void _saveHistory() {
    _syncActiveConversation();
    _conversations.sort((a, b) => b.updatedAt.compareTo(a.updatedAt));
    if (_conversations.length > _maxConversations) {
      _conversations.removeRange(_maxConversations, _conversations.length);
    }
    unawaited(_persistHistory());
  }

  Future<void> _persistHistory() async {
    _syncActiveConversation();
    if (!_historyLoaded) return;
    _historyWriter.schedule(
      _conversations.map((item) => item.toJson()).toList(),
    );
  }

  Future<void> _send([String? suggested, String? displayText]) async {
    final attachments = List<_AgentAttachment>.from(_pendingAttachments);
    final enteredText = (suggested ?? _controller.text).trim();
    final text = enteredText.isNotEmpty
        ? enteredText
        : attachments.any((item) => item.kind == 'cad')
        ? '请分析这张 CAD 图纸，并给出可执行的优化建议。'
        : attachments.isNotEmpty
        ? '请结合我附加的参考图片回答。'
        : '';
    if (text.isEmpty || _sending) return;
    if (!AppConstants.isAgentMessageWithinLimit(text)) {
      ScaffoldMessenger.of(
        context,
      ).showSnackBar(const SnackBar(content: Text('需求不能超过 2000 个字符，请缩短后重试')));
      return;
    }
    final visibleText = displayText?.trim().isNotEmpty == true
        ? displayText!.trim()
        : text;
    if (!widget.apiReady) {
      ScaffoldMessenger.of(context)
          .showSnackBar(const SnackBar(content: Text('请先连接小车并确认 API 已就绪')));
      return;
    }
    if (_agentMode == 'base' &&
        RegExp(r'^(确认|确认执行|执行|好的|开始)$').hasMatch(text)) {
      for (var index = _messages.length - 1; index >= 0; index--) {
        final pending = _messages[index].pendingAction;
        if (pending != null &&
            (pending['name']?.toString() == 'drive_robot' ||
                pending['name']?.toString() == 'drive_sequence')) {
          setState(() {
            _messages.add(_AgentChatItem(role: 'user', content: text));
            _controller.clear();
          });
          await _confirm(pending, true);
          return;
        }
      }
    }

    // Persisted conversations may contain roles from older Agent versions.
    // FastAPI accepts only user/assistant messages for the chat history.
    final fullHistory = _messages
        .where(
          (item) =>
              (item.role == 'user' || item.role == 'assistant') &&
              item.content.trim().isNotEmpty,
        )
        .map(
          (item) => {
            'role': item.role,
            'content': item.content.length <= 4000
                ? item.content
                : item.content.substring(0, 4000),
          },
        )
        .toList();
    final history = fullHistory.length <= _maxRequestHistory
        ? fullHistory
        : fullHistory.sublist(fullHistory.length - _maxRequestHistory);
    setState(() {
      _messages.add(
        _AgentChatItem(
          role: 'user',
          content: visibleText,
          requestText: text,
          attachments: attachments,
        ),
      );
      _messages.add(
        const _AgentChatItem(role: 'assistant', content: '正在分析...'),
      );
      _controller.clear();
      _pendingAttachments.clear();
      _sending = true;
    });
    final assistantIndex = _messages.length - 1;
    final requestConversationId = _conversationId;
    final requestGeneration = ++_requestGeneration;
    var backendAccepted = false;
    _saveHistory();
    _scrollToBottom();

    try {
      var streamedText = '';
      final requestBody = <String, Object?>{
        'message': text,
        'history': history,
        'mode': _agentMode,
        'client_id': widget.clientId,
        if (_agentMode == 'advanced' && _selectedProjectId != null)
          'project_id': _selectedProjectId,
        if (_agentMode == 'advanced' &&
            _selectedProjectId != null &&
            _previewedVariantId != null &&
            _previewedVariantId!.isNotEmpty)
          'variant_id': _previewedVariantId,
        'conversation_id': _conversationId == null
            ? null
            : _serverConversationId(_conversationId!),
      };
      final drawingSelectionPayload = _drawingSelectionRequestPayload();
      if (drawingSelectionPayload != null) {
        requestBody['drawing_selection'] = drawingSelectionPayload;
      }
      if (attachments.isNotEmpty) {
        requestBody['attachments'] = attachments
            .map((item) => item.toRequestJson())
            .toList();
      }
      final result = await _postStream(
        '/api/agent/chat/stream',
        requestBody,
        onRun: (_) {
          backendAccepted = true;
        },
        onDelta: (delta) {
          streamedText += delta;
          if (!mounted ||
              requestConversationId != _conversationId ||
              requestGeneration != _requestGeneration ||
              assistantIndex >= _messages.length) {
            return;
          }
          _streamRefresh.schedule(() {
            if (!mounted ||
                requestConversationId != _conversationId ||
                requestGeneration != _requestGeneration)
              return;
            final follow =
                !_scrollController.hasClients ||
                _scrollController.position.extentAfter < 100;
            setState(() {
              _messages[assistantIndex] = _messages[assistantIndex].copyWith(
                content: streamedText,
              );
            });
            if (follow) _scrollToBottom(animate: false);
          });
        },
      );
      _applyChatResult(
        result,
        assistantIndex,
        streamedText,
        requestConversationId,
        requestGeneration,
      );
    } catch (error) {
      if (!mounted ||
          requestConversationId != _conversationId ||
          requestGeneration != _requestGeneration) {
        return;
      }
      _streamRefresh.cancel();
      setState(() {
        _messages[assistantIndex] = _AgentChatItem(
          role: 'assistant',
          content: backendAccepted ? '正在后台处理中...' : friendlyAgentError(error),
          isError: !backendAccepted,
        );
      });
    } finally {
      if (mounted &&
          requestConversationId == _conversationId &&
          requestGeneration == _requestGeneration) {
        _streamRefresh.cancel();
        setState(() => _sending = false);
        _saveHistory();
        if (!_scrollController.hasClients ||
            _scrollController.position.extentAfter < 100)
          _scrollToBottom();
      }
    }
  }

  bool _restoreChecking = false;
  bool _recoveringChat = false;

  void _applyChatResult(
    Map<String, dynamic> result,
    int assistantIndex,
    String streamedText,
    String? requestConversationId,
    int requestGeneration,
  ) {
    _streamRefresh.flush();
    final usage = result['usage'] is Map
        ? Map<String, dynamic>.from(result['usage'] as Map)
        : const <String, dynamic>{};
    final pending = result['pending_action'] is Map
        ? Map<String, dynamic>.from(result['pending_action'] as Map)
        : null;
    final responseText = result['message']?.toString() ?? streamedText;
    final responseProjectId = _agentProjectId(result);
    final responseProject = result['project'] is Map
        ? Map<String, dynamic>.from(result['project'] as Map)
        : null;
    final targetClarification = result['target_clarification'] is Map
        ? Map<String, dynamic>.from(result['target_clarification'] as Map)
        : null;
    final pendingPreview = _agentPreviewPaths(pending?['preview_paths']);
    final motionPreview = _agentMotionPreviewPaths(
      pending?['motion_json'] ?? pending?['arguments'],
    );
    final pathPreview = result['path_preview'] is Map
        ? Map<String, dynamic>.from(result['path_preview'] as Map)
        : const <String, dynamic>{};
    final clarificationPreview = cadTargetClarificationPreviewPaths(
      targetClarification,
    );
    final responsePaths = _agentPreviewPaths(
      result['preview_paths'] ?? pathPreview['printing_paths'],
    );
    final responsePreview = pendingPreview.isNotEmpty
        ? pendingPreview
        : motionPreview.isNotEmpty
        ? motionPreview
        : responsePaths.isNotEmpty
        ? responsePaths
        : clarificationPreview.isNotEmpty
        ? clarificationPreview
        : _agentPreviewPathsFromJson(responseText);
    if (!mounted ||
        requestConversationId != _conversationId ||
        requestGeneration != _requestGeneration) {
      return;
    }
    setState(() {
      if (responseProjectId != null) {
        _projectSelectionEpoch++;
        _selectedProjectId = responseProjectId;
        _keepNewConversationUnselected = false;
      }
      if (responseProject != null) {
        final index = _projects.indexWhere(
          (item) => item['id']?.toString() == responseProjectId,
        );
        final nextProjects = List<Map<String, dynamic>>.from(_projects);
        if (index >= 0) {
          nextProjects[index] = responseProject;
        } else {
          nextProjects.insert(0, responseProject);
        }
        _projects = nextProjects;
      }
      _inputTokens += (usage['input_tokens'] as num?)?.toInt() ?? 0;
      _outputTokens += (usage['output_tokens'] as num?)?.toInt() ?? 0;
      final pathStatus = pathPreview['transition_status']?.toString();
      final pathNote = pathStatus == 'pending_ros2_replan'
          ? '\n喷墨路径预览已刷新，转场路径等待 ROS2 重新规划。'
          : '';
      _messages[assistantIndex] = _AgentChatItem(
        role: 'assistant',
        content: '$responseText$pathNote',
        pendingAction: pending,
        review: extractDrawingReview(
          pending?['review'] is Map ? pending! : result,
        ),
        knowledgeSources: _agentKnowledgeSources(result['knowledge_sources']),
        previewPaths: responsePreview,
        toolResults: _agentToolResults(
          result['tool_results'],
          acceptanceSummary: result['acceptance_summary'],
        ),
        targetClarification: targetClarification,
        jsonText:
            _agentJsonText(pending?['motion_json'] ?? pending?['arguments']) ??
            _agentJsonText(result['drawing_json']) ??
            _agentJsonTextFromContent(responseText),
        isError: result['ok'] != true,
      );
      if (result['object_memory'] is Map) {
        _memoryContext = Map<String, dynamic>.from(
          result['object_memory'] as Map,
        );
      }
    });
    if (responsePreview.isNotEmpty) {
      final variant = result['variant'];
      _showPreviewPaths(
        responsePreview,
        variantId: variant is Map ? variant['id']?.toString() : null,
        variant: variant is Map ? Map<String, dynamic>.from(variant) : null,
      );
    }
    // Tool results can create or advance a durable creative project without
    // returning preview paths. Refresh the project rail so its stage and
    // missing parameters reflect the same response immediately.
    unawaited(_loadProjects(silent: true));
  }

  Future<void> _restoreChatRun() async {
    final id = _conversationId;
    if (_restoreChecking ||
        !mounted ||
        !widget.apiReady ||
        id == null ||
        (_sending && !_recoveringChat) ||
        _messages.length < 2)
      return;
    final index = _messages.length - 1;
    final last = _messages[index];
    if (last.role != 'assistant' ||
        !(last.content == '正在分析...' || last.content == '正在后台处理中...'))
      return;
    final users = _messages.where((m) => m.role == 'user').toList();
    if (users.isEmpty) return;
    _restoreChecking = true;
    try {
      final encoded = Uri.encodeComponent(_serverConversationId(id));
      final response = await _get(
        '/api/agent/runs?conversation_id=$encoded&limit=1',
      );
      if (!mounted || id != _conversationId || index != _messages.length - 1)
        return;
      final runs = response['runs'];
      if (runs is! List || runs.isEmpty || runs.first is! Map) return;
      final run = Map<String, dynamic>.from(runs.first as Map);
      if (run['user_message'] !=
              (users.last.requestText ?? users.last.content) ||
          run['mode'] != _agentMode)
        return;
      final checkpoint = run['checkpoint'];
      final result = checkpoint is Map && checkpoint['step_id'] == 'finalized'
          ? checkpoint['result']
          : null;
      final state = run['state']?.toString();
      if ((checkpoint is Map && checkpoint['step_id'] == 'finalized') ||
          state == 'completed' ||
          state == 'failed' ||
          state == 'cancelled' ||
          state == 'paused') {
        _applyChatResult(
          result is Map
              ? Map<String, dynamic>.from(result)
              : {
                  'ok': false,
                  'message': state == 'cancelled' ? '此次处理已取消。' : '此次处理未完成，请重试。',
                },
          index,
          '',
          id,
          _requestGeneration,
        );
        setState(() {
          _sending = false;
          _recoveringChat = false;
        });
        _saveHistory();
      } else {
        setState(() {
          _sending = true;
          _recoveringChat = true;
          _messages[index] = last.copyWith(content: '正在后台处理中...');
        });
        _saveHistory();
      }
    } catch (_) {
      // Reconnect on the next poll; never resubmit the model request here.
    } finally {
      _restoreChecking = false;
    }
  }

  String? _agentProjectId(Map<String, dynamic> result) {
    final direct = result['project_id']?.toString().trim();
    if (direct != null && direct.isNotEmpty) return direct;
    final toolResults = result['tool_results'];
    if (toolResults is! List) return null;
    for (final item in toolResults.reversed) {
      if (item is! Map) continue;
      final projectId = item['project_id']?.toString().trim();
      if (projectId != null && projectId.isNotEmpty) return projectId;
    }
    return null;
  }

  Future<void> _showProjectDrawingVersions(
    Map<String, dynamic> drawingVersion,
    String projectId,
    String status,
  ) async {
    final drawingId = drawingVersion['drawing_id']?.toString();
    if (drawingId == null || drawingId.isEmpty || _sending) return;
    setState(() => _sending = true);
    try {
      final result = await _get('/api/drawings/versions/$drawingId');
      final versions = (result['versions'] as List? ?? const [])
          .whereType<Map>()
          .map((item) => Map<String, dynamic>.from(item))
          .toList();
      if (!mounted) return;
      final selected = await showDialog<Map<String, dynamic>>(
        context: context,
        builder: (context) => AlertDialog(
          title: const Text('图纸版本历史'),
          content: SizedBox(
            width: 460,
            child: versions.isEmpty
                ? const Text('没有可用的历史版本。')
                : ListView.separated(
                    shrinkWrap: true,
                    itemCount: versions.length,
                    separatorBuilder: (_, _) => const Divider(height: 1),
                    itemBuilder: (context, index) {
                      final version = versions[index];
                      return Material(
                        color: Colors.transparent,
                        child: ListTile(
                          dense: true,
                          title: Text(
                            'V${version['version'] ?? '-'} · ${version['file_name'] ?? ''}',
                          ),
                          subtitle: Text(
                            version['change_summary']?.toString().isNotEmpty ==
                                    true
                                ? version['change_summary'].toString()
                                : '无修改说明',
                          ),
                          trailing: const Icon(Icons.restore_rounded),
                          enabled: !{
                            'planning',
                            'pending_execution',
                            'executing',
                            'paused',
                          }.contains(status),
                          onTap: () => Navigator.of(context).pop(version),
                        ),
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
      final fileName = selected['file_name']?.toString();
      if (fileName == null || fileName.isEmpty) return;
      final rollback = await _post(
        '/api/drawings/versions/$fileName/rollback',
        {'project_id': projectId},
      );
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(rollback['message']?.toString() ?? '图纸版本已回退')),
      );
      await _loadProjects(silent: true);
    } catch (error) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text(friendlyAgentError(error, action: '读取图纸版本'))),
        );
      }
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  Future<void> _copyAgentMessage(String content) async {
    await Clipboard.setData(ClipboardData(text: content));
    if (!mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(
      const SnackBar(content: Text('已复制消息内容'), duration: Duration(seconds: 1)),
    );
  }

  void _quoteAgentMessage(String content) {
    final quoted = content
        .trim()
        .split('\n')
        .map((line) => '> $line')
        .join('\n');
    setState(() {
      _controller.text = '$quoted\n\n';
      _controller.selection = TextSelection.fromPosition(
        TextPosition(offset: _controller.text.length),
      );
    });
    ScaffoldMessenger.of(context).showSnackBar(
      const SnackBar(content: Text('已引用到输入框'), duration: Duration(seconds: 1)),
    );
  }

  void _regenerateAgentMessage(_AgentChatItem item) {
    final index = _messages.indexOf(item);
    if (index <= 0) return;
    for (var cursor = index - 1; cursor >= 0; cursor--) {
      if (_messages[cursor].role == 'user') {
        _send(_messages[cursor].content);
        return;
      }
    }
  }

  Future<void> _confirm(Map<String, dynamic> action, bool approved) async {
    final id = action['id']?.toString();
    if (id == null || _sending) return;
    setState(() => _sending = true);
    try {
      final result = await _post('/api/agent/confirm', {
        'action_id': id,
        'approved': approved,
        'client_id': widget.clientId,
      });
      final shouldPlan =
          approved &&
          result['ok'] == true &&
          result['next_action'] == 'plan_preview' &&
          result['file_name'] is String;
      if (!mounted) return;
      final resultPaths = _agentPreviewPaths(result['preview_paths']);
      final actionPaths = _agentPreviewPaths(
        agentConfirmationPreviewSource(action, approved),
      );
      final motionPaths = _agentMotionPreviewPaths(
        action['motion_json'] ?? action['arguments'],
      );
      final retryPending = agentRetryPendingAction(result['pending_action']);
      final resultPreview = resultPaths.isNotEmpty
          ? resultPaths
          : actionPaths.isNotEmpty
          ? actionPaths
          : motionPaths;
      setState(() {
        for (var index = 0; index < _messages.length; index++) {
          if (_messages[index].pendingAction?['id'] == id) {
            _messages[index] = _messages[index].copyWith(pendingAction: null);
          }
        }
        _messages.add(
          _AgentChatItem(
            role: 'assistant',
            content: result['message']?.toString() ?? '操作已处理。',
            pendingAction: retryPending,
            review: extractDrawingReview(result),
            previewPaths: resultPreview,
            toolResults: _agentToolResults(
              result['tool_results'],
              acceptanceSummary: result['acceptance_summary'],
            ),
            jsonText: _agentJsonText(result['drawing_json']),
            isError: result['ok'] != true,
          ),
        );
      });
      if (resultPreview.isNotEmpty) {
        _showPreviewPaths(resultPreview);
      }
      final taskId = result['task_id']?.toString();
      if (approved &&
          retryPending == null &&
          taskId != null &&
          taskId.isNotEmpty) {
        // Confirmation returns before hardware verification completes. Keep
        // the conversation synced with the durable backend task record.
        _activeTaskId = taskId;
        _saveHistory();
        unawaited(_watchAgentTask(taskId, restart: true));
      }
      final appliedFile = agentAppliedDrawingFile(action, result, approved);
      if (appliedFile != null) {
        try {
          await widget.onDrawingApplied?.call(appliedFile);
        } catch (_) {
          if (mounted) {
            setState(() {
              _messages.add(
                const _AgentChatItem(
                  role: 'assistant',
                  content: '修改已保存，但编辑器自动刷新失败，请返回图纸列表打开最新版本。',
                  isError: true,
                ),
              );
            });
          }
        }
        if (mounted) {
          setState(() => _drawingSelection = null);
          widget.onDrawingSelectionChanged(null);
        }
      }
      if (shouldPlan) {
        await _prepareAgentDrawing(result['file_name'] as String);
      }
      await _loadProjects(silent: true);
    } catch (error) {
      if (!mounted) return;
      setState(() {
        _messages.add(
          _AgentChatItem(
            role: 'assistant',
            content: friendlyAgentError(error, action: '操作确认'),
            isError: true,
          ),
        );
      });
    } finally {
      if (mounted) {
        setState(() => _sending = false);
        _saveHistory();
        _scrollToBottom();
      }
    }
  }

  Future<void> _watchAgentTask(String taskId, {bool restart = false}) async {
    const terminalStates = {
      'completed',
      'failed',
      'cancelled',
      'expired',
      'interrupted',
    };
    if (_taskTracking && !restart && _activeTaskId == taskId) return;
    final generation = ++_taskWatchGeneration;
    if (mounted) {
      setState(() {
        _taskTracking = true;
        _taskTrackingError = null;
        _taskProgressText = '正在读取任务执行状态';
      });
    }
    var lastState = '';
    var consecutiveFailures = 0;
    while (mounted &&
        generation == _taskWatchGeneration &&
        _activeTaskId == taskId) {
      if (!widget.apiReady) {
        if (_taskTrackingError != '连接已中断，恢复小车连接后将自动继续跟踪任务。') {
          setState(() {
            _taskTracking = false;
            _taskTrackingError = '连接已中断，恢复小车连接后将自动继续跟踪任务。';
          });
        }
        return;
      }
      try {
        await Future<void>.delayed(
          Duration(
            milliseconds: lastState == 'awaiting_verification' ? 2000 : 900,
          ),
        );
        if (!mounted || generation != _taskWatchGeneration) return;
        final response = await _get('/api/agent/tasks/$taskId');
        final task = extractAgentTask(response);
        if (task == null) {
          throw StateError('后端找不到任务记录');
        }
        final state = task['state']?.toString() ?? '';
        final result = task['result'] is Map
            ? Map<String, dynamic>.from(task['result'] as Map)
            : const <String, dynamic>{};
        final estimatedDuration = (result['estimated_duration_seconds'] as num?)
            ?.toDouble();
        final startedAt = DateTime.tryParse(
          result['motion_started_at']?.toString() ?? '',
        );
        String progressText;
        if (state == 'awaiting_verification' &&
            estimatedDuration != null &&
            estimatedDuration > 0 &&
            startedAt != null) {
          final elapsed =
              DateTime.now()
                  .toUtc()
                  .difference(startedAt.toUtc())
                  .inMilliseconds /
              1000.0;
          final remaining = math.max(0.0, estimatedDuration - elapsed);
          progressText = remaining > 0
              ? '小车正在执行运动演示，预计 ${estimatedDuration.toStringAsFixed(1)} 秒，剩余约 ${remaining.ceil()} 秒'
              : '运动时间已结束，正在确认小车停止状态';
        } else {
          final tool = task['tool']?.toString() ?? '';
          final taskVerification = result['verification'] is Map
              ? Map<String, dynamic>.from(result['verification'] as Map)
              : const <String, dynamic>{};
          final observed = taskVerification['observed'] is Map
              ? Map<String, dynamic>.from(taskVerification['observed'] as Map)
              : const <String, dynamic>{};
          final observedMissionStage =
              observed['mission_stage']?.toString() ?? '';
          final completedSegments =
              (observed['mission_completed'] as num?)?.toInt() ?? 0;
          final totalSegments =
              (observed['mission_total'] as num?)?.toInt() ?? 0;
          final segmentProgress = totalSegments > 0
              ? '，施工分段 $completedSegments/$totalSegments'
              : '';
          final isMissionTask = {
            'set_mission',
            'execute_prepared_mission',
          }.contains(tool);
          progressText = switch (state) {
            'executing' => '已确认，正在向小车提交运动指令',
            'verifying' => '小车已响应，正在确认运动状态',
            'awaiting_verification' when isMissionTask =>
              observedMissionStage == 'paused'
                  ? '施工任务已暂停$segmentProgress'
                  : '施工任务正在执行$segmentProgress，持续读取真实状态',
            'awaiting_verification' => '小车正在执行，持续读取真实状态',
            _ => _taskProgressText ?? '正在持续跟踪任务执行与真实状态验证',
          };
        }
        if (mounted && _taskProgressText != progressText) {
          setState(() => _taskProgressText = progressText);
        }
        consecutiveFailures = 0;
        if (_taskTrackingError != null && mounted) {
          setState(() {
            _taskTracking = true;
            _taskTrackingError = null;
          });
        }
        if (state.isEmpty || state == lastState) {
          if (terminalStates.contains(state)) break;
          continue;
        }
        lastState = state;
        if (!mounted || generation != _taskWatchGeneration) return;
        final verification = result['verification'] is Map
            ? Map<String, dynamic>.from(result['verification'] as Map)
            : const <String, dynamic>{};
        final evidence = (verification['evidence'] as List?)
            ?.map((item) => item.toString())
            .where((item) => item.trim().isNotEmpty)
            .join('；');
        final resultMessage = (result['message'] ?? task['message'] ?? '')
            .toString()
            .trim();
        final normalizedMessage = resultMessage.toLowerCase();
        final observedMissionStage =
            (verification['observed'] is Map
                    ? (verification['observed'] as Map)['mission_stage']
                    : null)
                ?.toString()
                .toLowerCase();
        final legacyOperatorCancellation =
            state == 'failed' &&
            (observedMissionStage == 'cancelled' ||
                normalizedMessage.contains('stopped by operator') ||
                normalizedMessage.contains('stop tool requested') ||
                resultMessage.contains('用户主动停止') ||
                resultMessage.contains('用户取消'));
        final displayState = legacyOperatorCancellation ? 'cancelled' : state;
        final message = switch (displayState) {
          'executing' => '任务状态：已确认，正在调用设备执行。',
          'verifying' => '任务状态：设备已响应，正在读取真实状态验证。',
          'awaiting_verification' =>
            {
                  'set_mission',
                  'execute_prepared_mission',
                }.contains(task['tool']?.toString())
                ? '任务状态：施工已启动，正在持续跟踪分段进度；完成前不会提前标记为已完成。'
                : '任务状态：暂未收到足够遥测证据，请打开监控页确认设备状态。',
          'completed' =>
            '任务状态：已完成，真实状态验证通过。${evidence?.isNotEmpty == true ? ' $evidence' : ''}',
          'failed' => '任务状态：执行失败。$resultMessage',
          'interrupted' => '任务状态：后端重启导致任务中断，未自动恢复。',
          'cancelled' => '任务已由用户取消，未继续执行。项目和图纸仍保留，可重新规划或开始其他任务。',
          'expired' => '任务状态：确认已过期。',
          _ => '任务状态：$state',
        };
        setState(() {
          _messages.add(
            _AgentChatItem(
              role: 'assistant',
              content: message,
              isError:
                  displayState == 'failed' || displayState == 'interrupted',
            ),
          );
        });
        _saveHistory();
        _scrollToBottom();
        if (terminalStates.contains(state)) break;
      } catch (error) {
        consecutiveFailures++;
        if (!mounted || generation != _taskWatchGeneration) return;
        setState(() {
          _taskTracking = false;
          _taskTrackingError = '任务状态暂时无法获取，将自动重试。';
        });
        final retrySeconds = math.min(
          15,
          1 << math.min(consecutiveFailures, 4),
        );
        await Future<void>.delayed(Duration(seconds: retrySeconds));
        if (!mounted || generation != _taskWatchGeneration) return;
        setState(() => _taskTracking = true);
      }
    }
    if (!mounted || generation != _taskWatchGeneration) return;
    setState(() {
      _taskTracking = false;
      _taskTrackingError = null;
      _taskProgressText = null;
      _activeTaskId = null;
    });
    _saveHistory();
  }

  Future<Map<String, dynamic>> _post(
    String path,
    Map<String, Object?> body,
  ) async {
    if (widget.previewMode) {
      throw StateError('布局预览模式不会发送后端请求');
    }
    if (!widget.apiReady) {
      throw StateError('小车 HTTP API 尚未就绪，请先重新连接小车');
    }
    return BackendClient('http://${widget.device.ip}:${widget.device.port}')
        .request(
          path,
          method: 'POST',
          body: {
            ...body,
            if (path == '/api/agent/projects' && _conversationId != null)
              'owner_conversation_id': _serverConversationId(_conversationId!),
          },
          timeout:
              path.startsWith('/api/agent/chat') ||
                  path.endsWith('/generate-candidate')
              ? const Duration(minutes: 20)
              : const Duration(seconds: 180),
        );
  }

  Future<Map<String, dynamic>> _postStream(
    String path,
    Map<String, Object?> body, {
    required ValueChanged<String> onDelta,
    ValueChanged<String>? onRun,
  }) async {
    if (widget.previewMode) {
      throw StateError('布局预览模式不会发送后端请求');
    }
    if (!widget.apiReady) {
      throw StateError('小车 HTTP API 尚未就绪，请先重新连接小车');
    }
    final client = HttpClient()..connectionTimeout = const Duration(seconds: 8);
    try {
      final request = await client.postUrl(
        Uri.parse('http://${widget.device.ip}:${widget.device.port}$path'),
      );
      request.headers.contentType = ContentType.json;
      request.write(jsonEncode(body));
      final response = await request.close().timeout(
        const Duration(minutes: 20),
      );
      if (response.statusCode >= 400) {
        final errorBody = await BackendClient.readText(response);
        var detail = 'HTTP ${response.statusCode}';
        try {
          final decoded = jsonDecode(errorBody);
          if (decoded is Map && decoded['detail'] != null) {
            detail = decoded['detail'] is List
                ? (decoded['detail'] as List)
                      .map(
                        (item) => item is Map
                            ? '${item['loc'] ?? ''}: ${item['msg'] ?? ''}'
                            : item.toString(),
                      )
                      .join('；')
                : decoded['detail'].toString();
          }
        } catch (_) {
          if (errorBody.trim().isNotEmpty) detail = errorBody.trim();
        }
        throw HttpException('$detail（请重试，旧聊天记录已自动过滤）');
      }
      Map<String, dynamic>? result;
      List<Map<String, dynamic>> knowledgeSources = const [];
      await for (final line
          in response
              .transform(utf8.decoder)
              .transform(const LineSplitter())
              .timeout(const Duration(minutes: 20))) {
        if (line.trim().isEmpty) continue;
        final decoded = jsonDecode(line);
        if (decoded is! Map) continue;
        final event = Map<String, dynamic>.from(decoded);
        if (event['type'] == 'run') {
          onRun?.call(event['agent_run_id']?.toString() ?? '');
        }
        if (event['type'] == 'context') {
          knowledgeSources = _agentKnowledgeSources(event['knowledge_sources']);
        }
        if (event['type'] == 'delta') {
          onDelta(event['text']?.toString() ?? '');
        } else if (event['type'] == 'result') {
          result = event;
        }
      }
      if (result == null) throw const FormatException('流式响应未完成');
      if (!result.containsKey('knowledge_sources') &&
          knowledgeSources.isNotEmpty) {
        result['knowledge_sources'] = knowledgeSources;
      }
      return result;
    } finally {
      client.close(force: true);
    }
  }

  static List<Map<String, dynamic>> _agentPreviewPaths(Object? value) {
    if (value is! List) return const [];
    return value.whereType<Map>().map((raw) {
      final path = Map<String, dynamic>.from(raw);
      if (path['route_type'] == null) {
        final namespace = path['namespace']?.toString().toLowerCase() ?? '';
        path['route_type'] =
            namespace.contains('transition') || namespace.contains('travel')
            ? 'transition'
            : 'drawing';
      }
      return path;
    }).toList();
  }

  static List<Map<String, dynamic>> _agentToolResults(
    Object? value, {
    Object? acceptanceSummary,
  }) {
    if (value is! List) return const [];
    return value.whereType<Map>().map((raw) {
      final tool = Map<String, dynamic>.from(raw);
      if (tool['kind'] == 'cad_construction_commit' &&
          acceptanceSummary is Map) {
        tool['acceptance_summary'] = Map<String, dynamic>.from(
          acceptanceSummary,
        );
      }
      return tool;
    }).toList();
  }

  static List<Map<String, dynamic>> _agentKnowledgeSources(Object? value) {
    if (value is! List) return const [];
    return value
        .whereType<Map>()
        .map(Map<String, dynamic>.from)
        .where((item) => item['source'] != null && item['id'] != null)
        .toList();
  }

  static List<Map<String, dynamic>> _agentMotionPreviewPaths(Object? value) {
    if (value is! Map) return const [];
    final payload = Map<String, dynamic>.from(value);
    final rawSteps = payload['steps'] is List
        ? payload['steps'] as List
        : payload.containsKey('linear') && payload.containsKey('angular')
        ? [payload]
        : const [];
    if (rawSteps.isEmpty) return const [];

    var x = 0.0;
    var y = 0.0;
    var heading = 0.0;
    final points = <List<double>>[
      [x, y],
    ];
    for (final rawStep in rawSteps) {
      if (rawStep is! Map) continue;
      final step = Map<String, dynamic>.from(rawStep);
      final linear = (step['linear'] as num?)?.toDouble() ?? 0.0;
      final angular = (step['angular'] as num?)?.toDouble() ?? 0.0;
      final duration = (step['duration_seconds'] as num?)?.toDouble() ?? 0.0;
      if (duration <= 0) continue;
      final samples = math.max(1, (duration / 0.08).ceil());
      final deltaTime = duration / samples;
      for (var sample = 0; sample < samples; sample++) {
        final middleHeading = heading + angular * deltaTime / 2;
        x += linear * math.cos(middleHeading) * deltaTime;
        y += linear * math.sin(middleHeading) * deltaTime;
        heading += angular * deltaTime;
        points.add([x, y]);
      }
    }
    if (points.length < 2) return const [];
    return [
      {
        'namespace': 'agent_motion_json',
        'frame_id': 'relative_map',
        'route_type': 'transition',
        'points': points,
      },
    ];
  }

  static String? _agentJsonText(Object? value) {
    if (value is! Map) return null;
    return const JsonEncoder.withIndent('  ').convert(value);
  }

  static String? _agentJsonTextFromContent(String content) {
    final trimmed = content.trim();
    if (!trimmed.startsWith('{') && !trimmed.startsWith('[')) return null;
    try {
      return const JsonEncoder.withIndent('  ').convert(jsonDecode(trimmed));
    } catch (_) {
      return null;
    }
  }

  Future<void> _deleteSelectedProject() async {
    final project = _selectedProject;
    final id = project?['id']?.toString();
    if (id == null || _sending) return;

    final selectedProject = project!;
    final name = selectedProject['name']?.toString() ?? '未命名项目';
    final status = selectedProject['status']?.toString();
    final stopsPendingTask =
        status == 'paused' || status == 'pending_execution';
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('删除项目'),
        content: Text(
          stopsPendingTask
              ? '确定删除“$name”吗？当前暂停或待确认的任务会先安全取消；图纸和审计记录仍会保留。'
              : '确定删除“$name”吗？项目本身将被删除，图纸、任务和审计记录不会受影响。',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(context).pop(false),
            child: const Text('取消'),
          ),
          FilledButton(
            onPressed: () => Navigator.of(context).pop(true),
            style: FilledButton.styleFrom(
              backgroundColor: const Color(0xffdc2626),
            ),
            child: const Text('删除'),
          ),
        ],
      ),
    );
    if (confirmed != true || !mounted) return;

    setState(() => _sending = true);
    try {
      final result = await _delete('/api/agent/projects/$id');
      if (!mounted) return;
      if (result['ok'] != true) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(result['message']?.toString() ?? '项目删除失败'),
            backgroundColor: const Color(0xffdc2626),
          ),
        );
        return;
      }
      setState(() {
        _projects = _projects
            .where((item) => item['id']?.toString() != id)
            .toList();
        _projectSelectionEpoch++;
        _selectedProjectId = null;
        _keepNewConversationUnselected = true;
        _previewedVariantId = null;
        _activePreviewPaths = const [];
        _drawingSelection = null;
      });
      widget.onPreviewPathsChanged(const []);
      widget.onPreviewContextChanged(null);
      widget.onDrawingSelectionChanged(null);
      _saveHistory();
      ScaffoldMessenger.of(context)
          .showSnackBar(SnackBar(content: Text('已删除项目“$name”')));
      await _loadProjects(silent: true);
    } catch (error) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(friendlyAgentError(error, action: '删除项目')),
          backgroundColor: const Color(0xffdc2626),
        ),
      );
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  static List<Map<String, dynamic>> _agentPreviewPathsFromJson(String content) {
    final trimmed = content.trim();
    if (!trimmed.startsWith('{') && !trimmed.startsWith('[')) return const [];
    dynamic decoded;
    try {
      decoded = jsonDecode(trimmed);
    } catch (_) {
      return const [];
    }
    final payload = decoded is Map
        ? Map<String, dynamic>.from(decoded)
        : <String, dynamic>{'paths': decoded};
    final motionPaths = _agentMotionPreviewPaths(payload);
    if (motionPaths.isNotEmpty) return motionPaths;
    final raw =
        payload['paths'] ??
        payload['preview_paths'] ??
        payload['shapes'] ??
        payload['lines'];
    if (raw is! List) return const [];
    final output = <Map<String, dynamic>>[];
    for (final item in raw) {
      if (item is List && item.length >= 2) {
        output.add({
          'namespace': 'chat_json',
          'route_type': 'drawing',
          'points': item,
        });
      } else if (item is Map) {
        final map = Map<String, dynamic>.from(item);
        final points = map['points'] ?? map['vertices'];
        if (points is List && points.length >= 2) {
          output.add({
            'namespace': 'chat_json',
            'route_type': 'drawing',
            'points': points,
          });
        } else if (map['start'] is List && map['end'] is List) {
          output.add({
            'namespace': 'chat_json',
            'route_type': 'drawing',
            'points': [map['start'], map['end']],
          });
        }
      }
    }
    return output;
  }

  static String _missionSummaryText(Map<String, dynamic> status) {
    final rawSummary = status['mission_summary'];
    final rawValidation = status['mission_validation'];
    final summary = rawSummary is Map
        ? Map<String, dynamic>.from(rawSummary)
        : const <String, dynamic>{};
    final validation = rawValidation is Map
        ? Map<String, dynamic>.from(rawValidation)
        : const <String, dynamic>{};
    final printingSegments =
        (summary['printing_segment_count'] as num?)?.toInt() ?? 0;
    final travelSegments =
        (summary['travel_segment_count'] as num?)?.toInt() ?? 0;
    final printingLength =
        (summary['printing_length_m'] as num?)?.toDouble() ?? 0;
    final travelLength = (summary['travel_length_m'] as num?)?.toDouble() ?? 0;
    final seconds =
        (summary['estimated_duration_seconds'] as num?)?.toInt() ?? 0;
    final printers =
        (summary['required_printers'] as List?)
            ?.map((item) => item.toString())
            .join('、') ??
        '';
    final warnings =
        (validation['warnings'] as List?)
            ?.map((item) => item.toString())
            .where((item) => item.isNotEmpty)
            .toList() ??
        const <String>[];
    final errors =
        (validation['errors'] as List?)
            ?.map((item) => item.toString())
            .where((item) => item.isNotEmpty)
            .toList() ??
        const <String>[];
    final buffer = StringBuffer(
      '任务摘要：喷墨 $printingSegments 段 / ${printingLength.toStringAsFixed(2)} m，'
      '转场 $travelSegments 段 / ${travelLength.toStringAsFixed(2)} m，'
      '预计约 $seconds 秒，喷头 ${printers.isEmpty ? '无' : printers}。',
    );
    if (warnings.isNotEmpty) buffer.write(' 提醒：${warnings.join('；')}。');
    if (errors.isNotEmpty) buffer.write(' 检查未通过：${errors.join('；')}。');
    return buffer.toString();
  }

  Future<Map<String, dynamic>> _get(
    String path, {
    bool allowWhenNotReady = false,
  }) async {
    if (widget.previewMode) {
      throw StateError('布局预览模式不会发送后端请求');
    }
    if (!widget.apiReady && !allowWhenNotReady) {
      throw StateError('小车 HTTP API 尚未就绪，请先重新连接小车');
    }
    return BackendClient('http://${widget.device.ip}:${widget.device.port}')
        .request(path);
  }

  Future<Map<String, dynamic>> _delete(String path) async {
    if (widget.previewMode) {
      throw StateError('布局预览模式不会发送后端请求');
    }
    if (!widget.apiReady) {
      throw StateError('小车 HTTP API 尚未就绪，请先重新连接小车');
    }
    return BackendClient('http://${widget.device.ip}:${widget.device.port}')
        .request(path, method: 'DELETE');
  }

  Future<void> _prepareAgentDrawing(String fileName) async {
    final accepted = await _post('/api/agent/plan-preview', {
      'file_name': fileName,
    });
    if (!mounted) return;
    setState(() {
      _messages.add(
        _AgentChatItem(
          role: 'assistant',
          content: accepted['message']?.toString() ?? '已提交规划。',
          isError: accepted['ok'] != true,
        ),
      );
    });
    _saveHistory();
    if (accepted['ok'] != true) return;

    for (var attempt = 0; attempt < 60; attempt++) {
      await Future<void>.delayed(const Duration(milliseconds: 500));
      final status = await _get('/api/status');
      if (!mounted) return;
      if (status['mission_file']?.toString() != fileName) continue;
      final stage = status['mission_stage']?.toString();
      if (stage == 'failed') {
        setState(() {
          _messages.add(
            _AgentChatItem(
              role: 'assistant',
              content: status['mission_error']?.toString() ?? '路径规划失败。',
              isError: true,
            ),
          );
        });
        _saveHistory();
        return;
      }
      if (stage != 'ready') continue;

      final execution = await _post('/api/agent/request-execution', {
        'file_name': fileName,
      });
      final pending = execution['pending_action'] is Map
          ? Map<String, dynamic>.from(execution['pending_action'] as Map)
          : null;
      final duplicateInkPaths =
          (status['mission_duplicate_ink_paths'] as num?)?.toInt() ?? 0;
      final duplicateNotice = duplicateInkPaths > 0
          ? ' 已拦截 $duplicateInkPaths 条重复喷墨路径。'
          : '';
      final summaryText = _missionSummaryText(status);
      final plannedPreview = _agentPreviewPaths(status['planned_paths']);
      if (!mounted) return;
      setState(() {
        _messages.add(
          _AgentChatItem(
            role: 'assistant',
            content: execution['ok'] == true
                ? '真实路径规划完成。蓝色为喷墨路径，橙色为小车转场路径，灰色为参考或辅助路径。$summaryText$duplicateNotice 请检查后再确认执行。'
                : execution['message']?.toString() ?? '无法请求执行。',
            previewPaths: plannedPreview,
            pendingAction: pending,
            isError: execution['ok'] != true,
          ),
        );
      });
      if (plannedPreview.isNotEmpty) {
        // Keep the home map and the chat preview on the same ROS2 result.
        _showPreviewPaths(plannedPreview);
      }
      _saveHistory();
      return;
    }
    if (mounted) {
      setState(() {
        _messages.add(
          const _AgentChatItem(
            role: 'assistant',
            content: '路径规划等待超时，请确认小车规划服务在线后重试。',
            isError: true,
          ),
        );
      });
      _saveHistory();
    }
  }

  Future<void> _showAttachmentMenu() async {
    if (_sending || _attachmentBusy) return;
    await showModalBottomSheet<void>(
      context: context,
      showDragHandle: true,
      builder: (sheetContext) => SafeArea(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            ListTile(
              leading: const Icon(Icons.auto_fix_high_outlined),
              title: const Text('图片转图纸'),
              subtitle: const Text('导入线稿图片，标定实际宽度后生成可编辑图纸'),
              onTap: () {
                Navigator.pop(sheetContext);
                unawaited(_importImageDrawingAttachment());
              },
            ),
            ListTile(
              leading: const Icon(Icons.architecture_outlined),
              title: const Text('导入 CAD 图纸'),
              subtitle: const Text('DXF 将转换为可预览、可编辑图纸'),
              onTap: () {
                Navigator.pop(sheetContext);
                unawaited(_importCadAttachment());
              },
            ),
            ListTile(
              leading: const Icon(Icons.draw_outlined),
              title: const Text('打开图纸编辑器'),
              subtitle: const Text('创建图纸或继续编辑当前 CAD'),
              onTap: () {
                Navigator.pop(sheetContext);
                final currentCad = _pendingAttachments
                    .where((item) => item.kind == 'cad')
                    .lastOrNull;
                unawaited(
                  widget.onOpenDrawingEditor(fileName: currentCad?.fileName),
                );
              },
            ),
          ],
        ),
      ),
    );
  }

  Future<void> _importImageDrawingAttachment() async {
    await _importDrawingAttachment(
      importer: widget.onImportImageDrawing,
      sourceLabel: '图片图纸',
    );
  }

  Future<void> _importCadAttachment() async {
    await _importDrawingAttachment(
      importer: widget.onImportCad,
      sourceLabel: 'CAD',
    );
  }

  String _imageDrawingReviewMessage(
    String fileName,
    Map<String, dynamic> analysis,
  ) {
    final count = (analysis['primitive_count'] as num?)?.toInt();
    final width = (analysis['physical_width_mm'] as num?)?.toDouble();
    final confidence = (analysis['mean_confidence'] as num?)?.toDouble();
    final lowCount = (analysis['low_confidence_count'] as num?)?.toInt() ?? 0;
    final details = <String>[];
    if (count != null) details.add('识别 $count 个可编辑图元');
    if (width != null) {
      final widthText = width == width.roundToDouble()
          ? width.toInt().toString()
          : width.toStringAsFixed(1);
      details.add('标定宽度 $widthText mm');
    }
    if (confidence != null) {
      details.add('平均置信度 ${(confidence * 100).clamp(0, 100).round()}%');
    }
    if (lowCount > 0) details.add('$lowCount 个低置信度图元');
    final summary = details.isEmpty ? '' : '\n识别摘要：${details.join('，')}。';
    return '图片已生成图纸并绑定为当前修改项目：$fileName。$summary\n'
        '施工前请确认实际尺寸，并检查断线、漏线和误识别线条；确认后可点选图形或描述修改。';
  }

  Future<void> _importDrawingAttachment({
    required Future<String?> Function() importer,
    required String sourceLabel,
  }) async {
    if (_pendingAttachments.length >= 4 &&
        !_pendingAttachments.any((item) => item.kind == 'cad')) {
      ScaffoldMessenger.of(context)
          .showSnackBar(const SnackBar(content: Text('每条消息最多添加 4 个附件')));
      return;
    }
    setState(() => _attachmentBusy = true);
    try {
      // Importing is allowed as soon as the sheet opens, while chat history
      // may still be loading. Wait for conversation activation so the new
      // project binding cannot be overwritten by late history restoration.
      while (!_historyLoaded && mounted) {
        await Future<void>.delayed(const Duration(milliseconds: 25));
      }
      if (!mounted) return;
      final fileName = await importer();
      if (fileName == null || !mounted) return;
      final preview = await _get(
        '/api/drawings/${Uri.encodeComponent(fileName)}',
      );
      final paths = _agentPreviewPaths(preview['planned_paths']);
      final cadAnalysis = preview['cad_analysis'] is Map
          ? Map<String, dynamic>.from(preview['cad_analysis'] as Map)
          : const <String, dynamic>{};
      final baseName = fileName
          .replaceFirst(RegExp(r'_v\d{3}\.json$'), '')
          .replaceFirst('.json', '');
      Map<String, dynamic>? createdProject;
      final listed = await _get('/api/agent/projects?limit=50');
      for (final raw in listed['projects'] as List? ?? const []) {
        if (raw is! Map) continue;
        final item = Map<String, dynamic>.from(raw);
        final source = item['source_drawing'];
        if (source is Map && source['file_name']?.toString() == fileName) {
          createdProject = item;
          break;
        }
      }
      if (createdProject == null) {
        final created = await _post('/api/agent/projects', {
          'name': '$baseName 图纸修改',
          'original_prompt': '基于已导入图纸 $fileName 进行局部修改，并保持未指定部分不变。',
          'source_file_name': fileName,
        });
        if (created['ok'] != true || created['project'] is! Map) {
          throw StateError(created['message']?.toString() ?? '无法为导入图纸创建修改项目');
        }
        createdProject = Map<String, dynamic>.from(created['project'] as Map);
      }
      final projectId = createdProject['id']?.toString() ?? '';
      if (projectId.isEmpty) throw StateError('导入图纸项目缺少项目编号');
      final detail = await _get('/api/agent/projects/$projectId');
      if (detail['project'] is Map) {
        createdProject = Map<String, dynamic>.from(detail['project'] as Map);
      }
      Map<String, dynamic> generatedProject = createdProject;
      Map<String, dynamic>? variant;
      List<Map<String, dynamic>> candidatePaths = const [];
      final variants = (createdProject['variants'] as List? ?? const [])
          .whereType<Map>()
          .map((item) => Map<String, dynamic>.from(item))
          .toList();
      if (variants.isNotEmpty) {
        variant = variants.last;
        candidatePaths = _agentPreviewPaths(variant['preview_paths']);
      } else {
        final generated = await _post(
          '/api/agent/projects/$projectId/generate-candidate',
          const {},
        );
        if (generated['ok'] != true || generated['variant'] is! Map) {
          throw StateError(
            generated['message']?.toString() ?? '无法建立导入图纸的初始候选方案',
          );
        }
        variant = Map<String, dynamic>.from(generated['variant'] as Map);
        if (generated['project'] is Map) {
          generatedProject = Map<String, dynamic>.from(
            generated['project'] as Map,
          );
        }
        candidatePaths = _agentPreviewPaths(generated['preview_paths']);
      }
      final variantId = variant['id']?.toString();
      if (variantId == null || variantId.isEmpty) {
        throw StateError('导入图纸候选方案缺少方案编号');
      }
      final visiblePaths = candidatePaths.isNotEmpty ? candidatePaths : paths;
      if (!mounted) return;
      setState(() {
        _projectSelectionEpoch++;
        _selectedProjectId = projectId;
        _keepNewConversationUnselected = false;
        _projects = [
          generatedProject,
          ..._projects.where((item) => item['id']?.toString() != projectId),
        ];
        _pendingAttachments.removeWhere((item) => item.kind == 'cad');
        _pendingAttachments.add(
          _AgentAttachment(
            kind: 'cad',
            displayName: fileName,
            fileName: fileName,
            previewPaths: visiblePaths,
          ),
        );
        _messages.add(
          _AgentChatItem(
            role: 'assistant',
            content: sourceLabel == 'CAD'
                ? 'CAD 已导入并绑定为当前修改项目。可以点选右侧图形，或直接描述移动、缩放、旋转、复制等修改。'
                : _imageDrawingReviewMessage(fileName, cadAnalysis),
          ),
        );
      });
      if (visiblePaths.isNotEmpty) {
        _showPreviewPaths(visiblePaths, variantId: variantId, variant: variant);
      }
      // Persist the binding before the polling refresh. If another project
      // refresh currently owns the loading lock, the imported CAD must still
      // become active and retain its candidate across app reopen.
      _saveHistory();
      _scrollToBottom();
      // A polling refresh may still be using the project list captured before
      // the import. Wait for it to finish, then perform an authoritative
      // refresh that explicitly keeps the imported CAD project active.
      while (_projectsLoading && mounted) {
        await Future<void>.delayed(const Duration(milliseconds: 50));
      }
      if (!mounted) return;
      await _loadProjects(silent: true, preferredProjectId: projectId);
      if (!mounted) return;
      setState(() {
        _projectSelectionEpoch++;
        _selectedProjectId = projectId;
        _keepNewConversationUnselected = false;
      });
      await _restoreSelectedProjectPreview();
      _saveHistory();
    } catch (error) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text(friendlyAgentError(error, action: '载入图纸预览'))),
        );
      }
    } finally {
      if (mounted) setState(() => _attachmentBusy = false);
    }
  }

  Widget _buildPendingAttachments() => Align(
    alignment: Alignment.centerLeft,
    child: Wrap(
      spacing: 8,
      runSpacing: 8,
      children: [
        for (final attachment in _pendingAttachments)
          InputChip(
            avatar: Icon(
              attachment.kind == 'cad'
                  ? Icons.architecture_outlined
                  : Icons.image_outlined,
              size: 18,
            ),
            label: Text(
              attachment.displayName,
              overflow: TextOverflow.ellipsis,
            ),
            onPressed: attachment.kind == 'cad'
                ? () =>
                      widget.onOpenDrawingEditor(fileName: attachment.fileName)
                : null,
            onDeleted: () =>
                setState(() => _pendingAttachments.remove(attachment)),
          ),
      ],
    ),
  );

  void _scrollToBottom({bool animate = true}) {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!_scrollController.hasClients) return;
      if (!animate) {
        _scrollController.jumpTo(_scrollController.position.maxScrollExtent);
        return;
      }
      _scrollController.animateTo(
        _scrollController.position.maxScrollExtent,
        duration: const Duration(milliseconds: 220),
        curve: Curves.easeOut,
      );
    });
  }

  @override
  Widget build(BuildContext context) {
    const suggestions = ['检查小车是否可以开始任务', '解释当前未就绪的原因', '规划一个 5×3 米矩形'];
    Widget buildPrinterControl() {
      return Tooltip(
        message: _printerConnected
            ? '基础模式喷墨：$_printerSprayLabel。打开后可边控制小车边喷墨'
            : '喷码机未连接',
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            const Icon(Icons.print_rounded, size: 17, color: Color(0xff64748b)),
            const SizedBox(width: 2),
            if (_printerSprayBusy) ...[
              const SizedBox(
                width: 13,
                height: 13,
                child: CircularProgressIndicator(strokeWidth: 2),
              ),
              const SizedBox(width: 4),
            ],
            Switch.adaptive(
              value: _printerSprayRequested,
              onChanged: _printerConnected && !_sending && !_printerSprayBusy
                  ? (value) => widget.onPrinterSprayChanged('center', value)
                  : null,
            ),
          ],
        ),
      );
    }

    Widget buildHeaderMenu() {
      return PopupMenuButton<String>(
        tooltip: '更多操作',
        icon: const Icon(Icons.more_horiz_rounded),
        onSelected: (value) {
          switch (value) {
            case 'profile':
              _showRequirementProfile();
            case 'history':
              _manageConversations();
            case 'new':
              setState(() => _startNewConversation(notify: false));
            case 'printer':
              if (_printerConnected && !_sending && !_printerSprayBusy) {
                widget.onPrinterSprayChanged('center', !_printerSprayRequested);
              }
          }
        },
        itemBuilder: (context) => [
          PopupMenuItem(
            value: 'profile',
            enabled: _historyLoaded,
            child: const ListTile(
              contentPadding: EdgeInsets.zero,
              leading: Icon(Icons.assignment_turned_in_outlined),
              title: Text('需求档案'),
            ),
          ),
          PopupMenuItem(
            value: 'history',
            enabled: _historyLoaded,
            child: const ListTile(
              contentPadding: EdgeInsets.zero,
              leading: Icon(Icons.history_rounded),
              title: Text('最近会话'),
            ),
          ),
          PopupMenuItem(
            value: 'new',
            enabled: !_sending,
            child: const ListTile(
              contentPadding: EdgeInsets.zero,
              leading: Icon(Icons.add_comment_outlined),
              title: Text('新建会话'),
            ),
          ),
          if (_agentMode == 'base')
            PopupMenuItem(
              value: 'printer',
              enabled: _printerConnected && !_sending && !_printerSprayBusy,
              child: ListTile(
                contentPadding: EdgeInsets.zero,
                leading: const Icon(Icons.print_rounded),
                title: Text(_printerSprayRequested ? '关闭喷墨' : '开启喷墨'),
              ),
            ),
        ],
      );
    }

    return Column(
      children: [
        Container(
          margin: const EdgeInsets.fromLTRB(14, 8, 14, 0),
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
          decoration: BoxDecoration(
            color: Colors.white,
            border: Border.all(color: const Color(0xffdce3ea)),
            borderRadius: BorderRadius.circular(10),
          ),
          child: LayoutBuilder(
            builder: (context, constraints) {
              final compact = constraints.maxWidth < 560;
              return Row(
                children: [
                  const AppLogo(size: 30),
                  const SizedBox(width: 8),
                  Expanded(
                    child: Text(
                      '智能助手',
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: const TextStyle(fontWeight: FontWeight.w800),
                    ),
                  ),
                  DropdownButtonHideUnderline(
                    child: DropdownButton<String>(
                      value: _agentMode,
                      isDense: true,
                      borderRadius: BorderRadius.circular(8),
                      items: const [
                        DropdownMenuItem(value: 'base', child: Text('基础模式')),
                        DropdownMenuItem(
                          value: 'advanced',
                          child: Text('进阶模式'),
                        ),
                      ],
                      onChanged: _sending
                          ? null
                          : (value) {
                              if (value == null) return;
                              _switchAgentMode(value);
                            },
                    ),
                  ),
                  const SizedBox(width: 6),
                  _StatusChip(
                    text:
                        widget.drawingImportActivity?.statusText ??
                        (widget.bridgeConnected && widget.apiReady
                            ? '小车已连接'
                            : widget.apiReady
                            ? 'AI 后端可用'
                            : widget.bridgeConnected
                            ? '小车连接中'
                            : '等待小车连接'),
                    color: widget.drawingImportActivity != null
                        ? const Color(0xff2563eb)
                        : widget.bridgeConnected && widget.apiReady
                        ? const Color(0xff22c55e)
                        : widget.apiReady
                        ? const Color(0xff2563eb)
                        : widget.bridgeConnected
                        ? const Color(0xfff59e0b)
                        : const Color(0xff64748b),
                  ),
                  if (_agentMode == 'base' && !compact) ...[
                    const SizedBox(width: 4),
                    buildPrinterControl(),
                  ],
                  if (!compact)
                    IconButton(
                      tooltip: '需求档案',
                      icon: const Icon(Icons.assignment_turned_in_outlined),
                      onPressed: _historyLoaded
                          ? _showRequirementProfile
                          : null,
                    ),
                  if (!compact)
                    IconButton(
                      tooltip: '最近会话',
                      icon: const Icon(Icons.history_rounded),
                      onPressed: _historyLoaded ? _manageConversations : null,
                    ),
                  if (!compact)
                    IconButton(
                      tooltip: '新建会话',
                      onPressed: _sending
                          ? null
                          : () => setState(
                              () => _startNewConversation(notify: false),
                            ),
                      icon: const Icon(Icons.add_comment_outlined),
                    ),
                  if (compact) buildHeaderMenu(),
                ],
              );
            },
          ),
        ),
        if (_agentMode == 'advanced') ...[
          if (_drawingSelection case final selection?)
            Container(
              margin: const EdgeInsets.fromLTRB(14, 8, 14, 0),
              padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 7),
              decoration: BoxDecoration(
                color: const Color(0xffeff6ff),
                border: Border.all(color: const Color(0xffbfdbfe)),
                borderRadius: BorderRadius.circular(8),
              ),
              child: Row(
                children: [
                  const Icon(
                    Icons.select_all_rounded,
                    size: 17,
                    color: Color(0xff2563eb),
                  ),
                  const SizedBox(width: 6),
                  Expanded(
                    child: Text(
                      selection['scope'] == 'logical_object'
                          ? '已选择：${selection['label'] ?? '所选图形'}'
                          : selection['scope'] == 'group'
                          ? '已绑定整个图形，AI 只会修改当前选区'
                          : '已绑定选中线段，AI 只会修改当前选区',
                      style: const TextStyle(
                        color: Color(0xff1e40af),
                        fontSize: 12,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                  ),
                  IconButton(
                    tooltip: '取消选择',
                    visualDensity: VisualDensity.compact,
                    onPressed: () {
                      setState(() => _drawingSelection = null);
                      widget.onDrawingSelectionChanged(null);
                    },
                    icon: const Icon(Icons.close_rounded, size: 18),
                  ),
                ],
              ),
            ),
          if (widget.drawingSelection != null && _drawingSelection == null)
            Container(
              margin: const EdgeInsets.fromLTRB(14, 8, 14, 0),
              padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 7),
              decoration: BoxDecoration(
                color: const Color(0xfff0fdf4),
                border: Border.all(color: const Color(0xffbbf7d0)),
                borderRadius: BorderRadius.circular(8),
              ),
              child: const Row(
                children: [
                  Icon(
                    Icons.check_circle_outline_rounded,
                    size: 17,
                    color: Color(0xff15803d),
                  ),
                  SizedBox(width: 6),
                  Expanded(
                    child: Text(
                      '修改已应用，图纸编辑器已刷新；请返回图纸重新选择后继续修改',
                      style: TextStyle(
                        color: Color(0xff166534),
                        fontSize: 12,
                        fontWeight: FontWeight.w700,
                      ),
                    ),
                  ),
                ],
              ),
            ),
          if (_historyLoadError != null)
            Padding(
              padding: const EdgeInsets.all(12),
              child: Column(
                children: [
                  Text(_historyLoadError!),
                  TextButton(
                    onPressed: () => unawaited(_loadHistory()),
                    child: const Text('重新读取记录'),
                  ),
                ],
              ),
            ),
          _buildWorkGuide(),
          _buildPinnedCandidatePanel(),
          const Divider(height: 1, color: Color(0xffe2e8f0)),
        ],
        Expanded(
          child: CustomScrollView(
            controller: _scrollController,
            slivers: [
              SliverPadding(
                padding: const EdgeInsets.fromLTRB(14, 14, 14, 0),
                sliver: SliverToBoxAdapter(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      if (_activeTaskId != null) ...[
                        _buildTaskTrackingBanner(),
                        const SizedBox(height: 10),
                      ],
                      if (_messages.length == 1)
                        Wrap(
                          spacing: 8,
                          runSpacing: 8,
                          children: [
                            for (final suggestion in suggestions)
                              ActionChip(
                                avatar: const Icon(
                                  Icons.auto_awesome_rounded,
                                  size: 16,
                                ),
                                label: Text(suggestion),
                                onPressed: () => _send(suggestion),
                              ),
                          ],
                        ),
                      if (_messages.length == 1) const SizedBox(height: 14),
                    ],
                  ),
                ),
              ),
              SliverPadding(
                padding: const EdgeInsets.symmetric(horizontal: 14),
                sliver: SliverList.builder(
                  itemCount: _messages.length,
                  itemBuilder: (context, index) {
                    final message = _messages[index];
                    return isProjectDetailsChatRole(message.role)
                        ? Padding(
                            padding: const EdgeInsets.only(bottom: 18),
                            child: _buildProjectWorkspace(
                              _projectForDetailsMessage(message),
                            ),
                          )
                        : _AgentBubble(
                            item: message,
                            selectedGeometryIds:
                                (_drawingSelection?['geometry_ids'] as List? ??
                                        const [])
                                    .whereType<num>()
                                    .map((value) => value.toInt())
                                    .toSet(),
                            onPreviewGeometryTap: _togglePreviewGeometry,
                            onTargetChoice: _selectCadTargetOption,
                            onCopy: () => _copyAgentMessage(
                              message.role == 'assistant'
                                  ? _friendlyAgentContent(message.content)
                                  : message.content,
                            ),
                            onQuote: () => _quoteAgentMessage(
                              message.role == 'assistant'
                                  ? _friendlyAgentContent(message.content)
                                  : message.content,
                            ),
                            onRegenerate: message.role == 'assistant'
                                ? () => _regenerateAgentMessage(message)
                                : null,
                            onOpenDrawing: (fileName) =>
                                widget.onOpenDrawingEditor(fileName: fileName),
                            onConfirm: message.pendingAction == null
                                ? null
                                : (approved) => _confirm(
                                    message.pendingAction!,
                                    approved,
                                  ),
                          );
                  },
                ),
              ),
              SliverPadding(
                padding: const EdgeInsets.fromLTRB(14, 0, 14, 8),
                sliver: SliverToBoxAdapter(
                  child: Column(
                    children: [
                      if (_sending)
                        const Padding(
                          padding: EdgeInsets.symmetric(vertical: 12),
                          child: Row(
                            children: [
                              SizedBox(
                                width: 18,
                                height: 18,
                                child: CircularProgressIndicator(
                                  strokeWidth: 2,
                                ),
                              ),
                              SizedBox(width: 10),
                              Text('正在分析机器人状态…'),
                            ],
                          ),
                        ),
                    ],
                  ),
                ),
              ),
            ],
          ),
        ),
        Container(
          padding: const EdgeInsets.fromLTRB(14, 10, 14, 12),
          decoration: const BoxDecoration(
            color: Colors.white,
            border: Border(top: BorderSide(color: Color(0xffe2e8f0))),
          ),
          child: SafeArea(
            top: false,
            child: Column(
              children: [
                ValueListenableBuilder<int>(
                  valueListenable: widget.agentMotionNotifier,
                  builder: (context, remainingMs, _) {
                    if (remainingMs < 0) return const SizedBox.shrink();
                    return Padding(
                      padding: const EdgeInsets.only(bottom: 10),
                      child: FilledButton.icon(
                        style: FilledButton.styleFrom(
                          backgroundColor: const Color(0xffdc2626),
                          foregroundColor: Colors.white,
                          minimumSize: const Size.fromHeight(50),
                        ),
                        onPressed: widget.onStopAgentMotion,
                        icon: const Icon(Icons.stop_circle_rounded),
                        label: Text(
                          '停止 AI 控制小车运动'
                          '${remainingMs > 0 ? ' · ${(remainingMs / 1000).ceil()} 秒' : ''}',
                        ),
                      ),
                    );
                  },
                ),
                if (_pendingAttachments.isNotEmpty) ...[
                  _buildPendingAttachments(),
                  const SizedBox(height: 8),
                ],
                Container(
                  padding: const EdgeInsets.symmetric(
                    horizontal: 6,
                    vertical: 4,
                  ),
                  decoration: BoxDecoration(
                    color: const Color(0xfff8fafc),
                    border: Border.all(color: const Color(0xffdbe4ec)),
                    borderRadius: BorderRadius.circular(22),
                  ),
                  child: Row(
                    children: [
                      IconButton(
                        tooltip: '添加图片、CAD 或打开图纸编辑器',
                        onPressed:
                            _sending || !_historyLoaded || _attachmentBusy
                            ? null
                            : _showAttachmentMenu,
                        style: IconButton.styleFrom(
                          foregroundColor: const Color(0xff475569),
                          backgroundColor: const Color(0xfff1f5f9),
                        ),
                        icon: _attachmentBusy
                            ? const SizedBox(
                                width: 18,
                                height: 18,
                                child: CircularProgressIndicator(
                                  strokeWidth: 2,
                                ),
                              )
                            : const Icon(Icons.add_rounded),
                      ),
                      const SizedBox(width: 6),
                      Expanded(
                        child: TextField(
                          controller: _controller,
                          maxLength: AppConstants.maxAgentMessageLength,
                          focusNode: _inputFocusNode,
                          enabled:
                              !_sending && _historyLoaded && !_attachmentBusy,
                          minLines: 1,
                          maxLines: 4,
                          style: const TextStyle(
                            color: Color(0xff0f172a),
                            fontSize: 15,
                          ),
                          scrollPadding: const EdgeInsets.only(bottom: 120),
                          textInputAction: TextInputAction.send,
                          onSubmitted: (_) => _send(),
                          decoration: _agentInputDecoration(
                            _listening ? '正在录音，再次点击麦克风结束' : '输入任务或问题',
                            _listening
                                ? Icons.graphic_eq_rounded
                                : Icons.chat_bubble_outline_rounded,
                          ),
                        ),
                      ),
                      const SizedBox(width: 6),
                      IconButton(
                        tooltip: _listening
                            ? '结束录音并在本机转换'
                            : _speechStarting
                            ? '正在加载离线语音模型'
                            : '离线语音转文字',
                        onPressed:
                            _sending || !_historyLoaded || _speechStarting
                            ? null
                            : _toggleSpeechInput,
                        style: IconButton.styleFrom(
                          foregroundColor: _listening
                              ? const Color(0xffdc2626)
                              : const Color(0xff475569),
                          backgroundColor: _listening
                              ? const Color(0xffffe4e6)
                              : const Color(0xfff1f5f9),
                        ),
                        icon: Icon(
                          _listening
                              ? Icons.mic_rounded
                              : Icons.mic_none_rounded,
                        ),
                      ),
                      const SizedBox(width: 10),
                      IconButton.filled(
                        tooltip: '发送',
                        style: IconButton.styleFrom(
                          minimumSize: const Size(40, 40),
                          maximumSize: const Size(40, 40),
                          padding: EdgeInsets.zero,
                          backgroundColor: const Color(0xff176b52),
                        ),
                        onPressed:
                            _sending ||
                                !_historyLoaded ||
                                _listening ||
                                _attachmentBusy
                            ? null
                            : _send,
                        icon: const Icon(Icons.send_rounded),
                      ),
                    ],
                  ),
                ),
                if (_speechMessage != null) ...[
                  const SizedBox(height: 7),
                  Row(
                    children: [
                      Icon(
                        _speechMessageIsError
                            ? Icons.error_outline_rounded
                            : _listening
                            ? Icons.graphic_eq_rounded
                            : Icons.mic_none_rounded,
                        size: 15,
                        color: _speechMessageIsError
                            ? const Color(0xffdc2626)
                            : const Color(0xff2563eb),
                      ),
                      const SizedBox(width: 5),
                      Expanded(
                        child: Text(
                          _speechMessage!,
                          style: TextStyle(
                            color: _speechMessageIsError
                                ? const Color(0xffb91c1c)
                                : const Color(0xff475569),
                            fontSize: 11,
                          ),
                        ),
                      ),
                    ],
                  ),
                ],
              ],
            ),
          ),
        ),
      ],
    );
  }

  Widget _buildTaskTrackingBanner() {
    final hasError = _taskTrackingError != null;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
      decoration: BoxDecoration(
        color: hasError ? const Color(0xfffffbeb) : const Color(0xffeff6ff),
        border: Border.all(
          color: hasError ? const Color(0xfffde68a) : const Color(0xffbfdbfe),
        ),
        borderRadius: BorderRadius.circular(7),
      ),
      child: Row(
        children: [
          if (_taskTracking)
            const SizedBox(
              width: 16,
              height: 16,
              child: CircularProgressIndicator(strokeWidth: 2),
            )
          else
            Icon(
              hasError
                  ? Icons.sync_problem_rounded
                  : Icons.pending_actions_rounded,
              size: 18,
              color: hasError
                  ? const Color(0xffb45309)
                  : const Color(0xff2563eb),
            ),
          const SizedBox(width: 8),
          Expanded(
            child: Text(
              _taskTrackingError ?? _taskProgressText ?? '正在持续跟踪任务执行与真实状态验证',
              style: const TextStyle(fontSize: 12),
            ),
          ),
          if (hasError)
            TextButton.icon(
              onPressed: widget.apiReady
                  ? () => _watchAgentTask(_activeTaskId!, restart: true)
                  : null,
              icon: const Icon(Icons.refresh_rounded, size: 17),
              label: const Text('重试'),
            ),
        ],
      ),
    );
  }

  Map<String, dynamic> get _pendingRequirementProfile {
    final profile = _memoryContext['requirement_profile'];
    if (profile is! Map || profile['pending'] is! Map) return const {};
    return Map<String, dynamic>.from(profile['pending'] as Map);
  }

  Widget _buildWorkGuide() {
    final project = _selectedProject;
    final status = project?['status']?.toString();
    final execution = project?['execution'] is Map
        ? Map<String, dynamic>.from(project!['execution'] as Map)
        : const <String, dynamic>{};
    final planning = project?['planning'] is Map
        ? Map<String, dynamic>.from(project!['planning'] as Map)
        : const <String, dynamic>{};
    final recovery = execution['recovery_assessment'] is Map
        ? Map<String, dynamic>.from(execution['recovery_assessment'] as Map)
        : planning['recovery'] is Map
        ? Map<String, dynamic>.from(planning['recovery'] as Map)
        : const <String, dynamic>{};
    final step = _projectStep(status);
    final waitingForAnswer =
        status == 'ready_for_design' && _latestAgentQuestionNeedsAnswer;
    final missing = project?['missing_parameters'] is List
        ? (project!['missing_parameters'] as List)
              .map((item) => projectMissingParameterLabel(item.toString()))
              .where((item) => item.trim().isNotEmpty)
              .toList()
        : const <String>[];
    final message = switch (status) {
      null => '直接描述要画什么，也可以导入已有 CAD 图纸。',
      'clarifying' || 'ready_for_design' =>
        waitingForAnswer
            ? '请先回答 AI 的澄清问题，再生成候选方案。'
            : missing.isEmpty
            ? '需求已完整，请确认后生成候选方案。'
            : '请补充：${missing.join('、')}。',
      'designing' => '选择一个满意的方案，AI 再生成小车可执行路线。',
      'ready_for_planning' => '方案已选定，可以生成真实路线预览。',
      'planning' => '正在生成喷墨路线和转场路线。',
      'planning_ready' => '路线已准备好，检查后再确认执行。',
      'pending_execution' => '等待你确认，确认前小车不会运动。',
      'executing' => '小车正在执行，可随时停止。',
      'paused' =>
        recovery['can_resume_current_mission'] == true
            ? '恢复条件已满足，请确认现场安全后继续当前任务。'
            : '任务已暂停，请先处理异常再继续。',
      'execution_failed' => '任务执行失败，请先处理异常再继续。',
      'completed' => '任务已完成，可以查看结果。',
      'cancelled' => '任务已取消，可以重新描述需求。',
      _ => '请按下方建议继续。',
    };
    final requirementActionLabel = projectRequirementActionLabel(
      project,
      latestQuestionNeedsAnswer: _latestAgentQuestionNeedsAnswer,
    );
    final primaryAction = requirementActionLabel == null
        ? _buildPrimaryProjectAction(
            status,
            recovery,
            isRecoveryPlan: planning['recovery'] is Map,
          )
        : _buildRequirementProjectActions(requirementActionLabel);
    final primaryActionWidgets = <Widget>[];
    if ({'planning', 'planning_ready', 'pending_execution'}.contains(status)) {
      primaryActionWidgets
        ..add(const SizedBox(width: 6))
        ..add(
          OutlinedButton.icon(
            onPressed: _sending ? null : _confirmExitCurrentPlan,
            style: OutlinedButton.styleFrom(
              visualDensity: VisualDensity.compact,
              minimumSize: const Size(0, 30),
              padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 5),
            ),
            icon: const Icon(Icons.edit_outlined, size: 16),
            label: const Text('退出规划'),
          ),
        );
    }
    if (primaryAction != null) {
      primaryActionWidgets
        ..add(const SizedBox(width: 6))
        ..add(primaryAction);
    }
    return Container(
      margin: const EdgeInsets.fromLTRB(14, 4, 14, 4),
      padding: const EdgeInsets.fromLTRB(10, 7, 8, 7),
      decoration: BoxDecoration(
        color: const Color(0xffeff6ff),
        border: Border.all(color: const Color(0xffbfdbfe)),
        borderRadius: BorderRadius.circular(8),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              const Icon(
                Icons.assistant_navigation,
                size: 19,
                color: Color(0xff2563eb),
              ),
              const SizedBox(width: 7),
              Expanded(
                child: Text(
                  project == null
                      ? '新建划线任务'
                      : project['name']?.toString() ?? '当前划线任务',
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(
                    fontSize: 13,
                    fontWeight: FontWeight.w700,
                  ),
                ),
              ),
              if (project != null)
                _StatusChip(
                  text: _projectStatusText(status ?? 'unknown'),
                  color: _projectStatusColor(status ?? 'unknown'),
                ),
              if (project == null)
                IconButton(
                  tooltip: '从图纸创建任务',
                  onPressed: _sending ? null : _createProjectFromDrawing,
                  visualDensity: VisualDensity.compact,
                  constraints: const BoxConstraints.tightFor(
                    width: 34,
                    height: 32,
                  ),
                  icon: const Icon(Icons.upload_file_rounded, size: 18),
                ),
            ],
          ),
          _buildProjectSwitcher(project),
          const SizedBox(height: 5),
          _buildProjectStepBar(
            waitingForAnswer ? 0 : step,
            currentLabel: waitingForAnswer
                ? '补充需求'
                : projectStageLabel(status, missing),
          ),
          const SizedBox(height: 5),
          if (message.isNotEmpty || primaryAction != null || project != null)
            Row(
              children: [
                Expanded(
                  child: Text(
                    message,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(
                      fontSize: 11,
                      height: 1.2,
                      color: Color(0xff475569),
                    ),
                  ),
                ),
                ...primaryActionWidgets,
                if (project != null)
                  Tooltip(
                    message: '在对话中查看当前图纸信息',
                    child: TextButton.icon(
                      onPressed: _sendProjectDetailsToChat,
                      style: TextButton.styleFrom(
                        visualDensity: VisualDensity.compact,
                        minimumSize: const Size(0, 30),
                        padding: const EdgeInsets.symmetric(horizontal: 7),
                      ),
                      icon: const Icon(Icons.description_outlined, size: 16),
                      label: const Text('查看图纸'),
                    ),
                  ),
              ],
            ),
        ],
      ),
    );
  }

  Widget _buildRequirementProjectActions(String actionLabel) {
    if (actionLabel == '继续补充需求') {
      return FilledButton.tonalIcon(
        onPressed: _sending || _memoryBusy
            ? null
            : () {
                _inputFocusNode.requestFocus();
                _scrollToBottom();
              },
        style: FilledButton.styleFrom(
          visualDensity: VisualDensity.compact,
          minimumSize: const Size(0, 30),
          padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
        ),
        icon: const Icon(Icons.edit_note_rounded, size: 16),
        label: const Text('继续补充需求'),
      );
    }
    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        TextButton(
          onPressed: _memoryBusy
              ? null
              : () {
                  if (_pendingRequirementProfile.isNotEmpty) {
                    unawaited(_decideRequirements(false));
                  } else {
                    _inputFocusNode.requestFocus();
                    _scrollToBottom();
                  }
                },
          style: TextButton.styleFrom(visualDensity: VisualDensity.compact),
          child: const Text('修改'),
        ),
        const SizedBox(width: 4),
        FilledButton.icon(
          onPressed: _sending || _memoryBusy
              ? null
              : () {
                  if (_pendingRequirementProfile.isNotEmpty) {
                    unawaited(_decideRequirements(true));
                  } else {
                    unawaited(_runProjectAction('generate-candidate'));
                  }
                },
          style: FilledButton.styleFrom(
            visualDensity: VisualDensity.compact,
            minimumSize: const Size(0, 30),
            padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
          ),
          icon: const Icon(Icons.auto_awesome_rounded, size: 16),
          label: Text(_memoryBusy ? '处理中' : actionLabel),
        ),
      ],
    );
  }

  bool get _latestAgentQuestionNeedsAnswer {
    for (var index = _messages.length - 1; index >= 0; index--) {
      final item = _messages[index];
      if (item.role != 'assistant') continue;
      return agentResponseNeedsClarification(item.content);
    }
    return false;
  }

  static int _projectStep(String? status) {
    return switch (status) {
      'designing' ||
      'ready_for_planning' ||
      'planning' ||
      'planning_ready' ||
      'planning_failed' => 1,
      'pending_execution' || 'executing' || 'paused' || 'execution_failed' => 2,
      'completed' || 'cancelled' => 3,
      _ => 0,
    };
  }

  Widget _buildProjectStepBar(int currentStep, {String? currentLabel}) {
    const labels = ['描述需求', '查看方案', '确认执行', '查看结果'];
    return Row(
      children: [
        SizedBox(
          width: 92,
          child: Text(
            '${currentStep + 1}/4  ${currentLabel ?? labels[currentStep.clamp(0, 3)]}',
            style: const TextStyle(
              fontSize: 10,
              color: Color(0xff1e40af),
              fontWeight: FontWeight.w700,
            ),
          ),
        ),
        Expanded(
          child: ClipRRect(
            borderRadius: BorderRadius.circular(2),
            child: LinearProgressIndicator(
              value: (currentStep + 1) / labels.length,
              minHeight: 3,
              backgroundColor: const Color(0xffdbeafe),
              color: const Color(0xff2563eb),
            ),
          ),
        ),
      ],
    );
  }

  Widget _buildProjectSwitcher(Map<String, dynamic>? project) {
    if (_projects.isEmpty) return const SizedBox.shrink();
    final currentName = project?['name']?.toString().trim();
    final label = currentName == null || currentName.isEmpty
        ? '选择一个项目'
        : currentName;
    return Container(
      margin: const EdgeInsets.fromLTRB(14, 0, 14, 4),
      decoration: BoxDecoration(
        color: Colors.white,
        border: Border.all(color: const Color(0xffdbe3ec)),
        borderRadius: BorderRadius.circular(8),
      ),
      child: Row(
        children: [
          Expanded(
            child: PopupMenuButton<String>(
              tooltip: '切换当前项目',
              padding: EdgeInsets.zero,
              position: PopupMenuPosition.under,
              constraints: const BoxConstraints(minWidth: 280, maxWidth: 360),
              onSelected: (value) {
                if (value.startsWith('project:')) {
                  unawaited(_switchProject(value.substring(8)));
                }
              },
              itemBuilder: (context) => [
                const PopupMenuItem<String>(
                  enabled: false,
                  child: Text(
                    '切换项目',
                    style: TextStyle(
                      fontSize: 12,
                      fontWeight: FontWeight.w700,
                      color: Color(0xff64748b),
                    ),
                  ),
                ),
                for (final item in _projects)
                  PopupMenuItem<String>(
                    value: 'project:${item['id']}',
                    child: Row(
                      children: [
                        Icon(
                          item['id']?.toString() == _selectedProjectId
                              ? Icons.radio_button_checked_rounded
                              : Icons.radio_button_unchecked_rounded,
                          size: 18,
                          color: item['id']?.toString() == _selectedProjectId
                              ? const Color(0xff176b52)
                              : const Color(0xff94a3b8),
                        ),
                        const SizedBox(width: 8),
                        Expanded(
                          child: Text(
                            item['name']?.toString() ?? '未命名项目',
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                          ),
                        ),
                      ],
                    ),
                  ),
              ],
              child: Padding(
                padding: const EdgeInsets.fromLTRB(10, 8, 6, 8),
                child: Row(
                  children: [
                    const Icon(
                      Icons.folder_copy_outlined,
                      size: 18,
                      color: Color(0xff176b52),
                    ),
                    const SizedBox(width: 8),
                    const Text(
                      '当前项目',
                      style: TextStyle(fontSize: 11, color: Color(0xff64748b)),
                    ),
                    const SizedBox(width: 8),
                    Expanded(
                      child: Text(
                        label,
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                        style: const TextStyle(
                          fontSize: 12,
                          fontWeight: FontWeight.w700,
                          color: Color(0xff0f172a),
                        ),
                      ),
                    ),
                    Text(
                      '${_projects.length} 个',
                      style: const TextStyle(
                        fontSize: 11,
                        color: Color(0xff64748b),
                      ),
                    ),
                    const Icon(
                      Icons.unfold_more_rounded,
                      size: 18,
                      color: Color(0xff64748b),
                    ),
                  ],
                ),
              ),
            ),
          ),
          Container(width: 1, height: 28, color: const Color(0xffe2e8f0)),
          PopupMenuButton<String>(
            tooltip: '项目管理',
            onSelected: (value) {
              if (value == '__refresh__') {
                unawaited(_loadProjects());
              } else if (value == '__delete__') {
                unawaited(_deleteSelectedProject());
              }
            },
            itemBuilder: (context) => [
              const PopupMenuItem(
                value: '__refresh__',
                child: ListTile(
                  contentPadding: EdgeInsets.zero,
                  leading: Icon(Icons.refresh_rounded, size: 19),
                  title: Text('刷新项目列表'),
                ),
              ),
              if (project != null)
                const PopupMenuItem(
                  value: '__delete__',
                  child: ListTile(
                    contentPadding: EdgeInsets.zero,
                    leading: Icon(
                      Icons.delete_outline_rounded,
                      size: 19,
                      color: Color(0xffdc2626),
                    ),
                    title: Text(
                      '删除当前项目',
                      style: TextStyle(color: Color(0xffdc2626)),
                    ),
                  ),
                ),
            ],
            icon: const Icon(Icons.more_vert_rounded, size: 19),
          ),
        ],
      ),
    );
  }

  Widget _buildPinnedCandidatePanel() {
    final project = _selectedProject;
    final variants = project?['variants'] as List? ?? const [];
    if (variants.isEmpty) return const SizedBox.shrink();
    final selectedVariantId = project?['selected_variant_id']?.toString();
    final status = project?['status']?.toString() ?? 'unknown';
    return Container(
      margin: const EdgeInsets.fromLTRB(14, 0, 14, 6),
      decoration: BoxDecoration(
        color: const Color(0xfff8fafc),
        border: Border.all(color: const Color(0xffdbe3ec)),
        borderRadius: BorderRadius.circular(8),
      ),
      clipBehavior: Clip.antiAlias,
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          InkWell(
            onTap: () => setState(
              () => _candidatePanelExpanded = !_candidatePanelExpanded,
            ),
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 7),
              child: Row(
                children: [
                  const Icon(
                    Icons.layers_outlined,
                    size: 18,
                    color: Color(0xff2563eb),
                  ),
                  const SizedBox(width: 7),
                  Text(
                    '候选方案 · ${variants.length}',
                    style: const TextStyle(
                      fontSize: 12,
                      fontWeight: FontWeight.w700,
                    ),
                  ),
                  const Spacer(),
                  const SizedBox(width: 4),
                  Icon(
                    _candidatePanelExpanded
                        ? Icons.expand_less_rounded
                        : Icons.expand_more_rounded,
                    size: 20,
                    color: const Color(0xff475569),
                  ),
                ],
              ),
            ),
          ),
          if (_candidatePanelExpanded) ...[
            const Divider(height: 1),
            ConstrainedBox(
              constraints: BoxConstraints(
                maxHeight: agentCandidatePanelMaxHeight(
                  MediaQuery.sizeOf(context).height,
                ),
              ),
              child: SingleChildScrollView(
                padding: const EdgeInsets.fromLTRB(8, 8, 8, 0),
                child: _buildVariantCards(
                  variants,
                  selectedVariantId: selectedVariantId,
                  canSelect:
                      !_sending &&
                      {'designing', 'ready_for_planning'}.contains(status),
                ),
              ),
            ),
          ],
        ],
      ),
    );
  }

  Widget? _buildPrimaryProjectAction(
    String? status,
    Map<String, dynamic> recovery, {
    required bool isRecoveryPlan,
  }) {
    void run(String action, {String method = 'post'}) {
      unawaited(_runProjectAction(action, method: method));
    }

    final (label, icon, callback) = switch (status) {
      'ready_for_design' => (
        '生成方案',
        Icons.auto_awesome_rounded,
        () => run('generate-candidate'),
      ),
      'ready_for_planning' => ('生成路线', Icons.route_outlined, () => run('plan')),
      'planning' => (
        '查看规划结果',
        Icons.refresh_rounded,
        () => run('plan', method: 'get'),
      ),
      'planning_ready' => (
        '检查并执行',
        Icons.play_arrow_rounded,
        () => run('request-execution'),
      ),
      'pending_execution' || 'executing' => (
        '查看执行状态',
        Icons.sync_rounded,
        () => run('execution', method: 'get'),
      ),
      'paused' when recovery['can_resume_current_mission'] == true => (
        '继续当前任务',
        Icons.play_arrow_rounded,
        () => unawaited(_confirmResumeCurrentTask()),
      ),
      'paused' || 'execution_failed' => (
        '查看恢复建议',
        Icons.health_and_safety_outlined,
        () => run('recovery', method: 'get'),
      ),
      'planning_failed' => (
        '重新规划',
        Icons.restart_alt_rounded,
        () => run(isRecoveryPlan ? 'recovery' : 'plan'),
      ),
      'completed' => (
        '查看结果',
        Icons.assignment_turned_in_outlined,
        () => run('report'),
      ),
      _ => (null, null, null),
    };
    if (label == null || icon == null || callback == null) return null;
    return FilledButton.icon(
      onPressed: _sending ? null : callback,
      style: FilledButton.styleFrom(
        visualDensity: VisualDensity.compact,
        minimumSize: const Size(0, 30),
        padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
      ),
      icon: Icon(icon, size: 16),
      label: Text(label),
    );
  }

  Future<void> _confirmResumeCurrentTask() async {
    if (_sending || !mounted) return;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: const Text('继续当前任务'),
        content: const Text('系统已重新检查急停、移动控制权、定位和当前任务。请确认作业区安全，小车将从暂停位置继续执行。'),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(dialogContext, false),
            child: const Text('取消'),
          ),
          FilledButton.icon(
            onPressed: () => Navigator.pop(dialogContext, true),
            icon: const Icon(Icons.play_arrow_rounded),
            label: const Text('确认继续'),
          ),
        ],
      ),
    );
    if (confirmed == true && mounted) {
      await _runProjectAction('resume-execution');
    }
  }

  Widget _buildProjectWorkspace(Map<String, dynamic>? project) {
    if (_projectsLoading && project == null) {
      return const LinearProgressIndicator(minHeight: 2);
    }
    if (project == null) {
      return Container(
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
        decoration: BoxDecoration(
          color: const Color(0xfff8fafc),
          border: Border.all(color: const Color(0xffdbe3ec)),
          borderRadius: BorderRadius.circular(8),
        ),
        child: const Row(
          children: [
            Icon(Icons.sync_rounded, size: 17, color: Color(0xff64748b)),
            SizedBox(width: 7),
            Expanded(
              child: Text(
                '正在同步图纸信息…',
                style: TextStyle(fontSize: 12, color: Color(0xff64748b)),
              ),
            ),
          ],
        ),
      );
    }
    final status = project['status']?.toString() ?? 'unknown';
    final execution = project['execution'] is Map
        ? Map<String, dynamic>.from(project['execution'] as Map)
        : const <String, dynamic>{};
    final planning = project['planning'] is Map
        ? Map<String, dynamic>.from(project['planning'] as Map)
        : const <String, dynamic>{};
    final recovery = execution['recovery_assessment'] is Map
        ? Map<String, dynamic>.from(execution['recovery_assessment'] as Map)
        : planning['recovery'] is Map
        ? Map<String, dynamic>.from(planning['recovery'] as Map)
        : const <String, dynamic>{};
    final drawingVersion = planning['drawing_version'] is Map
        ? Map<String, dynamic>.from(planning['drawing_version'] as Map)
        : const <String, dynamic>{};
    final routeComparison = agentRouteOptimizationComparison(planning);
    final routeBaseline = routeComparison['baseline'] is Map
        ? Map<String, dynamic>.from(routeComparison['baseline'] as Map)
        : const <String, dynamic>{};
    final routeAdvisory = routeComparison['advisory'] is Map
        ? Map<String, dynamic>.from(routeComparison['advisory'] as Map)
        : const <String, dynamic>{};
    final routeRos2 = routeComparison['ros2_result'] is Map
        ? Map<String, dynamic>.from(routeComparison['ros2_result'] as Map)
        : const <String, dynamic>{};
    final progress = ((execution['progress'] as num?)?.toDouble() ?? 0).clamp(
      0.0,
      1.0,
    );
    final variants = project['variants'] as List? ?? const [];
    final sourceDrawing = project['source_drawing'] is Map
        ? Map<String, dynamic>.from(project['source_drawing'] as Map)
        : const <String, dynamic>{};
    final cadGroupsPending = cadInstanceGroupsPending(sourceDrawing);
    final designBaseVariantId = project['design_base_variant_id']?.toString();
    Map<String, dynamic>? designBaseVariant;
    for (final item in variants.whereType<Map>()) {
      if (item['id']?.toString() == designBaseVariantId) {
        designBaseVariant = Map<String, dynamic>.from(item);
      }
    }
    final requirementDetails = projectRequirementDetails(project);
    final requirementTags =
        (requirementDetails['tags'] as List<String>?) ?? const <String>[];
    final missingDetails =
        (requirementDetails['missing'] as List<String>?) ?? const <String>[];
    final isCurrentProject = project['id']?.toString() == _selectedProjectId;
    final projectActions = isCurrentProject
        ? _projectActions(status, recovery)
        : const <Widget>[];
    return Container(
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: Colors.white,
        border: Border.all(color: const Color(0xffcbd5e1)),
        borderRadius: BorderRadius.circular(8),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              const Icon(
                Icons.description_outlined,
                size: 17,
                color: Color(0xff2563eb),
              ),
              const SizedBox(width: 6),
              const Text(
                '当前图纸需求',
                style: TextStyle(fontSize: 13, fontWeight: FontWeight.w700),
              ),
              const Spacer(),
              Text(
                requirementDetails['stage']?.toString() ?? '整理需求',
                style: const TextStyle(
                  fontSize: 11,
                  color: Color(0xff2563eb),
                  fontWeight: FontWeight.w600,
                ),
              ),
            ],
          ),
          const SizedBox(height: 6),
          Text(
            requirementDetails['prompt']?.toString() ?? '需求尚待补充',
            maxLines: 2,
            overflow: TextOverflow.ellipsis,
            style: const TextStyle(
              fontSize: 12,
              height: 1.35,
              color: Color(0xff334155),
            ),
          ),
          if (requirementTags.isNotEmpty) ...[
            const SizedBox(height: 7),
            Wrap(
              spacing: 6,
              runSpacing: 5,
              children: requirementTags
                  .map(
                    (tag) => Container(
                      padding: const EdgeInsets.symmetric(
                        horizontal: 7,
                        vertical: 3,
                      ),
                      decoration: BoxDecoration(
                        color: const Color(0xfff1f5f9),
                        borderRadius: BorderRadius.circular(5),
                      ),
                      child: Text(
                        tag,
                        style: const TextStyle(
                          fontSize: 11,
                          color: Color(0xff475569),
                        ),
                      ),
                    ),
                  )
                  .toList(growable: false),
            ),
          ],
          if (missingDetails.isNotEmpty) ...[
            const SizedBox(height: 6),
            Text(
              '待补充：${missingDetails.join('、')}',
              style: const TextStyle(fontSize: 11, color: Color(0xffb45309)),
            ),
          ],
          if ((requirementDetails['latest_update']?.toString() ?? '')
              .isNotEmpty) ...[
            const SizedBox(height: 6),
            Text(
              '最近进展：${requirementDetails['latest_update']}',
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(fontSize: 11, color: Color(0xff64748b)),
            ),
          ],
          if (cadGroupsPending ||
              designBaseVariant != null ||
              status == 'executing' ||
              status == 'paused' ||
              drawingVersion.isNotEmpty ||
              projectActions.isNotEmpty)
            const Divider(height: 18),
          if (cadGroupsPending) ...[
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
              decoration: BoxDecoration(
                color: const Color(0xfffffbeb),
                border: Border.all(color: const Color(0xfffbbf24)),
                borderRadius: BorderRadius.circular(6),
              ),
              child: Row(
                children: [
                  const Icon(
                    Icons.account_tree_outlined,
                    size: 18,
                    color: Color(0xffb45309),
                  ),
                  const SizedBox(width: 7),
                  const Expanded(
                    child: Text(
                      '导入图纸尚未分组，确认每个完整图形后才能校验数量。',
                      style: TextStyle(fontSize: 12, color: Color(0xff92400e)),
                    ),
                  ),
                  TextButton(
                    onPressed: _sending
                        ? null
                        : () => _confirmCadInstanceGroups(project),
                    child: const Text('确认分组'),
                  ),
                ],
              ),
            ),
            const SizedBox(height: 8),
          ],
          if (designBaseVariant != null) ...[
            const SizedBox(height: 6),
            Row(
              children: [
                const Icon(
                  Icons.fork_right_rounded,
                  size: 16,
                  color: Color(0xff2563eb),
                ),
                const SizedBox(width: 5),
                Expanded(
                  child: Text(
                    '当前优化基准：${designBaseVariant['name'] ?? '未命名方案'}',
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(
                      fontSize: 12,
                      color: Color(0xff1d4ed8),
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                ),
                const Text(
                  '新方案将保留原图和历史版本',
                  style: TextStyle(fontSize: 11, color: Color(0xff64748b)),
                ),
              ],
            ),
          ],
          if ((planning['partition_segment_id']?.toString() ?? '')
              .isNotEmpty) ...[
            const SizedBox(height: 8),
            Row(
              children: [
                const Icon(
                  Icons.segment_rounded,
                  size: 16,
                  color: Color(0xff2563eb),
                ),
                const SizedBox(width: 5),
                Expanded(
                  child: Text(
                    '当前施工：${planning['partition_zone_id']} · '
                    '分段 ${(planning['partition_segment'] as Map?)?['sequence'] ?? '-'} · '
                    '局部坐标系',
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(
                      fontSize: 11,
                      color: Color(0xff475569),
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                ),
              ],
            ),
          ],
          if (routeComparison.isNotEmpty) ...[
            const SizedBox(height: 8),
            Container(
              width: double.infinity,
              padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
              decoration: BoxDecoration(
                color: const Color(0xfff8fafc),
                border: Border.all(color: const Color(0xffcbd5e1)),
                borderRadius: BorderRadius.circular(6),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Row(
                    children: [
                      Icon(
                        Icons.alt_route_rounded,
                        size: 17,
                        color: Color(0xff475569),
                      ),
                      SizedBox(width: 6),
                      Expanded(
                        child: Text(
                          '路线顺序对照（仅建议）',
                          style: TextStyle(
                            fontSize: 12,
                            fontWeight: FontWeight.w700,
                            color: Color(0xff334155),
                          ),
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 5),
                  Text(
                    '原顺序转场 ${((routeBaseline['transition_length_m'] as num?)?.toDouble() ?? 0).toStringAsFixed(2)} m'
                    ' · 几何建议 ${((routeAdvisory['transition_length_m'] as num?)?.toDouble() ?? 0).toStringAsFixed(2)} m'
                    ' · 预计减少 ${((routeComparison['estimated_transition_saving_m'] as num?)?.toDouble() ?? 0).toStringAsFixed(2)} m',
                    style: const TextStyle(
                      fontSize: 11,
                      color: Color(0xff475569),
                    ),
                  ),
                  if (routeRos2['available'] == true) ...[
                    const SizedBox(height: 3),
                    Text(
                      'ROS2 实际转场 ${((routeRos2['transition_length_m'] as num?)?.toDouble() ?? 0).toStringAsFixed(2)} m；施工仍以 ROS2 校验结果为准。',
                      style: const TextStyle(
                        fontSize: 11,
                        color: Color(0xff166534),
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                  ] else ...[
                    const SizedBox(height: 3),
                    const Text(
                      '等待 ROS2 规划后再对照实际转场；该建议不可直接执行。',
                      style: TextStyle(fontSize: 11, color: Color(0xff64748b)),
                    ),
                  ],
                ],
              ),
            ),
          ],
          if (status == 'executing' || status == 'paused') ...[
            const SizedBox(height: 8),
            LinearProgressIndicator(value: progress),
            const SizedBox(height: 4),
            Text(
              '已完成 ${execution['completed_segments'] ?? 0}/${execution['total_segments'] ?? 0} 段'
              '${execution['last_verified_segment_id'] == null ? '' : ' · 已验证 ${execution['last_verified_segment_id']}'}',
              style: const TextStyle(fontSize: 12, color: Color(0xff64748b)),
            ),
          ],
          if (status == 'paused' && recovery.isNotEmpty) ...[
            const SizedBox(height: 8),
            Container(
              width: double.infinity,
              padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
              decoration: BoxDecoration(
                color: recovery['can_resume_current_mission'] == true
                    ? const Color(0xfff0fdf4)
                    : const Color(0xfffffbeb),
                border: Border.all(
                  color: recovery['can_resume_current_mission'] == true
                      ? const Color(0xff86efac)
                      : const Color(0xfffcd34d),
                ),
                borderRadius: BorderRadius.circular(6),
              ),
              child: Text(
                recovery['can_resume_current_mission'] == true
                    ? '恢复评估：设备与原任务均已就绪，可确认后继续当前任务。'
                    : '恢复评估：${(recovery['reasons'] as List? ?? const ['仍有条件未恢复']).join('；')}',
                style: TextStyle(
                  fontSize: 12,
                  color: recovery['can_resume_current_mission'] == true
                      ? const Color(0xff166534)
                      : const Color(0xff92400e),
                ),
              ),
            ),
          ],
          if (drawingVersion.isNotEmpty) ...[
            const SizedBox(height: 8),
            OutlinedButton.icon(
              onPressed: _sending
                  ? null
                  : () => _showProjectDrawingVersions(
                      drawingVersion,
                      project['id'].toString(),
                      status,
                    ),
              icon: const Icon(Icons.history_rounded, size: 18),
              label: Text('图纸版本 V${drawingVersion['version'] ?? '-'}'),
            ),
          ],
          if (projectActions.isNotEmpty) ...[
            const SizedBox(height: 10),
            Wrap(spacing: 8, runSpacing: 8, children: projectActions),
          ],
        ],
      ),
    );
  }

  Future<void> _saveVariantDrawing(
    Map<String, dynamic> variant, {
    bool saveAs = false,
  }) async {
    final projectId = _selectedProjectId;
    final variantId = variant['id']?.toString();
    final conversation = _conversationId;
    if (_sending || projectId == null || variantId == null) return;
    var name = variant['name']?.toString() ?? 'AI 图纸';
    if (saveAs) {
      final chosen = await showDialog<String>(
        context: context,
        builder: (_) => _DrawingSaveNameDialog(initialName: name),
      );
      if (chosen == null || !mounted) return;
      name = chosen;
    }
    if (!mounted ||
        _sending ||
        _selectedProjectId != projectId ||
        _conversationId != conversation)
      return;
    final key =
        '${widget.device.ip}:${widget.device.port}:$projectId:$variantId:$name';
    String? requestId;
    setState(() => _sending = true);
    try {
      if (saveAs) requestId = await PersistentRequestIds.acquire(key);
      final result = await _post(
        '/api/agent/projects/${Uri.encodeComponent(projectId)}/variants/${Uri.encodeComponent(variantId)}/save-drawing',
        {
          'name': name,
          if (conversation != null)
            'conversation_id': _serverConversationId(conversation),
          if (saveAs) ...{'save_as': true, 'request_id': requestId},
        },
      );
      if (result['ok'] != true ||
          result['file_name'] is! String ||
          result['version'] is! Map) {
        throw StateError(result['message']?.toString() ?? '保存图纸失败');
      }
      final file = result['file_name'] as String;
      final version = Map<String, dynamic>.from(result['version'] as Map);
      if (saveAs) await PersistentRequestIds.complete(key, requestId!);
      await widget.onDrawingSaved?.call(file);
      if (!mounted ||
          _selectedProjectId != projectId ||
          _conversationId != conversation)
        return;
      setState(() {
        _projects = _projects
            .map(
              (p) => p['id'] != projectId
                  ? p
                  : {
                      ...p,
                      'variants': (p['variants'] as List? ?? [])
                          .map(
                            (v) => v is Map && v['id'] == variantId
                                ? {...v, 'saved_drawing': version}
                                : v,
                          )
                          .toList(),
                    },
            )
            .toList();
      });
      final action = await showDialog<String>(
        context: context,
        builder: (c) => AlertDialog(
          title: Text(result['reused'] == true ? '此候选已保存' : '图纸已保存'),
          content: SelectableText(
            '$file\n版本 V${version['version']}\n保存未启动规划或执行。',
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(c),
              child: const Text('继续设计'),
            ),
            TextButton(
              onPressed: () => Navigator.pop(c, 'open'),
              child: const Text('打开图纸'),
            ),
            FilledButton(
              onPressed: () => Navigator.pop(c, 'task'),
              child: const Text('前往任务'),
            ),
          ],
        ),
      );
      if (!mounted) return;
      if (action == 'open') await widget.onOpenDrawingEditor(fileName: file);
      if (action == 'task') await widget.onUseSavedDrawing?.call(file);
    } catch (error) {
      if (mounted)
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text(friendlyAgentError(error, action: '保存图纸'))),
        );
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  Widget _buildVariantCards(
    List<dynamic> variants, {
    required String? selectedVariantId,
    required bool canSelect,
  }) {
    final comparisonBounds = agentVariantComparisonBounds(variants);
    return Column(
      children: [
        for (final raw in variants.whereType<Map>())
          _buildVariantCard(
            Map<String, dynamic>.from(raw),
            selectedVariantId: selectedVariantId,
            canSelect: canSelect,
            comparisonBounds: comparisonBounds,
          ),
      ],
    );
  }

  Widget _buildVariantCard(
    Map<String, dynamic> variant, {
    required String? selectedVariantId,
    required bool canSelect,
    required Rect? comparisonBounds,
  }) {
    final id = variant['id']?.toString();
    final selected = id != null && id == selectedVariantId;
    final saved = variant['saved_drawing'] is Map
        ? Map<String, dynamic>.from(variant['saved_drawing'] as Map)
        : <String, dynamic>{};
    final previewed = id != null && id == _previewedVariantId;
    final assessment = variant['assessment'] is Map
        ? Map<String, dynamic>.from(variant['assessment'] as Map)
        : const <String, dynamic>{};
    final feasibility = assessment['feasibility'] is Map
        ? Map<String, dynamic>.from(assessment['feasibility'] as Map)
        : const <String, dynamic>{};
    final paths = _variantPreviewPaths(variant['preview_paths']);
    final diffPaths = _diffPreviewPaths(variant['diff_preview_paths']);
    final score = assessment['score']?.toString() ?? '-';
    final hasErrors = (feasibility['errors'] as List?)?.isNotEmpty == true;
    final riskLevel =
        assessment['risk_level']?.toString() ?? (hasErrors ? 'high' : 'low');
    final revision = agentCadRevision(variant);
    final diff = agentCadRevisionDiff(variant);
    final diffAvailable = revision.isNotEmpty || diff['available'] == true;
    final rationale = variant['rationale']?.toString().trim() ?? '';
    final changeSummary =
        assessment['change_summary_text']?.toString().trim() ?? '';
    final summary = rationale.isNotEmpty ? rationale : changeSummary;
    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: Material(
        color: selected ? const Color(0xffeff6ff) : const Color(0xfff8fafc),
        shape: RoundedRectangleBorder(
          side: BorderSide(
            color: previewed || selected
                ? const Color(0xff2563eb)
                : const Color(0xffdbe3ec),
            width: previewed || selected ? 1.5 : 1,
          ),
          borderRadius: BorderRadius.circular(8),
        ),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          onTap: paths.isEmpty
              ? null
              : () {
                  _showPreviewPaths(paths, variantId: id, variant: variant);
                  setState(() => _candidatePanelExpanded = false);
                },
          child: Padding(
            padding: const EdgeInsets.all(8),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                SizedBox(
                  width: 72,
                  height: 56,
                  child: paths.isEmpty
                      ? const Center(
                          child: Icon(Icons.image_not_supported_outlined),
                        )
                      : CustomPaint(
                          painter: _VariantThumbnailPainter(
                            paths: diffPaths.isNotEmpty ? diffPaths : paths,
                            comparisonBounds: comparisonBounds,
                          ),
                        ),
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Row(
                        children: [
                          Expanded(
                            child: Text(
                              variant['name']?.toString() ?? '未命名方案',
                              style: const TextStyle(
                                fontWeight: FontWeight.w700,
                              ),
                              overflow: TextOverflow.ellipsis,
                            ),
                          ),
                          if (previewed) ...[
                            const SizedBox(width: 4),
                            const Tooltip(
                              message: '当前显示在右侧',
                              child: Icon(
                                Icons.visibility_rounded,
                                size: 17,
                                color: Color(0xff2563eb),
                              ),
                            ),
                          ],
                        ],
                      ),
                      const SizedBox(height: 4),
                      Wrap(
                        spacing: 4,
                        runSpacing: 4,
                        crossAxisAlignment: WrapCrossAlignment.center,
                        children: [
                          _StatusChip(
                            text: '$score 分',
                            color: hasErrors
                                ? const Color(0xffdc2626)
                                : const Color(0xff16a34a),
                          ),
                          _StatusChip(
                            text: _riskLabel(riskLevel),
                            color: _riskColor(riskLevel),
                          ),
                        ],
                      ),
                      Padding(
                        padding: const EdgeInsets.only(top: 5),
                        child: Text(
                          saved.isEmpty
                              ? '候选草稿 · 尚未保存到图纸库'
                              : '已保存 V${saved['version']} · ${saved['file_name']}',
                          style: const TextStyle(fontSize: 11),
                        ),
                      ),
                      Wrap(
                        spacing: 6,
                        children: [
                          TextButton.icon(
                            onPressed: _sending || hasErrors || id == null
                                ? null
                                : () => _saveVariantDrawing(variant),
                            icon: const Icon(Icons.save_outlined, size: 16),
                            label: const Text('保存到图纸库'),
                          ),
                          TextButton(
                            onPressed: _sending || hasErrors || id == null
                                ? null
                                : () => _saveVariantDrawing(
                                    variant,
                                    saveAs: true,
                                  ),
                            child: const Text('另存为'),
                          ),
                        ],
                      ),
                      if (summary.isNotEmpty) ...[
                        const SizedBox(height: 5),
                        Text(
                          summary,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                          style: const TextStyle(
                            fontSize: 11,
                            color: Color(0xff475569),
                          ),
                        ),
                      ],
                      if (previewed || selected) ...[
                        const SizedBox(height: 5),
                        Wrap(
                          alignment: WrapAlignment.end,
                          spacing: 6,
                          runSpacing: 4,
                          children: [
                            if (diffAvailable)
                              TextButton.icon(
                                onPressed: () => _showVariantDiff(variant),
                                icon: const Icon(
                                  Icons.compare_arrows_rounded,
                                  size: 16,
                                ),
                                label: const Text('查看差异'),
                                style: TextButton.styleFrom(
                                  visualDensity: VisualDensity.compact,
                                  padding: const EdgeInsets.symmetric(
                                    horizontal: 6,
                                  ),
                                ),
                              ),
                            if (agentSpatialPartition(variant).isNotEmpty)
                              TextButton.icon(
                                onPressed: () => _showSpatialPartition(variant),
                                icon: const Icon(
                                  Icons.grid_view_rounded,
                                  size: 16,
                                ),
                                label: const Text('分段进度'),
                                style: TextButton.styleFrom(
                                  visualDensity: VisualDensity.compact,
                                  padding: const EdgeInsets.symmetric(
                                    horizontal: 6,
                                  ),
                                ),
                              ),
                            TextButton.icon(
                              onPressed: _sending
                                  ? null
                                  : () => unawaited(
                                      _continueFromVariant(variant),
                                    ),
                              icon: const Icon(
                                Icons.fork_right_rounded,
                                size: 16,
                              ),
                              label: const Text('继续优化'),
                              style: TextButton.styleFrom(
                                visualDensity: VisualDensity.compact,
                                padding: const EdgeInsets.symmetric(
                                  horizontal: 6,
                                ),
                              ),
                            ),
                            selected
                                ? const Text(
                                    '已选择',
                                    style: TextStyle(
                                      fontSize: 12,
                                      color: Color(0xff2563eb),
                                      fontWeight: FontWeight.w600,
                                    ),
                                  )
                                : OutlinedButton.icon(
                                    onPressed: canSelect && !hasErrors
                                        ? () => unawaited(
                                            _selectProjectVariant(id),
                                          )
                                        : null,
                                    icon: const Icon(
                                      Icons.check_rounded,
                                      size: 16,
                                    ),
                                    label: const Text('选择方案'),
                                    style: OutlinedButton.styleFrom(
                                      visualDensity: VisualDensity.compact,
                                    ),
                                  ),
                          ],
                        ),
                      ],
                    ],
                  ),
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }

  List<Widget> _projectActions(String status, Map<String, dynamic> recovery) {
    final actions = <Widget>[];
    void add(
      String label,
      IconData icon,
      String action, {
      String method = 'post',
    }) {
      actions.add(
        FilledButton.tonalIcon(
          onPressed: _sending
              ? null
              : () => _runProjectAction(action, method: method),
          icon: Icon(icon, size: 18),
          label: Text(label),
        ),
      );
    }

    if (status == 'planning_ready') {
      if (recovery['manual_inspection_required'] == true &&
          recovery['manual_inspection_confirmed'] != true) {
        actions.add(
          OutlinedButton.icon(
            onPressed: _sending
                ? null
                : () => _runProjectAction(
                    'recovery-inspection',
                    body: const {'confirmed': true},
                  ),
            icon: const Icon(Icons.fact_check_outlined, size: 18),
            label: const Text('已检查部分喷墨段'),
          ),
        );
      }
    }
    if ({'paused', 'execution_failed', 'cancelled'}.contains(status)) {
      if (status == 'paused' &&
          recovery['can_resume_current_mission'] == true) {
        actions.add(
          FilledButton.tonalIcon(
            onPressed: _sending ? null : _confirmResumeCurrentTask,
            icon: const Icon(Icons.play_arrow_rounded, size: 18),
            label: const Text('继续当前任务'),
          ),
        );
      }
      add('重新规划', Icons.restart_alt_rounded, 'recovery');
    }
    return actions;
  }

  static List<Map<String, dynamic>> _variantPreviewPaths(Object? value) {
    return agentVariantPreviewPaths(value);
  }

  static List<Map<String, dynamic>> _diffPreviewPaths(Object? value) {
    if (value is! List) return const [];
    return [
      for (final raw in value.whereType<Map>())
        if (raw['points'] is List)
          {
            'namespace': 'creative_variant_diff',
            'route_type': 'diff',
            'diff_kind': raw['diff_kind']?.toString() ?? 'unchanged',
            'points': raw['points'],
          },
    ];
  }

  static String _riskLabel(String level) {
    switch (level) {
      case 'high':
        return '高风险';
      case 'medium':
        return '需检查';
      default:
        return '低风险';
    }
  }

  static Color _riskColor(String level) {
    switch (level) {
      case 'high':
        return const Color(0xffdc2626);
      case 'medium':
        return const Color(0xffb45309);
      default:
        return const Color(0xff15803d);
    }
  }

  Future<void> _showVariantDiff(Map<String, dynamic> variant) async {
    final sourcePaths = _variantPreviewPaths(variant['source_preview_paths']);
    final diffPaths = _diffPreviewPaths(variant['diff_preview_paths']);
    final revision = agentCadRevision(variant);
    final diff = agentCadRevisionDiff(variant);
    if (!mounted) return;
    var showingDiff = true;
    await showDialog<void>(
      context: context,
      builder: (context) => StatefulBuilder(
        builder: (context, setDialogState) {
          return _VariantDiffDialog(
            variantName: variant['name']?.toString() ?? '候选方案',
            sourcePaths: sourcePaths,
            diffPaths: diffPaths,
            diff: diff,
            revision: revision,
            showingDiff: showingDiff,
            onModeChanged: (value) => setDialogState(() => showingDiff = value),
          );
        },
      ),
    );
  }

  Future<void> _showSpatialPartition(Map<String, dynamic> variant) async {
    final partition = agentSpatialPartition(variant);
    final zones = (partition['zones'] as List? ?? const [])
        .whereType<Map>()
        .map(Map<String, dynamic>.from)
        .where((zone) => zone['status'] != 'not_required')
        .toList(growable: false);
    if (!mounted || zones.isEmpty) return;
    await showModalBottomSheet<void>(
      context: context,
      showDragHandle: true,
      isScrollControlled: true,
      builder: (sheetContext) => SafeArea(
        child: SizedBox(
          height: MediaQuery.sizeOf(sheetContext).height * 0.64,
          child: Column(
            children: [
              Padding(
                padding: const EdgeInsets.fromLTRB(16, 0, 16, 10),
                child: Row(
                  children: [
                    const Icon(Icons.grid_view_rounded, size: 20),
                    const SizedBox(width: 8),
                    Expanded(
                      child: Text(
                        '施工区进度 · ${zones.length} 个区域',
                        style: Theme.of(sheetContext).textTheme.titleMedium
                            ?.copyWith(fontWeight: FontWeight.w700),
                      ),
                    ),
                  ],
                ),
              ),
              const Divider(height: 1),
              Expanded(
                child: ListView.separated(
                  padding: const EdgeInsets.symmetric(vertical: 6),
                  itemCount: zones.length,
                  separatorBuilder: (_, _) => const Divider(height: 1),
                  itemBuilder: (context, index) {
                    final zone = zones[index];
                    final status = zone['status']?.toString() ?? 'pending';
                    final progress = zone['progress'] is Map
                        ? Map<String, dynamic>.from(zone['progress'] as Map)
                        : const <String, dynamic>{};
                    final zonePaths = _variantPreviewPaths(
                      zone['preview_paths'],
                    );
                    return ListTile(
                      dense: true,
                      leading: CircleAvatar(
                        radius: 16,
                        backgroundColor: status == 'completed'
                            ? const Color(0xffdcfce7)
                            : status == 'failed'
                            ? const Color(0xfffee2e2)
                            : const Color(0xffdbeafe),
                        child: Text(
                          '${zone['sequence'] ?? index + 1}',
                          style: const TextStyle(
                            fontSize: 11,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                      ),
                      title: Text(
                        '第 ${zone['sequence'] ?? index + 1} 施工区 · '
                        '${agentPartitionZoneStatusLabel(status)}',
                      ),
                      subtitle: Text(
                        '分段 ${progress['segment_completed'] ?? 0}/'
                        '${progress['segment_total'] ?? 0} · '
                        '图形 ${progress['geometry_completed'] ?? 0}/'
                        '${progress['geometry_total'] ?? 0} · '
                        '源图元 ${(zone['source_geometry_ids'] as List? ?? const []).length} 个',
                      ),
                      trailing: zonePaths.isEmpty
                          ? null
                          : const Icon(Icons.visibility_outlined, size: 19),
                      onTap: zonePaths.isEmpty
                          ? null
                          : () {
                              Navigator.of(sheetContext).pop();
                              _showPreviewPaths(
                                zonePaths,
                                variantId: variant['id']?.toString(),
                                variant: variant,
                              );
                            },
                    );
                  },
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }

  static String _projectStatusText(String status) =>
      const {
        'clarifying': '待补参数',
        'ready_for_design': '待生成',
        'designing': '设计中',
        'ready_for_planning': '待规划',
        'planning': '规划中',
        'planning_ready': '可确认',
        'planning_failed': '规划失败',
        'pending_execution': '待确认',
        'executing': '执行中',
        'paused': '已暂停',
        'execution_failed': '执行失败',
        'completed': '已完成',
        'cancelled': '已取消',
      }[status] ??
      status;

  static Color _projectStatusColor(String status) {
    if (status == 'completed' || status == 'planning_ready') {
      return const Color(0xff16a34a);
    }
    if (status.contains('failed')) return const Color(0xffdc2626);
    if (status == 'executing' || status == 'planning') {
      return const Color(0xff2563eb);
    }
    if (status == 'paused' || status == 'pending_execution') {
      return const Color(0xffd97706);
    }
    return const Color(0xff64748b);
  }
}

Rect? agentVariantComparisonBounds(List<dynamic> variants) {
  final xs = <double>[];
  final ys = <double>[];
  for (final variant in variants.whereType<Map>()) {
    for (final path in agentVariantPreviewPaths(variant['preview_paths'])) {
      for (final point in path['points'] as List? ?? const []) {
        if (point is List &&
            point.length >= 2 &&
            point[0] is num &&
            point[1] is num) {
          xs.add((point[0] as num).toDouble());
          ys.add((point[1] as num).toDouble());
        }
      }
    }
  }
  if (xs.isEmpty || ys.isEmpty) return null;
  var left = xs.reduce(math.min);
  var right = xs.reduce(math.max);
  var bottom = ys.reduce(math.min);
  var top = ys.reduce(math.max);
  if ((right - left).abs() < .001) {
    left -= .5;
    right += .5;
  }
  if ((top - bottom).abs() < .001) {
    bottom -= .5;
    top += .5;
  }
  return Rect.fromLTRB(left, bottom, right, top);
}

@visibleForTesting
Map<String, dynamic>? resolveAgentPreviewVariant(
  Map<String, dynamic>? project,
  String? requestedVariantId,
) {
  if (project == null) return null;
  final variants = (project['variants'] as List? ?? const [])
      .whereType<Map>()
      .map(Map<String, dynamic>.from)
      .toList(growable: false);
  if (variants.isEmpty) return null;

  Map<String, dynamic>? findById(String? id) {
    if (id == null || id.isEmpty) return null;
    for (final variant in variants) {
      if (variant['id']?.toString() == id) return variant;
    }
    return null;
  }

  final requested = findById(requestedVariantId);
  if (requested != null) return requested;
  final selected = findById(project['selected_variant_id']?.toString());
  if (selected != null) return selected;
  final designBase = findById(project['design_base_variant_id']?.toString());
  if (designBase != null) return designBase;
  // New projects may have one generated candidate before the user explicitly
  // selects it. The sole candidate is unambiguous and restores grouping data
  // omitted by compact chat preview responses.
  return variants.length == 1 ? variants.single : null;
}

@visibleForTesting
bool agentPreviewSelectionIsValid({
  required Map<String, dynamic>? selection,
  required String? nextVariantId,
  required Map<String, dynamic>? variant,
}) {
  if (selection == null) return false;
  final selectedIds = (selection['geometry_ids'] as List? ?? const [])
      .whereType<num>()
      .map((value) => value.toInt())
      .toSet();
  if (selectedIds.isEmpty) return false;
  final selectedVariantId = selection['variant_id']?.toString();
  if (selectedVariantId?.isNotEmpty == true &&
      nextVariantId?.isNotEmpty == true &&
      selectedVariantId != nextVariantId) {
    return false;
  }
  final authoritativeIds = (variant?['geometries'] as List? ?? const [])
      .whereType<Map>()
      .map((item) => (item['id'] as num?)?.toInt())
      .whereType<int>()
      .toSet();
  return authoritativeIds.isEmpty ||
      selectedIds.every(authoritativeIds.contains);
}

List<Map<String, dynamic>> agentVariantPreviewPaths(Object? value) {
  // Variants historically stored a bare list. Newer responses may carry the
  // path-preview contract, so unwrap its printing paths for thumbnails too.
  if (value is Map) {
    final contract = Map<String, dynamic>.from(value);
    value =
        contract['printing_paths'] ??
        contract['paths'] ??
        contract['preview_paths'];
  }
  if (value is! List) return const [];
  final result = <Map<String, dynamic>>[];
  for (final raw in value) {
    if (raw is Map && raw['points'] is List) {
      result.add({
        ...Map<String, dynamic>.from(raw),
        'namespace': raw['namespace']?.toString() ?? 'creative_variant',
        'route_type': raw['route_type']?.toString() ?? 'drawing',
      });
    } else if (raw is List) {
      result.add({
        'namespace': 'creative_variant',
        'route_type': 'drawing',
        'points': raw,
      });
    }
  }
  return result;
}

@visibleForTesting
List<Map<String, dynamic>> enrichVariantPreviewPaths(
  List<Map<String, dynamic>> paths,
  Map<String, dynamic>? variant,
) {
  if (paths.isEmpty || variant == null) return paths;

  final geometriesById = <int, Map<String, dynamic>>{};
  for (final raw in (variant['geometries'] as List? ?? const [])) {
    if (raw is! Map) continue;
    final geometry = Map<String, dynamic>.from(raw);
    final geometryId = (geometry['id'] as num?)?.toInt();
    if (geometryId != null) geometriesById[geometryId] = geometry;
  }

  final objectByGeometryId = <int, Map<String, dynamic>>{};
  for (final raw in (variant['logical_objects'] as List? ?? const [])) {
    if (raw is! Map) continue;
    final object = Map<String, dynamic>.from(raw);
    for (final rawId in (object['geometry_refs'] as List? ?? const [])) {
      final geometryId = (rawId as num?)?.toInt();
      if (geometryId != null) {
        objectByGeometryId.putIfAbsent(geometryId, () => object);
      }
    }
  }

  return paths
      .map((rawPath) {
        final path = Map<String, dynamic>.from(rawPath);
        final geometryId = (path['geometry_id'] as num?)?.toInt();
        if (geometryId == null) return path;
        final geometry = geometriesById[geometryId];
        final object = objectByGeometryId[geometryId];

        final templateInstance =
            (path['template_instance'] as num?)?.toInt() ??
            (geometry?['template_instance'] as num?)?.toInt();
        if (templateInstance != null && templateInstance > 0) {
          path['template_instance'] = templateInstance;
        }
        final templateType =
            path['template_type']?.toString().trim() ??
            geometry?['template_type']?.toString().trim() ??
            '';
        if (templateType.isNotEmpty) path['template_type'] = templateType;

        final objectId =
            path['logical_object_id']?.toString().trim() ??
            object?['object_id']?.toString().trim() ??
            '';
        if (objectId.isNotEmpty) path['logical_object_id'] = objectId;
        final label =
            path['label']?.toString().trim() ??
            object?['label']?.toString().trim() ??
            geometry?['label']?.toString().trim() ??
            '';
        if (label.isNotEmpty) path['label'] = label;
        return path;
      })
      .toList(growable: false);
}

class _VariantThumbnailPainter extends CustomPainter {
  const _VariantThumbnailPainter({
    required this.paths,
    required this.comparisonBounds,
  });

  final List<Map<String, dynamic>> paths;
  final Rect? comparisonBounds;

  @override
  void paint(Canvas canvas, Size size) {
    final background = RRect.fromRectAndRadius(
      Offset.zero & size,
      const Radius.circular(5),
    );
    canvas.drawRRect(background, Paint()..color = const Color(0xfff1f5f9));
    canvas.clipRRect(background);
    final bounds = comparisonBounds ?? _pathBounds();
    if (bounds == null) return;
    const padding = 7.0;
    final scale = math.min(
      math.max(1.0, size.width - padding * 2) / bounds.width,
      math.max(1.0, size.height - padding * 2) / bounds.height,
    );
    final contentWidth = bounds.width * scale;
    final contentHeight = bounds.height * scale;
    final left = (size.width - contentWidth) / 2;
    final top = (size.height - contentHeight) / 2;
    Offset world(num x, num y) => Offset(
      left + (x.toDouble() - bounds.left) * scale,
      top + contentHeight - (y.toDouble() - bounds.top) * scale,
    );

    for (final segment in paths) {
      final points = segment['points'] as List? ?? const [];
      if (points.length < 2) continue;
      final path = Path();
      var valid = 0;
      for (final raw in points) {
        if (raw is! List ||
            raw.length < 2 ||
            raw[0] is! num ||
            raw[1] is! num) {
          continue;
        }
        final point = world(raw[0] as num, raw[1] as num);
        valid++ == 0
            ? path.moveTo(point.dx, point.dy)
            : path.lineTo(point.dx, point.dy);
      }
      if (valid < 2) continue;
      final kind = segment['diff_kind']?.toString();
      final color = switch (kind) {
        'modified' || 'modified_before' => const Color(0xfff59e0b),
        'added' => const Color(0xff16a34a),
        'removed' => const Color(0xffdc2626),
        'unchanged' => const Color(0xff94a3b8),
        _ => const Color(0xff2563eb),
      };
      canvas.drawPath(
        path,
        Paint()
          ..color = color
          ..style = PaintingStyle.stroke
          ..strokeWidth = kind == 'unchanged' ? 1.35 : 2.1
          ..strokeCap = StrokeCap.round
          ..strokeJoin = StrokeJoin.round,
      );
    }
    canvas.drawRRect(
      background.deflate(.5),
      Paint()
        ..color = const Color(0xffcbd5e1)
        ..style = PaintingStyle.stroke,
    );
  }

  Rect? _pathBounds() {
    final xs = <double>[];
    final ys = <double>[];
    for (final segment in paths) {
      for (final point in segment['points'] as List? ?? const []) {
        if (point is List &&
            point.length >= 2 &&
            point[0] is num &&
            point[1] is num) {
          xs.add((point[0] as num).toDouble());
          ys.add((point[1] as num).toDouble());
        }
      }
    }
    if (xs.isEmpty) return null;
    var left = xs.reduce(math.min);
    var right = xs.reduce(math.max);
    var bottom = ys.reduce(math.min);
    var top = ys.reduce(math.max);
    if ((right - left).abs() < .001) {
      left -= .5;
      right += .5;
    }
    if ((top - bottom).abs() < .001) {
      bottom -= .5;
      top += .5;
    }
    return Rect.fromLTRB(left, bottom, right, top);
  }

  @override
  bool shouldRepaint(covariant _VariantThumbnailPainter oldDelegate) =>
      oldDelegate.paths != paths ||
      oldDelegate.comparisonBounds != comparisonBounds;
}

class _VariantDiffDialog extends StatelessWidget {
  const _VariantDiffDialog({
    required this.variantName,
    required this.sourcePaths,
    required this.diffPaths,
    required this.diff,
    required this.revision,
    required this.showingDiff,
    required this.onModeChanged,
  });

  final String variantName;
  final List<Map<String, dynamic>> sourcePaths;
  final List<Map<String, dynamic>> diffPaths;
  final Map<String, dynamic> diff;
  final Map<String, dynamic> revision;
  final bool showingDiff;
  final ValueChanged<bool> onModeChanged;

  int _count(String key) {
    final counts = diff['counts'];
    if (counts is Map && counts[key] is num) {
      return (counts[key] as num).toInt();
    }
    return 0;
  }

  @override
  Widget build(BuildContext context) {
    final paths = showingDiff ? diffPaths : sourcePaths;
    final before = revision['before_snapshot'] is Map
        ? Map<String, dynamic>.from(revision['before_snapshot'] as Map)
        : const <String, dynamic>{};
    final after = revision['after_snapshot'] is Map
        ? Map<String, dynamic>.from(revision['after_snapshot'] as Map)
        : const <String, dynamic>{};
    final validation = revision['validation'] is Map
        ? Map<String, dynamic>.from(revision['validation'] as Map)
        : const <String, dynamic>{};
    final afterValidation = validation['after'] is Map
        ? Map<String, dynamic>.from(validation['after'] as Map)
        : const <String, dynamic>{};
    final rollback = revision['rollback'] is Map
        ? Map<String, dynamic>.from(revision['rollback'] as Map)
        : const <String, dynamic>{};
    final pathImpact =
        revision['diff'] is Map &&
            (revision['diff'] as Map)['path_impact'] is Map
        ? Map<String, dynamic>.from(
            (revision['diff'] as Map)['path_impact'] as Map,
          )
        : const <String, dynamic>{};
    return AlertDialog(
      title: Text('$variantName · 图纸差异'),
      content: SizedBox(
        width: 520,
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            SegmentedButton<bool>(
              segments: const [
                ButtonSegment<bool>(value: true, label: Text('差异叠加')),
                ButtonSegment<bool>(value: false, label: Text('原图')),
              ],
              selected: {showingDiff},
              onSelectionChanged: (selected) {
                if (selected.isNotEmpty) onModeChanged(selected.first);
              },
            ),
            const SizedBox(height: 10),
            SizedBox(
              height: 250,
              width: double.infinity,
              child: paths.isEmpty
                  ? const Center(child: Text('暂无可显示的几何路径'))
                  : CustomPaint(
                      painter: _MapPainter(
                        lineRunning: false,
                        gridMap: const {},
                        plannedPaths: paths,
                        robotPose: const {},
                        poseTrace: const [],
                        showDrawing: true,
                        showPlan: true,
                        showTrace: false,
                        showRobot: false,
                      ),
                    ),
            ),
            if (showingDiff) ...[
              const SizedBox(height: 8),
              Wrap(
                spacing: 10,
                runSpacing: 5,
                children: [
                  _DiffLegend(
                    color: const Color(0xff2563eb),
                    label: '新增 ${_count('added')}',
                  ),
                  _DiffLegend(
                    color: const Color(0xffdc2626),
                    label: '删除 ${_count('removed')}',
                  ),
                  _DiffLegend(
                    color: const Color(0xffd97706),
                    label: '修改 ${_count('modified')}',
                  ),
                  _DiffLegend(
                    color: const Color(0xff94a3b8),
                    label: '未变化 ${_count('unchanged')}',
                  ),
                ],
              ),
            ],
            if (revision.isNotEmpty) ...[
              const SizedBox(height: 10),
              const Divider(height: 1),
              const SizedBox(height: 8),
              Wrap(
                spacing: 12,
                runSpacing: 5,
                children: [
                  Text(
                    revision['status'] == 'verified' ? '修改前后已验证' : '修改验证未通过',
                    style: TextStyle(
                      fontSize: 12,
                      fontWeight: FontWeight.w600,
                      color: revision['status'] == 'verified'
                          ? const Color(0xff15803d)
                          : const Color(0xffdc2626),
                    ),
                  ),
                  Text(
                    afterValidation['ok'] == true ? '图纸校验通过' : '图纸校验未通过',
                    style: const TextStyle(fontSize: 12),
                  ),
                  if (pathImpact['requires_replan'] == true)
                    const Text(
                      '喷印路径需要重新规划',
                      style: TextStyle(fontSize: 12, color: Color(0xffb45309)),
                    ),
                  if (rollback['available'] == true)
                    const Text('可回滚到上一候选', style: TextStyle(fontSize: 12)),
                ],
              ),
              if (before['snapshot_id'] != null || after['snapshot_id'] != null)
                Padding(
                  padding: const EdgeInsets.only(top: 5),
                  child: Text(
                    '快照 ${before['snapshot_id'] ?? '-'} → ${after['snapshot_id'] ?? '-'}',
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: const TextStyle(
                      fontSize: 11,
                      color: Color(0xff64748b),
                    ),
                  ),
                ),
            ],
          ],
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(context),
          child: const Text('关闭'),
        ),
      ],
    );
  }
}

class _DiffLegend extends StatelessWidget {
  const _DiffLegend({required this.color, required this.label});

  final Color color;
  final String label;

  @override
  Widget build(BuildContext context) => Row(
    mainAxisSize: MainAxisSize.min,
    children: [
      Container(width: 18, height: 4, color: color),
      const SizedBox(width: 4),
      Text(label, style: const TextStyle(fontSize: 12)),
    ],
  );
}

class _AgentAuditPage extends StatefulWidget {
  const _AgentAuditPage({required this.device, required this.previewMode});

  final RoverDevice device;
  final bool previewMode;

  @override
  State<_AgentAuditPage> createState() => _AgentAuditPageState();
}

class _AgentAuditPageState extends State<_AgentAuditPage> {
  bool loading = true;
  Map<String, dynamic> status = const {};
  Map<String, dynamic> policy = const {};
  Map<String, dynamic> faults = const {};
  List<Map<String, dynamic>> audits = const [];
  List<Map<String, dynamic>> tasks = const [];
  List<Map<String, dynamic>> cases = const [];
  List<Map<String, dynamic>> savedDiagnostics = const [];
  final List<String> sourceErrors = [];
  String auditFilter = 'all';

  @override
  void initState() {
    super.initState();
    _load();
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

  Future<Map<String, dynamic>> _safeGet(String label, String path) async {
    try {
      return await _get(path);
    } catch (error) {
      sourceErrors.add('$label：$error');
      return const {};
    }
  }

  static List<Map<String, dynamic>> _items(Object? value, String key) {
    if (value is! Map || value[key] is! List) return const [];
    return (value[key] as List)
        .whereType<Map>()
        .map(Map<String, dynamic>.from)
        .toList();
  }

  Future<void> _load() async {
    setState(() {
      loading = true;
      sourceErrors.clear();
    });
    final stored = await FaultRecordPreferences.load();
    if (widget.previewMode) {
      if (!mounted) return;
      setState(() {
        savedDiagnostics = stored;
        loading = false;
        sourceErrors.add('布局预览模式不会读取小车 AI 审计接口');
      });
      return;
    }
    final responses = await Future.wait([
      _safeGet('Agent 状态', '/api/agent/status'),
      _safeGet('策略评测', '/api/agent/evaluation'),
      _safeGet('故障评测', '/api/agent/fault-evaluation'),
      _safeGet('工具审计', '/api/agent/audit?limit=100'),
      _safeGet('任务验证', '/api/agent/tasks?limit=50'),
      _safeGet('AI 案例', '/api/agent/cases?limit=50'),
    ]);
    if (!mounted) return;
    setState(() {
      status = responses[0];
      policy = responses[1];
      faults = responses[2];
      audits = extractAgentAuditEvents(responses[3]);
      tasks = _items(responses[4], 'tasks');
      cases = _items(responses[5], 'cases');
      savedDiagnostics = stored;
      loading = false;
    });
  }

  @override
  Widget build(BuildContext context) => DefaultTabController(
    length: 3,
    child: Scaffold(
      appBar: AppBar(
        title: const Text('AI 审计与诊断'),
        actions: [
          IconButton(
            tooltip: '刷新审计数据',
            onPressed: loading ? null : _load,
            icon: const Icon(Icons.refresh_rounded),
          ),
        ],
        bottom: const TabBar(
          tabs: [
            Tab(icon: Icon(Icons.health_and_safety_outlined), text: '状态与诊断'),
            Tab(icon: Icon(Icons.receipt_long_outlined), text: '工具审计'),
            Tab(icon: Icon(Icons.fact_check_outlined), text: '验证与案例'),
          ],
        ),
      ),
      body: Stack(
        children: [
          TabBarView(
            children: [
              _buildOverview(),
              _buildAuditLog(),
              _buildVerification(),
            ],
          ),
          if (loading) const LinearProgressIndicator(minHeight: 2),
        ],
      ),
    ),
  );

  Widget _buildOverview() {
    final checks = _items(faults, 'checks');
    final latest = savedDiagnostics.isEmpty ? null : savedDiagnostics.first;
    final diagnosis = latest?['diagnosis'] is Map
        ? Map<String, dynamic>.from(latest!['diagnosis'] as Map)
        : const <String, dynamic>{};
    final comparison = diagnosis['comparison'] is Map
        ? Map<String, dynamic>.from(diagnosis['comparison'] as Map)
        : const <String, dynamic>{};
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        if (sourceErrors.isNotEmpty) _sourceErrorBanner(),
        _AuditSection(
          title: 'Agent 运行状态',
          child: Wrap(
            spacing: 24,
            runSpacing: 10,
            children: [
              _SummaryItem(
                Icons.cloud_done_outlined,
                'API 配置',
                status['configured'] == true ? '已配置' : '未配置',
              ),
              _SummaryItem(
                Icons.psychology_outlined,
                '提供方',
                status['provider']?.toString() ?? '未获取',
              ),
              _SummaryItem(
                Icons.model_training_outlined,
                '基础模型',
                status['base_model']?.toString() ??
                    status['model']?.toString() ??
                    '未获取',
              ),
              _SummaryItem(
                Icons.rule_rounded,
                '策略评测',
                policy.isEmpty
                    ? '未获取'
                    : '${policy['passed'] ?? 0}/${policy['total'] ?? 0} 通过',
              ),
            ],
          ),
        ),
        _AuditSection(
          title: '实时只读故障评测',
          child: checks.isEmpty
              ? const Text(
                  '未获取故障评测结果',
                  style: TextStyle(color: Color(0xff64748b)),
                )
              : Column(
                  children: [
                    for (final check in checks)
                      _AuditStatusLine(
                        label:
                            check['label']?.toString() ??
                            check['code']?.toString() ??
                            '检查项',
                        detail: check['detail']?.toString() ?? '',
                        ok: check['ok'] == true,
                        warning: check['severity'] == 'warning',
                      ),
                  ],
                ),
        ),
        _AuditSection(
          title: '最近保存的 AI 诊断快照',
          child: latest == null
              ? const Text(
                  '尚未保存 AI 诊断记录',
                  style: TextStyle(color: Color(0xff64748b)),
                )
              : Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(
                      _auditTime(latest['observed_at']),
                      style: const TextStyle(fontWeight: FontWeight.w700),
                    ),
                    const SizedBox(height: 5),
                    Text(_auditApiAnalysis(diagnosis['api_analysis'])),
                    if (comparison.isNotEmpty) ...[
                      const SizedBox(height: 8),
                      _DiagnosisVerdict(comparison: comparison),
                    ],
                  ],
                ),
        ),
      ],
    );
  }

  Widget _buildAuditLog() {
    final filtered = audits.where((item) {
      if (auditFilter == 'failed') return item['ok'] != true;
      if (auditFilter == 'blocked') {
        return item['event']?.toString().contains('blocked') == true;
      }
      return true;
    }).toList();
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        if (sourceErrors.isNotEmpty) _sourceErrorBanner(),
        Align(
          alignment: Alignment.centerLeft,
          child: SegmentedButton<String>(
            showSelectedIcon: false,
            segments: const [
              ButtonSegment(value: 'all', label: Text('全部')),
              ButtonSegment(value: 'failed', label: Text('失败')),
              ButtonSegment(value: 'blocked', label: Text('风险拦截')),
            ],
            selected: {auditFilter},
            onSelectionChanged: (value) =>
                setState(() => auditFilter = value.first),
          ),
        ),
        const SizedBox(height: 12),
        if (filtered.isEmpty)
          const _AuditEmpty(
            icon: Icons.receipt_long_outlined,
            text: '没有符合条件的工具审计记录',
          )
        else
          for (final event in filtered) _AuditEventTile(event: event),
      ],
    );
  }

  Widget _buildVerification() {
    final failedCases = cases.where((item) => item['ok'] != true).toList();
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        if (sourceErrors.isNotEmpty) _sourceErrorBanner(),
        _AuditSection(
          title: '工具执行验证',
          child: tasks.isEmpty
              ? const _AuditEmpty(
                  icon: Icons.pending_actions_outlined,
                  text: '暂无 Agent 任务验证记录',
                )
              : Column(
                  children: [
                    for (final task in tasks)
                      _AgentVerificationTile(task: task),
                  ],
                ),
        ),
        _AuditSection(
          title: 'AI 失败案例',
          child: failedCases.isEmpty
              ? const _AuditEmpty(
                  icon: Icons.check_circle_outline_rounded,
                  text: '当前没有保存的失败案例',
                )
              : Column(
                  children: [
                    for (final item in failedCases) _AgentCaseTile(item: item),
                  ],
                ),
        ),
      ],
    );
  }

  Widget _sourceErrorBanner() => Container(
    margin: const EdgeInsets.only(bottom: 12),
    padding: const EdgeInsets.all(10),
    decoration: BoxDecoration(
      color: const Color(0xfffffbeb),
      border: Border.all(color: const Color(0xfffde68a)),
      borderRadius: BorderRadius.circular(7),
    ),
    child: Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        const Icon(
          Icons.sync_problem_rounded,
          color: Color(0xffb45309),
          size: 19,
        ),
        const SizedBox(width: 8),
        Expanded(
          child: Text(
            '部分数据源不可用，其他审计内容仍可查看：${sourceErrors.join('；')}',
            style: const TextStyle(fontSize: 12),
          ),
        ),
      ],
    ),
  );
}

class _AuditSection extends StatelessWidget {
  const _AuditSection({required this.title, required this.child});
  final String title;
  final Widget child;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.only(bottom: 18),
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(
          title,
          style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w800),
        ),
        const SizedBox(height: 8),
        child,
        const SizedBox(height: 10),
        const Divider(),
      ],
    ),
  );
}

class _AuditStatusLine extends StatelessWidget {
  const _AuditStatusLine({
    required this.label,
    required this.detail,
    required this.ok,
    required this.warning,
  });
  final String label, detail;
  final bool ok, warning;

  @override
  Widget build(BuildContext context) {
    final color = ok
        ? const Color(0xff16a66a)
        : warning
        ? const Color(0xffb45309)
        : const Color(0xffdc2626);
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 5),
      child: Row(
        children: [
          Icon(
            ok
                ? Icons.check_circle_outline_rounded
                : Icons.error_outline_rounded,
            size: 18,
            color: color,
          ),
          const SizedBox(width: 8),
          SizedBox(
            width: 100,
            child: Text(
              label,
              style: const TextStyle(fontWeight: FontWeight.w700),
            ),
          ),
          Expanded(
            child: Text(
              detail,
              style: const TextStyle(fontSize: 12, color: Color(0xff64748b)),
            ),
          ),
        ],
      ),
    );
  }
}

class _AuditEventTile extends StatelessWidget {
  const _AuditEventTile({required this.event});
  final Map<String, dynamic> event;

  @override
  Widget build(BuildContext context) {
    final blocked = event['event']?.toString().contains('blocked') == true;
    final ok = event['ok'] == true;
    final arguments = event['arguments'];
    return ExpansionTile(
      tilePadding: EdgeInsets.zero,
      leading: Icon(
        blocked
            ? Icons.gpp_bad_outlined
            : ok
            ? Icons.check_circle_outline_rounded
            : Icons.error_outline_rounded,
        color: blocked || !ok
            ? const Color(0xffdc2626)
            : const Color(0xff16a66a),
      ),
      title: Text(event['tool']?.toString() ?? '未知工具'),
      subtitle: Text(
        '${_auditEventLabel(event['event'])} · ${_auditTime(event['at'])}',
      ),
      children: [
        Align(
          alignment: Alignment.centerLeft,
          child: Padding(
            padding: const EdgeInsets.only(left: 48, right: 8, bottom: 10),
            child: SelectableText(
              '${event['message']?.toString().isNotEmpty == true ? event['message'] : '无补充说明'}\n参数：${const JsonEncoder.withIndent('  ').convert(arguments ?? const {})}',
              style: const TextStyle(fontSize: 12),
            ),
          ),
        ),
      ],
    );
  }
}

class _AgentVerificationTile extends StatelessWidget {
  const _AgentVerificationTile({required this.task});
  final Map<String, dynamic> task;

  @override
  Widget build(BuildContext context) {
    final result = task['result'] is Map
        ? Map<String, dynamic>.from(task['result'] as Map)
        : const <String, dynamic>{};
    final verification = result['verification'] is Map
        ? Map<String, dynamic>.from(result['verification'] as Map)
        : const <String, dynamic>{};
    final evidence = verification['evidence'] is List
        ? (verification['evidence'] as List)
              .map((item) => item.toString())
              .join('；')
        : '没有遥测验证证据';
    final state = task['state']?.toString() ?? 'unknown';
    final ok = state == 'completed';
    return ListTile(
      contentPadding: EdgeInsets.zero,
      leading: Icon(
        ok ? Icons.verified_outlined : Icons.pending_actions_outlined,
        color: ok ? const Color(0xff16a66a) : const Color(0xffb45309),
      ),
      title: Text(task['tool']?.toString() ?? 'Agent 任务'),
      subtitle: Text(
        '$state · $evidence',
        maxLines: 3,
        overflow: TextOverflow.ellipsis,
      ),
      trailing: Text(
        _auditTime(task['updated_at']),
        style: const TextStyle(fontSize: 11, color: Color(0xff64748b)),
      ),
    );
  }
}

class _AgentCaseTile extends StatelessWidget {
  const _AgentCaseTile({required this.item});
  final Map<String, dynamic> item;

  @override
  Widget build(BuildContext context) => ExpansionTile(
    tilePadding: EdgeInsets.zero,
    leading: const Icon(Icons.error_outline_rounded, color: Color(0xffdc2626)),
    title: Text(item['tool']?.toString() ?? '未知工具'),
    subtitle: Text(
      '${item['category'] ?? '未分类'} · ${_auditTime(item['created_at'])}',
    ),
    children: [
      Align(
        alignment: Alignment.centerLeft,
        child: Padding(
          padding: const EdgeInsets.only(left: 48, right: 8, bottom: 10),
          child: SelectableText(
            const JsonEncoder.withIndent('  ')
                .convert(item['result'] ?? const {}),
            style: const TextStyle(fontSize: 12),
          ),
        ),
      ),
    ],
  );
}

class _AuditEmpty extends StatelessWidget {
  const _AuditEmpty({required this.icon, required this.text});
  final IconData icon;
  final String text;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.symmetric(vertical: 20),
    child: Row(
      mainAxisAlignment: MainAxisAlignment.center,
      children: [
        Icon(icon, color: const Color(0xff94a3b8)),
        const SizedBox(width: 8),
        Text(text, style: const TextStyle(color: Color(0xff64748b))),
      ],
    ),
  );
}

String _auditEventLabel(Object? event) => switch (event?.toString()) {
  'safe_tool_executed' => '已执行并记录',
  'safe_tool_blocked' => '安全策略拦截',
  'mode_policy_blocked' => '模式权限拦截',
  _ => event?.toString() ?? '未知事件',
};

String _auditTime(Object? value) {
  final time = DateTime.tryParse(value?.toString() ?? '')?.toLocal();
  if (time == null) return '时间未知';
  return '${time.month}/${time.day} ${time.hour.toString().padLeft(2, '0')}:${time.minute.toString().padLeft(2, '0')}';
}

String _auditApiAnalysis(Object? value) {
  if (value is String && value.trim().isNotEmpty) return value.trim();
  if (value is Map) {
    for (final key in const ['message', 'reply', 'content', 'analysis']) {
      final text = value[key]?.toString().trim();
      if (text != null && text.isNotEmpty) return text;
    }
  }
  return '该快照没有可展示的 API 分析说明。';
}

class _SelectableAgentPreview extends StatelessWidget {
  const _SelectableAgentPreview({
    required this.paths,
    required this.selectedGeometryIds,
    this.onTapPath,
  });

  final List<Map<String, dynamic>> paths;
  final Set<int> selectedGeometryIds;
  final ValueChanged<Map<String, dynamic>>? onTapPath;

  @override
  Widget build(BuildContext context) {
    return LayoutBuilder(
      builder: (context, constraints) {
        final size = Size(constraints.maxWidth, constraints.maxHeight);
        return GestureDetector(
          behavior: HitTestBehavior.opaque,
          onTapUp: onTapPath == null
              ? null
              : (details) {
                  final hit = _agentPreviewHitTest(
                    paths,
                    details.localPosition,
                    size,
                  );
                  if (hit != null) onTapPath!(hit);
                },
          child: CustomPaint(
            painter: _MapPainter(
              lineRunning: false,
              gridMap: const {},
              plannedPaths: paths,
              robotPose: const {},
              poseTrace: const [],
              showDrawing: true,
              showPlan: true,
              showTrace: false,
              showRobot: false,
              selectedGeometryIds: selectedGeometryIds,
            ),
            child: const SizedBox.expand(),
          ),
        );
      },
    );
  }
}

Offset? _agentPreviewWorldToScreen(
  num x,
  num y,
  List<Map<String, dynamic>> paths,
  Size size,
) {
  final xs = <double>[];
  final ys = <double>[];
  for (final segment in paths) {
    for (final raw in segment['points'] as List? ?? const []) {
      if (raw is List && raw.length >= 2 && raw[0] is num && raw[1] is num) {
        xs.add((raw[0] as num).toDouble());
        ys.add((raw[1] as num).toDouble());
      }
    }
  }
  if (xs.isEmpty || ys.isEmpty) return null;
  var minX = xs.reduce(math.min);
  var maxX = xs.reduce(math.max);
  var minY = ys.reduce(math.min);
  var maxY = ys.reduce(math.max);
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
  var worldWidth = maxX - minX;
  var worldHeight = maxY - minY;
  final viewportWidth = math.max(1.0, size.width - margin * 2);
  final viewportHeight = math.max(1.0, size.height - margin * 2);
  final viewportAspect = viewportWidth / viewportHeight;
  final worldAspect = worldWidth / worldHeight;
  if (worldAspect < viewportAspect) {
    final extra = (worldHeight * viewportAspect - worldWidth) / 2;
    minX -= extra;
    maxX += extra;
    worldWidth = maxX - minX;
  } else if (worldAspect > viewportAspect) {
    final extra = (worldWidth / viewportAspect - worldHeight) / 2;
    minY -= extra;
    maxY += extra;
    worldHeight = maxY - minY;
  }
  final scale = math.min(
    viewportWidth / worldWidth,
    viewportHeight / worldHeight,
  );
  return Offset(
    margin + ((x.toDouble() - minX) * scale),
    margin + viewportHeight - ((y.toDouble() - minY) * scale),
  );
}

Map<String, dynamic>? _agentPreviewHitTest(
  List<Map<String, dynamic>> paths,
  Offset position,
  Size size,
) {
  var bestDistance = 18.0;
  Map<String, dynamic>? best;
  for (final segment in paths) {
    if ((segment['geometry_id'] as num?)?.toInt() == null) continue;
    final points = segment['points'] as List? ?? const [];
    final screen = <Offset>[];
    for (final raw in points) {
      if (raw is! List || raw.length < 2 || raw[0] is! num || raw[1] is! num) {
        continue;
      }
      final mapped = _agentPreviewWorldToScreen(
        raw[0] as num,
        raw[1] as num,
        paths,
        size,
      );
      if (mapped != null) screen.add(mapped);
    }
    for (var index = 1; index < screen.length; index++) {
      final a = screen[index - 1];
      final b = screen[index];
      final delta = b - a;
      final t = delta.distanceSquared == 0
          ? 0.0
          : ((position - a).dx * delta.dx + (position - a).dy * delta.dy) /
                delta.distanceSquared;
      final projected = a + delta * t.clamp(0.0, 1.0);
      final distance = (position - projected).distance;
      if (distance < bestDistance) {
        bestDistance = distance;
        best = segment;
      }
    }
  }
  return best;
}

@visibleForTesting
int? agentPreviewHitGeometryId(
  List<Map<String, dynamic>> paths,
  Offset position,
  Size size,
) => (_agentPreviewHitTest(paths, position, size)?['geometry_id'] as num?)
    ?.toInt();

class _AgentBubble extends StatelessWidget {
  const _AgentBubble({
    required this.item,
    this.selectedGeometryIds = const {},
    this.onPreviewGeometryTap,
    this.onCopy,
    this.onQuote,
    this.onRegenerate,
    this.onOpenDrawing,
    this.onConfirm,
    this.onTargetChoice,
  });

  final _AgentChatItem item;
  final Set<int> selectedGeometryIds;
  final ValueChanged<Map<String, dynamic>>? onPreviewGeometryTap;
  final VoidCallback? onCopy;
  final VoidCallback? onQuote;
  final VoidCallback? onRegenerate;
  final ValueChanged<String?>? onOpenDrawing;
  final ValueChanged<bool>? onConfirm;
  final ValueChanged<Map<String, dynamic>>? onTargetChoice;

  @override
  Widget build(BuildContext context) {
    final user = item.role == 'user';
    final displayContent = user
        ? item.content
        : _friendlyAgentContent(item.content);
    final color = item.isError
        ? const Color(0xfffff1f2)
        : user
        ? const Color(0xff176b52)
        : Colors.white;
    final pendingReady = item.pendingAction == null
        ? true
        : agentPendingActionReady(item.pendingAction!);
    final hasDiffPreview = item.previewPaths.any(
      (path) => (path['diff_kind']?.toString() ?? '').isNotEmpty,
    );
    final hasMotionPreview = agentPreviewContainsMotionPath(item.previewPaths);
    return Align(
      alignment: user ? Alignment.centerRight : Alignment.centerLeft,
      child: Container(
        constraints: const BoxConstraints(maxWidth: 620),
        margin: EdgeInsets.only(
          left: user ? 44 : 0,
          right: user ? 0 : 22,
          bottom: 18,
        ),
        padding: const EdgeInsets.symmetric(horizontal: 15, vertical: 12),
        decoration: BoxDecoration(
          color: color,
          border: item.isError
              ? Border.all(color: const Color(0xfffecaca))
              : user
              ? null
              : Border.all(color: const Color(0xffe2e8f0)),
          borderRadius: BorderRadius.only(
            topLeft: const Radius.circular(16),
            topRight: const Radius.circular(16),
            bottomLeft: Radius.circular(user ? 16 : 5),
            bottomRight: Radius.circular(user ? 5 : 16),
          ),
          boxShadow: user || item.isError
              ? const []
              : const [
                  BoxShadow(
                    color: Color(0x0a0f172a),
                    blurRadius: 8,
                    offset: Offset(0, 2),
                  ),
                ],
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                if (!user) ...[
                  Container(
                    width: 26,
                    height: 26,
                    decoration: BoxDecoration(
                      color: const Color(0xffe8f5ef),
                      borderRadius: BorderRadius.circular(8),
                    ),
                    child: const Icon(
                      Icons.auto_awesome_rounded,
                      size: 15,
                      color: Color(0xff176b52),
                    ),
                  ),
                  const SizedBox(width: 7),
                  const Text(
                    'Dashes AI',
                    style: TextStyle(
                      fontSize: 12,
                      fontWeight: FontWeight.w700,
                      color: Color(0xff475569),
                    ),
                  ),
                ],
              ],
            ),
            const SizedBox(height: 6),
            if (item.attachments.isNotEmpty) ...[
              Wrap(
                spacing: 6,
                runSpacing: 6,
                children: [
                  for (final attachment in item.attachments)
                    ActionChip(
                      avatar: Icon(
                        attachment.kind == 'cad'
                            ? Icons.architecture_outlined
                            : Icons.image_outlined,
                        size: 16,
                      ),
                      label: Text(
                        attachment.displayName,
                        overflow: TextOverflow.ellipsis,
                      ),
                      onPressed:
                          attachment.kind == 'cad' && onOpenDrawing != null
                          ? () => onOpenDrawing!(attachment.fileName)
                          : null,
                    ),
                ],
              ),
              const SizedBox(height: 8),
            ],
            AgentSelectableMessageText(
              displayContent,
              style: TextStyle(
                height: 1.5,
                fontSize: 15,
                color: user ? Colors.white : const Color(0xff172033),
              ),
            ),
            if (!user) ...[
              const SizedBox(height: 2),
              Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  _AgentMessageAction(
                    tooltip: '复制整段',
                    icon: Icons.copy_rounded,
                    onPressed: onCopy,
                  ),
                  _AgentMessageAction(
                    tooltip: '引用整段',
                    icon: Icons.format_quote_rounded,
                    onPressed: onQuote,
                  ),
                  if (onRegenerate != null)
                    _AgentMessageAction(
                      tooltip: '重新生成',
                      icon: Icons.refresh_rounded,
                      onPressed: onRegenerate,
                    ),
                ],
              ),
            ],
            if (item.review != null) ...[
              const SizedBox(height: 10),
              DrawingReviewSummary(review: item.review!),
            ],
            if (item.toolResults.isNotEmpty) ...[
              const SizedBox(height: 8),
              _AgentOperationStatus(results: item.toolResults),
            ],
            if (item.toolResults.any(
              (entry) => entry['edit_chain'] is Map,
            )) ...[
              const SizedBox(height: 8),
              _EditChainSteps(results: item.toolResults),
            ],
            if (!user && item.targetClarification != null) ...[
              const SizedBox(height: 10),
              _CadTargetChoices(
                clarification: item.targetClarification!,
                onSelected: onTargetChoice,
              ),
            ],
            if (item.previewPaths.isNotEmpty && !hasDiffPreview) ...[
              const SizedBox(height: 10),
              Container(
                width: double.infinity,
                height: 220,
                clipBehavior: Clip.antiAlias,
                decoration: BoxDecoration(
                  color: const Color(0xfff8fafc),
                  border: Border.all(color: const Color(0xffcbd5e1)),
                  borderRadius: BorderRadius.circular(7),
                ),
                child: _SelectableAgentPreview(
                  paths: item.previewPaths,
                  selectedGeometryIds: selectedGeometryIds,
                  onTapPath: onPreviewGeometryTap,
                ),
              ),
              const SizedBox(height: 6),
              Text(
                hasMotionPreview
                    ? '运动路径预览 · 确认后才能执行'
                    : '图纸预览 · 点击图形可选择修改目标 · 保存后仍需确认才能执行',
                style: const TextStyle(color: Color(0xff64748b), fontSize: 11),
              ),
              if (selectedGeometryIds.isNotEmpty) ...[
                const SizedBox(height: 3),
                Text(
                  '已选择 ${selectedGeometryIds.length} 个图元，下一次修改将绑定此目标',
                  style: const TextStyle(
                    color: Color(0xff15803d),
                    fontSize: 11,
                    fontWeight: FontWeight.w600,
                  ),
                ),
              ],
            ],
            if (!user &&
                item.pendingAction != null &&
                (item.pendingAction!['name']?.toString() == 'drive_robot' ||
                    item.pendingAction!['name']?.toString() ==
                        'drive_sequence')) ...[
              const SizedBox(height: 6),
              const Text(
                '这是有限时移动演示，不保证精确距离、角度或闭合图形。需要精确路线时请切换到进阶模式。',
                style: TextStyle(color: Color(0xffb45309), fontSize: 11),
              ),
            ],
            if (item.pendingAction != null) ...[
              const SizedBox(height: 12),
              if (item.pendingAction!['preflight'] is Map)
                _PreflightChecklist(
                  preflight: Map<String, dynamic>.from(
                    item.pendingAction!['preflight'] as Map,
                  ),
                ),
              if (item.pendingAction!['preflight'] is Map)
                const SizedBox(height: 8),
              Container(
                width: double.infinity,
                padding: const EdgeInsets.all(10),
                decoration: BoxDecoration(
                  color: Colors.white,
                  borderRadius: BorderRadius.circular(7),
                ),
                child: Row(
                  children: [
                    const Icon(
                      Icons.build_circle_outlined,
                      color: Color(0xfff59e0b),
                    ),
                    const SizedBox(width: 8),
                    Expanded(
                      child: Text(
                        item.pendingAction!['label']?.toString() ?? '机器人操作',
                        style: const TextStyle(fontWeight: FontWeight.w700),
                      ),
                    ),
                  ],
                ),
              ),
              const SizedBox(height: 10),
              Row(
                children: [
                  Expanded(
                    child: OutlinedButton(
                      onPressed: () => onConfirm?.call(false),
                      child: Text(
                        item.pendingAction!['name']?.toString() ==
                                    'modify_drawing' ||
                                item.pendingAction!['name']?.toString() ==
                                    'apply_cad_candidate_edit'
                            ? '放弃修改'
                            : '取消',
                      ),
                    ),
                  ),
                  const SizedBox(width: 10),
                  Expanded(
                    child: FilledButton.icon(
                      onPressed: pendingReady
                          ? () => onConfirm?.call(true)
                          : null,
                      icon: const Icon(Icons.check_rounded),
                      label: Text(
                        agentPendingActionPrimaryLabel(item.pendingAction!),
                      ),
                    ),
                  ),
                ],
              ),
            ],
          ],
        ),
      ),
    );
  }

  static String _toolVerificationStatus(Map<String, dynamic> tool) {
    final acceptance = tool['acceptance_summary'];
    if (acceptance is Map && acceptance['status'] != 'passed')
      return 'unverified';
    final verification = tool['verification'];
    if (verification is Map) {
      return verification['status']?.toString() ??
          (verification['verified'] == true ? 'success' : 'pending');
    }
    return tool['ok'] == true ? 'success' : 'failed';
  }
}

class _AgentMessageAction extends StatelessWidget {
  const _AgentMessageAction({
    required this.tooltip,
    required this.icon,
    this.onPressed,
  });

  final String tooltip;
  final IconData icon;
  final VoidCallback? onPressed;

  @override
  Widget build(BuildContext context) => IconButton(
    tooltip: tooltip,
    onPressed: onPressed,
    visualDensity: VisualDensity.compact,
    padding: const EdgeInsets.all(5),
    constraints: const BoxConstraints.tightFor(width: 30, height: 30),
    iconSize: 16,
    color: const Color(0xff64748b),
    icon: Icon(icon),
  );
}

class _CadTargetChoices extends StatelessWidget {
  const _CadTargetChoices({required this.clarification, this.onSelected});

  final Map<String, dynamic> clarification;
  final ValueChanged<Map<String, dynamic>>? onSelected;

  @override
  Widget build(BuildContext context) {
    final options = cadTargetChoiceOptions(clarification);
    if (options.isEmpty) return const SizedBox.shrink();
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.all(10),
      decoration: BoxDecoration(
        color: const Color(0xfff8fafc),
        border: Border.all(color: const Color(0xffcbd5e1)),
        borderRadius: BorderRadius.circular(7),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Row(
            children: [
              Icon(
                Icons.touch_app_outlined,
                size: 17,
                color: Color(0xff176b52),
              ),
              SizedBox(width: 6),
              Text(
                '选择修改目标',
                style: TextStyle(
                  fontSize: 12,
                  fontWeight: FontWeight.w700,
                  color: Color(0xff334155),
                ),
              ),
            ],
          ),
          const SizedBox(height: 8),
          Wrap(
            spacing: 7,
            runSpacing: 7,
            children: [
              for (final option in options)
                ActionChip(
                  avatar: const Icon(Icons.select_all_rounded, size: 16),
                  label: Text(
                    option['label']?.toString() ??
                        '图形 ${option['instance_id']}',
                  ),
                  tooltip: '选择后继续刚才的修改',
                  onPressed: onSelected == null
                      ? null
                      : () => onSelected!(option),
                ),
            ],
          ),
        ],
      ),
    );
  }
}

class _AgentOperationStatus extends StatelessWidget {
  const _AgentOperationStatus({required this.results});

  final List<Map<String, dynamic>> results;

  @override
  Widget build(BuildContext context) {
    final statuses = results.map(_AgentBubble._toolVerificationStatus).toList();
    final layoutValidationFailed = results.any((item) {
      final validation = item['layout_validation'];
      return validation is Map && validation['ok'] != true;
    });
    final status = layoutValidationFailed || statuses.contains('failed')
        ? 'failed'
        : statuses.contains('unverified')
        ? 'unverified'
        : statuses.any((item) => item != 'success')
        ? 'pending'
        : 'success';
    final onlyProjectCreation =
        results.isNotEmpty &&
        results.every(
          (item) => const {
            'parameterize_design',
            'clarify_requirements',
            'create_creative_project',
          }.contains(item['name']?.toString()),
        );
    final completedDesignVariant =
        results.isNotEmpty &&
        results.every(
          (item) =>
              item['name']?.toString() == 'add_design_variant' &&
              item['ok'] == true &&
              item['project_status']?.toString() == 'designing' &&
              (item['preview_paths'] as List?)?.isNotEmpty == true &&
              (item['layout_validation'] is! Map ||
                  (item['layout_validation'] as Map)['ok'] == true),
        );
    final title = agentOperationStatusTitle(
      results,
      status: status,
      onlyProjectCreation: onlyProjectCreation,
      completedDesignVariant: completedDesignVariant,
    );
    final failedResult = results.cast<Map<String, dynamic>?>().firstWhere(
      (item) =>
          item != null &&
          _AgentBubble._toolVerificationStatus(item) != 'success',
      orElse: () => null,
    );
    final rawDetail = failedResult?['message']?.toString().trim() ?? '';
    final detail = rawDetail.isEmpty
        ? null
        : _shortUserText(_normalizeAgentDisplayText(rawDetail));
    final color = switch (status) {
      'success' => const Color(0xff15803d),
      'failed' => const Color(0xffb91c1c),
      'unverified' => const Color(0xff64748b),
      _ => const Color(0xffb45309),
    };
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
      decoration: BoxDecoration(
        color: color.withValues(alpha: 0.08),
        border: Border.all(color: color.withValues(alpha: 0.35)),
        borderRadius: BorderRadius.circular(7),
      ),
      child: Row(
        children: [
          Icon(
            status == 'success'
                ? Icons.check_circle_outline_rounded
                : status == 'failed'
                ? Icons.error_outline_rounded
                : Icons.hourglass_top_rounded,
            size: 18,
            color: color,
          ),
          const SizedBox(width: 8),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  results.length > 1 ? '$title（${results.length} 项）' : title,
                  style: TextStyle(fontWeight: FontWeight.w700, color: color),
                ),
                if (detail != null && status != 'success')
                  Text(
                    detail,
                    style: const TextStyle(
                      fontSize: 11,
                      color: Color(0xff475569),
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

class _EditChainSteps extends StatelessWidget {
  const _EditChainSteps({required this.results});

  final List<Map<String, dynamic>> results;

  static const _operationLabels = <String, String>{
    'translate': '平移',
    'rotate': '旋转',
    'scale': '缩放',
    'resize': '尺寸调整',
    'align': '对齐',
  };

  @override
  Widget build(BuildContext context) {
    final chainResult = results.cast<Map<String, dynamic>?>().firstWhere(
      (item) => item != null && item['edit_chain'] is Map,
      orElse: () => null,
    );
    if (chainResult == null) return const SizedBox.shrink();
    final chain = Map<String, dynamic>.from(chainResult['edit_chain'] as Map);
    final rawSteps = (chain['steps'] as List? ?? const [])
        .whereType<Map>()
        .map(Map<String, dynamic>.from)
        .toList(growable: false);
    final replay = (chainResult['chain_replay'] as List? ?? const [])
        .whereType<Map>()
        .map(Map<String, dynamic>.from)
        .toList(growable: false);
    final replayByStep = <int, Map<String, dynamic>>{
      for (final entry in replay)
        if ((entry['step'] as num?)?.toInt() != null)
          (entry['step'] as num).toInt(): entry,
    };
    final rows = <Widget>[];
    for (var index = 0; index < rawSteps.length; index++) {
      final step = rawSteps[index];
      final stepNumber = index + 1;
      final replayStep = replayByStep[stepNumber];
      final operation = step['operation']?.toString() ?? '';
      final operationLabel = _operationLabels[operation] ?? '修改';
      final target = step['target'] is Map
          ? Map<String, dynamic>.from(step['target'] as Map)
          : const <String, dynamic>{};
      final targetIds = (target['instance_ids'] as List? ?? const [])
          .whereType<num>()
          .map((value) => value.toInt())
          .toList(growable: false);
      final targetText = targetIds.isEmpty
          ? ''
          : '目标：第 ${targetIds.join('、')} 个图形';
      final verified = replayStep?['verification']?['verified'] == true;
      final modifiedIds =
          (replayStep?['modified_geometry_ids'] as List? ?? const [])
              .whereType<num>()
              .map((value) => value.toInt())
              .toList(growable: false);
      final countText = modifiedIds.isEmpty
          ? ''
          : '修改 ${modifiedIds.length} 图元';
      final risk = replayStep?['verification']?['risk_level']?.toString() ?? '';
      rows.add(
        Padding(
          padding: const EdgeInsets.symmetric(vertical: 3),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Icon(
                verified ? Icons.check_circle_rounded : Icons.error_rounded,
                size: 16,
                color: verified
                    ? const Color(0xff15803d)
                    : const Color(0xffb91c1c),
              ),
              const SizedBox(width: 6),
              Expanded(
                child: Text(
                  [
                    '第 $stepNumber 步 $operationLabel',
                    if (targetText.isNotEmpty) targetText,
                    if (countText.isNotEmpty) countText,
                    verified ? '验证通过' : '验证未通过',
                    if (risk.isNotEmpty && verified) '风险 $risk',
                  ].join(' · '),
                  style: const TextStyle(fontSize: 12, height: 1.4),
                ),
              ),
            ],
          ),
        ),
      );
    }
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 8),
      decoration: BoxDecoration(
        color: const Color(0xfff0fdf4),
        border: Border.all(color: const Color(0xffbbf7d0)),
        borderRadius: BorderRadius.circular(7),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            '分步执行（${rawSteps.length} 步 · 原子提交）',
            style: const TextStyle(
              fontWeight: FontWeight.w700,
              fontSize: 12,
              color: Color(0xff166534),
            ),
          ),
          const SizedBox(height: 4),
          ...rows,
        ],
      ),
    );
  }
}

@visibleForTesting
Map<String, Object> projectRequirementDetails(Map<String, dynamic> project) {
  final requirements = project['requirements'] is Map
      ? Map<String, dynamic>.from(project['requirements'] as Map)
      : const <String, dynamic>{};
  final dimensions = requirements['dimensions'] is Map
      ? Map<String, dynamic>.from(requirements['dimensions'] as Map)
      : const <String, dynamic>{};
  final prompt = _shortUserText(
    project['original_prompt']?.toString().trim().isNotEmpty == true
        ? project['original_prompt'].toString()
        : project['name']?.toString() ?? '需求尚待补充',
    maxLength: 120,
  );
  final tags = <String>[];
  final components = (requirements['template_components'] as List? ?? const [])
      .whereType<Map>()
      .map(Map<String, dynamic>.from)
      .toList(growable: false);
  final shape =
      requirements['shape'] ??
      requirements['template'] ??
      requirements['drawing_type'];
  if (components.isNotEmpty) {
    for (final component in components) {
      final label = component['label']?.toString().trim().isNotEmpty == true
          ? component['label'].toString().trim()
          : _projectRequirementValueLabel(component['template']?.toString());
      final count = (component['quantity'] as num?)?.toInt() ?? 1;
      final componentDimensions = component['dimensions'] is Map
          ? Map<String, dynamic>.from(component['dimensions'] as Map)
          : const <String, dynamic>{};
      final componentWidth = componentDimensions['width_m'];
      final componentHeight = componentDimensions['height_m'];
      final componentRadius = componentDimensions['radius_m'];
      var size = '';
      if (componentWidth is num && componentHeight is num) {
        size =
            '${_compactNumber(componentWidth)} × ${_compactNumber(componentHeight)} 米';
      } else if (componentRadius is num) {
        size = '半径 ${_compactNumber(componentRadius)} 米';
      }
      if (label != null) {
        tags.add(
          '$label ${count.clamp(1, 50)}个${size.isEmpty ? '' : ' · $size'}',
        );
      }
    }
    if (requirements['arrangement'] == null &&
        components.any((item) => item['placement_inferred'] == true)) {
      tags.add('按提及顺序并排');
    }
  } else {
    final shapeLabel = _projectRequirementValueLabel(shape?.toString());
    if (shapeLabel != null) tags.add(shapeLabel);

    final quantity = (requirements['quantity'] as num?)?.toInt();
    if (quantity != null && quantity > 0) tags.add('$quantity 个');
  }

  final arrangement = _projectRequirementValueLabel(
    requirements['arrangement']?.toString(),
  );
  if (arrangement != null) tags.add(arrangement);

  final width = dimensions['width_m'] ?? requirements['width_m'];
  final height = dimensions['height_m'] ?? requirements['height_m'];
  if (components.isEmpty && width is num && height is num) {
    tags.add('${_compactNumber(width)} × ${_compactNumber(height)} 米');
  } else if (components.isEmpty) {
    final radius = dimensions['radius_m'] ?? requirements['radius_m'];
    final diameter = dimensions['diameter_m'] ?? requirements['diameter_m'];
    if (radius is num) tags.add('半径 ${_compactNumber(radius)} 米');
    if (diameter is num) tags.add('直径 ${_compactNumber(diameter)} 米');
  }

  final spacing = requirements['spacing_m'];
  if (spacing is num && (components.isEmpty || spacing > 0)) {
    final reference = requirements['spacing_reference']?.toString();
    tags.add(
      reference == 'standard_parking_space_width'
          ? '间距 ${_compactNumber(spacing)} 米（标准车位宽度）'
          : '间距 ${_compactNumber(spacing)} 米',
    );
  }

  final origin = _projectRequirementValueLabel(
    requirements['origin']?.toString(),
  );
  if (origin != null) tags.add(origin);

  final printer = _projectRequirementValueLabel(
    requirements['printer']?.toString(),
  );
  if (printer != null) tags.add(printer);

  final missing = (project['missing_parameters'] as List? ?? const [])
      .map((item) => projectMissingParameterLabel(item.toString()))
      .where((item) => item.trim().isNotEmpty)
      .toList(growable: false);
  final events = (project['events'] as List? ?? const []).whereType<Map>();
  String latestUpdate = '';
  for (final event in events.toList().reversed) {
    latestUpdate = _projectEventDisplay(event);
    if (latestUpdate.isNotEmpty) break;
  }
  final status = project['status']?.toString();
  return <String, Object>{
    'prompt': prompt.isEmpty ? '需求尚待补充' : prompt,
    'tags': tags,
    'missing': missing,
    'stage': projectStageLabel(status, missing),
    'latest_update': latestUpdate,
  };
}

String? _projectRequirementValueLabel(String? value) {
  if (value == null || value.trim().isEmpty) return null;
  return const <String, String>{
        'parking': '停车位',
        'parking_space': '停车位',
        'basketball': '篮球场',
        'basketball_court': '篮球场',
        'badminton': '羽毛球场',
        'badminton_court': '羽毛球场',
        'football': '足球场',
        'football_field': '足球场',
        'rectangle': '矩形',
        'square': '正方形',
        'circle': '圆形',
        'line': '直线',
        'polyline': '折线',
        'long_side_adjacent': '长边并排',
        'short_side_adjacent': '短边并排',
        'horizontal': '横向排列',
        'vertical': '纵向排列',
        'current_robot_pose': '从小车当前位置开始',
        'center': '中心喷码机',
        'left': '左侧喷码机',
        'right': '右侧喷码机',
      }[value] ??
      (RegExp(r'^[a-zA-Z0-9_:\-./\\]+$').hasMatch(value) ? null : value);
}

String _compactNumber(num value) {
  final number = value.toDouble();
  return number == number.roundToDouble()
      ? number.toInt().toString()
      : number.toStringAsFixed(2).replaceFirst(RegExp(r'0+$'), '');
}

String _projectEventDisplay(Map event) {
  final type = event['event']?.toString() ?? event['type']?.toString() ?? '';
  return switch (type) {
    'created' => '已记录图纸需求',
    'updated' => '已更新图纸需求',
    'variant_added' => '已生成新的候选方案',
    'variant_selected' => '已选择候选方案',
    'planning_started' => '正在生成可执行路线',
    'planning_ready' => '可执行路线已生成',
    'execution_started' => '任务已开始执行',
    'completed' => '任务已完成',
    'cancelled' => '任务已取消',
    _ => '',
  };
}

@visibleForTesting
String agentOperationStatusTitle(
  List<Map<String, dynamic>> results, {
  required String status,
  required bool onlyProjectCreation,
  required bool completedDesignVariant,
}) {
  if (results.any(
    (item) =>
        item['acceptance_summary'] is Map &&
        (item['acceptance_summary'] as Map)['status'] != 'passed',
  ))
    return '草稿待复核';
  if (onlyProjectCreation) {
    return results.any(
          (item) => (item['missing_parameters'] as List?)?.isNotEmpty == true,
        )
        ? '需求已记录，等待补充参数'
        : '需求已记录';
  }
  if (completedDesignVariant) return '候选方案已生成';
  if (status == 'success' &&
      results.isNotEmpty &&
      results.every((item) => item['name']?.toString() == 'get_robot_status')) {
    return '状态已查询';
  }
  return switch (status) {
    'success' => '操作已完成',
    'failed' => '操作未完成',
    'unverified' => '暂时无法确认结果',
    _ => '正在等待设备反馈',
  };
}

@visibleForTesting
String projectMissingParameterLabel(String value) => switch (value) {
  'shape' => '图形类型',
  'dimensions' => '关键尺寸',
  'printer' => '喷码机',
  'origin' => '起点位置',
  'unsupported_printer:xline_ws3_only_has_center' => '喷码机型号',
  _ => value,
};

@visibleForTesting
bool agentResponseNeedsClarification(String content) {
  final text = content.trim();
  if (text.isEmpty) return false;
  return text.contains('？') ||
      text.contains('?') ||
      (text.contains('请') &&
          (text.contains('选择') ||
              text.contains('提供') ||
              text.contains('说明') ||
              text.contains('确认')));
}

@visibleForTesting
String projectStageLabel(String? status, List<String> missingParameters) {
  if (status == 'ready_for_design' && missingParameters.isEmpty) {
    return '确认需求';
  }
  return switch (status) {
    'designing' ||
    'ready_for_planning' ||
    'planning' ||
    'planning_ready' ||
    'planning_failed' => '查看方案',
    'pending_execution' ||
    'executing' ||
    'paused' ||
    'execution_failed' => '确认执行',
    'completed' || 'cancelled' => '查看结果',
    _ => '描述需求',
  };
}

@visibleForTesting
String? projectRequirementActionLabel(
  Map<String, dynamic>? project, {
  required bool latestQuestionNeedsAnswer,
}) {
  if (project == null) return null;
  final status = project['status']?.toString();
  if (!{'clarifying', 'ready_for_design'}.contains(status)) return null;
  final missing = project['missing_parameters'];
  final hasMissing = missing is List && missing.isNotEmpty;
  if (status == 'clarifying' || hasMissing || latestQuestionNeedsAnswer) {
    return '继续补充需求';
  }
  return '确认需求并生成候选方案';
}

@visibleForTesting
bool shouldAutoGenerateCandidate(Map<String, dynamic>? project) {
  if (project?['status']?.toString() != 'ready_for_design') return false;
  final missing = project?['missing_parameters'];
  return missing is! List || missing.isEmpty;
}

@visibleForTesting
bool projectActionReportsMissing(Map<String, dynamic> result) {
  if (_projectActionTextReportsMissing(result['message']) ||
      _projectActionTextReportsMissing(result['error'])) {
    return true;
  }
  final toolResults = result['tool_results'];
  if (toolResults is List) {
    for (final item in toolResults.whereType<Map>()) {
      if (_projectActionTextReportsMissing(item['message']) ||
          _projectActionTextReportsMissing(item['error'])) {
        return true;
      }
    }
  }
  return false;
}

@visibleForTesting
bool projectActionErrorReportsMissing(Object? error) =>
    _projectActionTextReportsMissing(error);

bool _projectActionTextReportsMissing(Object? value) {
  final text = value?.toString() ?? '';
  return text.contains('创意项目不存在') ||
      text.contains('项目或候选方案不存在') ||
      text.contains('项目不存在');
}

bool cadInstanceGroupsPending(Map<String, dynamic> sourceDrawing) {
  final sourceFormat = sourceDrawing['source_format']?.toString().toLowerCase();
  if (sourceFormat != 'dxf' &&
      sourceFormat != 'dwg' &&
      sourceFormat != 'image') {
    return false;
  }
  final analysis = sourceDrawing['cad_analysis'];
  return analysis is! Map || analysis['instance_groups_confirmed'] != true;
}

List<List<String>> parseCadInstanceGroups(String value) => value
    .split(RegExp(r'[;；]+'))
    .map(
      (group) => group
          .split(RegExp(r'[,，\s]+'))
          .map((item) => item.trim())
          .where((item) => item.isNotEmpty)
          .toList(),
    )
    .where((group) => group.isNotEmpty)
    .toList();

class _CadGroupingDialog extends StatefulWidget {
  const _CadGroupingDialog({
    required this.geometries,
    this.suggestedGroups = const [],
  });

  final List<dynamic> geometries;
  final List<dynamic> suggestedGroups;

  @override
  State<_CadGroupingDialog> createState() => _CadGroupingDialogState();
}

class _CadGroupingDialogState extends State<_CadGroupingDialog> {
  final List<List<int>> groups = [];
  final Set<int> current = <int>{};

  @override
  void initState() {
    super.initState();
    final validIds = allIds.toSet();
    final used = <int>{};
    for (final raw in widget.suggestedGroups.whereType<Map>()) {
      final ids =
          (raw['geometry_ids'] as List? ?? const [])
              .map((value) => int.tryParse(value.toString()))
              .whereType<int>()
              .where((id) => validIds.contains(id) && used.add(id))
              .toList()
            ..sort();
      if (ids.isNotEmpty) groups.add(ids);
    }
  }

  List<int> get allIds => widget.geometries
      .whereType<Map>()
      .map((item) => int.tryParse(item['id']?.toString() ?? ''))
      .whereType<int>()
      .toList();

  Set<int> get assigned => groups.expand((group) => group).toSet();

  void toggle(int id) {
    if (assigned.contains(id)) return;
    setState(() {
      if (!current.add(id)) current.remove(id);
    });
  }

  void finishGroup() {
    if (current.isEmpty) return;
    setState(() {
      groups.add(current.toList()..sort());
      current.clear();
    });
  }

  void undoLastGroup() {
    if (groups.isEmpty || current.isNotEmpty) return;
    setState(() {
      current.addAll(groups.removeLast());
    });
  }

  @override
  Widget build(BuildContext context) {
    final missing = allIds
        .where((id) => !assigned.contains(id) && !current.contains(id))
        .length;
    return AlertDialog(
      title: const Text('确认图纸实例分组'),
      content: SizedBox(
        width: 760,
        height: 500,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              widget.suggestedGroups.isEmpty
                  ? '点击线段加入当前实例；同一实例选完后点击“完成当前分组”。'
                  : '已按图形连通关系预填建议分组。请检查颜色范围；不正确时可撤销后重新点选。',
            ),
            const SizedBox(height: 8),
            Expanded(
              child: DecoratedBox(
                decoration: BoxDecoration(
                  color: const Color(0xfff8fafc),
                  border: Border.all(color: const Color(0xffcbd5e1)),
                  borderRadius: BorderRadius.circular(8),
                ),
                child: _CadGroupingCanvas(
                  geometries: widget.geometries,
                  completedGroups: groups,
                  currentIds: current,
                  onTapGeometry: toggle,
                ),
              ),
            ),
            const SizedBox(height: 8),
            Text(
              '已完成 ${groups.length} 组 · 当前选择 ${current.length} 条 · 待分组 $missing 条',
              style: const TextStyle(fontSize: 12, color: Color(0xff475569)),
            ),
          ],
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(context),
          child: const Text('取消'),
        ),
        OutlinedButton(
          onPressed: groups.isEmpty || current.isNotEmpty
              ? null
              : undoLastGroup,
          child: const Text('撤销上一组'),
        ),
        OutlinedButton(
          onPressed: current.isEmpty ? null : finishGroup,
          child: const Text('完成当前分组'),
        ),
        FilledButton(
          onPressed: missing == 0 && current.isEmpty && groups.isNotEmpty
              ? () => Navigator.pop(context, groups)
              : null,
          child: const Text('确认全部分组'),
        ),
      ],
    );
  }
}

class _CadGroupingCanvas extends StatelessWidget {
  const _CadGroupingCanvas({
    required this.geometries,
    required this.completedGroups,
    required this.currentIds,
    required this.onTapGeometry,
  });

  final List<dynamic> geometries;
  final List<List<int>> completedGroups;
  final Set<int> currentIds;
  final ValueChanged<int> onTapGeometry;

  @override
  Widget build(BuildContext context) {
    return LayoutBuilder(
      builder: (context, constraints) => GestureDetector(
        behavior: HitTestBehavior.opaque,
        onTapUp: (details) {
          final hit = _cadGeometryHitTest(
            geometries,
            details.localPosition,
            Size(constraints.maxWidth, constraints.maxHeight),
          );
          if (hit != null) onTapGeometry(hit);
        },
        child: CustomPaint(
          painter: _CadGroupingPainter(
            geometries: geometries,
            completedGroups: completedGroups,
            currentIds: currentIds,
          ),
          child: const SizedBox.expand(),
        ),
      ),
    );
  }
}

class _CadGeometryRender {
  const _CadGeometryRender({required this.id, required this.points});

  final int id;
  final List<Offset> points;
}

List<_CadGeometryRender> _cadGeometryScreenPoints(
  List<dynamic> geometries,
  Size size,
) {
  final world = <({int id, List<Offset> points})>[];
  for (final raw in geometries.whereType<Map>()) {
    final id = int.tryParse(raw['id']?.toString() ?? '');
    if (id == null) continue;
    final type = raw['type']?.toString().toLowerCase();
    List<Offset> points = [];
    Offset? point(Object? value) {
      if (value is! Map || value['x'] is! num || value['y'] is! num) {
        return null;
      }
      return Offset(
        (value['x'] as num).toDouble(),
        (value['y'] as num).toDouble(),
      );
    }

    if (type == 'line') {
      final start = point(raw['start']);
      final end = point(raw['end']);
      if (start != null && end != null) points = [start, end];
    } else if (type == 'polyline') {
      points = (raw['vertices'] as List? ?? const [])
          .map(point)
          .whereType<Offset>()
          .toList();
    } else if (type == 'circle' || type == 'arc') {
      final center = point(raw['center']);
      final radius = (raw['radius'] as num?)?.toDouble();
      if (center != null && radius != null && radius > 0) {
        final start = type == 'arc'
            ? ((raw['start_angle'] as num?)?.toDouble() ?? 0) * math.pi / 180
            : 0.0;
        var end = type == 'arc'
            ? ((raw['end_angle'] as num?)?.toDouble() ?? 360) * math.pi / 180
            : 2 * math.pi;
        if (end <= start) end += 2 * math.pi;
        final count = type == 'arc' ? 24 : 48;
        points = [
          for (var i = 0; i <= count; i++)
            Offset(
              center.dx + radius * math.cos(start + (end - start) * i / count),
              center.dy + radius * math.sin(start + (end - start) * i / count),
            ),
        ];
      }
    } else if (type == 'ellipse') {
      final center = point(raw['center']);
      final major = point(raw['major_axis']);
      final ratio = (raw['ratio'] as num?)?.toDouble() ?? 1.0;
      if (center != null && major != null && major.distance > 0 && ratio > 0) {
        final majorLength = major.distance;
        final minorLength = majorLength * ratio;
        final angle = math.atan2(major.dy, major.dx);
        final start =
            ((raw['start_angle'] as num?)?.toDouble() ?? 0) * math.pi / 180;
        var end =
            ((raw['end_angle'] as num?)?.toDouble() ?? 360) * math.pi / 180;
        if (end <= start) end += 2 * math.pi;
        points = [
          for (var i = 0; i <= 48; i++)
            Offset(
              center.dx +
                  majorLength *
                      math.cos(start + (end - start) * i / 48) *
                      math.cos(angle) -
                  minorLength *
                      math.sin(start + (end - start) * i / 48) *
                      math.sin(angle),
              center.dy +
                  majorLength *
                      math.cos(start + (end - start) * i / 48) *
                      math.sin(angle) +
                  minorLength *
                      math.sin(start + (end - start) * i / 48) *
                      math.cos(angle),
            ),
        ];
      }
    } else if (type == 'spline') {
      points = (raw['control_points'] as List? ?? const [])
          .map(point)
          .whereType<Offset>()
          .toList();
    } else if (type == 'text') {
      final anchor = point(raw['position']);
      final height = (raw['height'] as num?)?.toDouble() ?? 100;
      if (anchor != null && height > 0) {
        final half = height / 2;
        points = [
          Offset(anchor.dx - half, anchor.dy),
          Offset(anchor.dx + half, anchor.dy),
          Offset(anchor.dx, anchor.dy - half),
          Offset(anchor.dx, anchor.dy + half),
        ];
      }
    }
    if (points.length >= 2) world.add((id: id, points: points));
  }
  if (world.isEmpty) return const [];
  final all = world.expand((item) => item.points).toList();
  var minX = all.map((point) => point.dx).reduce(math.min);
  var maxX = all.map((point) => point.dx).reduce(math.max);
  var minY = all.map((point) => point.dy).reduce(math.min);
  var maxY = all.map((point) => point.dy).reduce(math.max);
  final spanX = math.max(1.0, maxX - minX);
  final spanY = math.max(1.0, maxY - minY);
  final scale = math.min((size.width - 48) / spanX, (size.height - 48) / spanY);
  final offset = Offset(
    (size.width - spanX * scale) / 2 - minX * scale,
    (size.height - spanY * scale) / 2 + maxY * scale,
  );
  return world
      .map(
        (item) => _CadGeometryRender(
          id: item.id,
          points: item.points
              .map(
                (point) => Offset(
                  offset.dx + point.dx * scale,
                  offset.dy - point.dy * scale,
                ),
              )
              .toList(),
        ),
      )
      .toList();
}

int? _cadGeometryHitTest(List<dynamic> geometries, Offset position, Size size) {
  final paths = _cadGeometryScreenPoints(geometries, size);
  var bestDistance = 18.0;
  int? bestId;
  for (final render in paths) {
    final points = render.points;
    final id = render.id;
    for (var i = 1; i < points.length; i++) {
      final a = points[i - 1];
      final b = points[i];
      final delta = b - a;
      final t = delta.distanceSquared == 0
          ? 0.0
          : ((position - a).dx * delta.dx + (position - a).dy * delta.dy) /
                delta.distanceSquared;
      final clamped = t.clamp(0.0, 1.0);
      final distance = (position - (a + delta * clamped)).distance;
      if (distance < bestDistance) {
        bestDistance = distance;
        bestId = id;
      }
    }
  }
  return bestId;
}

class _CadGroupingPainter extends CustomPainter {
  const _CadGroupingPainter({
    required this.geometries,
    required this.completedGroups,
    required this.currentIds,
  });

  final List<dynamic> geometries;
  final List<List<int>> completedGroups;
  final Set<int> currentIds;

  @override
  void paint(Canvas canvas, Size size) {
    final paths = _cadGeometryScreenPoints(geometries, size);
    const groupColors = [
      Color(0xff2563eb),
      Color(0xff9333ea),
      Color(0xffea580c),
      Color(0xff0891b2),
      Color(0xffbe123c),
      Color(0xff4f46e5),
    ];
    final completedGroupById = <int, int>{};
    for (
      var groupIndex = 0;
      groupIndex < completedGroups.length;
      groupIndex++
    ) {
      for (final id in completedGroups[groupIndex]) {
        completedGroupById[id] = groupIndex;
      }
    }
    for (final render in paths) {
      final id = render.id;
      final points = render.points;
      final groupIndex = completedGroupById[id];
      final paint = Paint()
        ..style = PaintingStyle.stroke
        ..strokeWidth = currentIds.contains(id)
            ? 4
            : groupIndex != null
            ? 3
            : 1.8
        ..color = currentIds.contains(id)
            ? const Color(0xff16a34a)
            : groupIndex != null
            ? groupColors[groupIndex % groupColors.length]
            : const Color(0xff64748b);
      final path = Path()..moveTo(points.first.dx, points.first.dy);
      for (final point in points.skip(1)) {
        path.lineTo(point.dx, point.dy);
      }
      canvas.drawPath(path, paint);
    }
  }

  @override
  bool shouldRepaint(covariant _CadGroupingPainter oldDelegate) =>
      oldDelegate.geometries != geometries ||
      oldDelegate.completedGroups != completedGroups ||
      oldDelegate.currentIds != currentIds;
}

class _PreflightChecklist extends StatelessWidget {
  const _PreflightChecklist({required this.preflight});
  final Map<String, dynamic> preflight;

  @override
  Widget build(BuildContext context) {
    final ready = preflight['ready'] == true;
    final checks = (preflight['checks'] as List? ?? const [])
        .whereType<Map>()
        .map((item) => Map<String, dynamic>.from(item));
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.all(9),
      decoration: BoxDecoration(
        color: ready ? const Color(0xfff0fdf4) : const Color(0xfffff7ed),
        border: Border.all(
          color: ready ? const Color(0xffbbf7d0) : const Color(0xfffed7aa),
        ),
        borderRadius: BorderRadius.circular(7),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Icon(
                ready ? Icons.verified_rounded : Icons.warning_amber_rounded,
                size: 18,
                color: ready
                    ? const Color(0xff15803d)
                    : const Color(0xffc2410c),
              ),
              const SizedBox(width: 6),
              Text(
                ready ? '执行前检查已通过' : '执行前检查未通过',
                style: TextStyle(
                  fontSize: 12,
                  fontWeight: FontWeight.w800,
                  color: ready
                      ? const Color(0xff15803d)
                      : const Color(0xffc2410c),
                ),
              ),
            ],
          ),
          const SizedBox(height: 5),
          for (final check in checks)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 2),
              child: Row(
                children: [
                  Icon(
                    check['ok'] == true
                        ? Icons.check_circle_outline_rounded
                        : Icons.cancel_outlined,
                    size: 15,
                    color: check['ok'] == true
                        ? const Color(0xff16a34a)
                        : const Color(0xffdc2626),
                  ),
                  const SizedBox(width: 5),
                  Expanded(
                    child: Text(
                      '${check['label'] ?? '检查项'}：${check['detail'] ?? ''}',
                      style: const TextStyle(fontSize: 11),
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

/// Compact, expandable view for the structured review returned after a
/// drawing modification. It exposes risk and geometry/path impact without
/// forcing users to inspect raw JSON.
class DrawingReviewSummary extends StatelessWidget {
  const DrawingReviewSummary({super.key, required this.review});

  final Map<String, dynamic> review;

  @override
  Widget build(BuildContext context) {
    final summary = agentReviewMap(review['summary']);
    final plan = agentReviewMap(review['plan_summary']);
    final risk = agentReviewMap(review['risk']);
    final execution = agentReviewMap(review['execution']);
    final geometryDiff = agentReviewMap(review['geometry_diff']);
    final pathImpact = agentReviewMap(review['path_impact']);
    final level = risk['level']?.toString() ?? 'low';
    final levelLabel = switch (level) {
      'high' => '高风险',
      'medium' => '中风险',
      _ => '低风险',
    };
    final riskColor = level == 'high'
        ? const Color(0xffdc2626)
        : level == 'medium'
        ? const Color(0xffd97706)
        : const Color(0xff16a34a);
    final warnings = agentReviewStringList(risk['warnings']);
    final modified = agentReviewMapList(geometryDiff['modified']);
    final added = agentReviewMapList(geometryDiff['added']);
    final removed = agentReviewMapList(geometryDiff['removed']);
    final affectedPaths = agentReviewMapList(pathImpact['affected_paths']);
    final hasDetails =
        modified.isNotEmpty ||
        added.isNotEmpty ||
        removed.isNotEmpty ||
        affectedPaths.isNotEmpty;
    return Container(
      width: double.infinity,
      padding: const EdgeInsets.all(10),
      decoration: BoxDecoration(
        color: const Color(0xfff8fafc),
        border: Border.all(color: const Color(0xffcbd5e1)),
        borderRadius: BorderRadius.circular(7),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              const Icon(
                Icons.fact_check_outlined,
                size: 18,
                color: Color(0xff2563eb),
              ),
              const SizedBox(width: 6),
              const Expanded(
                child: Text(
                  '图纸修改复核',
                  style: TextStyle(fontWeight: FontWeight.w700),
                ),
              ),
              Text(
                '风险 $levelLabel',
                style: TextStyle(color: riskColor, fontWeight: FontWeight.w700),
              ),
            ],
          ),
          const SizedBox(height: 8),
          if (plan.isNotEmpty) ...[
            Container(
              width: double.infinity,
              padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 6),
              decoration: BoxDecoration(
                color: const Color(0xffeff6ff),
                borderRadius: BorderRadius.circular(6),
              ),
              child: Wrap(
                spacing: 12,
                runSpacing: 4,
                children: [
                  _ReviewMetric(label: '修改对象', value: plan['object_label']),
                  _ReviewMetric(label: '编辑粒度', value: plan['target_level']),
                  _ReviewMetric(label: '操作', value: plan['operation_label']),
                  _ReviewMetric(
                    label: '预计影响图元',
                    value: plan['affected_geometry_count'],
                  ),
                  _ReviewMetric(
                    label: '影响路径',
                    value: plan['affects_path'] == true ? '是' : '否',
                  ),
                ],
              ),
            ),
            const SizedBox(height: 6),
          ],
          Wrap(
            spacing: 12,
            runSpacing: 4,
            children: [
              _ReviewMetric(label: '新增', value: summary['geometry_added']),
              _ReviewMetric(label: '修改', value: summary['geometry_modified']),
              _ReviewMetric(label: '删除', value: summary['geometry_removed']),
              _ReviewMetric(label: '受影响路径', value: summary['paths_affected']),
            ],
          ),
          if (execution['requires_replan'] == true) ...[
            const SizedBox(height: 7),
            const Text(
              '修改影响喷印路径，需要重新规划后才能执行。',
              style: TextStyle(color: Color(0xffb45309), fontSize: 12),
            ),
          ],
          if (warnings.isNotEmpty) ...[
            const SizedBox(height: 5),
            Text(
              warnings.take(2).map((item) => '• $item').join('\n'),
              style: const TextStyle(fontSize: 11, color: Color(0xff64748b)),
            ),
          ],
          if (hasDetails)
            Material(
              type: MaterialType.transparency,
              child: ExpansionTile(
                tilePadding: EdgeInsets.zero,
                childrenPadding: const EdgeInsets.only(bottom: 2),
                dense: true,
                title: const Text(
                  '查看修改明细',
                  style: TextStyle(fontSize: 12, fontWeight: FontWeight.w600),
                ),
                children: [
                  ...modified
                      .take(6)
                      .map(
                        (_) => _ReviewDetailLine(label: '修改', value: '已有图形已调整'),
                      ),
                  ...added
                      .take(6)
                      .map(
                        (_) => _ReviewDetailLine(label: '新增', value: '新增图形'),
                      ),
                  ...removed
                      .take(6)
                      .map(
                        (_) => _ReviewDetailLine(label: '删除', value: '删除图形'),
                      ),
                  ...affectedPaths
                      .take(6)
                      .map(
                        (_) => _ReviewDetailLine(label: '路径', value: '喷印路径受影响'),
                      ),
                ],
              ),
            ),
        ],
      ),
    );
  }
}

class _ReviewDetailLine extends StatelessWidget {
  const _ReviewDetailLine({required this.label, required this.value});

  final String label;
  final String value;

  @override
  Widget build(BuildContext context) => Align(
    alignment: Alignment.centerLeft,
    child: Padding(
      padding: const EdgeInsets.only(top: 3),
      child: Text(
        '$label：$value',
        style: const TextStyle(fontSize: 11, color: Color(0xff475569)),
      ),
    ),
  );
}

class _ReviewMetric extends StatelessWidget {
  const _ReviewMetric({required this.label, required this.value});

  final String label;
  final Object? value;

  @override
  Widget build(BuildContext context) => Text(
    '$label ${value ?? '-'}',
    style: const TextStyle(fontSize: 12, color: Color(0xff334155)),
  );
}

class AgentSelectableMessageText extends StatelessWidget {
  const AgentSelectableMessageText(this.text, {super.key, this.style});

  final String text;
  final TextStyle? style;

  @override
  Widget build(BuildContext context) => SelectableText(
    text,
    style: style,
    contextMenuBuilder: (context, editableTextState) =>
        AdaptiveTextSelectionToolbar.editableText(
          editableTextState: editableTextState,
        ),
  );
}

InputDecoration _agentInputDecoration(String hint, IconData icon) {
  return InputDecoration(
    hintText: hint,
    prefixIcon: Icon(icon, size: 19, color: const Color(0xff94a3b8)),
    filled: true,
    fillColor: Colors.white,
    isDense: true,
    contentPadding: const EdgeInsets.symmetric(horizontal: 12, vertical: 11),
    border: OutlineInputBorder(
      borderRadius: BorderRadius.circular(18),
      borderSide: BorderSide.none,
    ),
    enabledBorder: OutlineInputBorder(
      borderRadius: BorderRadius.circular(18),
      borderSide: BorderSide.none,
    ),
    focusedBorder: OutlineInputBorder(
      borderRadius: BorderRadius.circular(18),
      borderSide: const BorderSide(color: Color(0xff8bc7ad), width: 1.2),
    ),
  );
}

String _friendlyAgentContent(String content) {
  final displayText = _normalizeAgentDisplayText(content);
  final trimmed = content.trim();
  if (trimmed.isEmpty || !trimmed.startsWith('{')) return displayText;
  try {
    final decoded = jsonDecode(trimmed);
    if (decoded is! Map) return content;
    final data = Map<String, dynamic>.from(decoded);
    final ok = data['ok'] == true;
    final shape = data['shape']?.toString();
    final dimensions = data['dimensions'] is Map
        ? Map<String, dynamic>.from(data['dimensions'] as Map)
        : const <String, dynamic>{};
    final missing = (data['missing'] is List)
        ? (data['missing'] as List).map((item) => item.toString()).toList()
        : const <String>[];
    final capabilities =
        data['vehicle'] is Map &&
            (data['vehicle'] as Map)['capabilities'] is Map
        ? Map<String, dynamic>.from(
            ((data['vehicle'] as Map)['capabilities'] as Map),
          )
        : const <String, dynamic>{};
    final runtime =
        data['vehicle'] is Map && (data['vehicle'] as Map)['runtime'] is Map
        ? Map<String, dynamic>.from(
            ((data['vehicle'] as Map)['runtime'] as Map),
          )
        : const <String, dynamic>{};
    final safety =
        data['vehicle'] is Map && (data['vehicle'] as Map)['safety'] is Map
        ? Map<String, dynamic>.from(((data['vehicle'] as Map)['safety'] as Map))
        : const <String, dynamic>{};
    final inferredMissing = <String>[];
    if (data['shape'] == null &&
        data['paths'] == null &&
        data['lines'] == null) {
      inferredMissing.add('drawing');
    }
    if (runtime['control_ready'] == false || data['control_ready'] == false) {
      inferredMissing.add('control_ready');
    }
    if (safety['emergency_stopped'] == true ||
        data['emergency_stopped'] == true) {
      inferredMissing.add('emergency_stop');
    }
    if (data['localization_valid'] == false ||
        data['localization'] is Map &&
            (data['localization'] as Map)['valid'] == false) {
      inferredMissing.add('localization');
    }
    if (capabilities['path_planning'] == false) {
      inferredMissing.add('path_planning');
    }
    final allMissing = {...missing, ...inferredMissing}.toList();
    final lines = <String>[];

    final hasGeneratedGeometry =
        data['paths'] is List && (data['paths'] as List).isNotEmpty ||
        data['lines'] is List && (data['lines'] as List).isNotEmpty;
    if (shape != null && shape.isNotEmpty) {
      final shapeName =
          const {
            'circle': '圆形',
            'rectangle': '矩形',
            'line': '直线',
            'polyline': '折线',
          }[shape] ??
          shape;
      final size = <String>[];
      if (dimensions['radius_m'] != null) {
        size.add('半径 ${dimensions['radius_m']} 米');
      }
      if (dimensions['width_m'] != null) {
        size.add('宽 ${dimensions['width_m']} 米');
      }
      if (dimensions['height_m'] != null) {
        size.add('高 ${dimensions['height_m']} 米');
      }
      final shapeDescription =
          '$shapeName${size.isEmpty ? '' : '（${size.join('，')}）'}';
      lines.add(
        hasGeneratedGeometry
            ? '已生成$shapeDescription。'
            : '已识别为$shapeDescription。',
      );
    }

    final origin = data['origin']?.toString();
    if (origin != null && origin.isNotEmpty) {
      lines.add('起点：${origin == 'current_robot_pose' ? '小车当前位置' : origin}。');
    }

    if (ok) {
      lines.add(
        hasGeneratedGeometry ? '候选方案已生成，可以查看预览或继续规划。' : '设计要求已记录，尚未生成候选方案。',
      );
    } else {
      lines.add('当前还不能生成完整可执行任务。');
      if (allMissing.isNotEmpty) {
        final missingNames = allMissing
            .map(
              (item) =>
                  const {
                    'printer': '喷码机',
                    'localization': '定位',
                    'drawing': '图纸',
                    'vehicle': '小车连接',
                    'control_ready': '控制就绪',
                    'emergency_stop': '解除急停',
                    'path_planning': '路径规划能力',
                  }[item] ??
                  item,
            )
            .join('、');
        lines.add('当前缺少或未满足：$missingNames。');
        if (allMissing.contains('emergency_stop')) {
          lines.add('请先解除硬件急停，并确认车轮架空或现场环境安全。');
        } else if (allMissing.contains('control_ready')) {
          lines.add('请检查 CAN、电机节点、控制权和安全门禁状态。');
        } else if (allMissing.contains('printer')) {
          lines.add('请先配置喷码机，或选择“只生成小车行驶路径”。');
        } else if (allMissing.contains('drawing')) {
          lines.add('请先提供图形和尺寸，或让 AI 生成一份设计 JSON。');
        } else {
          lines.add('请补齐上述条件后再继续。');
        }
      } else {
        lines.add('请检查任务参数后重试。');
      }
    }
    return lines.join('\n');
  } catch (_) {
    return displayText;
  }
}

String friendlyAgentError(Object error, {String action = '请求'}) {
  final raw = error.toString();
  final lowered = raw.toLowerCase();
  if (lowered.contains('attachments') &&
      (lowered.contains('extra') || lowered.contains('422'))) {
    return '当前小车服务暂不支持 AI 附件，请更新小车服务后重试。';
  }
  if (lowered.contains('流式响应未完成') || lowered.contains('streamed response')) {
    return 'AI 回答中途断开，请重试；若持续出现，请检查小车上的 AI 服务。';
  }
  if (lowered.contains('timeout') || lowered.contains('timed out')) {
    return '$action超时，请稍后重试。';
  }
  if (lowered.contains('socket') ||
      lowered.contains('connection') ||
      lowered.contains('无法连接') ||
      lowered.contains('http api 尚未就绪')) {
    return '$action未完成，请确认小车已连接。';
  }
  if (lowered.contains('401') ||
      lowered.contains('403') ||
      lowered.contains('api key') ||
      lowered.contains('密钥')) {
    return '$action未完成，AI 服务配置需要检查。';
  }
  if (lowered.contains('429') || lowered.contains('rate limit')) {
    return 'AI 服务当前较忙，请稍后重试。';
  }
  if (lowered.contains('500') ||
      lowered.contains('502') ||
      lowered.contains('503')) {
    return '$action暂时不可用，请稍后重试。';
  }
  return '$action未完成，请重试。';
}

String _shortUserText(String value, {int maxLength = 90}) {
  final compact = value.replaceAll(RegExp(r'\s+'), ' ').trim();
  if (compact.length <= maxLength) return compact;
  final sentenceEnd = compact.lastIndexOf(RegExp(r'[。！？；]'), maxLength);
  if (sentenceEnd >= 12) return compact.substring(0, sentenceEnd + 1);
  return '${compact.substring(0, maxLength)}…';
}

String requirementDisplay(String key, Object? value) {
  final labels = const {
    'drawing_type': '图纸',
    'width_m': '宽',
    'height_m': '高',
    'radius_m': '半径',
    'diameter_m': '直径',
    'line_width_mm': '线宽',
    'ink_color': '颜色',
    'localization': '定位',
    'speed_preference': '速度',
    'linear_speed_mps': '线速度',
    'printer': '喷码机',
    'quantity': '数量',
    'spacing_m': '间距',
    'spacing_reference': '间距依据',
  };
  final names = const {
    'basketball_court': '篮球场',
    'football_field': '足球场',
    'parking_space': '停车位',
    'rectangle': '矩形',
    'square': '正方形',
    'circle': '圆形',
    'line': '直线',
    'polyline': '折线',
    'relative': '相对定位',
    'total_station': '全站仪定位',
    'low': '低速',
    'high': '高速',
    'left': '左侧',
    'center': '中间',
    'right': '右侧',
    'standard_parking_space_width': '标准停车位宽度',
  };
  final unit = switch (key) {
    'width_m' || 'height_m' || 'radius_m' || 'diameter_m' => '米',
    'line_width_mm' => '毫米',
    'linear_speed_mps' => '米/秒',
    'quantity' => '个',
    'spacing_m' => '米',
    _ => '',
  };
  return '${labels[key] ?? '要求'}：${names[value?.toString()] ?? value}$unit';
}

String _normalizeAgentDisplayText(String content) {
  final blocks = content
      .replaceAll('\r\n', '\n')
      .split(RegExp(r'\n\s*\n'))
      .where((block) {
        final compact = block.trim();
        final lowered = compact.replaceFirst(RegExp(r'^[（(]\s*'), '');
        if (RegExp(r'^(先更正|更正上一轮|纠正上一轮|内部说明|来源说明)').hasMatch(lowered)) {
          return false;
        }
        return !(RegExp(r'\bK\d+\b').hasMatch(compact) &&
            (compact.contains('实际是') ||
                compact.contains('不能作为') ||
                compact.contains('说成')));
      })
      .map((block) => block.trim())
      .where((block) => block.isNotEmpty)
      .join('\n\n');
  return blocks
      .replaceAll(RegExp(r'\bXLine\b', caseSensitive: false), 'Dashes')
      .replaceAll(RegExp(r'^\s{0,3}#{1,6}\s*', multiLine: true), '')
      .replaceAll(RegExp(r'^\s*>\s?', multiLine: true), '')
      .replaceAllMapped(
        RegExp(r'\*\*(.*?)\*\*', dotAll: true),
        (match) => match.group(1) ?? '',
      )
      .replaceAllMapped(
        RegExp(r'__(.*?)__', dotAll: true),
        (match) => match.group(1) ?? '',
      )
      .replaceAllMapped(
        RegExp(r'(?<!\*)\*([^*\n]+)\*(?!\*)'),
        (match) => match.group(1) ?? '',
      )
      .replaceAllMapped(RegExp(r'`([^`\n]+)`'), (match) => match.group(1) ?? '')
      .replaceAll(RegExp(r'\s*\[K\d+\]'), '')
      .replaceAllMapped(
        RegExp(r'\s+(?:与|和)\s*([。；，])'),
        (match) => match.group(1) ?? '',
      )
      .replaceAll(
        RegExp(
          r'\b(?:[a-z]:\\|/home/|/opt/|/var/)[^\s，。；、（）()]+',
          caseSensitive: false,
        ),
        '项目文件',
      )
      .replaceAll(
        RegExp(
          r'\b(?:xline_ws3|backend|test1)/[a-z0-9_./-]+',
          caseSensitive: false,
        ),
        '项目资料',
      )
      .replaceAll(
        RegExp(r'(?<![\w])/(?:api|ws)/[a-z0-9_./{}-]+', caseSensitive: false),
        '对应功能接口',
      )
      .replaceAll(RegExp(r'[ \t]+\n'), '\n')
      .replaceAll(RegExp(r'\n{3,}'), '\n\n')
      .trim();
}

class _DrawingSaveNameDialog extends StatefulWidget {
  const _DrawingSaveNameDialog({required this.initialName});
  final String initialName;
  @override
  State<_DrawingSaveNameDialog> createState() => _DrawingSaveNameDialogState();
}

class _DrawingSaveNameDialogState extends State<_DrawingSaveNameDialog> {
  late final controller = TextEditingController(text: widget.initialName);
  @override
  void dispose() {
    controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
    title: const Text('另存为独立图纸'),
    content: TextField(
      controller: controller,
      maxLength: 160,
      decoration: const InputDecoration(labelText: '图纸名称'),
    ),
    actions: [
      TextButton(
        onPressed: () => Navigator.pop(context),
        child: const Text('取消'),
      ),
      FilledButton(
        onPressed: () {
          if (controller.text.trim().isNotEmpty)
            Navigator.pop(context, controller.text.trim());
        },
        child: const Text('另存为'),
      ),
    ],
  );
}
