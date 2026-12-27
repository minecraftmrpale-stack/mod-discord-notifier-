# New Mods → Discord Notifier (24/7 via GitHub Actions)

يرسل إشعاراً تلقائياً إلى ديسكورد كلما نشرت **موداً جديداً** على **CurseForge** (واختيارياً **Modrinth**)، مع:
- رابط المود المباشر
- صورة المود (إن وجدت)
- رسالة ثابتة في آخر الإشعار تحتوي على **اسم المود + طلب الدعم والنشر والمشاركة**

## الخطوات للتشغيل 24/7

1. أنشئ مستودعاً جديداً (**Private**) على GitHub (مثلاً: `mod-discord-notifier`).
2. ارفع ملفات هذا المجلد (بما فيها `.github/workflows/check-mods.yml`).
3. أضف الأسرار في **Settings → Secrets and variables → Actions → Secrets**:
   - `DISCORD_WEBHOOK_URL` : رابط Webhook البوت الجديد.
   - `CURSEFORGE_API_KEY` : مفتاح CurseForge API الخاص بك.
4. *(اختياري)* في تبويب **Variables** يمكنك إضافة:
   - `CURSEFORGE_AUTHOR_ID` : رقم حسابك على CurseForge (أدق من الاسم).
   - `CURSEFORGE_USERNAME` : اسم حسابك على CurseForge (الافتراضي: `ariosgameover`).
   - `MODRINTH_USERNAME` : اسم حسابك على Modrinth إذا أردت متابعته أيضاً.
5. **أول تشغيل:** من تبويب **Actions → Check New Mods and Notify Discord → Run workflow**:
   - إذا أردت حفظ موداتك الحالية **بدون** إرسالها دفعة واحدة، فعّل خيار `seed_only`.
   - بعدها سيُرسل فقط **أي مود جديد** يُنشر لاحقاً تلقائياً كل 15 دقيقة 24/7.
