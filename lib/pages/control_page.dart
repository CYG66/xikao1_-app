part of '../main.dart';

double? parseLinearSpeedInput(String input) {
  final value = double.tryParse(input.trim());
  if (value == null ||
      !value.isFinite ||
      value < 0.01 ||
      value > AppConstants.maxLinearVelocity) {
    return null;
  }
  return value;
}

/// 手动控制页：速度调节和摇杆底盘控制。
class _ControlPage extends StatelessWidget {
  const _ControlPage({
    required this.linearSpeed,
    required this.angularSpeed,
    required this.currentLinearVelocity,
    required this.currentAngularVelocity,
    required this.onLinearSpeedChanged,
    required this.onAngularSpeedChanged,
    required this.onDriveCommand,
    required this.printerStatus,
    required this.onPrinterChanged,
    this.fixedLayout = false,
    this.showPrinterPanel = true,
    this.translucent = false,
    this.showTopic = true,
    this.showHeader = true,
    this.showSettings = true,
    this.showQuickSpeed = true,
    this.showSpeedPanel = false,
  });

  final double linearSpeed;
  final double angularSpeed;
  final double currentLinearVelocity;
  final double currentAngularVelocity;
  final ValueChanged<double> onLinearSpeedChanged;
  final ValueChanged<double> onAngularSpeedChanged;
  final void Function(double linear, double angular) onDriveCommand;
  final Map<String, dynamic> printerStatus;
  final void Function(String printerName, bool active) onPrinterChanged;
  final bool fixedLayout;
  final bool showPrinterPanel;
  final bool translucent;
  final bool showTopic;
  final bool showHeader;
  final bool showSettings;
  final bool showQuickSpeed;
  final bool showSpeedPanel;

