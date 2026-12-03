/// 一次连接结果的不可变数据快照。
///
/// [connected] 表示是否连接成功，[message] 用于向界面展示原因。
/// 当前连接主状态仍在 `main.dart` 中，后续拆分状态管理时可扩展此文件。
class ConnectionSnapshot {
  const ConnectionSnapshot({required this.connected, required this.message});

  final bool connected;
  final String message;
}

/// Identifies the device and connection that owns an asynchronous operation.
class ConnectionTicket {
  const ConnectionTicket(this.generation, this.host, this.port);
  final int generation;
  final String host;
  final int port;
  String get baseUrl => Uri(scheme: 'http', host: host, port: port).toString();
  bool matches(ConnectionTicket current) =>
      generation == current.generation &&
      host == current.host &&
      port == current.port;
}

/// A late completion must never unlock a newer request on another connection.
class ConnectionRequestSlot {
  ConnectionTicket? _owner;
  bool begin(ConnectionTicket ticket) {
    if (_owner?.matches(ticket) == true) return false;
    _owner = ticket;
    return true;
  }

  void finish(ConnectionTicket ticket) {
    if (identical(_owner, ticket)) _owner = null;
  }
}
