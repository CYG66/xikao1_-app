part of '../main.dart';

Map<String, int> extractDatabaseCounts(Object? value) {
  if (value is! Map || value['ok'] != true || value['counts'] is! Map) {
    return const {};
  }
  return Map<String, dynamic>.from(value['counts'] as Map)
      .map((key, count) => MapEntry(key, (count as num?)?.toInt() ?? 0));
}

Map<String, dynamic> extractDatabaseCleanupResult(Object? value) {
  if (value is! Map || value['ok'] != true) return const {};
  final result = Map<String, dynamic>.from(value);
  if (result['backup'] is! Map || result['integrity'] is! Map) return const {};
  return result;
}

class _SettingsPage extends StatelessWidget {
  const _SettingsPage({
    required this.device,
    required this.clientId,
    required this.previewMode,
    required this.localizationSource,
    required this.onAddDevice,
    required this.onOpenDevices,
    required this.bridgeState,
    required this.printerStatus,
    required this.printerStatusData,
    required this.onPrinterChanged,
    required this.onPrinterEnabledChanged,
    required this.onPrinterCommand,
    required this.onPrinterRawCommand,
  });

  final RoverDevice device;
  final String clientId;
  final bool previewMode;
  final String localizationSource;
  final VoidCallback onAddDevice;
  final VoidCallback onOpenDevices;
  final BridgeState bridgeState;
  final String printerStatus;
  final Map<String, dynamic> printerStatusData;
  final void Function(String, bool) onPrinterChanged;
  final void Function(String, bool) onPrinterEnabledChanged;
  final void Function(String, String) onPrinterCommand;
  final void Function(String, String) onPrinterRawCommand;

  @override
  Widget build(BuildContext context) {
    return ListView(
      key: const ValueKey('settings'),
      padding: const EdgeInsets.all(14),
      children: [
        _Panel(
          title: '连接配置',
          trailing: Wrap(
            spacing: 4,
            runSpacing: 4,
            crossAxisAlignment: WrapCrossAlignment.center,
            children: [
              IconButton(
                tooltip: '数据维护',
                onPressed: () => Navigator.of(context).push(
                  MaterialPageRoute(
                    builder: (_) => _DatabaseMaintenancePage(
                      device: device,
                      previewMode: previewMode,
                    ),
                  ),
                ),
                icon: const Icon(Icons.storage_rounded),
              ),
              TextButton.icon(
                onPressed: onOpenDevices,
                icon: const Icon(Icons.devices_rounded),
                label: const Text('设备管理'),
              ),
            ],
          ),
          child: Column(
            children: [
              _ConfigRow('当前设备', device.name),
              _ConfigRow('机器人 IP', device.ip),
              _ConfigRow('Bridge', device.bridgeUrl),
              _ConfigRow('ROS Domain ID', '${device.domainId}'),
              _ConfigRow('连接状态', bridgeState.label),
              const SizedBox(height: 8),
              Align(
                alignment: Alignment.centerLeft,
                child: TextButton.icon(
                  onPressed: onAddDevice,
                  icon: const Icon(Icons.add_link_rounded),
                  label: const Text('添加设备'),
                ),
              ),
            ],
          ),
        ),
        const SizedBox(height: 14),
        _Panel(
          title: 'ROS2 接口',
          child: Column(
            children: [
              _ConfigRow('定位来源', _localizationLabel),
              _ConfigRow('手动控制', '/tablet_cmd_vel'),
              _ConfigRow('路径规划', '/plan_path'),
              _ConfigRow('任务执行', '/execute_plan'),
            ],
          ),
        ),
        const SizedBox(height: 14),
        _AiSettingsPanel(
          device: device,
          clientId: clientId,
          bridgeConnected: bridgeState == BridgeState.connected,
        ),
      ],
    );
  }

  String get _localizationLabel {
    switch (localizationSource) {
      case 'ln150_imu':
        return 'LN150 + IMU';
      case 'odom_imu_relative':
        return '轮速里程计 + IMU（相对定位）';
      default:
        return '未就绪';
    }
  }
}

class _DatabaseMaintenancePage extends StatefulWidget {
  const _DatabaseMaintenancePage({
    required this.device,
    required this.previewMode,
  });

  final RoverDevice device;
  final bool previewMode;

  @override
  State<_DatabaseMaintenancePage> createState() =>
      _DatabaseMaintenancePageState();
}