  @override
  Widget build(BuildContext context) {
    final drive = _Panel(
      title: '遥控底盘',
      backgroundColor: translucent
          ? Colors.white.withValues(alpha: 0.06)
          : Colors.white,
      expandChild: fixedLayout,
      showHeader: showHeader,
      trailing: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Text(
            '当前 ${currentLinearVelocity.toStringAsFixed(2)}m/s · ${currentAngularVelocity.toStringAsFixed(2)}rad/s',
            style: const TextStyle(color: Color(0xff64748b), fontSize: 12),
          ),
          if (showQuickSpeed) ...[
            const SizedBox(width: 2),
            _SpeedQuickMenu(
              linearSpeed: linearSpeed,
              onLinearSpeedChanged: onLinearSpeedChanged,
              onAngularSpeedChanged: onAngularSpeedChanged,
            ),
          ],
          if (showSettings) ...[
            const SizedBox(width: 4),
            IconButton(
              tooltip: '控制设置',
              onPressed: () => _showControlSettings(context),
              icon: const Icon(Icons.tune_rounded, size: 20),
            ),
          ],
        ],
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (showSpeedPanel) ...[
            _ControlSettingsPanel(
              linearSpeed: linearSpeed,
              angularSpeed: angularSpeed,
              onLinearSpeedChanged: onLinearSpeedChanged,
              onAngularSpeedChanged: onAngularSpeedChanged,
              translucent: translucent,
            ),
            const SizedBox(height: 8),
          ],
          if (!showHeader) ...[
            Padding(
              padding: const EdgeInsets.only(bottom: 2),
              child: Row(
                mainAxisAlignment: MainAxisAlignment.center,
                children: [
                  Text(
                    '${currentLinearVelocity.toStringAsFixed(2)}m/s · '
                    '${currentAngularVelocity.toStringAsFixed(2)}rad/s',
                    style: const TextStyle(
                      color: Color(0xff64748b),
                      fontSize: 12,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                  if (showQuickSpeed) ...[
                    const SizedBox(width: 2),
                    _SpeedQuickMenu(
                      linearSpeed: linearSpeed,
                      onLinearSpeedChanged: onLinearSpeedChanged,
                      onAngularSpeedChanged: onAngularSpeedChanged,
                    ),
                  ],
                  if (showSettings) ...[
                    const SizedBox(width: 2),
                    IconButton(
                      tooltip: '控制设置',
                      onPressed: () => _showControlSettings(context),
                      icon: const Icon(Icons.tune_rounded, size: 18),
                      visualDensity: VisualDensity.compact,
                      padding: EdgeInsets.zero,
                      constraints: const BoxConstraints.tightFor(
                        width: 28,
                        height: 28,
                      ),
                    ),
                  ],
                ],
              ),
            ),
            const SizedBox(height: 4),
          ],
          if (showTopic) ...[
            const Text(
              '/tablet_cmd_vel',
              style: TextStyle(color: Color(0xff64748b), fontSize: 12),
            ),
            const SizedBox(height: 8),
          ],
          if (fixedLayout)
            Expanded(
              child: _Joystick(
                maxLinearSpeed: linearSpeed,
                maxAngularSpeed: angularSpeed,
                onCommand: onDriveCommand,
              ),
            )
          else
            _Joystick(
              maxLinearSpeed: linearSpeed,
              maxAngularSpeed: angularSpeed,
              onCommand: onDriveCommand,
            ),
        ],
      ),
    );
    return LayoutBuilder(
      builder: (context, constraints) {
        final content = Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Expanded(child: drive),
            if (showPrinterPanel) ...[
              const SizedBox(height: 8),
              _PrinterTogglePanel(
                status: printerStatus,
                onSprayChanged: onPrinterChanged,
                translucent: translucent,
              ),
            ],
          ],
        );
        if (fixedLayout && constraints.hasBoundedHeight) {
          return SizedBox.expand(child: content);
        }
        return SingleChildScrollView(
          key: const ValueKey('control'),
          padding: EdgeInsets.all(constraints.maxWidth < 840 ? 16 : 24),
          physics: fixedLayout ? const NeverScrollableScrollPhysics() : null,
          child: Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 760),
              child: Column(
                children: [
                  drive,
                  if (showPrinterPanel) ...[
                    const SizedBox(height: 12),
                    _PrinterTogglePanel(
                      status: printerStatus,
                      onSprayChanged: onPrinterChanged,
                      translucent: translucent,
                    ),
                  ],
                ],
              ),
            ),
          ),
        );
      },
    );
  }

  Future<void> _showControlSettings(BuildContext context) async {
    await showDialog<void>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: const Text('控制设置'),
        contentPadding: const EdgeInsets.fromLTRB(24, 12, 24, 8),
        content: SizedBox(
          width: 520,
          child: _ControlSettingsPanel(
            linearSpeed: linearSpeed,
            angularSpeed: angularSpeed,
            onLinearSpeedChanged: onLinearSpeedChanged,
            onAngularSpeedChanged: onAngularSpeedChanged,
            onSaved: () => Navigator.pop(dialogContext),
          ),
        ),
        actions: const [],
      ),
    );
  }
}

/// 图2样式的控制设置面板：预设档位 + 线速度/角速度滑块 + 恢复默认/保存设置。
/// 档位数值与原有快捷速度保持一致：
/// 慢速 0.05 / 标准 0.10 / 快速 1.00（角速度 0.2 / 0.3 / 0.4）。
class _ControlSettingsPanel extends StatefulWidget {
  const _ControlSettingsPanel({
    required this.linearSpeed,
    required this.angularSpeed,
    required this.onLinearSpeedChanged,
    required this.onAngularSpeedChanged,
    this.translucent = false,
    this.onSaved,
  });

  final double linearSpeed;
  final double angularSpeed;
  final ValueChanged<double> onLinearSpeedChanged;
  final ValueChanged<double> onAngularSpeedChanged;
  final bool translucent;

  /// 保存成功后的回调（例如对话框关闭）。
  final VoidCallback? onSaved;

  @override
  State<_ControlSettingsPanel> createState() => _ControlSettingsPanelState();
}

class _ControlSettingsPanelState extends State<_ControlSettingsPanel> {
  late double _draftLinear;
  late double _draftAngular;

  static const Color _accent = Color(0xFF1F7A3D); // 深绿交互
  static const Color _background = Color(0xFFF1F8F1); // 浅绿底
  static const Color _text = Color(0xFF233322);

