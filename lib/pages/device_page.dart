part of '../main.dart';

/// 设备管理页：切换小车、测试/断开连接、查看 Bridge 日志。
class _DevicePage extends StatelessWidget {
  const _DevicePage({
    required this.devices,
    required this.activeDevice,
    required this.message,
    required this.bridgeState,
    required this.logs,
    required this.previewMode,
    required this.apiReady,
    required this.backendOnline,
    required this.rosAvailable,
    required this.controlReady,
    required this.driveDeviceConnected,
    required this.motorDriverReady,
    required this.telemetryAgeMs,
    required this.localizationValid,
    required this.printerReady,
    required this.onAddDevice,
    required this.onDiscoverDevice,
    required this.onConnect,
    required this.onDelete,
    required this.onTestActive,
    required this.onDisconnect,
    required this.onProvisionWifi,
  });

  final List<RoverDevice> devices;
  final RoverDevice activeDevice;
  final String message;
  final BridgeState bridgeState;
  final List<String> logs;
  final bool previewMode;
  final bool apiReady;
  final bool backendOnline;
  final bool rosAvailable;
  final bool controlReady;
  final bool driveDeviceConnected;
  final bool motorDriverReady;
  final int? telemetryAgeMs;
  final bool localizationValid;
  final bool printerReady;
  final VoidCallback onAddDevice;
  final VoidCallback onDiscoverDevice;
  final ValueChanged<int> onConnect;
  final ValueChanged<int> onDelete;
  final VoidCallback onTestActive;
  final VoidCallback onDisconnect;
  final VoidCallback onProvisionWifi;

  @override
  Widget build(BuildContext context) {
    return ListView(
      key: const ValueKey('devices'),
      padding: const EdgeInsets.all(14),
      children: [
        _Panel(
          title: '设备管理',
          trailing: Wrap(
            spacing: 8,
            children: [
              OutlinedButton.icon(
                onPressed: onDiscoverDevice,
                icon: const Icon(Icons.radar_rounded),
                label: const Text('自动查找'),
              ),
              FilledButton.icon(
                onPressed: onAddDevice,
                icon: const Icon(Icons.add_rounded),
                label: const Text('添加'),
              ),
            ],
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(message, style: const TextStyle(color: Color(0xff94a3b8))),
              const SizedBox(height: 12),
              Wrap(
                spacing: 8,
                runSpacing: 4,
                crossAxisAlignment: WrapCrossAlignment.center,
                children: [
                  _StatusChip(
                    text: bridgeState.label,
                    color: bridgeState.color,
                  ),
                  TextButton.icon(
                    onPressed: onTestActive,
                    icon: const Icon(Icons.network_check_rounded),
                    label: const Text('连接测试'),
                  ),
                  TextButton.icon(
                    onPressed: onDisconnect,
                    icon: const Icon(Icons.link_off_rounded),
                    label: const Text('断开'),
                  ),
                ],
              ),
              const SizedBox(height: 12),
              OutlinedButton.icon(
                onPressed: onProvisionWifi,
                icon: const Icon(Icons.wifi_find_rounded),
                label: const Text('为小车接入 Wi-Fi'),
              ),
              const SizedBox(height: 12),
              for (var i = 0; i < devices.length; i++)
                _DeviceTile(
                  device: devices[i],
                  onConnect: () => onConnect(i),
                  onDelete: () => onDelete(i),
                ),
            ],
          ),
        ),
        const SizedBox(height: 14),
        _ConnectionDiagnostics(
          device: devices.isEmpty ? null : activeDevice,
          bridgeState: bridgeState,
          message: message,
          previewMode: previewMode,
          apiReady: apiReady,
          backendOnline: backendOnline,
          rosAvailable: rosAvailable,
          controlReady: controlReady,
          driveDeviceConnected: driveDeviceConnected,
          motorDriverReady: motorDriverReady,
          telemetryAgeMs: telemetryAgeMs,
          localizationValid: localizationValid,
          printerReady: printerReady,
        ),
        const SizedBox(height: 14),
        _Panel(
          title: 'Bridge 通信日志',
          trailing: const Text(
            'JSON ROS Bridge',
            style: TextStyle(color: Color(0xff94a3b8), fontSize: 12),
          ),
          child: ExpansionTile(
            tilePadding: EdgeInsets.zero,
            childrenPadding: EdgeInsets.zero,
            title: Text(
              logs.isEmpty ? '暂无日志' : '查看最近 ${logs.take(10).length} 条日志',
              style: const TextStyle(fontSize: 13, color: Color(0xff64748b)),
            ),
            children: [
              for (final line in logs.take(10))
                Align(
                  alignment: Alignment.centerLeft,
                  child: Padding(
                    padding: const EdgeInsets.symmetric(vertical: 4),
                    child: Text(
                      line,
                      style: const TextStyle(
                        color: Color(0xff64748b),
                        fontSize: 12,
                      ),
                    ),
                  ),
                ),
            ],
          ),
        ),
      ],
    );
  }
}

