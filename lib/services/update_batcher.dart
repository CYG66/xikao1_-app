import 'dart:convert';
import 'dart:async';

/// Coalesces bursts while keeping writes ordered. A failed write retains the
/// latest snapshot for an explicit retry; it never retries hardware commands.
class LatestValueWriter<T> {
  LatestValueWriter({
    required this.write,
    required this.onError,
    this.delay = const Duration(milliseconds: 200),
  });
  final Future<void> Function(T) write;
  final void Function(Object) onError;
  final Duration delay;
  Timer? _timer;
  T? _pending;
  Future<void>? _active;
  void schedule(T value) {
    _pending = value;
    _timer ??= Timer(delay, () {
      _timer = null;
      unawaited(flush());
    });
  }

  Future<void> flush() async {
    _timer?.cancel();
    _timer = null;
    if (_active != null) {
      await _active;
      return;
    }
    _active = _drain();
    await _active;
    _active = null;
  }

  Future<void> _drain() async {
    while (_pending != null) {
      final value = _pending as T;
      _pending = null;
      try {
        await write(value);
      } catch (e) {
        _pending ??= value;
        onError(e);
        return;
      }
    }
  }
}

/// At most one UI refresh per interval, even when token chunks arrive rapidly.
class RefreshBatcher {
  RefreshBatcher(this.interval);
  final Duration interval;
  Timer? _timer;
  void Function()? _latest;
  void schedule(void Function() callback) {
    _latest = callback;
    _timer ??= Timer(interval, flush);
  }

  void flush() {
    _timer?.cancel();
    _timer = null;
    final callback = _latest;
    _latest = null;
    callback?.call();
  }

  void cancel() {
    _timer?.cancel();
    _timer = null;
    _latest = null;
  }
}

String encodeHistorySnapshot(List<Map<String, dynamic>> value) =>
    jsonEncode(value);
