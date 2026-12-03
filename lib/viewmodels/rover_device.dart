import 'package:material_ui/material_ui.dart';

/// 一台可连接的 XLine 小车配置。
///
/// 页面添加设备后会创建该对象，[bridgeUrl] 根据 IP 和端口
/// 自动生成 WebSocket 地址。
class RoverDevice {
  const RoverDevice({
    required this.name,
    required this.ip,
    required this.port,
    required this.domainId,
    required this.type,
    required this.connected,
    this.deviceId = '',
  });

  final String name;
  final String ip;
  final int port;
  final int domainId;
  final String type;
  final bool connected;
  final String deviceId;

  bool get isConfigured => name.trim().isNotEmpty && ip.trim().isNotEmpty;

  String get bridgeUrl => 'ws://$ip:$port';

  RoverDevice withConnected(bool value) => RoverDevice(
    name: name,
    ip: ip,
    port: port,
    domainId: domainId,
    type: type,
    connected: value,
    deviceId: deviceId,
  );

  Map<String, dynamic> toJson() => {
    'name': name,
    'ip': ip,
    'port': port,
    'domain_id': domainId,
    'type': type,
    'device_id': deviceId,
  };

  factory RoverDevice.fromJson(
    Map<String, dynamic> json, {
    bool connected = false,
  }) {
    return RoverDevice(
      name: json['name']?.toString() ?? '',
      ip: json['ip']?.toString() ?? '',
      port: (json['port'] as num?)?.toInt() ?? 8000,
      domainId: (json['domain_id'] as num?)?.toInt() ?? 0,
      type: json['type']?.toString() ?? 'FastAPI Backend',
      connected: connected,
      deviceId: json['device_id']?.toString() ?? '',
    );
  }

  static const unconfigured = RoverDevice(
    name: '未配置小车',
    ip: '',
    port: 8000,
    domainId: 0,
    type: 'FastAPI Backend',
    connected: false,
    deviceId: '',
  );
}

/// App 到 FastAPI/ROS2 Bridge 的连接状态机。
enum BridgeState { disconnected, connecting, connected, failed }

/// 将连接状态转成界面可直接使用的文字和颜色。
extension BridgeStateLabel on BridgeState {
  String get label {
    switch (this) {
      case BridgeState.connecting:
        return '连接中';
      case BridgeState.connected:
        return '已连接';
      case BridgeState.failed:
        return '连接失败';
      case BridgeState.disconnected:
        return '未连接';
    }
  }

  Color get color {
    switch (this) {
      case BridgeState.connected:
        return const Color(0xff22c55e);
      case BridgeState.connecting:
        return const Color(0xfff59e0b);
      case BridgeState.failed:
        return const Color(0xffef4444);
      case BridgeState.disconnected:
        return const Color(0xff64748b);
    }
  }
}
