/// App 的全局默认参数。
///
/// 常用修改点：默认小车 IP、端口、ROS Domain 和设备名称。
/// 这些只是新安装 App 时的初始值，用户在设备页可以再次修改。
class AppConstants {
  const AppConstants._();

  static const appTitle = 'Dashes';
  static const roverTitle = 'Dashes 划线小车';
  static const defaultPort = 8000;
  static const defaultDomainId = 0;
  static const defaultBridgeType = 'FastAPI Backend';
  static const defaultLinearVelocity = 0.10;
  static const maxLinearVelocity = 1.00;
  static const maxAngularVelocity = 0.40;
  // FastAPI AgentChatRequest.message uses Python's Unicode code-point length.
  static const maxAgentMessageLength = 2000;
  static bool isAgentMessageWithinLimit(String message) =>
      message.runes.length <= maxAgentMessageLength;

  /// UI-only preview for screenshots and layout work. Real builds default off.
  static const layoutPreviewMode = bool.fromEnvironment(
    'XLINE_LAYOUT_PREVIEW',
    defaultValue: false,
  );

  /// WebSocket 连接成功后 App 会自动订阅的 ROS2 话题。
  static const coreTopics = [
    '/imu',
    '/robot_pose',
    '/reflector_position',
    '/printer_status',
  ];
}