class _DatabaseMaintenancePageState extends State<_DatabaseMaintenancePage> {
  Map<String, dynamic> summary = const {};
  Map<String, dynamic> integrity = const {};
  Map<String, dynamic> migrations = const {};
  bool loading = true;
  String? error;
  int retentionDays = 30;

  Uri _uri(String path) =>
      Uri.parse('http://${widget.device.ip}:${widget.device.port}$path');

  @override
  void initState() {
    super.initState();
    unawaited(_load());
  }

  Future<Map<String, dynamic>> _request(String path, {Object? body}) async {
    final client = HttpClient()..connectionTimeout = const Duration(seconds: 4);
    try {
      final request = body == null
          ? await client.getUrl(_uri(path))
          : await client.postUrl(_uri(path));
      request.headers.contentType = ContentType.json;
      if (body != null) request.write(jsonEncode(body));
      final response = await request.close().timeout(
        const Duration(seconds: 8),
      );
      final decoded = jsonDecode(await BackendClient.readText(response));
      if (response.statusCode != 200 || decoded is! Map) {
        throw const FormatException('数据库接口响应无效');
      }
      return Map<String, dynamic>.from(decoded);
    } finally {
      client.close(force: true);
    }
  }

  Future<void> _load() async {
    setState(() {
      loading = true;
      error = null;
    });
    if (widget.previewMode) {
      setState(() {
        summary = {
          'ok': true,
          'path': '/var/lib/dashes/xline.db',
          'counts': {
            'projects': 6,
            'design_versions': 12,
            'execution_tasks': 9,
            'telemetry': 864,
            'audit_logs': 38,
            'ai_case_memory': 5,
          },
          'latest_telemetry_at': '2026-09-14T10:30:00Z',
        };
        integrity = {
          'ok': true,
          'checks': ['ok'],
          'database_bytes': 2359296,
          'wal_bytes': 81920,
          'reclaimable_bytes': 40960,
          'backup_count': 3,
        };
        migrations = {'ok': true, 'current_version': 3};
        loading = false;
      });
      return;
    }
    try {
      final values = await Future.wait([
        _request('/api/database/summary'),
        _request('/api/database/integrity'),
        _request('/api/database/migrations'),
      ]);
      if (!mounted) return;
      setState(() {
        summary = values[0];
        integrity = values[1];
        migrations = values[2];
      });
    } catch (exception) {
      if (mounted) setState(() => error = '无法读取数据库状态：$exception');
    } finally {
      if (mounted) setState(() => loading = false);
    }
  }