class _ConnectionDiagnostics extends StatelessWidget {
  const _ConnectionDiagnostics({
    required this.device,
    required this.bridgeState,
    required this.message,
    required this.previewMode,
    required this.apiReady,
    required this.backendOnline,
    required this.rosAvailable,
    required this.controlReady,
    required this.driveDeviceConnected,
    required this.motorDriverReady,
    required this.telemetryAgeMs,
    required this.localizationValid,
    required this.printerReady,
  });
  final RoverDevice? device;
  final BridgeState bridgeState;
  final String message;
  final bool previewMode;
  final bool apiReady;
  final bool backendOnline;
  final bool rosAvailable;
  final bool controlReady;
  final bool driveDeviceConnected;
  final bool motorDriverReady;
  final int? telemetryAgeMs;
  final bool localizationValid;
  final bool printerReady;

  @override
  Widget build(BuildContext context) {
    final connected = bridgeState == BridgeState.connected;
    final connecting = bridgeState == BridgeState.connecting;
    final telemetryReady = telemetryAgeMs != null && telemetryAgeMs! < 3000;
    final checks = <_DiagnosticCheck>[
      _DiagnosticCheck(
        '设备配置',
        device == null ? '未配置设备' : '${device!.ip}:${device!.port}',
        device != null,
      ),
      _DiagnosticCheck(
        '小车 HTTP API',
        previewMode
            ? '布局预览（未连接真实 API）'
            : !connected
            ? '等待 Bridge 连接'
            : apiReady
            ? '健康检查正常'
            : '未就绪',
        previewMode || connected && apiReady,
      ),
      _DiagnosticCheck(
        'FastAPI / ROS2 Bridge',
        connecting
            ? '正在连接'
            : connected
            ? backendOnline
                  ? '运行中'
                  : '后端未就绪'
            : '未连接',
        connected && backendOnline,
      ),
      _DiagnosticCheck(
        'ROS2 运行层',
        !connected
            ? '等待 Bridge 连接'
            : rosAvailable
            ? '运行中'
            : '未就绪',
        connected && rosAvailable,
      ),
      _DiagnosticCheck(
        '遥测链路',
        !connected
            ? '等待 Bridge 连接'
            : telemetryAgeMs == null
            ? '未上报'
            : telemetryReady
            ? '${telemetryAgeMs}ms 前更新'
            : '数据超时（${telemetryAgeMs}ms）',
        connected && telemetryReady,
      ),
      _DiagnosticCheck(
        'CAN 底盘',
        driveDeviceConnected ? '已连接' : '未连接',
        connected && driveDeviceConnected,
      ),
      _DiagnosticCheck(
        '电机驱动',
        motorDriverReady ? '运行中' : '未就绪',
        connected && motorDriverReady,
      ),
      _DiagnosticCheck(
        '运动控制',
        controlReady ? '已就绪' : '未就绪',
        connected && controlReady,
      ),
      _DiagnosticCheck(
        '定位',
        localizationValid ? '有效' : '无有效定位',
        connected && localizationValid,
      ),
      _DiagnosticCheck(
        '喷码机',
        printerReady ? '已就绪' : '未就绪',
        connected && printerReady,
      ),
    ];
    final allReady = connected && checks.skip(1).every((check) => check.ok);
    return _Panel(
      title: '连接诊断',
      trailing: _StatusChip(
        text: allReady
            ? '全部就绪'
            : connected
            ? '部分就绪'
            : connecting
            ? '检测中'
            : '需要处理',
        color: allReady
            ? const Color(0xff16a66a)
            : connected
            ? const Color(0xffb45309)
            : connecting
            ? const Color(0xff2563eb)
            : const Color(0xffb45309),
      ),
      child: Column(
        children: [
          for (final check in checks) _DiagnosticCheckRow(check: check),
          const Divider(height: 18),
          Align(
            alignment: Alignment.centerLeft,
            child: Text(
              message,
              maxLines: 2,
              overflow: TextOverflow.ellipsis,
              style: const TextStyle(fontSize: 12, color: Color(0xff64748b)),
            ),
          ),
        ],
      ),
    );
  }
}

class _DiagnosticCheck {
  const _DiagnosticCheck(this.title, this.detail, this.ok);
  final String title, detail;
  final bool ok;
}

class _DiagnosticCheckRow extends StatelessWidget {
  const _DiagnosticCheckRow({required this.check});
  final _DiagnosticCheck check;

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.symmetric(vertical: 5),
    child: Row(
      children: [
        Icon(
          check.ok
              ? Icons.check_circle_rounded
              : Icons.radio_button_unchecked_rounded,
          size: 18,
          color: check.ok ? const Color(0xff16a66a) : const Color(0xff94a3b8),
        ),
        const SizedBox(width: 9),
        Expanded(
          child: Text(
            check.title,
            style: const TextStyle(fontWeight: FontWeight.w700),
          ),
        ),
        Text(
          check.detail,
          style: TextStyle(
            fontSize: 12,
            color: check.ok ? const Color(0xff15803d) : const Color(0xff64748b),
          ),
        ),
      ],
    ),
  );
}

class _WifiProvisionSheet extends StatefulWidget {
  const _WifiProvisionSheet({
    required this.device,
    required this.onStatus,
    required this.onScan,
    required this.onConnect,
    required this.onConnectSaved,
    required this.onVerify,
    required this.onAddressChanged,
    required this.onReconnect,
    required this.onDiscover,
    required this.onDisconnect,
    required this.onForget,
  });

