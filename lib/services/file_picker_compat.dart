import 'dart:typed_data';

import 'package:file_picker/file_picker.dart' as picker;
export 'package:file_picker/file_picker.dart' show FileType;

/// Bridges the old native CAD picker and file_picker 13 without loading large
/// CAD files into memory. Existing multipart upload callers consume readStream.
class PlatformFile {
  PlatformFile({
    required this.name,
    required this.size,
    this.path,
    this.bytes,
    this.readStream,
  });
  final String name;
  final int size;
  final String? path;
  final Uint8List? bytes;
  final Stream<List<int>>? readStream;
}

class FilePickerResult {
  FilePickerResult(this.files);
  final List<PlatformFile> files;
}

class FilePicker {
  static const platform = FilePicker._();
  const FilePicker._();
  Future<Uri?> saveFile({
    required String fileName,
    required Uint8List bytes,
    String? dialogTitle,
    picker.FileType type = picker.FileType.any,
    List<String>? allowedExtensions,
  }) => picker.FilePicker.saveFile(
    fileName: fileName,
    bytes: bytes,
    dialogTitle: dialogTitle,
  );
  Future<FilePickerResult?> pickFiles({
    picker.FileType type = picker.FileType.any,
    List<String>? allowedExtensions,
    bool withData = false,
    bool withReadStream = false,
  }) async {
    final files = await picker.FilePicker.pickFiles(
      type: type,
      allowedExtensions: allowedExtensions,
    );
    if (files.isEmpty) return null;
    final converted = <PlatformFile>[];
    for (final file in files) {
      converted.add(
        PlatformFile(
          name: file.name,
          size: await file.length() ?? 0,
          path: file.path,
          bytes: withData && !withReadStream ? await file.readAsBytes() : null,
          readStream: withReadStream ? file.readAsByteStream() : null,
        ),
      );
    }
    return FilePickerResult(converted);
  }
}
