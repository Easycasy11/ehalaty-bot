# نشر بوت إحالاتي ٢٤ ساعة (Render المجاني، من غير بطاقة)

## ١. الريبو
الريبو جاهز ومتعمل له commit محليًا في المجلد ده (`.env` مستثنى من الجيت عن طريق `.gitignore`).
لما نوصل لخطوة الرفع: نعمل ريبو **خاص** (Private) اسمه `ehalaty-bot` على GitHub وندفع الملفات.

## ٢. الخدمة على Render
1. render.com → New → **Web Service** → نختار الريبو.
2. الإعدادات:
   - Runtime: Python 3
   - Build command: `pip install -r requirements.txt`
   - Start command: `python server.py`
   - Plan: **Free**
   - Health check path: `/health`
3. Environment (Add Environment Variable):
   - `TELEGRAM_BOT_TOKEN` = توكن @BotFather
   - `SUPABASE_URL` = `https://stblxvucvidmbdmqhcnj.supabase.co`
   - `SUPABASE_SERVICE_KEY` = مفتاح secret من Supabase → Project Settings → API keys → Secret keys (Copy)
   - `SITE_URL` = `https://easy-cash-exchange.surge.sh`
   (بديل: `DATABASE_URL` بكلمة سر الداتابيز بدل `SUPABASE_SERVICE_KEY`.)
4. Create Web Service → استنى البيلد.

## ٣. منع النوم
Render بينيم الخدمة المجانية بعد ١٥ دقيقة بدون طلبات.
1. cron-job.org → سجّل (مجاني، من غير كارت) → Create cronjob.
2. URL: `https://<اسم-الخدمة>.onrender.com/health` — كل **٥ دقايق**.
3. Save. من هنا الخدمة مش بتنيم، والبوت بيفضل شغال.

## ٤. التأكد
- افتح `https://<اسم-الخدمة>.onrender.com/health` → لازم يرجع `{"ok": true, ...}`.
- افتح @EhalatyaiBot → `/start` → لازم يرد بالقائمة ورصيد العضو.
- Logs على Render: `bot started as @EhalatyaiBot`.

## بديل: Docker
`Dockerfile` موجود، فأي منصة بتقبل Docker (Koyeb / Fly / VPS) تشغّله بنفس المتغيرات والبورت 8080.

## الطريقة الشغالة فعلاً: GitHub Actions (مجاني بالكامل، من غير كارت)

الريبو: https://github.com/Easycasy11/ehalaty-bot

- `.github/workflows/bot.yml` بيشتغل كل ٥ دقايق. كل تشغيل بيفتح `worker.py`، اللي بياخد قفل في Postgres
  (`pg_try_advisory_lock`) عشان مفيش نسختين يعملوا poll في نفس الوقت، وبيـ poll لمدة ٣٥٠ دقيقة وبعدها يخرج،
  والتشغيل اللي بعده بيكمل على طول. النتيجة: البوت متصل ٢٤/٧ عملياً (فجوة ثواني كل ~٦ ساعات).
- `.github/workflows/heartbeat.yml` بيعمل commit شهري عشان GitHub ميقفلش الجدولة بعد ٦٠ يوم سكون.
- الأسرار في Settings → Secrets and variables → Actions: `TELEGRAM_BOT_TOKEN`، `DATABASE_URL`، `SUPABASE_URL`، `SITE_URL`.
  مفيش أي سر في الكود، و `.env` مش مرفوع.
- التشغيل اليدوي: Actions → bot → Run workflow.

## البدائل اللي اتجربت ووقفت
- **Render**: بيطلب كارت (تفويض مؤقت ١ دولار) حتى على الخطة المجانية.
- **Hugging Face Spaces**: الإيميل المستخدم فيه حساب بالفعل، ومفيش باسورد متسجل عندنا ولا وصول للإيميل، فمش قادرين ندخل.
  لو الباسورد اتوفر، نفس الـ Dockerfile بيشتغل زي ما هو، والـ secrets هي نفسها.

## تطبيق الـ SQL الجديد (15 ديسمبر 2026)
`sql/bot_extras.sql` فيه جداول المميزات الجديدة (تذكيرات، إعدادات الجروبات، كاش الأدوات، مسابقة النقاط).
مش محتاج تشغله بإيدك: `.github/workflows/migrate.yml` بيشغّله بـ `psql` من سر `DATABASE_URL` كل مرة
الملف يتغير (أو يدويًا من Actions ← migrate ← Run workflow). لو الـrun ده فشل، البوت بيكمل شغل عادي
والمميزات الجديدة بس هي اللي بتقول «لسه بتتظبط على السيرفر».