  @override
  void initState() {
    super.initState();
    _draftLinear = widget.linearSpeed.clamp(
      0.01,
      AppConstants.maxLinearVelocity,
    );
    _draftAngular = widget.angularSpeed.clamp(
      0.1,
      AppConstants.maxAngularVelocity,
    );
  }

  String _presetOf(double linear) {
    if ((linear - 0.05).abs() < 0.0001) return 'slow';
    if ((linear - AppConstants.defaultLinearVelocity).abs() < 0.0001) {
      return 'standard';
    }
    if ((linear - AppConstants.maxLinearVelocity).abs() < 0.0001) {
      return 'fast';
    }
    return 'standard';
  }

  void _applyPreset(String value) {
    setState(() {
      switch (value) {
        case 'slow':
          _draftLinear = 0.05;
          _draftAngular = 0.2;
        case 'fast':
          _draftLinear = AppConstants.maxLinearVelocity;
          _draftAngular = AppConstants.maxAngularVelocity;
        default:
          _draftLinear = AppConstants.defaultLinearVelocity;
          _draftAngular = 0.3;
      }
    });
  }

  void _restoreDefault() {
    setState(() {
      _draftLinear = AppConstants.defaultLinearVelocity;
      _draftAngular = 0.3;
    });
  }

  void _save() {
    widget.onLinearSpeedChanged(_draftLinear);
    widget.onAngularSpeedChanged(_draftAngular);
    widget.onSaved?.call();
  }

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: const EdgeInsets.fromLTRB(12, 10, 12, 12),
      decoration: BoxDecoration(
        color: widget.translucent
            ? _background.withValues(alpha: 0.92)
            : _background,
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: _accent.withValues(alpha: 0.25)),
      ),
      child: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              const Icon(Icons.tune_rounded, size: 16, color: _accent),
              const SizedBox(width: 6),
              const Text(
                '控制设置',
                style: TextStyle(
                  fontSize: 13,
                  fontWeight: FontWeight.w700,
                  color: _text,
                ),
              ),
            ],
          ),
          const SizedBox(height: 10),
          const Text(
            '预设档位',
            style: TextStyle(fontSize: 12, fontWeight: FontWeight.w600),
          ),
          const SizedBox(height: 6),
          SegmentedButton<String>(
            showSelectedIcon: false,
            style: SegmentedButton.styleFrom(
              selectedBackgroundColor: _accent,
              selectedForegroundColor: Colors.white,
              foregroundColor: _accent,
              visualDensity: VisualDensity.compact,
              side: const BorderSide(color: _accent),
              textStyle: const TextStyle(
                fontSize: 12,
                fontWeight: FontWeight.w600,
              ),
            ),
            segments: const [
              ButtonSegment(value: 'slow', label: Text('慢速')),
              ButtonSegment(value: 'standard', label: Text('标准')),
              ButtonSegment(value: 'fast', label: Text('快速')),
            ],
            selected: <String>{_presetOf(_draftLinear)},
            onSelectionChanged: (selected) => _applyPreset(selected.first),
          ),
          const SizedBox(height: 12),
          _SpeedSettingRow(
            label: '线速度',
            valueLabel: '${_draftLinear.toStringAsFixed(2)} m/s',
            value: _draftLinear,
            min: 0.01,
            max: AppConstants.maxLinearVelocity,
            divisions: 99,
            onChanged: (value) => setState(() => _draftLinear = value),
          ),
          const SizedBox(height: 8),
          _SpeedSettingRow(
            label: '角速度',
            valueLabel: '${_draftAngular.toStringAsFixed(1)} rad/s',
            value: _draftAngular,
            min: 0.1,
            max: AppConstants.maxAngularVelocity,
            divisions: 3,
            onChanged: (value) => setState(() => _draftAngular = value),
          ),
          const SizedBox(height: 10),
          Row(
            mainAxisAlignment: MainAxisAlignment.end,
            children: [
              OutlinedButton.icon(
                onPressed: _restoreDefault,
                style: OutlinedButton.styleFrom(
                  foregroundColor: _accent,
                  side: const BorderSide(color: _accent),
                  visualDensity: VisualDensity.compact,
                ),
                icon: const Icon(Icons.refresh_rounded, size: 16),
                label: const Text('恢复默认'),
              ),
              const SizedBox(width: 8),
              FilledButton.icon(
                onPressed: _save,
                style: FilledButton.styleFrom(
                  backgroundColor: _accent,
                  foregroundColor: Colors.white,
                  visualDensity: VisualDensity.compact,
                ),
                icon: const Icon(Icons.save_rounded, size: 16),
                label: const Text('保存设置'),
              ),
            ],
          ),
        ],
      ),
    );
  }
}

