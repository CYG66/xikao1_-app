/// Browser transport for the existing App API surface. Native builds retain dart:io.
library;

import 'dart:async';
import 'dart:convert';
import 'dart:js_interop';
import 'dart:typed_data';

import 'package:web/web.dart' as web;

import 'dart:io' show ContentType;
export 'dart:io'
    hide HttpClient, HttpClientRequest, HttpClientResponse, WebSocket;

Uri _sameOrigin(Uri input) => Uri.base.resolveUri(
  Uri(path: input.path, query: input.hasQuery ? input.query : null),
);

class HttpClient {
  Duration? connectionTimeout;
  final _requests = <web.AbortController>[];
  Future<HttpClientRequest> openUrl(String method, Uri uri) async =>
      HttpClientRequest(this, method, _sameOrigin(uri));
  Future<HttpClientRequest> getUrl(Uri uri) => openUrl('GET', uri);
  Future<HttpClientRequest> postUrl(Uri uri) => openUrl('POST', uri);
  Future<HttpClientRequest> deleteUrl(Uri uri) => openUrl('DELETE', uri);
  void close({bool force = false}) {
    for (final controller in _requests) {
      controller.abort();
    }
    _requests.clear();
  }
}

class _Headers {
  final values = <String, String>{};
  void set(String key, Object value) {
    values[key] = value.toString();
  }

  set contentType(ContentType value) {
    set('Content-Type', value);
  }
}

class HttpClientRequest {
  HttpClientRequest(this.client, this.method, this.uri);
  final HttpClient client;
  final String method;
  final Uri uri;
  final headers = _Headers();
  final _body = BytesBuilder();
  void write(Object? value) => _body.add(utf8.encode(value.toString()));
  void add(List<int> bytes) => _body.add(bytes);
  Future<void> addStream(Stream<List<int>> stream) async {
    await for (final bytes in stream) {
      add(bytes);
    }
  }

  Future<HttpClientResponse> close() async {
    final controller = web.AbortController();
    client._requests.add(controller);
    final request = web.RequestInit(
      method: method,
      headers: headers.values.jsify() as JSObject,
      signal: controller.signal,
      body: method == 'GET' || method == 'HEAD' ? null : _body.takeBytes().toJS,
    );
    final response = await web.window
        .fetch(uri.toString().toJS, request)
        .toDart;
    return HttpClientResponse(response);
  }
}

class HttpClientResponse extends Stream<List<int>> {
  HttpClientResponse(this.response);
  final web.Response response;
  int get statusCode => response.status;
  Stream<List<int>> _read() async* {
    if (response.body == null) return;
    final reader =
        response.body!.getReader() as web.ReadableStreamDefaultReader;
    try {
      while (true) {
        final result = await reader.read().toDart;
        if (result.done) break;
        yield (result.value as JSUint8Array).toDart;
      }
    } finally {
      reader.releaseLock();
    }
  }

  @override
  StreamSubscription<List<int>> listen(
    void Function(List<int>)? onData, {
    Function? onError,
    void Function()? onDone,
    bool? cancelOnError,
  }) => _read().listen(
    onData,
    onError: onError,
    onDone: onDone,
    cancelOnError: cancelOnError,
  );
}

class WebSocket extends Stream<dynamic> {
  WebSocket._(this.socket, this.controller);
  final web.WebSocket socket;
  final StreamController<dynamic> controller;
  static Future<WebSocket> connect(String address) async {
    final input = Uri.parse(address);
    final path = input.path.isEmpty || input.path == '/'
        ? '/ws/rosbridge'
        : input.path;
    final uri = Uri.base.replace(
      scheme: Uri.base.scheme == 'https' ? 'wss' : 'ws',
      path: path,
      query: input.hasQuery ? input.query : null,
    ).removeFragment();
    final socket = web.WebSocket(uri.toString());
    final controller = StreamController<dynamic>();
    final ready = Completer<WebSocket>();
    socket.addEventListener(
      'open',
      ((web.Event _) {
        if (!ready.isCompleted) ready.complete(WebSocket._(socket, controller));
      }).toJS,
    );
    socket.addEventListener(
      'message',
      ((web.MessageEvent e) {
        controller.add((e.data as JSString).toDart);
      }).toJS,
    );
    socket.addEventListener(
      'error',
      ((web.Event _) {
        if (!ready.isCompleted) {
          ready.completeError(StateError('WebSocket连接失败'));
        } else {
          controller.addError(StateError('WebSocket连接失败'));
        }
      }).toJS,
    );
    socket.addEventListener(
      'close',
      ((web.Event _) {
        if (!ready.isCompleted) ready.completeError(StateError('WebSocket已关闭'));
        controller.close();
      }).toJS,
    );
    return ready.future;
  }

  void add(dynamic value) => socket.send(value.toString().toJS);
  Future<void> close([int? code, String? reason]) async {
    socket.close(code ?? 1000, reason ?? '');
  }

  @override
  StreamSubscription<dynamic> listen(
    void Function(dynamic)? onData, {
    Function? onError,
    void Function()? onDone,
    bool? cancelOnError,
  }) => controller.stream.listen(
    onData,
    onError: onError,
    onDone: onDone,
    cancelOnError: cancelOnError,
  );
}