  final RoverDevice device;
  final Future<Map<String, dynamic>> Function() onStatus;
  final Future<Map<String, dynamic>> Function() onScan;
  final Future<Map<String, dynamic>> Function({
    required String ssid,
    required String password,
    required bool hidden,
  })
  onConnect;
  final Future<Map<String, dynamic>> Function(String ssid) onConnectSaved;
  final Future<Map<String, dynamic>> Function(String ssid) onVerify;
  final ValueChanged<String> onAddressChanged;
  final VoidCallback onReconnect;
  final Future<Map<String, dynamic>> Function(String ssid) onDiscover;
  final Future<Map<String, dynamic>> Function(String ssid) onDisconnect;
  final Future<Map<String, dynamic>> Function(String ssid) onForget;

  @override
  State<_WifiProvisionSheet> createState() => _WifiProvisionSheetState();
}

class _WifiProvisionSheetState extends State<_WifiProvisionSheet> {
  final ssidController = TextEditingController();
  final passwordController = TextEditingController();
  List<Map<String, dynamic>> networks = const [];
  List<Map<String, dynamic>> savedNetworks = const [];
  String status = '正在检查小车无线网卡...';
  bool loading = true;
  bool connecting = false;
  bool hidden = false;
  bool obscurePassword = true;
  String? currentSsid;
  String? selectedSsid;
  Map<String, dynamic> connectionDetails = const {};
  bool showConnectionDetails = false;
  bool manualEntry = false;
  bool statusIsError = false;
  int reconnectCountdown = 0;

  @override
  void initState() {
    super.initState();
    unawaited(_loadNetworks());
  }

  @override
  void dispose() {
    ssidController.dispose();
    passwordController.dispose();
    super.dispose();
  }

  Future<void> _loadNetworks() async {
    setState(() {
      loading = true;
      status = '正在扫描小车周边 Wi-Fi...';
      statusIsError = false;
      networks = const [];
      savedNetworks = const [];
    });
    try {
      final adapter = await widget.onStatus();
      if (adapter['available'] != true) {
        if (!mounted) return;
        setState(() => status = adapter['message']?.toString() ?? '小车无线网卡不可用');
        return;
      }
      final result = await widget.onScan();
      if (!mounted) return;
      final raw = result['networks'];
      setState(() {
        currentSsid = null;
        connectionDetails = adapter['connection'] is Map
            ? Map<String, dynamic>.from(adapter['connection'] as Map)
            : const {};
        final devices = adapter['wireless_devices'];
        if (devices is List) {
          for (final device in devices.whereType<Map>()) {
            final connection = device['connection']?.toString().trim();
            if (connection != null &&
                connection.isNotEmpty &&
                connection != '--') {
              currentSsid = connection;
              break;
            }
          }
        }
        networks = raw is List
            ? raw.whereType<Map>().map(Map<String, dynamic>.from).toList()
            : const [];
        final savedRaw = result['saved_networks'];
        savedNetworks = savedRaw is List
            ? savedRaw
                  .whereType<Map>()
                  .map(Map<String, dynamic>.from)
                  .where(
                    (network) =>
                        network['ssid']?.toString().trim().isNotEmpty == true,
                  )
                  .toList()
            : networks.where((network) => network['saved'] == true).toList();
        status = result['message']?.toString() ?? '扫描完成';
        statusIsError = result['ok'] != true;
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        status = '无法访问小车网络配置接口，请确认后端已同步';
        statusIsError = true;
      });
    } finally {
      if (mounted) setState(() => loading = false);
    }
  }

  Future<void> _connect() async {
    final ssid = ssidController.text.trim();
    if (ssid.isEmpty) {
      setState(() => status = '请选择或输入 Wi-Fi 名称');
      return;
    }
    final confirmed = await _confirmNetworkSwitch(ssid);
    if (!confirmed || !mounted) return;
    setState(() {
      connecting = true;
      status = '正在将 Wi-Fi 配置保存到小车...';
      statusIsError = false;
      reconnectCountdown = 0;
    });
    try {
      final result = await widget.onConnect(
        ssid: ssid,
        password: passwordController.text,
        hidden: hidden,
      );
      if (!mounted) return;
      _adoptConnectionAddress(result);
      final ok = result['ok'] == true;
      final errorCode = result['error_code']?.toString();
      setState(() {
        status = ok
            ? '配置已提交，小车正在切换到 $ssid。'
            : switch (errorCode) {
                'authentication_failed' => '密码错误或认证失败，请重新输入密码。',
                'network_unavailable' => '未找到该 Wi-Fi，请确认网络名称和信号。',
                _ => result['message']?.toString() ?? 'Wi-Fi 连接失败，请稍后重试。',
              };
        statusIsError = !ok;
      });
      if (ok) unawaited(_runReconnectCountdown(ssid));
    } catch (_) {
      if (!mounted) return;
      setState(() {
        status = '小车正在切换网络，App 会自动继续确认；请稍候再查看结果。';
        statusIsError = true;
      });
    } finally {
      if (mounted) setState(() => connecting = false);
    }
  }