  Future<void> _backup() async {
    if (widget.previewMode) return _previewNotice();
    setState(() => loading = true);
    try {
      final result = await _request('/api/database/backup', body: const {});
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('备份完成：${result['path'] ?? '小车本地'}')),
      );
      await _load();
    } catch (exception) {
      if (mounted) _notice('备份失败：$exception');
    } finally {
      if (mounted) setState(() => loading = false);
    }
  }

  Future<void> _cleanup() async {
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('清理历史数据'),
        content: Text('将删除 $retentionDays 天前的遥测、AI 工具审计和失败案例。项目、图纸及任务记录不会删除。'),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('取消'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text('确认清理'),
          ),
        ],
      ),
    );
    if (confirmed != true) return;
    if (widget.previewMode) return _previewNotice();
    setState(() => loading = true);
    try {
      final result = await _request(
        '/api/database/cleanup',
        body: {
          'retention_days': retentionDays,
          'targets': ['telemetry', 'audit_logs', 'ai_case_memory'],
        },
      );
      if (!mounted) return;
      final completed = extractDatabaseCleanupResult(result);
      if (completed.isEmpty) {
        throw const FormatException('后端未返回备份或完整性验证结果');
      }
      await _load();
      if (!mounted) return;
      final backup = Map<String, dynamic>.from(completed['backup'] as Map);
      final verified =
          Map<String, dynamic>.from(completed['integrity'] as Map)['ok'] ==
          true;
      await showDialog<void>(
        context: context,
        builder: (context) => AlertDialog(
          title: Text(verified ? '清理完成' : '清理完成，但验证异常'),
          content: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text('已清理 ${completed['deleted_total'] ?? 0} 条历史记录。'),
              const SizedBox(height: 8),
              Text(verified ? '清理后数据库完整性验证通过。' : '请停止继续维护并检查小车后端日志。'),
              const SizedBox(height: 8),
              SelectableText(
                '恢复备份：${backup['path'] ?? '未返回路径'}',
                style: const TextStyle(color: Color(0xff64748b)),
              ),
            ],
          ),
          actions: [
            FilledButton(
              onPressed: () => Navigator.pop(context),
              child: const Text('完成'),
            ),
          ],
        ),
      );
    } catch (exception) {
      if (mounted) _notice('清理失败：$exception');
    } finally {
      if (mounted) setState(() => loading = false);
    }
  }

  void _previewNotice() => _notice('布局预览模式不会修改真实数据库');

  void _notice(String message) => ScaffoldMessenger.of(context)
    ..hideCurrentSnackBar()
    ..showSnackBar(SnackBar(content: Text(message)));

  String _size(Object? bytes) {
    final value = (bytes as num?)?.toDouble() ?? 0;
    return value >= 1024 * 1024
        ? '${(value / 1024 / 1024).toStringAsFixed(1)} MB'
        : '${(value / 1024).toStringAsFixed(1)} KB';
  }

  @override
  Widget build(BuildContext context) {
    final counts = extractDatabaseCounts(summary);
    final healthy = integrity['ok'] == true;
    return Scaffold(
      appBar: AppBar(
        title: const Text('数据维护'),
        actions: [
          IconButton(
            tooltip: '刷新',
            onPressed: loading ? null : _load,
            icon: const Icon(Icons.refresh_rounded),
          ),
        ],
      ),
      body: loading && summary.isEmpty
          ? const Center(child: CircularProgressIndicator())
          : error != null && summary.isEmpty
          ? Center(
              child: FilledButton.icon(
                onPressed: _load,
                icon: const Icon(Icons.refresh_rounded),
                label: Text(error!),
              ),
            )
          : ListView(
              padding: const EdgeInsets.all(14),
              children: [
                _Panel(
                  title: '数据库状态',
                  trailing: _StatusChip(
                    text: healthy ? '完整性正常' : '需要检查',
                    color: healthy
                        ? const Color(0xff22c55e)
                        : const Color(0xffdc2626),
                  ),
                  child: Column(
                    children: [
                      _ConfigRow('数据库', _size(integrity['database_bytes'])),
                      _ConfigRow('写入日志', _size(integrity['wal_bytes'])),
                      _ConfigRow(
                        '可回收空间',
                        _size(integrity['reclaimable_bytes']),
                      ),
                      _ConfigRow(
                        '结构版本',
                        '${migrations['current_version'] ?? '-'}',
                      ),
                      _ConfigRow('已有备份', '${integrity['backup_count'] ?? 0} 份'),
                      _ConfigRow(
                        '最近遥测',
                        summary['latest_telemetry_at']?.toString() ?? '暂无数据',
                      ),
                    ],
                  ),
                ),
                const SizedBox(height: 14),
                _Panel(
                  title: '记录数量',
                  child: Wrap(
                    spacing: 10,
                    runSpacing: 10,
                    children: [
                      _DatabaseCount('项目', counts['projects'] ?? 0),
                      _DatabaseCount('图纸版本', counts['design_versions'] ?? 0),
                      _DatabaseCount('执行任务', counts['execution_tasks'] ?? 0),
                      _DatabaseCount('遥测', counts['telemetry'] ?? 0),
                      _DatabaseCount('工具审计', counts['audit_logs'] ?? 0),
                      _DatabaseCount('AI 案例', counts['ai_case_memory'] ?? 0),
                    ],
                  ),
                ),
                const SizedBox(height: 14),
                _Panel(
                  title: '维护操作',
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      OutlinedButton.icon(
                        onPressed: loading ? null : _backup,
                        icon: const Icon(Icons.backup_outlined),
                        label: const Text('创建一致性备份'),
                      ),
                      const SizedBox(height: 10),
                      DropdownButtonFormField<int>(
                        initialValue: retentionDays,
                        decoration: _inputDecoration(
                          '历史数据保留时间',
                          Icons.history_toggle_off_rounded,
                        ),
                        items: const [7, 30, 90, 180]
                            .map(
                              (days) => DropdownMenuItem(
                                value: days,
                                child: Text('保留最近 $days 天'),
                              ),
                            )
                            .toList(),
                        onChanged: loading
                            ? null
                            : (value) => setState(
                                () => retentionDays = value ?? retentionDays,
                              ),
                      ),
                      const SizedBox(height: 10),
                      FilledButton.icon(
                        onPressed: loading ? null : _cleanup,
                        icon: const Icon(Icons.cleaning_services_outlined),
                        label: const Text('清理过期历史'),
                      ),
                      const SizedBox(height: 8),
                      const Text(
                        '仅清理遥测、工具审计和 AI 案例；不会删除项目、图纸或任务记录。',
                        style: TextStyle(color: Color(0xff64748b)),
                      ),
                    ],
                  ),
                ),
              ],
            ),
    );
  }
}