class _SpeedQuickMenu extends StatelessWidget {
  const _SpeedQuickMenu({
    required this.linearSpeed,
    required this.onLinearSpeedChanged,
    required this.onAngularSpeedChanged,
  });

  final double linearSpeed;
  final ValueChanged<double> onLinearSpeedChanged;
  final ValueChanged<double> onAngularSpeedChanged;

  /// 与 [_showControlSettings] 的预设档位保持一致：
  /// 慢速 0.05 / 标准 0.10 / 快速 1.00（角速度 0.2 / 0.3 / 0.4）。
  String _currentPreset() {
    if ((linearSpeed - 0.05).abs() < 0.0001) return 'slow';
    if ((linearSpeed - AppConstants.defaultLinearVelocity).abs() < 0.0001) {
      return 'standard';
    }
    if ((linearSpeed - AppConstants.maxLinearVelocity).abs() < 0.0001) {
      return 'fast';
    }
    return 'custom';
  }

  void _applyPreset(String value) {
    switch (value) {
      case 'slow':
        onLinearSpeedChanged(0.05);
        onAngularSpeedChanged(0.2);
      case 'fast':
        onLinearSpeedChanged(AppConstants.maxLinearVelocity);
        onAngularSpeedChanged(AppConstants.maxAngularVelocity);
      default:
        onLinearSpeedChanged(AppConstants.defaultLinearVelocity);
        onAngularSpeedChanged(0.3);
    }
  }

  Future<void> _selectSpeed(BuildContext context, String value) async {
    if (value != 'custom') {
      _applyPreset(value);
      return;
    }
    final controller = TextEditingController(
      text: linearSpeed.toStringAsFixed(2),
    );
    String? errorText;
    try {
      final selected = await showDialog<double>(
        context: context,
        builder: (dialogContext) {
          return StatefulBuilder(
            builder: (context, setDialogState) => AlertDialog(
              title: const Text('自定义线速度'),
              content: Column(
                mainAxisSize: MainAxisSize.min,
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  TextField(
                    controller: controller,
                    autofocus: true,
                    keyboardType: const TextInputType.numberWithOptions(
                      decimal: true,
                    ),
                    inputFormatters: [
                      TextInputFormatter.withFunction((oldValue, newValue) {
                        return RegExp(r'^\d*\.?\d{0,3}$')
                                .hasMatch(newValue.text)
                            ? newValue
                            : oldValue;
                      }),
                    ],
                    decoration: InputDecoration(
                      labelText: '线速度',
                      suffixText: 'm/s',
                      hintText:
                          '0.01 - ${AppConstants.maxLinearVelocity.toStringAsFixed(2)}',
                      errorText: errorText,
                    ),
                    onChanged: (_) {
                      if (errorText != null) {
                        setDialogState(() => errorText = null);
                      }
                    },
                  ),
                  const SizedBox(height: 8),
                  Text(
                    '可设置范围：0.01 - ${AppConstants.maxLinearVelocity.toStringAsFixed(2)} m/s',
                    style: const TextStyle(
                      fontSize: 12,
                      color: Color(0xff64748b),
                    ),
                  ),
                ],
              ),
              actions: [
                TextButton(
                  onPressed: () => Navigator.pop(dialogContext),
                  child: const Text('取消'),
                ),
                FilledButton(
                  onPressed: () {
                    final speed = parseLinearSpeedInput(controller.text);
                    if (speed == null) {
                      setDialogState(
                        () => errorText =
                            '请输入 0.01 - '
                            '${AppConstants.maxLinearVelocity.toStringAsFixed(2)} 之间的速度',
                      );
                      return;
                    }
                    Navigator.pop(dialogContext, speed);
                  },
                  child: const Text('应用'),
                ),
              ],
            ),
          );
        },
      );
      if (selected != null) onLinearSpeedChanged(selected);
    } finally {
      controller.dispose();
    }
  }

  @override
  Widget build(BuildContext context) {
    final current = _currentPreset();
    return PopupMenuButton<String>(
      tooltip: '快捷速度',
      initialValue: current,
      icon: const Icon(Icons.speed_rounded, size: 20),
      onSelected: (value) => _selectSpeed(context, value),
      itemBuilder: (context) => [
        const PopupMenuItem(
          value: 'slow',
          child: Row(
            children: [
              Icon(Icons.slow_motion_video_rounded, size: 18),
              SizedBox(width: 8),
              Text('慢速 0.05 m/s'),
            ],
          ),
        ),
        const PopupMenuItem(
          value: 'standard',
          child: Row(
            children: [
              Icon(Icons.play_arrow_rounded, size: 18),
              SizedBox(width: 8),
              Text('标准 0.10 m/s'),
            ],
          ),
        ),
        const PopupMenuItem(
          value: 'fast',
          child: Row(
            children: [
              Icon(Icons.fast_forward_rounded, size: 18),
              SizedBox(width: 8),
              Text('快速 1.00 m/s'),
            ],
          ),
        ),
        PopupMenuItem(
          value: 'custom',
          child: Row(
            children: [
              const Icon(Icons.tune_rounded, size: 18),
              const SizedBox(width: 8),
              Text(
                current == 'custom'
                    ? '自定义 ${linearSpeed.toStringAsFixed(2)} m/s'
                    : '自定义速度…',
              ),
            ],
          ),
        ),
      ],
    );
  }
}