  Future<void> _connectSaved(String ssid) async {
    final confirmed = await _confirmNetworkSwitch(ssid);
    if (!confirmed || !mounted) return;
    setState(() {
      connecting = true;
      status = '正在使用小车已保存的 Wi-Fi 配置...';
      statusIsError = false;
      reconnectCountdown = 0;
    });
    try {
      final result = await widget.onConnectSaved(ssid);
      if (!mounted) return;
      _adoptConnectionAddress(result);
      final ok = result['ok'] == true;
      setState(() {
        status = ok
            ? '小车正在切换到 $ssid，正在自动确认连接结果。'
            : _friendlyNetworkError(result);
        statusIsError = !ok;
      });
      if (ok) unawaited(_runReconnectCountdown(ssid));
    } catch (_) {
      if (mounted) {
        setState(() {
          status = '小车网络正在切换，App 暂时无法确认结果；请稍候重试。';
          statusIsError = true;
        });
      }
    } finally {
      if (mounted) setState(() => connecting = false);
    }
  }

  String _friendlyNetworkError(Map<String, dynamic> result) {
    return switch (result['error_code']?.toString()) {
      'authentication_failed' => '密码错误或认证失败，请重新输入密码。',
      'network_unavailable' => '未发现该 Wi-Fi，请确认小车附近有该网络。',
      'signal_weak' => 'Wi-Fi 信号太弱，请将小车移近路由器。',
      'ip_assignment_failed' => 'Wi-Fi 已连接，但小车未获取到 IP 地址。',
      'connection_timeout' => '连接超时，请确认信号后重试。',
      'profile_not_found' => '小车没有保存该网络，请重新输入密码连接。',
      'phone_not_on_target_wifi' => '请先将手机连接到目标 Wi-Fi，App 会自动寻找小车。',
      'backend_not_restored' => '小车已找到，但后端服务还未恢复，请稍候重试。',
      'network_not_connected' => '小车尚未连接到目标 Wi-Fi，请检查信号或重新输入密码。',
      _ => result['message']?.toString() ?? '小车连接 Wi-Fi 失败，请稍后重试。',
    };
  }

  void _adoptConnectionAddress(Map<String, dynamic> result) {
    final connection = result['connection'];
    if (connection is! Map) return;
    final ip = connection['ip_address']?.toString().trim();
    if (ip != null && ip.isNotEmpty) widget.onAddressChanged(ip);
  }

  Future<bool> _confirmNetworkSwitch(String ssid) async {
    final result = await showDialog<bool>(
      context: context,
      barrierDismissible: false,
      builder: (context) => AlertDialog(
        title: const Row(
          children: [
            Icon(Icons.warning_amber_rounded, color: Color(0xffb45309)),
            SizedBox(width: 8),
            Expanded(child: Text('确认切换小车网络')),
          ],
        ),
        content: Text(
          '即将让小车连接“$ssid”。此操作只修改小车的无线网络，不会修改平板或手机的 Wi-Fi。\n\n'
          '如果当前 App 是通过小车热点连接，切换期间可能暂时无法访问小车。切换完成后，请让手机连接同一个 Wi-Fi；App 会自动找到小车并更新地址。',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('取消'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text('确认切换'),
          ),
        ],
      ),
    );
    return result == true;
  }

  Future<void> _runReconnectCountdown(String ssid) async {
    String? verificationError;
    Map<String, dynamic>? discoveryResult;
    unawaited(
      widget
          .onDiscover(ssid)
          .then<void>((value) => discoveryResult = value)
          .catchError((_) {
            discoveryResult = {
              'ok': false,
              'error_code': 'phone_not_on_target_wifi',
            };
          }),
    );
    for (var seconds = 20; seconds > 0; seconds--) {
      if (!mounted) return;
      try {
        final verification = await widget
            .onVerify(ssid)
            .timeout(const Duration(seconds: 2));
        if (verification['verified'] == true) {
          if (!mounted) return;
          setState(() {
            reconnectCountdown = 0;
            connectionDetails = Map<String, dynamic>.from(verification);
            final ip = verification['ip_address']?.toString().trim();
            if (ip != null && ip.isNotEmpty) widget.onAddressChanged(ip);
            currentSsid = ssid;
            status = verification['error_code'] == 'signal_weak'
                ? '小车已连接，但 Wi-Fi 信号较弱。'
                : '小车已确认连接 $ssid。';
            statusIsError = false;
          });
          widget.onReconnect();
          return;
        }
        verificationError = verification['error_code']?.toString();
      } catch (_) {
        // The old address may be unreachable while the rover changes networks.
      }
      final discovered = discoveryResult;
      if (discovered != null) {
        if (discovered['ok'] == true) {
          if (!mounted) return;
          setState(() {
            reconnectCountdown = 0;
            currentSsid = ssid;
            final ip = discovered['ip_address']?.toString().trim();
            if (ip != null && ip.isNotEmpty) widget.onAddressChanged(ip);
            status = '已自动找到小车并恢复连接。';
            statusIsError = false;
          });
          widget.onReconnect();
          unawaited(_loadNetworks());
          return;
        }
        verificationError = discovered['error_code']?.toString();
        if (verificationError == 'backend_not_restored') break;
      }
      setState(() {
        reconnectCountdown = seconds;
        status = '小车正在切换网络，请勿重复提交。预计还需 $seconds 秒；切换期间 App 连接可能中断。';
        statusIsError = false;
      });
      await Future<void>.delayed(const Duration(seconds: 1));
    }
    if (!mounted) return;
    setState(() {
      reconnectCountdown = 0;
      status = switch (verificationError) {
        'authentication_failed' => 'Wi-Fi 密码错误，小车未能连接。请重新输入密码。',
        'signal_weak' => '目标 Wi-Fi 信号不足，请将小车移近路由器后重试。',
        'network_not_connected' => '小车尚未连接到 $ssid，请检查信号或重新输入密码。',
        'ip_assignment_failed' => '小车已关联 Wi-Fi，但未获取到 IP 地址。请检查路由器 DHCP 设置。',
        'backend_not_restored' => '已找到小车，但小车后端服务尚未恢复。请稍候点击重试。',
        'phone_not_on_target_wifi' => '请先将手机连接到“$ssid”；连接后 App 会自动寻找小车。',
        _ => '暂时未找到小车。请确认手机已连接“$ssid”，App 将在重新扫描时自动恢复。',
      };
      statusIsError = true;
    });
  }

