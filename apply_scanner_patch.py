#!/usr/bin/env python3
from pathlib import Path
import sys

root = Path(sys.argv[1])
main_file = root / "lib" / "main.dart"
pubspec_file = root / "pubspec.yaml"
source = main_file.read_text(encoding="utf-8")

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

replacement = r"""  Future<docscan.ScanFilter> _chooseScanFilter() async {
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
                  child: Text('اختر شكل المستند بعد المسح', style: TextStyle(fontSize: 17, fontWeight: FontWeight.bold)),
                ),
              ),
              ListTile(
                leading: const Icon(Icons.auto_awesome, color: Color(0xFF1769D2)),
                title: const Text('تحسين ذكي بالألوان'),
                subtitle: const Text('ينظف خلفية الورقة ويحافظ على الألوان'),
                onTap: () => Navigator.pop(sheetContext, docscan.ScanFilter.magicColor),
              ),
              ListTile(
                leading: const Icon(Icons.description_outlined),
                title: const Text('مستند رمادي محسّن'),
                subtitle: const Text('تباين أوضح مع درجات رمادية طبيعية'),
                onTap: () => Navigator.pop(sheetContext, docscan.ScanFilter.enhance),
              ),
              ListTile(
                leading: const Icon(Icons.filter_b_and_w),
                title: const Text('أبيض وأسود'),
                subtitle: const Text('نص أسود وخلفية بيضاء بطابع السكان التقليدي'),
                onTap: () => Navigator.pop(sheetContext, docscan.ScanFilter.blackWhite),
              ),
              ListTile(
                leading: const Icon(Icons.image_outlined),
                title: const Text('ألوان أصلية'),
                subtitle: const Text('قص وتصحيح المنظور دون تغيير الألوان'),
                onTap: () => Navigator.pop(sheetContext, docscan.ScanFilter.none),
              ),
              const SizedBox(height: 8),
            ],
          ),
        ),
      ),
    );
    return selected ?? docscan.ScanFilter.enhance;
  }

  Future<void> _addImages() async {
    if (_busy) return;
    setState(() {
      _busy = true;
      _status = 'اختر صور المستندات من الهاتف...';
    });
    try {
      // Pick source photos first, then run a local OpenCV detection and
      // perspective-correction pipeline independent of Google Play Services.
      final picked = await ImagePicker().pickMultiImage(imageQuality: 100);
      if (picked.isEmpty || !mounted) return;

      final filter = await _chooseScanFilter();
      if (!mounted) return;

      final dir = await _scanDirectory();
      final detector = docscan.DocumentScanner();
      final added = <ScanPage>[];
      var notDetected = 0;

      for (var i = 0; i < picked.length; i++) {
        final source = File(picked[i].path);
        if (!await source.exists()) continue;

        docscan.ScannedDocument? scanned;
        try {
          scanned = await detector.scan(
            docscan.ScanInput.file(source.path),
            filter: filter,
            output: docscan.ScanOutputFormat.jpegAt(94),
          );
        } catch (_) {
          scanned = null;
        }

        final target = File('${dir.path}/scan_${DateTime.now().microsecondsSinceEpoch}_$i.jpg');
        if (scanned != null) {
          await target.writeAsBytes(scanned.bytes, flush: true);
          added.add(ScanPage(target));
        } else {
          // Keep the photo if no reliable page boundary can be found.
          // The page remains available for manual crop from its action menu.
          await source.copy(target.path);
          added.add(ScanPage(target));
          notDetected++;
        }

        if (mounted) {
          setState(() => _status = 'جاري معالجة الصورة ${i + 1} من ${picked.length}...');
        }
      }

      if (!mounted) return;
      setState(() {
        _pages.addAll(added);
        _status = 'تم استيراد ${added.length} صورة';
      });
      if (notDetected > 0) {
        _toast('تمت إضافة ${added.length} صورة. لم تُكتشف حواف ${notDetected} صورة؛ افتحها واضغط «قص وتعديل الحدود» للضبط اليدوي.');
      } else if (added.isNotEmpty) {
        _toast('تم اكتشاف الحواف وقص ${added.length} صفحة وتصحيح المنظور وتحسينها');
      }
    } catch (e) {
      _toast('تعذّر استيراد الصور ومعالجتها: $e');
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }
"""
source = source[:start] + replacement + source[end:]
source = source.replace("'استيراد مع قص وتحسين'", "'استيراد مع سكان تلقائي'")
source = source.replace("applicationVersion: '1.4.2'", "applicationVersion: '1.5.0'")
main_file.write_text(source, encoding="utf-8")

pub = pubspec_file.read_text(encoding="utf-8")
pub = pub.replace("version: 1.4.2+7", "version: 1.5.0+8")
if "  document_scan: ^0.2.3" not in pub:
    pub = pub.replace(
        "  cunning_document_scanner: ^3.1.0\n",
        "  cunning_document_scanner: ^3.1.0\n"
        "  document_scan: ^0.2.3\n"
        "  image_picker: ^1.1.2\n",
        1,
    )
pubspec_file.write_text(pub, encoding="utf-8")
print("Applied scanner v1.5.0 patch.")