class _PrinterTogglePanel extends StatelessWidget {
  const _PrinterTogglePanel({
    required this.status,
    required this.onSprayChanged,
    this.translucent = false,
  });

  final Map<String, dynamic> status;
  final void Function(String printerName, bool spraying) onSprayChanged;
  final bool translucent;

  @override
  Widget build(BuildContext context) {
    final printers =
        status.keys
            .where((key) => key.startsWith('printer_') && status[key] is Map)
            .map((key) => key.substring('printer_'.length))
            .toList()
          ..sort();
    return _Panel(
      title: '喷码机开关',
      backgroundColor: translucent
          ? Colors.white.withValues(alpha: 0.06)
          : Colors.white,
      trailing: const Icon(Icons.print_rounded, size: 19),
      child: printers.isEmpty
          ? const SizedBox(
              height: 42,
              child: Align(
                alignment: Alignment.centerLeft,
                child: Text('未检测到喷码机'),
              ),
            )
          : Column(
              children: [
                for (final name in printers)
                  _PrinterSwitchRow(
                    name: name,
                    status: Map<String, dynamic>.from(
                      status['printer_$name'] as Map,
                    ),
                    onActiveChanged: (value) => onSprayChanged(name, value),
                  ),
              ],
            ),
    );
  }
}

class _PrinterSwitchRow extends StatelessWidget {
  const _PrinterSwitchRow({
    required this.name,
    required this.status,
    required this.onActiveChanged,
  });

  final String name;
  final Map<String, dynamic> status;
  final ValueChanged<bool> onActiveChanged;

  @override
  Widget build(BuildContext context) {
    final connected = status['connected'] == true;
    final spraying = connected && status['spraying'] == true;
    final sprayState =
        status['spray_state']?.toString() ?? (spraying ? 'spraying' : 'idle');
    final busy = sprayState == 'starting' || sprayState == 'stopping';
    final requestedValue = sprayState == 'starting' ? true : spraying;
    final stateLabel = switch (sprayState) {
      'starting' => '正在开启',
      'stopping' => '正在关闭',
      'spraying' => '喷墨中',
      'triggered_unverified' => '已触发·待确认',
      'error' => '操作失败',
      _ => '喷墨',
    };
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 2),
      child: Row(
        children: [
          const Icon(Icons.print_rounded, color: Color(0xff16a66a), size: 20),
          const SizedBox(width: 8),
          Expanded(
            child: Text(
              name.toUpperCase(),
              style: const TextStyle(fontWeight: FontWeight.w700),
            ),
          ),
          _StatusChip(
            text: connected ? '已连接' : '未连接',
            color: connected
                ? const Color(0xff16a66a)
                : const Color(0xff64748b),
          ),
          const SizedBox(width: 10),
          if (busy) ...[
            const SizedBox(
              width: 15,
              height: 15,
              child: CircularProgressIndicator(strokeWidth: 2),
            ),
            const SizedBox(width: 6),
          ],
          Text(
            stateLabel,
            style: TextStyle(
              color: sprayState == 'error'
                  ? const Color(0xffdc2626)
                  : const Color(0xff64748b),
            ),
          ),
          Switch(
            value: requestedValue,
            onChanged: connected && !busy ? onActiveChanged : null,
          ),
        ],
      ),
    );
  }
}

