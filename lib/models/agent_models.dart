part of '../main.dart';

class _AgentAttachment {
  const _AgentAttachment({
    required this.kind,
    required this.displayName,
    this.attachmentId,
    this.fileName,
    this.mimeType,
    this.size = 0,
    this.previewPaths = const [],
  });

  final String kind;
  final String displayName;
  final String? attachmentId;
  final String? fileName;
  final String? mimeType;
  final int size;
  final List<Map<String, dynamic>> previewPaths;

  Map<String, dynamic> toRequestJson() => {
    'kind': kind,
    'display_name': displayName,
    if (attachmentId != null) 'attachment_id': attachmentId,
    if (fileName != null) 'file_name': fileName,
  };

  Map<String, dynamic> toJson() => {
    ...toRequestJson(),
    'mime_type': mimeType,
    'size': size,
    'preview_paths': previewPaths,
  };

  factory _AgentAttachment.fromJson(Map<String, dynamic> json) =>
      _AgentAttachment(
        kind: json['kind']?.toString() ?? 'image',
        displayName: json['display_name']?.toString() ?? '附件',
        attachmentId: json['attachment_id']?.toString(),
        fileName: json['file_name']?.toString(),
        mimeType: json['mime_type']?.toString(),
        size: (json['size'] as num?)?.toInt() ?? 0,
        previewPaths: _AgentPageState._agentPreviewPaths(json['preview_paths']),
      );
}

class _AgentChatItem {
  const _AgentChatItem({
    required this.role,
    required this.content,
    this.requestText,
    this.pendingAction,
    this.review,
    this.knowledgeSources = const [],
    this.previewPaths = const [],
    this.toolResults = const [],
    this.targetClarification,
    this.jsonText,
    this.attachments = const [],
    this.isError = false,
  });

  final String role;
  final String content;
  final String? requestText;
  final Map<String, dynamic>? pendingAction;
  final Map<String, dynamic>? review;
  final List<Map<String, dynamic>> knowledgeSources;
  final List<Map<String, dynamic>> previewPaths;
  final List<Map<String, dynamic>> toolResults;
  final Map<String, dynamic>? targetClarification;
  final String? jsonText;
  final List<_AgentAttachment> attachments;
  final bool isError;

  _AgentChatItem copyWith({
    String? content,
    Map<String, dynamic>? pendingAction,
  }) {
    return _AgentChatItem(
      role: role,
      content: content ?? this.content,
      requestText: requestText,
      pendingAction: pendingAction,
      review: review,
      knowledgeSources: knowledgeSources,
      previewPaths: previewPaths,
      toolResults: toolResults,
      targetClarification: targetClarification,
      jsonText: jsonText,
      attachments: attachments,
      isError: isError,
    );
  }

  static String _redactSecrets(String value) => value
      .replaceAll(
        RegExp(r'\bsk-[A-Za-z0-9_-]{12,}\b', caseSensitive: false),
        '[已隐藏密钥]',
      )
      .replaceAll(
        RegExp(
          r'((?:api[_ -]?key|token|password)\s*[:=]\s*)\S+',
          caseSensitive: false,
        ),
        r'$1[已隐藏密钥]',
      );

  Map<String, dynamic> toJson() => {
    'role': role,
    'content': _redactSecrets(content),
    'request_text': requestText == null ? null : _redactSecrets(requestText!),
    'preview_paths': previewPaths,
    'review': review,
    'knowledge_sources': knowledgeSources,
    'tool_results': toolResults,
    'target_clarification': targetClarification,
    'json_text': jsonText == null ? null : _redactSecrets(jsonText!),
    'attachments': attachments.map((item) => item.toJson()).toList(),
    'is_error': isError,
  };

  factory _AgentChatItem.fromJson(Map<String, dynamic> json) => _AgentChatItem(
    role: json['role']?.toString() ?? 'assistant',
    content: json['content']?.toString() ?? '',
    requestText: json['request_text']?.toString(),
    previewPaths: _AgentPageState._agentPreviewPaths(json['preview_paths']),
    review: json['review'] is Map
        ? Map<String, dynamic>.from(json['review'] as Map)
        : null,
    knowledgeSources: _AgentPageState._agentKnowledgeSources(
      json['knowledge_sources'],
    ),
    toolResults: _AgentPageState._agentToolResults(json['tool_results']),
    targetClarification: json['target_clarification'] is Map
        ? Map<String, dynamic>.from(json['target_clarification'] as Map)
        : null,
    jsonText: json['json_text']?.toString(),
    attachments: (json['attachments'] as List? ?? const [])
        .whereType<Map>()
        .map(
          (item) => _AgentAttachment.fromJson(Map<String, dynamic>.from(item)),
        )
        .toList(),
    isError: json['is_error'] == true,
  );
}

