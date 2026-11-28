# scanner DSH

مشروع تطبيق ماسح مستندات لأندرويد وiOS باستخدام Flutter.

## بناء APK
1. ارفع مشروع Flutter الكامل إلى جذر المستودع، ويجب أن يحتوي على `pubspec.yaml` ومجلد `lib/` ومجلد `android/`.
2. من تبويب **Actions** شغّل **Build scanner DSH APK** أو ادفع commit إلى main.
3. بعد نجاح المهمة، نزّل الملف من **Artifacts** باسم `scanner-dsh-release-apk`.

## ملاحظات
- هذا المستودع يحتوي حالياً على إعداد GitHub Actions فقط؛ ملفات تطبيق Flutter يجب رفعها قبل نجاح البناء.
- هذا workflow يفحص التنسيق والتحليل قبل إنشاء APK.
- البناء هنا ينتج Android APK. إصدار iOS يحتاج macOS/Xcode وملف توقيع iOS منفصل.
- لا تضع مفاتيح توقيع أو أسراراً داخل المستودع.