class _PrinterControlPanel extends StatelessWidget {
  const _PrinterControlPanel({
    required this.enabled,
    required this.status,
    required this.onPrinterChanged,
    required this.onPrinterEnabledChanged,
    required this.onPrinterCommand,
    required this.onPrinterRawCommand,
  });

  final bool enabled;
  final Map<String, dynamic> status;
  final void Function(String printerName, bool active) onPrinterChanged;
  final void Function(String printerName, bool enabled) onPrinterEnabledChanged;
  final void Function(String printerName, String action) onPrinterCommand;
  final void Function(String printerName, String jsonData) onPrinterRawCommand;

  @override
  Widget build(BuildContext context) {
    final printers =
        status.keys
            .where((key) => key.startsWith('printer_') && status[key] is Map)
            .map((key) => key.substring('printer_'.length))
            .toList()
          ..sort();
    return _Panel(
      title: '喷码机控制',
      trailing: _StatusChip(
        text: enabled ? 'Ready' : 'Off',
        color: enabled ? const Color(0xff16a66a) : const Color(0xff64748b),
      ),
      child: Column(
        children: [
          if (printers.isEmpty)
            const Padding(
              padding: EdgeInsets.symmetric(vertical: 18),
              child: Text('未检测到已配置的喷码机'),
            ),
          for (var index = 0; index < printers.length; index++) ...[
            _PrinterControlRow(
              name: printers[index],
              status: Map<String, dynamic>.from(
                status['printer_${printers[index]}'] as Map,
              ),
              onActive: (active) => onPrinterChanged(printers[index], active),
              onEnabled: (value) =>
                  onPrinterEnabledChanged(printers[index], value),
              onCommand: (action) => onPrinterCommand(printers[index], action),
              onRawCommand: (jsonData) =>
                  onPrinterRawCommand(printers[index], jsonData),
            ),
            if (index != printers.length - 1) const Divider(height: 20),
          ],
        ],
      ),
    );
  }
}

class _SpeedSettingRow extends StatelessWidget {
  const _SpeedSettingRow({
    required this.label,
    required this.valueLabel,
    required this.value,
    required this.min,
    required this.max,
    required this.divisions,
    required this.onChanged,
  });

  final String label;
  final String valueLabel;
  final double value;
  final double min;
  final double max;
  final int divisions;
  final ValueChanged<double> onChanged;

  @override
  Widget build(BuildContext context) => Column(
    children: [
      Row(
        children: [
          Expanded(
            child: Text(
              label,
              style: const TextStyle(fontWeight: FontWeight.w700),
            ),
          ),
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
            decoration: BoxDecoration(
              color: const Color(0xffe8f5ef),
              borderRadius: BorderRadius.circular(8),
            ),
            child: Text(
              valueLabel,
              style: const TextStyle(
                color: Color(0xff0f8a5f),
                fontWeight: FontWeight.w700,
              ),
            ),
          ),
        ],
      ),
      Slider(
        value: value,
        min: min,
        max: max,
        divisions: divisions,
        onChanged: onChanged,
      ),
    ],
  );
}

class _PrinterControlRow extends StatelessWidget {
  const _PrinterControlRow({
    required this.name,
    required this.status,
    required this.onActive,
    required this.onEnabled,
    required this.onCommand,
    required this.onRawCommand,
  });