class _DatabaseCount extends StatelessWidget {
  const _DatabaseCount(this.label, this.count);

  final String label;
  final int count;

  @override
  Widget build(BuildContext context) => SizedBox(
    width: 140,
    child: DecoratedBox(
      decoration: BoxDecoration(
        color: const Color(0xfff8fafc),
        border: Border.all(color: const Color(0xffe2e8f0)),
        borderRadius: BorderRadius.circular(8),
      ),
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(label, style: const TextStyle(color: Color(0xff64748b))),
            const SizedBox(height: 4),
            Text(
              '$count',
              style: const TextStyle(fontSize: 20, fontWeight: FontWeight.w700),
            ),
          ],
        ),
      ),
    ),
  );
}

class _AiSettingsPanel extends StatefulWidget {
  const _AiSettingsPanel({
    required this.device,
    required this.clientId,
    required this.bridgeConnected,
  });

  final RoverDevice device;
  final String clientId;
  final bool bridgeConnected;

  @override
  State<_AiSettingsPanel> createState() => _AiSettingsPanelState();
}

class _AiSettingsPanelState extends State<_AiSettingsPanel> {
  static const Map<String, String> providerLabels = {
    'openai': 'OpenAI',
    'anthropic': 'Claude（Anthropic）',
    'gemini': 'Gemini（Google）',
    'deepseek': 'DeepSeek',
    'qwen': '通义千问（Qwen）',
    'kimi': 'Kimi（月之暗面）',
    'glm': '智谱 GLM',
    'minimax': 'MiniMax',
    'local': '本地诊断助手（零 Token）',
  };

  static const Map<String, List<String>> modelsByProvider = {
    'openai': ['gpt-5.1', 'gpt-5-mini', 'gpt-5-nano', 'gpt-4.1'],
    'anthropic': ['claude-opus-5', 'claude-sonnet-5', 'claude-haiku-4-5'],
    'gemini': [
      'gemini-3.6-flash',
      'gemini-3.5-flash',
      'gemini-3.1-pro-preview',
      'gemini-2.5-pro',
    ],
    'deepseek': [
      'deepseek-flash',
      'deepseek-chat',
      'deepseek-reasoner',
      'deepseek-v4-pro',
    ],
    'qwen': ['qwen3.7-max', 'qwen3.7-plus', 'qwen3.6-flash'],
    'kimi': ['kimi-k2.5', 'kimi-k2-thinking', 'moonshot-v1-auto'],
    'glm': ['glm-5', 'glm-4.7', 'glm-4.5-air'],
    'minimax': ['MiniMax-M2.7', 'MiniMax-M2.7-highspeed', 'MiniMax-M2.5'],
    'local': ['xline-local-diagnostics'],
  };

  final TextEditingController apiKeyController = TextEditingController();
  String mode = 'deepseek';
  String model = 'deepseek-flash';
  bool apiKeyConfigured = false;
  Set<String> configuredProviders = {};
  bool showApiKey = false;
  bool loading = false;
  String message = '连接小车后读取 AI 配置';
  int _configRequestGeneration = 0;

  @override
  void initState() {
    super.initState();
    if (widget.bridgeConnected) unawaited(_load());
  }

  @override
  void didUpdateWidget(covariant _AiSettingsPanel oldWidget) {
    super.didUpdateWidget(oldWidget);
    final deviceChanged =
        oldWidget.device.ip != widget.device.ip ||
        oldWidget.device.port != widget.device.port ||
        oldWidget.device.deviceId != widget.device.deviceId ||
        oldWidget.clientId != widget.clientId;
    if (deviceChanged) {
      _configRequestGeneration++;
      apiKeyController.clear();
      apiKeyConfigured = false;
      configuredProviders = {};
      mode = 'deepseek';
      model = modelsByProvider[mode]!.first;
      message = widget.bridgeConnected ? '正在读取新设备的 AI 配置' : '连接新设备后读取 AI 配置';
    }
    if (widget.bridgeConnected &&
        (deviceChanged || !oldWidget.bridgeConnected)) {
      unawaited(_load());
    }
  }