  void _selectNetwork(String ssid) {
    setState(() {
      selectedSsid = ssid;
      ssidController.text = ssid;
      passwordController.clear();
      hidden = false;
      manualEntry = false;
      status = ssid == currentSsid ? '当前已连接此网络' : '请输入 $ssid 的密码';
    });
  }

  Future<bool> _confirmAction(
    String title,
    String message,
    String action,
  ) async {
    final result = await showDialog<bool>(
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
            onPressed: () => Navigator.pop(context, true),
            child: Text(action),
          ),
        ],
      ),
    );
    return result == true;
  }

  Future<void> _disconnect(String ssid) async {
    if (!await _confirmAction(
          '断开小车 Wi-Fi',
          '只会断开小车当前的“$ssid”，不会修改手机或平板 Wi-Fi。',
          '断开',
        ) ||
        !mounted) {
      return;
    }
    setState(() => status = '正在断开小车 Wi-Fi...');
    try {
      final result = await widget.onDisconnect(ssid);
      if (!mounted) return;
      setState(() {
        status = result['ok'] == true
            ? '小车已断开 Wi-Fi'
            : result['message']?.toString() ?? '断开失败';
        statusIsError = result['ok'] != true;
      });
      if (result['ok'] == true) unawaited(_loadNetworks());
    } catch (_) {
      if (mounted) {
        setState(() {
          status = '无法访问小车 Wi-Fi 接口';
          statusIsError = true;
        });
      }
    }
  }

  Future<void> _forget(String ssid) async {
    if (!await _confirmAction(
          '忘记此网络',
          '将从小车删除“$ssid”的已保存配置，之后需要重新输入密码。',
          '删除',
        ) ||
        !mounted) {
      return;
    }
    setState(() => status = '正在从小车删除 Wi-Fi 配置...');
    try {
      final result = await widget.onForget(ssid);
      if (!mounted) return;
      setState(() {
        status = result['ok'] == true
            ? '已从小车删除 $ssid'
            : result['message']?.toString() ?? '删除失败';
        statusIsError = result['ok'] != true;
      });
      if (result['ok'] == true) unawaited(_loadNetworks());
    } catch (_) {
      if (mounted) {
        setState(() {
          status = '无法访问小车 Wi-Fi 接口';
          statusIsError = true;
        });
      }
    }
  }

  Future<void> _showNetworkActions(
    String ssid, {
    required bool connected,
    required bool saved,
  }) async {
    if (!connected && !saved) {
      _selectNetwork(ssid);
      return;
    }
    final action = await showModalBottomSheet<String>(
      context: context,
      builder: (context) => SafeArea(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            ListTile(
              leading: Icon(
                connected ? Icons.link_off_rounded : Icons.wifi_rounded,
              ),
              title: Text(connected ? '断开此网络' : '连接此网络'),
              onTap: () =>
                  Navigator.pop(context, connected ? 'disconnect' : 'connect'),
            ),
            if (saved && !connected)
              ListTile(
                leading: const Icon(Icons.delete_outline_rounded),
                title: const Text('忘记此网络'),
                onTap: () => Navigator.pop(context, 'forget'),
              ),
          ],
        ),
      ),
    );
    if (!mounted || action == null) return;
    if (action == 'disconnect') return _disconnect(ssid);
    if (action == 'forget') return _forget(ssid);
    if (action == 'connect') return _connectSaved(ssid);
    _selectNetwork(ssid);
  }

  void _showManualEntry() {
    setState(() {
      selectedSsid = null;
      ssidController.clear();
      passwordController.clear();
      hidden = true;
      manualEntry = true;
      status = '请输入未出现在扫描结果中的 Wi-Fi 信息';
    });
  }

  Widget _networkTile(Map<String, dynamic> network, {required bool saved}) {
    final ssid = network['ssid']?.toString() ?? '';
    final signalValue = network['signal'];
    final signal = signalValue is num
        ? signalValue.toInt()
        : int.tryParse(signalValue?.toString() ?? '');
    final signalLabel = signal == null ? '--' : '$signal%';
    final connected = network['connected'] == true || ssid == currentSsid;
    final selected = selectedSsid == ssid;
    final secured = network['security']?.toString() != '开放网络';
    return ListTile(
      dense: true,
      selected: selected,
      selectedTileColor: const Color(0xffe8f5ef),
      shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(7)),
      leading: Icon(
        signal != null && signal < 40
            ? Icons.network_wifi_1_bar_rounded
            : signal != null && signal < 70
            ? Icons.network_wifi_2_bar_rounded
            : Icons.wifi_rounded,
        color: selected ? const Color(0xff168a60) : const Color(0xff334155),
      ),
      title: Text(ssid, style: const TextStyle(fontWeight: FontWeight.w700)),
      subtitle: Text(
        connected
            ? '当前已连接 · ${network['security'] ?? '当前网络'}'
            : saved
            ? '${network['connectable'] == false ? '已保存 · 当前不可见' : '已保存'}'
                  '${signal == null ? '' : ' · 信号 $signalLabel'}'
            : '附近未连接 · ${network['security'] ?? '未知加密'} · 信号 $signalLabel',
      ),
      trailing: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          if (connected)
            const Chip(
              label: Text('已连接'),
              visualDensity: VisualDensity.compact,
              labelStyle: TextStyle(fontSize: 11),
            )
          else if (saved)
            const Text(
              '已保存',
              style: TextStyle(
                color: Color(0xff64748b),
                fontSize: 11,
                fontWeight: FontWeight.w700,
              ),
            )
          else
            const Text(
              '可连接',
              style: TextStyle(
                color: Color(0xff168a60),
                fontSize: 11,
                fontWeight: FontWeight.w700,
              ),
            ),
          if (secured) ...[
            const SizedBox(width: 6),
            const Icon(Icons.lock_rounded, size: 16, color: Color(0xff94a3b8)),
          ],
          const SizedBox(width: 6),
          const Icon(Icons.chevron_right_rounded),
        ],
      ),
      onTap: () =>
          _showNetworkActions(ssid, connected: connected, saved: saved),
    );
  }

  Widget _connectionDetailsView() {
    if (connectionDetails.isEmpty) return const SizedBox.shrink();
    String value(String key) {
      final item = connectionDetails[key];
      return item == null || item.toString().isEmpty ? '--' : item.toString();
    }

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        TextButton.icon(
          onPressed: () =>
              setState(() => showConnectionDetails = !showConnectionDetails),
          icon: Icon(
            showConnectionDetails
                ? Icons.expand_less_rounded
                : Icons.expand_more_rounded,
          ),
          label: Text(showConnectionDetails ? '收起网络详情' : '查看网络详情'),
        ),
        if (showConnectionDetails)
          Padding(
            padding: const EdgeInsets.fromLTRB(12, 0, 12, 8),
            child: Wrap(
              spacing: 18,
              runSpacing: 6,
              children: [
                Text('IP 地址：${value('ip_address')}'),
                Text('网关：${value('gateway')}'),
                Text('信号：${value('signal')}%'),
                Text('连接时间：${value('connected_since')}'),
              ],
            ),
          ),
      ],
    );
  }

  @override
  Widget build(BuildContext context) {
    final keyboard = MediaQuery.of(context).viewInsets.bottom;
    return SafeArea(
      child: Padding(
        padding: EdgeInsets.fromLTRB(18, 18, 18, keyboard + 18),
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 620),
          child: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  children: [
                    const Icon(
                      Icons.wifi_find_rounded,
                      color: Color(0xff168a60),
                    ),
                    const SizedBox(width: 10),
                    const Expanded(
                      child: Text(
                        '配置小车 Wi-Fi',
                        style: TextStyle(
                          fontSize: 20,
                          fontWeight: FontWeight.w800,
                        ),
                      ),
                    ),
                    IconButton(
                      tooltip: '关闭',
                      onPressed: () => Navigator.pop(context),
                      icon: const Icon(Icons.close_rounded),
                    ),
                  ],
                ),
                const SizedBox(height: 8),
                Text(
                  '当前小车：${widget.device.name} · ${widget.device.ip}',
                  style: const TextStyle(
                    fontSize: 12,
                    color: Color(0xff64748b),
                  ),
                ),
                const SizedBox(height: 14),
                Container(
                  width: double.infinity,
                  padding: const EdgeInsets.all(12),
                  decoration: BoxDecoration(
                    color: const Color(0xffecfdf5),
                    borderRadius: BorderRadius.circular(8),
                    border: Border.all(color: const Color(0xffa7f3d0)),
                  ),
                  child: const Text(
                    'App 会通过当前连接把 Wi-Fi 名称和密码发送给小车，由小车自己的无线网卡连接目标网络。App 不会切换手机或平板 Wi-Fi。小车切换网络后，手机连接同一网络即可，App 会自动发现小车并更新地址。密码不会显示、保存到 App 或写入日志。',
                    style: TextStyle(
                      fontSize: 12,
                      height: 1.45,
                      color: Color(0xff166534),
                    ),
                  ),
                ),
                const SizedBox(height: 14),
                Row(
                  children: [
                    const Expanded(
                      child: Text(
                        '小车附近可用的 Wi-Fi',
                        style: TextStyle(fontWeight: FontWeight.w800),
                      ),
                    ),
                    IconButton(
                      tooltip: '重新扫描',
                      onPressed: loading ? null : _loadNetworks,
                      icon: loading
                          ? const SizedBox(
                              height: 18,
                              width: 18,
                              child: CircularProgressIndicator(strokeWidth: 2),
                            )
                          : const Icon(Icons.refresh_rounded),
                    ),
                  ],
                ),
                if (currentSsid != null) ...[
                  const Text(
                    '已连接',
                    style: TextStyle(
                      color: Color(0xff64748b),
                      fontWeight: FontWeight.w800,
                    ),
                  ),
                  const SizedBox(height: 4),
                  _networkTile(
                    networks.firstWhere(
                      (network) => network['ssid']?.toString() == currentSsid,
                      orElse: () => {
                        'ssid': currentSsid,
                        'connected': true,
                        'signal': null,
                        'security': '当前网络',
                      },
                    ),
                    saved: false,
                  ),
                  _connectionDetailsView(),
                  const SizedBox(height: 10),
                ],
                ...[
                  const Text(
                    '已保存的 WLAN',
                    style: TextStyle(
                      color: Color(0xff64748b),
                      fontWeight: FontWeight.w800,
                    ),
                  ),
                  const SizedBox(height: 4),
                  if (savedNetworks.every(
                    (network) => network['ssid']?.toString() == currentSsid,
                  ))
                    const Padding(
                      padding: EdgeInsets.symmetric(vertical: 8),
                      child: Text(
                        '暂无其他已保存的 WLAN',
                        style: TextStyle(
                          color: Color(0xff94a3b8),
                          fontSize: 12,
                        ),
                      ),
                    )
                  else
                    for (final network in savedNetworks)
                      if (network['ssid']?.toString() != currentSsid)
                        _networkTile(network, saved: true),
                  const SizedBox(height: 10),
                ],
                Builder(
                  builder: (context) {
                    final nearby = networks
                        .where(
                          (network) =>
                              network['ssid']?.toString() != currentSsid &&
                              !savedNetworks.any(
                                (saved) =>
                                    saved['ssid']?.toString() ==
                                    network['ssid']?.toString(),
                              ),
                        )
                        .toList();
                    return Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Row(
                          children: [
                            const Expanded(
                              child: Text(
                                '附近未连接的 WLAN',
                                style: TextStyle(
                                  color: Color(0xff64748b),
                                  fontWeight: FontWeight.w800,
                                ),
                              ),
                            ),
                            if (nearby.isNotEmpty)
                              Text(
                                '${nearby.length} 个网络',
                                style: const TextStyle(
                                  color: Color(0xff94a3b8),
                                  fontSize: 12,
                                ),
                              ),
                          ],
                        ),
                        const SizedBox(height: 4),
                        if (nearby.isEmpty && !loading)
                          Text(
                            status,
                            style: const TextStyle(
                              color: Color(0xff64748b),
                              fontSize: 12,
                            ),
                          )
                        else
                          ConstrainedBox(
                            constraints: const BoxConstraints(maxHeight: 240),
                            child: ListView.separated(
                              shrinkWrap: true,
                              itemCount: nearby.length,
                              separatorBuilder: (_, _) =>
                                  const Divider(height: 1),
                              itemBuilder: (context, index) =>
                                  _networkTile(nearby[index], saved: false),
                            ),
                          ),
                      ],
                    );
                  },
                ),
                const SizedBox(height: 8),
                TextButton.icon(
                  onPressed: connecting ? null : _showManualEntry,
                  icon: const Icon(Icons.add_rounded),
                  label: const Text('添加未显示的网络'),
                ),
                if (selectedSsid != null || manualEntry) ...[
                  const Divider(height: 20),
                  if (manualEntry)
                    TextField(
                      controller: ssidController,
                      maxLength: 32,
                      decoration: const InputDecoration(
                        labelText: 'Wi-Fi 名称（SSID）',
                        prefixIcon: Icon(Icons.wifi_rounded),
                      ),
                    )
                  else
                    Text(
                      '连接到 $selectedSsid',
                      style: const TextStyle(
                        fontSize: 16,
                        fontWeight: FontWeight.w800,
                      ),
                    ),
                  const SizedBox(height: 8),
                  TextField(
                    controller: passwordController,
                    obscureText: obscurePassword,
                    enableSuggestions: false,
                    autocorrect: false,
                    decoration: InputDecoration(
                      labelText: 'Wi-Fi 密码（开放网络可留空）',
                      prefixIcon: const Icon(Icons.lock_outline_rounded),
                      suffixIcon: IconButton(
                        tooltip: obscurePassword ? '显示密码' : '隐藏密码',
                        onPressed: () =>
                            setState(() => obscurePassword = !obscurePassword),
                        icon: Icon(
                          obscurePassword
                              ? Icons.visibility_outlined
                              : Icons.visibility_off_outlined,
                        ),
                      ),
                    ),
                  ),
                ],
                if (reconnectCountdown > 0) ...[
                  LinearProgressIndicator(value: reconnectCountdown / 15),
                  const SizedBox(height: 8),
                ],
                Text(
                  status,
                  style: TextStyle(
                    fontSize: 12,
                    color: statusIsError
                        ? const Color(0xffb91c1c)
                        : const Color(0xff64748b),
                    fontWeight: statusIsError ? FontWeight.w700 : null,
                  ),
                ),
                const SizedBox(height: 12),
                if (selectedSsid != null || manualEntry)
                  SizedBox(
                    width: double.infinity,
                    child: FilledButton.icon(
                      onPressed: connecting || reconnectCountdown > 0
                          ? null
                          : _connect,
                      icon: connecting
                          ? const SizedBox(
                              width: 18,
                              height: 18,
                              child: CircularProgressIndicator(
                                strokeWidth: 2,
                                color: Colors.white,
                              ),
                            )
                          : const Icon(Icons.wifi_password_rounded),
                      label: const Text('发送给小车并切换网络'),
                    ),
                  ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}

