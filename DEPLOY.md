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
