#!/usr/bin/env python3
from pathlib import Path
import re
import sys

root = Path(sys.argv[1])
main_file = root / "lib" / "main.dart"
pubspec_file = root / "pubspec.yaml"
source = main_file.read_text(encoding="utf-8")

# Add scanner dependencies to the app source exactly once.
if "import 'package:document_scan/document_scan.dart' as docscan;" not in source:
    source = source.replace(
        "import 'package:image/image.dart' as img;\n",
        "import 'package:image/image.dart' as img;\n"
        "import 'package:image_picker/image_picker.dart';\n"
        "import 'package:document_scan/document_scan.dart' as docscan;\n",
        1,
    )

start = source.find("  Future<void> _addImages() async {")
end = source.find("\n  Future<void> _exportRecognizedText()", start)
if start < 0 or end < 0:
    raise SystemExit("Could not locate the image-import method to patch")

replacement = r"""
  Future<docscan.ScanFilter> _chooseScanFilter() async {
    final selected = await showModalBottomSheet<docscan.ScanFilter>(
      context: context,
      showDragHandle: true,
      builder: (sheetContext) => Directionality(
        textDirection: TextDirection.rtl,
        child: SafeArea(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              const Padding(
                padding: EdgeInsets.fromLTRB(20, 8, 20, 12),
                child: Align(
                  alignment: Alignment.centerRight,
                  child: Text('اختر تحسين المستند', style: TextStyle(fontSize: 17, fontWeight: FontWeight.bold)),
                ),
              ),
              ListTile(
                leading: const Icon(Icons.auto_awesome, color: Color(0xFF1769D2)),
                title: const Text('سكان ألوان محسّن'),
                subtitle: const Text('ينظف الخلفية ويحسن وضوح الورقة مع الحفاظ على ألوان الأختام والشعارات'),
                onTap: () => Navigator.pop(sheetContext, docscan.ScanFilter.magicColor),
              ),
              ListTile(
                leading: const Icon(Icons.description_outlined),
                title: const Text('رمادي واضح'),
                subtitle: const Text('خلفية أنظف وتباين أعلى للنصوص'),
                onTap: () => Navigator.pop(sheetContext, docscan.ScanFilter.enhance),
              ),
              ListTile(
                leading: const Icon(Icons.filter_b_and_w),
                title: const Text('أبيض وأسود'),
                subtitle: const Text('مظهر ماسح ضوئي تقليدي'),
                onTap: () => Navigator.pop(sheetContext, docscan.ScanFilter.blackWhite),
              ),
              ListTile(
                leading: const Icon(Icons.tune),
                title: const Text('توضيح النصوص'),
                subtitle: const Text('زيادة حدّة الحروف والتفاصيل'),
                onTap: () => Navigator.pop(sheetContext, docscan.ScanFilter.sharpen),
              ),
              const SizedBox(height: 8),
            ],
          ),
        ),
      ),
    );
    return selected ?? docscan.ScanFilter.magicColor;
  }

  Future<File> _normalizeImageForScan(File source, Directory dir, int index) async {
    try {
      final bytes = await source.readAsBytes();
      final decoded = img.decodeImage(bytes);
      if (decoded == null) return source;
      // Bake EXIF orientation before passing the still image to native detection.
      final oriented = img.bakeOrientation(decoded);
      final target = File('${dir.path}/scan_input_${DateTime.now().microsecondsSinceEpoch}_$index.jpg');
      await target.writeAsBytes(img.encodeJpg(oriented, quality: 97), flush: true);
      return target;
    } catch (error) {
      debugPrint('Image normalization failed: $error');
      return source;
    }
  }

  Future<File?> _makeDetectionCopy(File source, Directory dir, int index, double contrast) async {
    try {
      final decoded = img.decodeImage(await source.readAsBytes());
      if (decoded == null) return null;
      var candidate = img.grayscale(decoded);
      candidate = img.adjustColor(candidate, contrast: contrast, brightness: 1.04);
      final target = File('${dir.path}/detect_${DateTime.now().microsecondsSinceEpoch}_${index}_${(contrast * 100).round()}.jpg');
      await target.writeAsBytes(img.encodeJpg(candidate, quality: 92), flush: true);
      return target;
    } catch (error) {
      debugPrint('Detection image preparation failed: $error');
      return null;
    }
  }

  Future<File?> _manualCropFallback(File source) async {
    return ImageCropper().cropImage(
      sourcePath: source.path,
      compressFormat: ImageCompressFormat.jpg,
      compressQuality: 97,
      uiSettings: [
        AndroidUiSettings(
          toolbarTitle: 'حدد حواف الورقة',
          toolbarColor: const Color(0xFF1769D2),
          toolbarWidgetColor: Colors.white,
          activeControlsWidgetColor: const Color(0xFF1769D2),
          lockAspectRatio: false,
        ),
        IOSUiSettings(title: 'حدد حواف الورقة', doneButtonTitle: 'حفظ', cancelButtonTitle: 'إلغاء'),
      ],
    ).then((result) => result == null ? null : File(result.path));
  }

  Future<Uint8List> _fallbackColorEnhancement(Uint8List bytes) async {
    final decoded = img.decodeImage(bytes);
    if (decoded == null) return bytes;
    final oriented = img.bakeOrientation(decoded);
    // A more visible but still natural scan treatment for fallback pages.
    final enhanced = img.adjustColor(
      oriented,
      contrast: 1.20,
      brightness: 1.045,
      saturation: 1.08,
    );
    return img.encodeJpg(enhanced, quality: 96);
  }

  Future<docscan.ScannedDocument?> _scanWithRetries(
    File normalizedFile,
    docscan.ScanFilter filter,
    Directory dir,
    int index,
  ) async {
    final input = docscan.ScanInput.file(normalizedFile.path);
    final detector = docscan.DocumentDetector();
    final processor = docscan.DocumentProcessor();

    // First attempt: detect the original page, then perspective-correct it.
    // The explicit two-step path is used instead of the one-call façade so the
    // same corners can also be reused by the contrast-retry path.
    try {
      final corners = await detector.detect(
        input,
        sensitivity: docscan.DetectionSensitivity.lenient,
      );
      if (corners != null) {
        final direct = await processor.crop(
          input,
          corners,
          filter: filter,
          output: docscan.ScanOutputFormat.jpegAt(96),
          background: true,
          maxDimension: 2600,
        );
        if (direct != null) return direct;
      }
    } catch (error) {
      debugPrint('Primary document detection/crop failed: $error');
    }

    // Retry detection on contrast-normalized grayscale copies. Cropping is still
    // applied to the original color image, so stamps and logos retain their color.
    for (final contrast in <double>[1.25, 1.55, 1.85]) {
      final candidate = await _makeDetectionCopy(normalizedFile, dir, index, contrast);
      if (candidate == null) continue;
      try {
        final corners = await detector.detect(
          docscan.ScanInput.file(candidate.path),
          sensitivity: docscan.DetectionSensitivity.lenient,
        );
        if (corners == null) continue;
        final cropped = await processor.crop(
          input,
          corners,
          filter: filter,
          output: docscan.ScanOutputFormat.jpegAt(96),
          maxDimension: 2600,
          background: true,
        );
        if (cropped != null) return cropped;
      } catch (error) {
        debugPrint('Contrast retry ($contrast) failed: $error');
      }
    }
    return null;
  }

  Future<Uint8List> _filterWholeImage(File source, docscan.ScanFilter filter) async {
    try {
      final result = await docscan.DocumentProcessor().applyFilter(
        docscan.ScanInput.file(source.path),
        filter,
        output: docscan.ScanOutputFormat.jpegAt(96),
        background: true,
      );
      if (result != null) return Uint8List.fromList(result.bytes);
    } catch (error) {
      debugPrint('Whole-image filter failed: $error');
    }
    return Uint8List.fromList(await _fallbackColorEnhancement(await source.readAsBytes()));
  }

  Future<void> _addImages() async {
    if (_busy) return;
    setState(() {
      _busy = true;
      _status = 'اختر صور المستندات من الااتف الومعالجتها...';
    });
    try {
      final picked = await ImagePicker().pickMultiImage(imageQuality: 100);
      if (picked.isEmpty || !mounted) return;

      final filter = await _chooseScanFilter();
      if (!mounted) return;
      final dir = await _scanDirectory();
      final added = <ScanPage>[];
      var manualCrops = 0;
      var filterOnly = 0;

      for (var i = 0; i < picked.length; i++) {
        final source = File(picked[i].path);
        if (!await source.exists()) continue;
        if (mounted) {
          setState(() => _status = 'جاري اكتشاف مددات ${i + 1} من ${picked.length}...');
        }

        final normalized = await _normalizeImageForScan(source, dir, i);
        final scanned = await _scanWithRetries(normalized, filter, dir, i);
        Uint8List outputBytes;

        if (scanned != null) {
          outputBytes = Uint8List.fromList(scanned.bytes);
        } else {
          // Last resort: offer a manual border selection. If the user skips it,
          // still apply the requested scan filter instead of inserting the raw photo.
          manualCrops++;
          final manuallyCropped = await _manualCropFallback(normalized);
          if (manuallyCropped != null) {
            outputBytes = await _filterWholeImage(manuallyCropped, filter);
          } else {
            filterOnly++;
            outputBytes = await _filterWholeImage(normalized, filter);
          }
        }

        final target = File('${dir.path}/scan_${DateTime.now().microsecondsSinceEpoch}_$i.jpg');
        await target.writeAsBytes(outputBytes, flush: true);
        added.add(ScanPage(target));
      }

      if (!mounted) return;
      setState(() {
        _pages.addAll(added);
        _status = 'تم جهيز ${added.length} صفحة للسكان';
      });
      if (added.isNotEmpty && manualCrops == 0) {
        _toast('|color|');
      } else if (added.isNotEmpty) {
        _toast('تمت معالجة ${added.length} صفحة. تعذر الكشف التلقائي في $manualCrops صورة؛ تم فتح القص اليدوي، و${filterOnly} صورة اكتفت بتحسين السكان دون قص تلقائي.');
      }
    } catch (e) {
      _toast('تعذّر استيراد الصور ومعالجتها: $e');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }
"""
source = source[:start] + replacement + source[end:]

