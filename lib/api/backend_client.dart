import 'dart:convert';
import 'platform_io.dart';

/// Shared transport for current FastAPI JSON contracts. Business-level ok:false
/// stays available to callers (planning rejections often include recovery data).
class BackendClient {
  BackendClient(this.baseUrl);
  final String baseUrl;
  Future<Map<String, dynamic>> testAgentConnection(String clientId) => request(
    '/api/agent/test?client_id=${Uri.encodeQueryComponent(clientId)}',
    method: 'POST',
    timeout: const Duration(seconds: 18),
  );

  /// Bound legacy upload/export response reads as well as JSON requests.
  static Future<String> readText(
    HttpClientResponse response, {
    Duration timeout = const Duration(seconds: 30),
  }) => utf8.decoder.bind(response).join().timeout(timeout);

  static Future<List<int>> readBytes(
    HttpClientResponse response, {
    Duration timeout = const Duration(seconds: 120),
  }) => response
      .fold<List<int>>(<int>[], (buffer, chunk) => buffer..addAll(chunk))
      .timeout(timeout);
  Future<Map<String, dynamic>> request(
    String path, {
    String method = 'GET',
    Map<String, Object?>? body,
    Duration timeout = const Duration(seconds: 15),
  }) async {
    final client = HttpClient()..connectionTimeout = const Duration(seconds: 8);
    try {
      return await (() async {
        final request = await client.openUrl(
          method,
          Uri.parse('$baseUrl$path'),
        );
        request.headers.set(HttpHeaders.acceptHeader, 'application/json');
        if (body != null) {
          request.headers.contentType = ContentType.json;
          request.write(jsonEncode(body));
        }
        final response = await request.close();
        final text = await utf8.decoder.bind(response).join();
        return decode(response.statusCode, text);
      })().timeout(timeout);
    } finally {
      client.close(force: true);
    }
  }

  static Map<String, dynamic> decode(int status, String text) {
    dynamic data;
    try {
      data = jsonDecode(text);
    } on FormatException {
      throw HttpException('后端响应不是 JSON（HTTP $status），请检查地址与代理配置');
    }
    if (status < 200 || status >= 300) {
      final detail = data is Map ? data['detail'] ?? data['message'] : null;
      throw HttpException('请求失败（HTTP $status）：${detail ?? '后端服务异常'}');
    }
    if (data is! Map<String, dynamic>) {
      throw const FormatException('后端响应不是 JSON 对象');
    }
    return data;
  }
}