/// 添加小车的底部弹窗入口。
class _AddDeviceSheet extends StatefulWidget {
  const _AddDeviceSheet();

  @override
  State<_AddDeviceSheet> createState() => _AddDeviceSheetState();
}

/// 管理设备表单、输入校验和测试状态。
class _AddDeviceSheetState extends State<_AddDeviceSheet> {
  final nameController = TextEditingController();
  final ipController = TextEditingController();
  final portController = TextEditingController(text: '8000');
  final domainController = TextEditingController(text: '0');
  static const String type = 'FastAPI Backend';
  String testStatus = '未测试';
  bool testing = false;

  @override
  void dispose() {
    nameController.dispose();
    ipController.dispose();
    portController.dispose();
    domainController.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: EdgeInsets.fromLTRB(
        18,
        18,
        18,
        MediaQuery.of(context).viewInsets.bottom + 18,
      ),
      child: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                const Expanded(
                  child: Text(
                    '添加划线小车',
                    style: TextStyle(fontSize: 22, fontWeight: FontWeight.w900),
                  ),
                ),
                IconButton(
                  onPressed: () => Navigator.pop(context),
                  icon: const Icon(Icons.close_rounded),
                ),
              ],
            ),
            const SizedBox(height: 12),
            _Field(
              label: '设备名称',
              controller: nameController,
              icon: Icons.badge_rounded,
            ),
            _Field(
              label: '机器人 IP',
              controller: ipController,
              icon: Icons.router_rounded,
              keyboardType: TextInputType.number,
            ),
            Row(
              children: [
                Expanded(
                  child: _Field(
                    label: '端口',
                    controller: portController,
                    icon: Icons.settings_ethernet_rounded,
                    keyboardType: TextInputType.number,
                  ),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: _Field(
                    label: 'ROS Domain',
                    controller: domainController,
                    icon: Icons.hub_rounded,
                    keyboardType: TextInputType.number,
                  ),
                ),
              ],
            ),
            const SizedBox(height: 10),
            const _ConfigRow('连接类型', 'FastAPI ROS2 Bridge'),
            const SizedBox(height: 12),
            Container(
              width: double.infinity,
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                borderRadius: BorderRadius.circular(8),
                color: const Color(0xfff8fafc),
                border: Border.all(color: const Color(0xffdce3ea)),
              ),
              child: Text(
                '连接地址：ws://${ipController.text}:${portController.text}\n状态：$testStatus',
                style: const TextStyle(color: Color(0xffcbd5e1), height: 1.5),
              ),
            ),
            const SizedBox(height: 14),
            Row(
              children: [
                Expanded(
                  child: OutlinedButton.icon(
                    onPressed: testing ? null : _testConnection,
                    icon: testing
                        ? const SizedBox(
                            width: 18,
                            height: 18,
                            child: CircularProgressIndicator(strokeWidth: 2),
                          )
                        : const Icon(Icons.network_check_rounded),
                    label: const Text('连接测试'),
                  ),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: FilledButton.icon(
                    onPressed: _saveDevice,
                    icon: const Icon(Icons.save_rounded),
                    label: const Text('保存并连接'),
                  ),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }

  /// 请求后端 `/health`，只有收到 `ok: true` 才判定连接测试成功。
  Future<void> _testConnection() async {
    setState(() {
      testing = true;
      testStatus = '正在检查 FastAPI ROS2 Bridge...';
    });
    final ip = ipController.text.trim();
    final port = int.tryParse(portController.text.trim());
    String result;
    if (ip.isEmpty || port == null) {
      result = '失败：请填写有效的 IP 和端口';
    } else {
      final client = HttpClient()
        ..connectionTimeout = const Duration(seconds: 3);
      try {
        final request = await client.getUrl(
          Uri.parse('http://$ip:$port/health'),
        );
        final response = await request.close().timeout(
          const Duration(seconds: 4),
        );
        final body = await BackendClient.readText(response);
        final decoded = jsonDecode(body);
        result =
            response.statusCode == 200 &&
                decoded is Map &&
                decoded['ok'] == true
            ? '测试通过：后端健康检查正常'
            : '失败：后端响应无效';
      } catch (error) {
        result = '失败：无法访问后端';
      } finally {
        client.close(force: true);
      }
    }
    if (!mounted) return;
    setState(() {
      testing = false;
      testStatus = result;
    });
  }

  /// 校验必填项，生成 [RoverDevice] 并关闭弹窗。
  void _saveDevice() {
    final ip = ipController.text.trim();
    final name = nameController.text.trim();
    final port = int.tryParse(portController.text.trim()) ?? 8000;
    final domainId = int.tryParse(domainController.text.trim()) ?? 0;
    if (ip.isEmpty || name.isEmpty) {
      setState(() => testStatus = '失败：设备名称和 IP 不能为空');
      return;
    }
    Navigator.pop(
      context,
      RoverDevice(
        name: name,
        ip: ip,
        port: port,
        domainId: domainId,
        type: type,
        connected: true,
      ),
    );
  }
}