  @override
  void dispose() {
    apiKeyController.dispose();
    super.dispose();
  }

  Future<Map<String, dynamic>> _request(String method, {Object? body}) async {
    final client = HttpClient()..connectionTimeout = const Duration(seconds: 4);
    try {
      final uri = Uri(
        scheme: 'http',
        host: widget.device.ip,
        port: widget.device.port,
        path: '/api/agent/config',
        queryParameters: {'client_id': widget.clientId},
      );
      final request = method == 'GET'
          ? await client.getUrl(uri)
          : await client.postUrl(uri);
      request.headers.contentType = ContentType.json;
      if (body != null) request.write(jsonEncode(body));
      final response = await request.close().timeout(
        const Duration(seconds: 6),
      );
      final text = await BackendClient.readText(response);
      final decoded = jsonDecode(text);
      if (response.statusCode != 200 || decoded is! Map) {
        throw const FormatException('AI 配置响应无效');
      }
      return Map<String, dynamic>.from(decoded);
    } finally {
      client.close(force: true);
    }
  }

  Future<void> _load() async {
    final requestGeneration = ++_configRequestGeneration;
    setState(() => loading = true);
    try {
      final result = await _request('GET');
      if (!mounted || requestGeneration != _configRequestGeneration) return;
      setState(() {
        final loadedMode = result['mode']?.toString() ?? 'deepseek';
        mode = modelsByProvider.containsKey(loadedMode)
            ? loadedMode
            : 'deepseek';
        final loadedModel = result['model']?.toString();
        model = modelsByProvider[mode]!.contains(loadedModel)
            ? loadedModel!
            : modelsByProvider[mode]!.first;
        apiKeyConfigured = result['api_key_configured'] == true;
        configuredProviders =
            ((result['configured_providers'] as List?) ?? const [])
                .map((item) => item.toString())
                .toSet();
        message = '配置已同步';
      });
    } catch (_) {
      if (mounted && requestGeneration == _configRequestGeneration) {
        setState(() => message = '无法读取后端 AI 配置');
      }
    } finally {
      if (mounted && requestGeneration == _configRequestGeneration) {
        setState(() => loading = false);
      }
    }
  }

  Future<void> _save() async {
    if (!widget.bridgeConnected) {
      setState(() => message = '请先连接小车');
      return;
    }
    setState(() {
      loading = true;
      message = '正在保存...';
    });
    try {
      final result = await _request(
        'POST',
        body: {
          'mode': mode,
          'model': model,
          if (apiKeyController.text.trim().isNotEmpty)
            'api_key': apiKeyController.text.trim(),
          'clear_api_key': false,
          'client_id': widget.clientId,
        },
      );
      if (!mounted) return;
      setState(() {
        apiKeyConfigured = result['api_key_configured'] == true;
        configuredProviders =
            ((result['configured_providers'] as List?) ?? const [])
                .map((item) => item.toString())
                .toSet();
        apiKeyController.clear();
        message = 'AI 配置已保存';
      });
    } catch (_) {
      if (mounted) setState(() => message = '保存失败，请检查后端连接');
    } finally {
      if (mounted) setState(() => loading = false);
    }
  }

  Future<void> _clearApiKey() async {
    if (!widget.bridgeConnected) {
      setState(() => message = '请先连接小车');
      return;
    }
    setState(() => loading = true);
    try {
      final result = await _request(
        'POST',
        body: {
          'mode': mode,
          'model': model,
          'clear_api_key': true,
          'client_id': widget.clientId,
        },
      );
      if (!mounted) return;
      setState(() {
        apiKeyConfigured = result['api_key_configured'] == true;
        configuredProviders =
            ((result['configured_providers'] as List?) ?? const [])
                .map((item) => item.toString())
                .toSet();
        apiKeyController.clear();
        message = 'API Key 已清除';
      });
    } catch (_) {
      if (mounted) setState(() => message = '清除失败，请检查后端连接');
    } finally {
      if (mounted) setState(() => loading = false);
    }
  }