  final String name;
  final Map<String, dynamic> status;
  final ValueChanged<bool> onActive;
  final ValueChanged<bool> onEnabled;
  final ValueChanged<String> onCommand;
  final ValueChanged<String> onRawCommand;

  @override
  Widget build(BuildContext context) {
    final connected = status['connected'] == true;
    final enabled = status['enabled'] == true;
    final autoConnect = status['auto_connect'] == true;
    final spraying = connected && status['spraying'] == true;
    final sprayState =
        status['spray_state']?.toString() ?? (spraying ? 'spraying' : 'idle');
    final sprayBusy = sprayState == 'starting' || sprayState == 'stopping';
    final sprayRequested = sprayState == 'starting' || spraying;
    final sprayLabel = switch (sprayState) {
      'starting' => '正在开启',
      'stopping' => '正在关闭',
      'spraying' => '喷墨中',
      'error' => '操作失败',
      _ => '待机',
    };
    final inkValue = status['ink_level'] is num
        ? (status['ink_level'] as num).toDouble().clamp(0.0, 100.0)
        : null;
    return Column(
      children: [
        SwitchListTile(
          contentPadding: EdgeInsets.zero,
          value: sprayRequested,
          onChanged: connected && !sprayBusy ? onActive : null,
          title: Text('${name.toUpperCase()} 喷码机'),
          subtitle: Text(
            connected
                ? '${status['status']?.toString() ?? '已连接'} · $sprayLabel'
                : '未连接',
          ),
        ),
        SwitchListTile(
          contentPadding: EdgeInsets.zero,
          value: autoConnect,
          onChanged: onEnabled,
          title: const Text('自动连接'),
          subtitle: const Text('对应 printer/set_enabled'),
        ),
        Row(
          children: [
            const Expanded(
              child: Text(
                '剩余用量',
                style: TextStyle(fontWeight: FontWeight.w700),
              ),
            ),
            Text(
              inkValue == null ? '设备未提供' : '${inkValue.toStringAsFixed(0)}%',
            ),
          ],
        ),
        if (inkValue != null) ...[
          const SizedBox(height: 6),
          LinearProgressIndicator(value: inkValue / 100, minHeight: 7),
        ],
        const SizedBox(height: 8),
        Row(
          children: [
            Expanded(
              child: OutlinedButton.icon(
                onPressed: connected && enabled
                    ? () => onCommand('test_print')
                    : null,
                icon: const Icon(Icons.science_rounded),
                label: const Text('测试'),
              ),
            ),
            const SizedBox(width: 10),
            Expanded(
              child: OutlinedButton.icon(
                onPressed: connected ? () => onCommand('stop_print') : null,
                icon: const Icon(Icons.stop_circle_rounded),
                label: const Text('停止'),
              ),
            ),
          ],
        ),
        const SizedBox(height: 8),
        SizedBox(
          width: double.infinity,
          child: OutlinedButton.icon(
            onPressed: connected ? () => _showRawCommandDialog(context) : null,
            icon: const Icon(Icons.data_object_rounded),
            label: const Text('JSON 命令'),
          ),
        ),
      ],
    );
  }

  Future<void> _showRawCommandDialog(BuildContext context) async {
    final controller = TextEditingController(text: '{\n  "EU2L": {}\n}');
    final result = await showDialog<String>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text('${name.toUpperCase()} JSON 命令'),
        content: SizedBox(
          width: 520,
          child: TextField(
            controller: controller,
            minLines: 6,
            maxLines: 12,
            decoration: const InputDecoration(border: OutlineInputBorder()),
          ),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context),
            child: const Text('取消'),
          ),
          FilledButton(
            onPressed: () {
              try {
                final decoded = jsonDecode(controller.text);
                if (decoded is! Map) throw const FormatException();
                Navigator.pop(context, jsonEncode(decoded));
              } catch (_) {
                ScaffoldMessenger.of(
                  context,
                ).showSnackBar(const SnackBar(content: Text('请输入有效的 JSON 对象')));
              }
            },
            child: const Text('发送'),
          ),
        ],
      ),
    );
    controller.dispose();
    if (result != null) onRawCommand(result);
  }
}