class _AgentConversation {
  const _AgentConversation({
    required this.id,
    required this.deviceKey,
    this.mode = 'base',
    required this.title,
    required this.createdAt,
    required this.updatedAt,
    required this.messages,
    this.projectId,
    this.activeTaskId,
    this.activePreviewPaths = const [],
    this.activePreviewVariantId,
    this.inputTokens = 0,
    this.outputTokens = 0,
  });

  final String id;
  final String deviceKey;
  final String mode;
  final String title;
  final DateTime createdAt;
  final DateTime updatedAt;
  final List<_AgentChatItem> messages;
  final String? projectId;
  final String? activeTaskId;
  final List<Map<String, dynamic>> activePreviewPaths;
  final String? activePreviewVariantId;
  final int inputTokens;
  final int outputTokens;

  _AgentConversation copyWith({
    String? title,
    DateTime? updatedAt,
    List<_AgentChatItem>? messages,
    int? inputTokens,
    int? outputTokens,
    Object? projectId = _unchangedAgentProjectId,
    Object? activeTaskId = _unchangedAgentTaskId,
    List<Map<String, dynamic>>? activePreviewPaths,
    Object? activePreviewVariantId = _unchangedAgentPreviewVariantId,
  }) => _AgentConversation(
    id: id,
    deviceKey: deviceKey,
    mode: mode,
    title: title ?? this.title,
    createdAt: createdAt,
    updatedAt: updatedAt ?? this.updatedAt,
    messages: messages ?? this.messages,
    inputTokens: inputTokens ?? this.inputTokens,
    outputTokens: outputTokens ?? this.outputTokens,
    projectId: identical(projectId, _unchangedAgentProjectId)
        ? this.projectId
        : projectId as String?,
    activeTaskId: identical(activeTaskId, _unchangedAgentTaskId)
        ? this.activeTaskId
        : activeTaskId as String?,
    activePreviewPaths: activePreviewPaths ?? this.activePreviewPaths,
    activePreviewVariantId:
        identical(activePreviewVariantId, _unchangedAgentPreviewVariantId)
        ? this.activePreviewVariantId
        : activePreviewVariantId as String?,
  );

  Map<String, dynamic> toJson() => {
    'id': id,
    'device_key': deviceKey,
    'mode': mode,
    'title': title,
    'created_at': createdAt.toIso8601String(),
    'updated_at': updatedAt.toIso8601String(),
    'messages': messages.map((item) => item.toJson()).toList(),
    'input_tokens': inputTokens,
    'output_tokens': outputTokens,
    'project_id': projectId,
    'active_task_id': activeTaskId,
    'active_preview_paths': activePreviewPaths,
    'active_preview_variant_id': activePreviewVariantId,
  };

  factory _AgentConversation.fromJson(Map<String, dynamic> json) {
    final now = DateTime.now();
    final rawMessages = json['messages'] as List? ?? const [];
    final messages = rawMessages
        .whereType<Map>()
        .map((item) => _AgentChatItem.fromJson(Map<String, dynamic>.from(item)))
        .toList();
    final retainedMessages = messages.length <= _AgentPageState._maxMessages
        ? messages
        : messages.sublist(messages.length - _AgentPageState._maxMessages);
    return _AgentConversation(
      id: json['id']?.toString() ?? now.microsecondsSinceEpoch.toString(),
      deviceKey: json['device_key']?.toString() ?? '',
      mode: json['mode']?.toString() == 'work'
          ? 'advanced'
          : (json['mode']?.toString() == 'chat'
                ? 'base'
                : json['mode']?.toString() ?? 'base'),
      title: json['title']?.toString() ?? '历史会话',
      createdAt: DateTime.tryParse(json['created_at']?.toString() ?? '') ?? now,
      updatedAt: DateTime.tryParse(json['updated_at']?.toString() ?? '') ?? now,
      messages: retainedMessages,
      inputTokens: (json['input_tokens'] as num?)?.toInt() ?? 0,
      outputTokens: (json['output_tokens'] as num?)?.toInt() ?? 0,
      projectId: json['project_id']?.toString(),
      activeTaskId: json['active_task_id']?.toString(),
      activePreviewPaths: _AgentPageState._agentPreviewPaths(
        json['active_preview_paths'],
      ),
      activePreviewVariantId: json['active_preview_variant_id']?.toString(),
    );
  }
}

const Object _unchangedAgentTaskId = Object();
const Object _unchangedAgentProjectId = Object();
const Object _unchangedAgentPreviewVariantId = Object();