  Future<void> _testConnection() async {
    if (!widget.bridgeConnected) {
      setState(() => message = '请先连接小车');
      return;
    }
    setState(() {
      loading = true;
      message = '正在测试 AI 服务...';
    });
    try {
      final result = await BackendClient(
        'http://${widget.device.ip}:${widget.device.port}',
      ).testAgentConnection(widget.clientId);
      if (!mounted) return;
      setState(() => message = result['message']?.toString() ?? '测试完成');
    } catch (_) {
      if (mounted) setState(() => message = '测试失败，请检查网络和后端');
    } finally {
      if (mounted) setState(() => loading = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final cloudProvider = mode != 'local';
    final serviceReady = !cloudProvider || apiKeyConfigured;
    final availableModels = modelsByProvider[mode]!;
    return _Panel(
      title: 'AI 服务',
      trailing: _StatusChip(
        text: serviceReady ? '可用' : '缺少 API Key',
        color: serviceReady ? const Color(0xff22c55e) : const Color(0xfff59e0b),
      ),
      child: Column(
        children: [
          DropdownButtonFormField<String>(
            key: ValueKey('agent-mode-$mode'),
            initialValue: mode,
            decoration: _inputDecoration('AI 类型', Icons.psychology_rounded),
            items: providerLabels.entries
                .map(
                  (entry) => DropdownMenuItem(
                    value: entry.key,
                    child: Text(
                      configuredProviders.contains(entry.key)
                          ? '${entry.value}  ·  已配置'
                          : entry.value,
                      overflow: TextOverflow.ellipsis,
                    ),
                  ),
                )
                .toList(),
            onChanged: loading
                ? null
                : (value) => setState(() {
                    mode = value ?? mode;
                    model = modelsByProvider[mode]!.first;
                    apiKeyConfigured = configuredProviders.contains(mode);
                    apiKeyController.clear();
                    message = mode == 'local' ? '本地模式无需密钥' : '请选择模型并保存配置';
                  }),
          ),
          const SizedBox(height: 12),
          DropdownButtonFormField<String>(
            key: ValueKey('agent-model-$model-$mode'),
            initialValue: availableModels.contains(model)
                ? model
                : availableModels.first,
            decoration: _inputDecoration('模型', Icons.memory_rounded),
            items: availableModels
                .map((item) => DropdownMenuItem(value: item, child: Text(item)))
                .toList(),
            onChanged: !loading
                ? (value) => setState(() => model = value ?? model)
                : null,
          ),
          const SizedBox(height: 10),
          if (cloudProvider) ...[
            TextField(
              controller: apiKeyController,
              obscureText: !showApiKey,
              enableSuggestions: false,
              autocorrect: false,
              decoration:
                  _inputDecoration(
                    apiKeyConfigured ? 'API Key（已配置，留空则保持）' : 'API Key',
                    Icons.key_rounded,
                  ).copyWith(
                    suffixIcon: IconButton(
                      tooltip: showApiKey ? '隐藏 API Key' : '显示 API Key',
                      onPressed: () => setState(() => showApiKey = !showApiKey),
                      icon: Icon(
                        showApiKey ? Icons.visibility_off : Icons.visibility,
                      ),
                    ),
                  ),
            ),
            const SizedBox(height: 8),
            _ConfigRow('密钥状态', apiKeyConfigured ? '已安全保存在小车' : '未配置'),
          ],
          Align(
            alignment: Alignment.centerLeft,
            child: Text(
              message,
              style: const TextStyle(color: Color(0xff94a3b8)),
            ),
          ),
          const SizedBox(height: 12),
          Row(
            children: [
              Expanded(
                child: OutlinedButton.icon(
                  onPressed: loading ? null : _testConnection,
                  icon: const Icon(Icons.wifi_tethering_rounded),
                  label: const Text('测试连接'),
                ),
              ),
              if (cloudProvider && apiKeyConfigured) ...[
                const SizedBox(width: 10),
                IconButton.outlined(
                  tooltip: '清除 API Key',
                  onPressed: loading ? null : _clearApiKey,
                  icon: const Icon(Icons.delete_outline_rounded),
                ),
              ],
            ],
          ),
          const SizedBox(height: 10),
          SizedBox(
            width: double.infinity,
            child: FilledButton.icon(
              onPressed: loading ? null : _save,
              icon: loading
                  ? const SizedBox(
                      width: 18,
                      height: 18,
                      child: CircularProgressIndicator(strokeWidth: 2),
                    )
                  : const Icon(Icons.save_rounded),
              label: const Text('保存 AI 配置'),
            ),
          ),
        ],
      ),
    );
  }
}
