/// 离线语音识别（临时占位版）。
///
/// ASR 功能（sherpa_onnx + Paraformer-zh-en 模型，约 350MB）已暂时移除以缩小
/// APK 体积、便于调试，等 App 最终版再加回来。真实实现见历史同步清单
/// 「2026-10-15 离线语音识别迁回新版」：依赖 path_provider/record/sherpa_onnx
/// 与 assets/asr/paraformer-zh-en/，模型副本仍保存在旧版工程
/// D:\xikao\test1\assets\asr\paraformer-zh-en\。
///
/// 本占位版保持与 agent_page 调用完全兼容（接口签名不变），
/// 不依赖任何外部插件包。
class OfflineSpeechException implements Exception {
  const OfflineSpeechException(this.message);

  final String message;

  @override
  String toString() => message;
}

class OfflineSpeechService {
  bool _recording = false;

  bool get isRecording => _recording;

  Future<void> initialize() async {
    throw const OfflineSpeechException('离线语音功能暂未启用（ASR 已临时移除，App 最终版将恢复）');
  }

  Future<void> start() async {
    throw const OfflineSpeechException('离线语音功能暂未启用（ASR 已临时移除，App 最终版将恢复）');
  }

  Future<String> stopAndRecognize() async => '';

  Future<void> cancel() async {
    _recording = false;
  }

  Future<void> dispose() async {
    _recording = false;
  }
}
