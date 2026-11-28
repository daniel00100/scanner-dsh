#!/usr/bin/env python3
from pathlib import Path
import re
import sys

root = Path(sys.argv[1])
main_file = root / "lib" / "main.dart"
pubspec_file = root / "pubspec.yaml"
source = main_file.read_text(encoding="utf-8")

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
                subtitle: const Text('قص تلقائي، خلفية أنظف، ألوان أوضح مع الحفاظ على الأختام'),
                onTap: () => Navigator.pop(sheetContext, docscan.ScanFilter.none),
              ),
              ListTile(
                leading: const Icon(Icons.description_outlined),
                title: const Text('رمادي واضح'),
                subtitle: const Text('تباين أعلى وخلفية أنظف للنصوص'),
                onTap: () => Navigator.pop(sheetContext, docscan.ScanFilter.enhance),
              ),
              ListTile(
                leading: const Icon(Icons.filter_b_and_w),
                title: const Text('أبيض وأسود'),
                subtitle: const Text('مظهر ماسح ضوئي تقليدي'),
                onTap: () => Navigator.pop(sheetContext, docscan.ScanFilter.blackWhite),
              ),
              const SizedBox(height: 8),
            ],
          ),
        ),
      ),
    );
    return selected ?? docscan.ScanFilter.none;
  }

  Future<File?> _manualCropFallback(File source) async {
    final cropped = await ImageCropper().cropImage(
      sourcePath: source.path,
      compressFormat: ImageCompressFormat.jpg,
      compressQuality: 96,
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
    );
    return cropped == null ? null : File(cropped.path);
  }

  Future<List<int>> _enhanceColorScan(List<int> bytes) async {
    final decoded = img.decodeImage(bytes);
    if (decoded == null) return bytes;
    // Mild color-preserving cleanup: lift paper brightness, improve contrast,
    // retain stamp/logo hues, and avoid converting the page to grayscale.
    final enhanced = img.adjustColor(
      decoded,
      contrast: 1.10,
      brightness: 1.025,
      saturation: 1.06,
    );
    return img.encodeJpg(enhanced, quality: 95);
  }

  Future<void> _addImages() async {
    if (_busy) return;
    setState(() {
      _busy = true;
      _status = 'اختر صور المستندات من الهاتف...';
    });
    try {
      final picked = await ImagePicker().pickMultiImage(imageQuality: 100);
      if (picked.isEmpty || !mounted) return;

      final filter = await _chooseScanFilter();
      if (!mounted) return;

      final dir = await _scanDirectory();
      final detector = docscan.DocumentScanner();
      final added = <ScanPage>[];
      var manualFallbacks = 0;
      var skipped = 0;

      for (var i = 0; i < picked.length; i++) {
        final source = File(picked[i].path);
        if (!await source.exists()) continue;

        docscan.ScannedDocument? scanned;
        try {
          scanned = await detector.scan(
            docscan.ScanInput.file(source.path),
            filter: filter,
            sensitivity: docscan.DetectionSensitivity.lenient,
            output: docscan.ScanOutputFormat.jpegAt(96),
          );
        } catch (error) {
          debugPrint('Automatic page detection failed: $error');
          scanned = null;
        }

        List<int>? outputBytes;
        if (scanned != null) {
          outputBytes = scanned.bytes;
        } else {
          // Never silently report a successful automatic scan when the
          // detector failed. Ask the user to mark the page boundary manually.
          manualFallbacks++;
          final manuallyCropped = await _manualCropFallback(source);
          if (manuallyCropped == null) {
            skipped++;
            continue;
          }
          outputBytes = await manuallyCropped.readAsBytes();
        }

        if (filter == docscan.ScanFilter.none) {
          outputBytes = await _enhanceColorScan(outputBytes);
        }

        final target = File('${dir.path}/scan_${DateTime.now().microsecondsSinceEpoch}_$i.jpg');
        await target.writeAsBytes(outputBytes, flush: true);
        added.add(ScanPage(target));

        if (mounted) {
          setState(() => _status = 'جاري معالجة الصورة ${i + 1} من ${picked.length}...');
        }
      }

      if (!mounted) return;
      setState(() {
        _pages.addAll(added);
        _status = 'تم تجهيز ${added.length} صفحة للسكان';
      });

      if (manualFallbacks > 0) {
        _toast('تم قص ${added.length} صفحة. احتاجت ${manualFallbacks} صورة لتحديد الحواف يدوياً، وتم تجاوز ${skipped} صورة.');
      } else if (added.isNotEmpty) {
        _toast('تم اكتشاف الحواف وقص ${added.length} صفحة وتحسينها كالسكان');
      }
    } catch (e) {
      _toast('تعذّر استيراد الصور ومعالجتها: $e');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }
"""
source = source[:start] + replacement + source[end:]
main_file.write_text(source, encoding="utf-8")

pub = pubspec_file.read_text(encoding="utf-8")
pub = re.sub(r"document_scan:\s*\^0\.2\.3", "document_scan: ^0.5.0", pub)
if "document_scan:" not in pub:
    pub = pub.replace(
        "  cunning_document_scanner: ^3.1.0\n",
        "  cunning_document_scanner: ^3.1.0\n  document_scan: ^0.5.0\n",
        1,
    )
pub = re.sub(r"version:\s*[^\n]+", "version: 1.6.0+9", pub, count=1)
pubspec_file.write_text(pub, encoding="utf-8")
print("Applied scanner DSH v1.6.0 scan and image-processing update.")