# Ensure dart:typed_data is available for Uint8List.
if "import 'dart:typed_data';" not in source:
    source = source.replace("import 'dart:io';\n", "import 'dart:io';\nimport 'dart:typed_data';\n", 1)

source = source.replace("applicationVersion: '1.4.2'", "applicationVersion: '1.7.1'")
source = source.replace("استيراد مع قص وتحسين", "استيراد الصور - سكان تلقائي")

main_file.write_text(source, encoding="utf-8")

pub = pubspec_file.read_text(encoding="utf-8")
pub = re.sub(r"document_scan:\s*\^?[^\n]+", "document_scan: ^0.5.0", pub)
if "document_scan:" not in pub:
    pub = pub.replace("  cunning_document_scanner: ^3.1.0\n", "  cunning_document_scanner: ^3.1.0\n  document_scan: ^0.5.0\n", 1)
if "image_picker:" not in pub:
    pub = pub.replace("  image: ^4.5.4\n", "  image: ^4.5.4\n  image_picker: ^1.2.0\n", 1)
pub = re.sub(r"version:\s*[^\n]+", "version: 1.7.1+11", pub, count=1)
pubspec_file.write_text(pub, encoding="utf-8")
print("Applied scanner DSH v1.7.1: multi-pass edge detection, perspective crop, and stronger scan filters.")
