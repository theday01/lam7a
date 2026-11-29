# لمحة — Lamha Desktop

![version](https://img.shields.io/badge/version-0.1.0-0c6b5d?style=flat-square)
![platform](https://img.shields.io/badge/platform-Windows%20x64-0078d4?style=flat-square)
![stack](https://img.shields.io/badge/stack-Electron%2035%20%7C%20React%2019%20%7C%20Python%203.11%2B-61dafb?style=flat-square)
![engine](https://img.shields.io/badge/engine-FFmpeg%20%7C%20Whisper-1-f59e0b?style=flat-square)
![local](https://img.shields.io/badge/processing-100%25%20local-0c6b5d?style=flat-square)

> **لمحة** تطبيق سطح مكتب لنظام Windows يحوّل حلقات البودكاست الطويلة إلى مقاطع عمودية جاهزة للنشر (9:16) مع ترجمة عربية متحركة مدمجة — القصّ، التفريغ، الترجمة، والتصيير كلها تتم على جهازك.

---

## فهرس المحتويات

- [نظرة عامة](#نظرة-عامة)
- [لقطات من الواجهة](#لقطات-من-الواجهة)
- [أبرز المزايا](#أبرز-المزايا)
- [المعمارية العامة](#المعمارية-العامة)
- [مسار المعالجة](#مسار-المعالجة)
- [أوضاع التشغيل](#أوضاع-التشغيل)
- [بنية المستودع](#بنية-المستودع)
- [المتطلبات](#المتطلبات)
- [التشغيل في وضع التطوير](#التشغيل-في-وضع-التطوير)
- [بناء نسخة Windows](#بناء-نسخة-windows)
- [مرجع أوامر محرك المعالجة](#مرجع-أوامر-محرك-المعالجة)
- [الخدمات الخلفية الاختيارية](#الخدمات-الخلفية-الاختيارية)
- [الاختبارات](#الاختبارات)
- [الخصوصية والأمان](#الخصوصية-والأمان)
- [استكشاف الأخطاء](#استكشاف-الأخطاء)
- [الحدود المعروفة](#الحدود-المعروفة)
- [English overview](#english-overview)
- [التواصل والترخيص](#التواصل-والترخيص)

---

## نظرة عامة

المشروع ليس تطبيق واجهة فقط، بل منظومة متكاملة من أربع طبقات:

1. **واجهة Electron/React** — ثلاث لغات (عربي/إنجليزي/فرنسي)، دعم RTL، شاشات الرفع والمعالجة والمراجعة والإعدادات.
2. **محرك Python محلي (`lamha_engine`)** — يستقبل الوسائط عبر FFmpeg، يفرّغ الصوت، يختار المقاطع، ينشئ ترجمة ASS، ويصيّر MP4 عمودي.
3. **عامل توزيعة Windows** — يجمّع المحرك والثنائيات في حزمة واحدة (`electron-builder` + `PyInstaller`).
4. **خدمات سحابية اختيارية (إرث)** — وكيل PHP وCloudflare Worker لإدارة التراخيص والحصص، لا تُستخدم في البناء الحالي للمستخدم النهائي.

الفيديو **لا يُرفع إلى أي خادم** في الوضع الافتراضي: يُقرأ محلياً، وتُرسل مقاطع الصوت فقط إلى OpenAI عندما يضيف المستخدم مفتاحه الخاص، ثم يعود النص ليُكمل التطبيق عمله على الجهاز.

---

## لقطات من الواجهة

| شاشة التهيئة | رفع الحلقة |
|:---:|:---:|
| <img src="scren/%D8%B4%D8%A7%D8%B4%D8%A9%20%D8%A7%D9%84%D8%AA%D9%87%D9%8A%D8%A6%D8%A9.png" width="420" alt="شاشة التهيئة"> | <img src="scren/%D8%B1%D9%81%D8%B9%20%D8%A7%D9%84%D8%AD%D9%84%D9%82%D8%A9.png" width="420" alt="رفع الحلقة"> |

| شاشة المعالجة | مراجعة المقاطع |
|:---:|:---:|
| <img src="scren/%D8%A7%D9%84%D9%85%D8%B9%D8%A7%D9%84%D8%AC%D8%A9.png" width="420" alt="المعالجة"> | <img src="scren/%D9%85%D8%B1%D8%A7%D8%AC%D8%B9%D8%A9%20%D8%A7%D9%84%D9%85%D9%82%D8%A7%D8%B7%D8%B9.png" width="420" alt="مراجعة المقاطع"> |

| الإعدادات / نهاية النسخة المجانية | معلومات المطوّر |
|:---:|:---:|
| <img src="scren/%D8%A7%D9%86%D8%AA%D9%87%D8%A7%D8%A1%20%D8%A7%D9%84%D9%86%D8%B3%D8%AE%D8%A9%20%D8%A7%D9%84%D9%85%D8%AC%D8%A7%D9%86%D9%8A%D8%A9.png" width="420" alt="الإعدادات"> | <img src="scren/%D8%B9%D9%86%20%D8%A7%D9%84%D9%85%D8%B7%D9%88%D9%91%D8%B1.png" width="420" alt="عن المطوّر"> |

> الصور الأصلية موجودة في مجلد [`scren/`](scren/) بالأسماء العربية نفسها.

---

## أبرز المزايا

- **إدخال مرن:** ملف فيديو محلي (MP4/MOV/MKV/WEBM/M4V/AVI) أو رابط YouTube، مع تحقّق محلي من المدة والحجم قبل التنزيل.
- **وعي باللهجة:** Darija / MSA / Gulf / Egyptian / Levantine — كل لهجة لها توجيه (prompt) خاص لتحسين الإملاء والترقيم والكلمات المختلطة.
- **اختيار ذكي للمقاطع:** 5–10 مقاطع غير متداخلة، مدتها 20–60 ثانية، تبدأ وتنتهي على حدود جمل كاملة، مع عنوان وخطاف وسبب وتقييم.
- **ترجمة عربية احترافية:** توليد ASS مع تشكيل صحيح عبر libass، إبراز الكلمة النشطة، وتخطيط زمني متناسب مع طول الكلمة عند التعديل اليدوي.
- **تصيير محلي بالكامل:** قص مركزي إلى 1080×1920، H.264 CRF 19، صوت AAC 192 kb/s / 48 kHz، موازنة مستوى الصوت EBU R128 (−14 LUFS / −1.5 dBTP)، و`faststart`.
- **مراجعة وتعديل:** معاينة الفيديوهات المُصدّرة عبر بروتوكول `lamha-media://` الآمن، تعديل نص الترجمة وإعادة التصيير، حفظ مقطع أو أرشفة الكل في ZIP.
- **خصوصية مشدّدة:** مفتاح OpenAI مشفّر عبر `Electron safeStorage` (DPAPI على Windows)، ولا يُخزَّن في SQLite ولا في السجلات؛ قاعدة بيانات محلية SQLite مع تنظيف تلقائي للمشاريع الأقدم من 7 أيام.
- **واجهة متعددة اللغات:** العربية (RTL)، الإنجليزية، والفرنسية مع رسائل خطأ مترجمة ثلاثياً.
- **وضع بلا إنترنت:** تفريغ صوتي محلي عبر `faster-whisper` أو `openai-whisper` واختيار مقاطع خوارزمي من النص الحقيقي — بدون أي تكلفة أو مفتاح.

---

## المعمارية العامة

```mermaid
flowchart LR
    U[User] --> UI[React 19 + Vite UI]
    UI <-->|IPC bridge / preload| M[Electron main process]
    M --> DB[(SQLite: projects, jobs,<br/>transcripts, clips)]
    M --> KEY[(OS-encrypted<br/>OpenAI key)]
    M -->|spawn JSON-lines CLI| E[Python engine: lamha_engine]
    E --> FF[FFmpeg / FFprobe]
    E --> ASR{Transcription mode}
    ASR -->|own key| OAI[OpenAI Whisper + Chat]
    ASR -->|offline| LOCAL[faster-whisper / openai-whisper]
    E --> R[ASS captions + 9:16 MP4]
    R --> MEDIA[lamha-media:// safe playback]
    MEDIA --> UI
```

**قواعد التصميم:**

| الطبقة | المسؤولية | نقطة الدخول |
|---|---|---|
| Renderer | العرض، الترجمات، حالة المراحل | [`src/App.tsx`](src/App.tsx) |
| IPC / Preload | واجهة آمنة (`contextIsolation`, `sandbox`) بين الواجهة والعملية الرئيسية | [`electron/preload.ts`](electron/preload.ts) |
| Main | إدارة النوافذ، المسارات، المفاتيح، قاعدة البيانات، تشغيل المحرك | [`electron/main.ts`](electron/main.ts) |
| Engine | ingest / ASR / selection / captions / render | [`engine/lamha_engine/cli.py`](engine/lamha_engine/cli.py) |
| Packaging | PyInstaller + electron-builder + manifest SHA-256 | [`scripts/build-dist.mjs`](scripts/build-dist.mjs) |

---

## مسار المعالجة

يُرسل المحرك تقدّماً كـ JSON لكل سطر (`{"event":"progress","stage":...,"percent":...}`)، وتُحدَّث الواجهة وقاعدة البيانات به مباشرة.

```mermaid
flowchart TD
    A[1. ingest] --> B[2. transcribe]
    B --> C[3. select_clips]
    C --> D[4. captions]
    D --> E[5. render]
    E --> F[Review / edit / export]
```

| المرحلة | ما يحدث | التنفيذ |
|---|---|---|
| `ingest` | فحص المدة/الحجم/الصيغة، تنزيل YouTube إن لزم، استخراج WAV 16 kHz mono | `ingest.py`, `limits.py` |
| `transcribe` | تقطيع إلى أجزاء 180s مع تداخل 5s، تفريغ بكلمة ودمج بلا انحراف زمني | `direct_api.py`, `local_asr.py`, `transcribe.py` |
| `select_clips` | نوافذ جمل كاملة → LLM أو تقييم محلي → مقاطع غير متداخلة | `clip_selector.py`, `offline_fallback.py` |
| `captions` | بناء ASS بأبعاد 1080×1920 وخط Tajawal المرفق | `captions.py`, `fonts/` |
| `render` | قص مركزي، حرق الترجمة، loudnorm، ترميز H.264/AAC | `renderer.py` |
| `rerender` | إعادة توزيع نص الترجمة المعدّل على زمن المقطع وإعادة التصيير | `renderer.rerender_clip_with_new_caption()` |

---

## أوضاع التشغيل

| الوضع | كيف يُفعّل | التفريغ | اختيار المقاطع | ملاحظات |
|---|---|---|---|---|
| **مفتاح المستخدم (الافتراضي للمستخدمين)** | إضافة `sk-...` من الإعدادات | OpenAI Whisper `whisper-1` | `gpt-4o-mini` | تُرسل المقاطع الصوتية فقط؛ التكلفة على حساب المستخدم (~$0.006/دقيقة تفريغ) |
| **محلي بالكامل (تطوير)** | بدون مفتاح + وجود `.venv-asr` فيه `faster-whisper` أو `whisper` | CPU int8، نموذج `small` افتراضياً | تقييم جمل محلي (20–60s، حتى 5 مقاطع) | لا إنترنت، لا تكلفة؛ النموذج يُنزّل مرة واحدة ثم يُخزَّن مؤقتاً |
| **وكيل/ترخيص (إرث)** | تمرير `--proxy-url` و`--hmac-secret` | عبر VPS Proxy | عبر VPS Proxy | الكود محفوظ في `backend-proxy/` و`workers/license-service/` لأغراض النشر المؤسسي؛ التطبيق الحالي لا يشترط ترخيصاً |

متغيرات البيئة المفيدة في المحرك: `LAMHA_PYTHON`, `LAMHA_FFMPEG_DIR`, `LAMHA_OPENAI_API_KEY`, `LAMHA_ASR_MODEL`, `LAMHA_ASR_MODEL_DIR`, `LAMHA_SELECTION_MODEL`, `PYTHONIOENCODING`.

---

## بنية المستودع

```text
lam7a/
├── src/                          # واجهة React
│   ├── App.tsx                   # حالة التطبيق وانتقال الشاشات
│   ├── screens/                  # Preload / Upload / Processing / Review / Developer
│   ├── components/               # AppHeader
│   ├── i18n/translations.ts      # ar / en / fr + رسائل الخطأ
│   ├── types/, utils/, styles/   # الأنواع، مساعد واتساب، التصميم
│   └── data/sampleClips.ts       # بيانات العرض الأولي
├── electron/                     # العملية الرئيسية لـ Electron
│   ├── main.ts                   # IPC، النافذة، البروتوكول الآمن، التدفق
│   ├── preload.ts                # window.lamha API
│   └── services/
│       ├── pipelineRunner.ts     # تشغيل CLI وقراءة JSON progress
│       ├── localDb.ts            # SQLite (node:sqlite)
│       ├── openaiKey.ts          # safeStorage (DPAPI)
│       ├── hardwareId.ts         # هوية الجهاز للتشخيص
│       └── logger.ts             # سجلات محلية
├── engine/                       # محرك Python
│   ├── lamha_engine/
│   │   ├── cli.py                # نقطة الدخول: analyze/render/rerender/zip
│   │   ├── ingest.py, limits.py  # إدخال الوسائط والحدود
│   │   ├── chunker.py            # تقسيم الصوت بتداخل
│   │   ├── transcribe.py, direct_api.py, local_asr.py
│   │   ├── clip_selector.py, offline_fallback.py
│   │   ├── prompts.py            # توجيهات اللهجات واختيار المقاطع
│   │   ├── captions.py, renderer.py
│   │   ├── proxy_client.py, models.py, binaries.py
│   │   └── lamha_engine_entry.py, __init__.py
│   ├── tests/                    # اختبارات pytest للمراحل 2 و3
│   ├── scripts/eval_darija.py    # تقييم جودة التفريغ بالدارجة
│   ├── fixtures/                 # عينة تقييم
│   ├── fonts/                    # Tajawal-Bold.ttf + OFL.txt
│   ├── pyproject.toml            # التبعيات (httpx, yt-dlp, +local-asr)
│   └── lamha-engine.spec         # PyInstaller
├── backend-proxy/                # وكيل PHP 8.2 اختياري (HMAC + حصص + سجلات)
│   ├── public/index.php
│   ├── src/{Config,HmacAuth,LicenseClient,Logger,ProxyController,Storage,UpstreamClient}.php
│   └── tests/proxy_test.php
├── workers/license-service/      # Cloudflare Worker لإدارة التراخيص (D1 + HMAC)
│   ├── src/{index,db,hmac,types}.ts
│   ├── schema.sql, wrangler.toml
│   └── test/license.test.ts
├── scripts/                      # build-dist, prepare-engine-dist, launch-electron, gen-icon, tests
├── assets/icon.ico               # أيقونة التطبيق
├── scren/                        # لقطات الواجهة
├── build-exe.bat                 # بناء شامل على Windows (دفعات)
├── package.json                  # سكربتات npm + تهيئة electron-builder
├── vite.config.ts, tsconfig*.json
└── README.md
```

> **ملاحظة:** المجلدات المولّدة (`node_modules/`, `.venv-asr/`, `dist/`, `dist-electron/`, `engine/build/`, `engine/dist/`, `engine-dist/`, `output/`, `release/`) مستبعدة عبر `.gitignore` ويمكن إعادة إنشائها بالسكربتات أدناه.

---

## المتطلبات

### للتطوير

| الأداة | الإصدار | الغرض |
|---|---|---|
| Node.js + npm | 20+ (18 كحد أدنى) | Vite, TypeScript, Electron |
| Python | 3.11+ | محرك المعالجة |
| FFmpeg + FFprobe | أي إصدار حديث | الاستخراج والتصيير، يُتوقع في `C:\ffmpeg\bin` أو عبر `LAMHA_FFMPEG_DIR` |
| (اختياري) PyInstaller | آخر إصدار | بناء `lamha-engine.exe` |
| (اختياري) `faster-whisper` | ≥1.2.1 مع `av>=18,<19` | التفريغ المحلي بلا مفتاح |

### للمستخدم النهائي

- Windows 10/11 x64 — نسخة المثبّت (NSIS) أو النسخة المحمولة (`win-unpacked/Lamha.exe`).
- مفتاح OpenAI شخصي **أو** بيئة تطوير مع محرك ASR محلي.

---

## التشغيل في وضع التطوير

```bash
# 1) تبعيات الواجهة
npm install

# 2) تبعيات المحرك (من جذر المشروع)
python -m pip install -e ./engine
# للتفريغ المحلي المجاني:
python -m pip install "faster-whisper>=1.2.1" "av>=18,<19"
# أنشئ .venv-asr فيه إذا أردت أن يكتشفه التطبيق تلقائياً:
python -m venv .venv-asr
.venv-asr\Scripts\python -m pip install -e ./engine "faster-whisper>=1.2.1" "av>=18,<19"

# 3) FFmpeg/FFprobe في C:\ffmpeg\bin  (أو عيّن LAMHA_FFMPEG_DIR)

# 4) تشغيل الواجهة + Electron معاً
npm run dev
```

سكربتات مفيدة:

| الأمر | الوصف |
|---|---|
| `npm run dev` | Vite على `localhost:5273` + Electron في وضع التطوير |
| `npm run typecheck` | فحص TypeScript للواجهة والمعالج الرئيسي |
| `npm run build` | بناء Vite ثم ترجمة Electron إلى `dist-electron/` |
| `npm start` | بناء ثم إقلاع Electron |
| `npm run smoke-test` | إقلاع فحصي يتحقق من تحميل واجهة React ثم يغلق التطبيق |

---

## بناء نسخة Windows

```bash
# مسار كامل: PyInstaller → staging → Vite/tsc → electron-builder
node scripts/build-dist.mjs            # مثبّت NSIS
node scripts/build-dist.mjs --dir      # نسخة غير مثبّتة فقط
node scripts/build-dist.mjs --skip-pyinstaller --skip-engine-dist

# أو من ملف الدفعات الجاهز
build-exe.bat
```

`scripts/prepare-engine-dist.mjs` ينسخ `lamha-engine.exe` و`ffmpeg.exe` و`ffprobe.exe` وخطوط الترجمة إلى `engine-dist/` ويكتب `manifest.json` بـ SHA-256 لكل ثنائي. ثم يضيف `electron-builder` هذا المجلد كـ `extraResources` داخل `resources/engine/`.

> `build-exe.bat` يكتب المخرجات افتراضياً في `F:\lamha-release` — عدّل `OUT_DIR` إن لزم. النسخة تُوقَّع رقمياً؟ لا (`signAndEditExecutable: false`)؛ التوقيع مطلوب إذا أردت توزيعاً تجارياً دون تحذير SmartScreen.

---

## مرجع أوامر محرك المعالجة

كل أمر يطبع أسطر JSON على `stdout`: `progress`، ثم `result` أخيراً، أو `error` عند الفشل مع رسائل `en/ar/fr`.

```bash
python -m lamha_engine.cli ingest    --source episode.mp4 --source-kind file --work-dir ./tmp
python -m lamha_engine.cli analyze   --source episode.mp4 --dialect darija \
                                     --openai-api-key sk-... --work-dir ./tmp
python -m lamha_engine.cli analyze   --source https://youtube.com/watch?v=... --source-kind youtube \
                                     --proxy-url local://offline --local-offline --asr-model small
python -m lamha_engine.cli transcribe --wav audio.wav --dialect msa --proxy-url https://... --hmac-secret ...
python -m lamha_engine.cli select-clips --transcript-json transcript.json --proxy-url https://... --hmac-secret ...
python -m lamha_engine.cli render    --source episode.mp4 --clip-id clip_01 \
                                     --clip-json clip_01.json --transcript-json transcript.json \
                                     --output-dir ./out
python -m lamha_engine.cli rerender  --source episode.mp4 --clip-id clip_01 \
                                     --clip-json clip_01.json --caption-text "نص مصحّح" --output-dir ./out
python -m lamha_engine.cli zip-clips --dest-zip clips.zip ./out/clip_01.mp4 ./out/clip_02.mp4
```

`PYTHONPATH=engine` مطلوب عند التشغيل من جذر المستودع (أو استخدم `-e ./engine`).

---

## الخدمات الخلفية الاختيارية

هذه الطبقة مُعدّة للنشر المؤسسي/الإرث؛ التطبيق الحالي يعمل بلا خادم ترخيص.

### Cloudflare Worker — `workers/license-service/`

| Point | المصادقة | الوصف |
|---|---|---|
| `GET /health` | — | فحص صحة الخدمة |
| `POST /claim` | HMAC على الجسم | إنشاء مطالبة خطة (UUID v4 + SHA-256 للجهاز/البريد) |
| `GET /status/:claim_id` | HMAC على جسم فارغ | حالة المطالبة |
| `POST /admin/revoke` | `Bearer ADMIN_TOKEN` | إلغاء مطالبة |
| `GET /admin/claims` | `Bearer ADMIN_TOKEN` | قائمة آخر المطالبات |

يستخدم Cloudflare D1 (`schema.sql`) ويمنع تكرار مطالبة الخطة المجانية لنفس الجهاز/البريد ذرياً.

### PHP Proxy — `backend-proxy/`

| Point | الوصف |
|---|---|
| `GET /health` | فحص صحة |
| `POST /claim` | توجيه إنشاء المطالبة إلى Worker |
| `POST /transcribe` | رفع جزء صوتي (≤25 MiB)، تحقق HMAC من SHA-256 للصوت، فحص الحصة، تفريغ عبر OpenAI |
| `POST /select-clips` | تحقق HMAC + حصة، اختيار المقاطع عبر Chat Completions، تسجيل التكلفة |

الحدود: 7 دقائق للخطة المجانية و120 دقيقة للخطة الكاملة، 25 MiB لكل جزء صوتي، تحديد معدل لكل IP ولكل ترخيص. انسخ `.env.example` إلى `.env` واملأ الأسرار قبل النشر — **لا ترفع الأسرار الحقيقية إلى Git**.

---

## الاختبارات

```bash
# واجهة / Electron
npm run typecheck
npm run smoke-test
node scripts/test-phase6-services.mjs
node scripts/test-phase7-packaging.mjs

# محرك Python (من engine/)
cd engine
python -m pytest tests -q
python scripts/eval_darija.py        # تقييم جودة التفريغ بالدارجة

# الخدمات الخلفية
php backend-proxy/tests/proxy_test.php
cd workers/license-service && npm test
```

---

## الخصوصية والأمان

- الفيديو نفسه **لا يخرج من الجهاز** أبداً؛ عند استخدام مفتاحك تُرسل أجزاء صوتية فقط إلى OpenAI، ويُحذف المفتاح من متغير البيئة قبل تشغيل ffmpeg/yt-dlp.
- المفتاح يُحفظ في ملف `openai-key.bin` مشفّراً عبر `safeStorage` (DPAPI على Windows) — لا في `lamha.sqlite` ولا في السجلات، ويُعرض مقنّعاً (`sk-…abcd`) في الإعدادات.
- تشغيل المحرك كعملية فرعية بلا `shell`، مع مهلة، وتحليل صارم لأسطر JSON القادمة منه.
- بروتوكول `lamha-media://` يسمح فقط بملفات `.mp4` داخل مجلد مشاريع `userData`.
- الروابط الخارجية محصورة بـ `platform.openai.com` و`wa.me`، والتنقل في النافذة مقيد.
- `contextIsolation` و`sandbox` مفعّلان، و`nodeIntegration` معطّل.
- المشاريع والمقاطع المؤقتة تُحذف تلقائياً بعد 7 أيام عند الإقلاع.

---

## استكشاف الأخطاء

| الخطأ / الرمز | السبب المحتمل | الحل |
|---|---|---|
| `TRANSCRIPTION_ENGINE_MISSING` | لا مفتاح ولا محرك ASR محلي | أضف مفتاحاً من الإعدادات أو ثبّت `faster-whisper` في `.venv-asr` |
| `INVALID_OPENAI_KEY` | المفتاح لا يبدأ بـ `sk-` أو رفضته OpenAI | تحقق من `platform.openai.com/api-keys` وأعد الإضافة |
| `OPENAI_RATE_LIMITED` (429) | رصيد/حد استخدام OpenAI | راجع الفوترة ثم أعد المحاولة |
| `RENDER_FAILED` / `FFPROBE_FAILED` | غياب FFmpeg أو ملف تالف | ضع FFmpeg في `C:\ffmpeg\bin` أو عيّن `LAMHA_FFMPEG_DIR` |
| `LOCAL_ASR_FAILED` | تعذّر تنزيل النموذج أو نفدت الذاكرة | قلّل `--asr-model` إلى `tiny`/`base` أو عيّن `LAMHA_ASR_MODEL_DIR` |
| `EMPTY_TRANSCRIPT` | صوت صامت أو غير مدعوم | جرّب حلقة بصوت واضح |
| `NO_VALID_CLIPS` / `MALFORMED_CLIPS_JSON` | النموذج لم يُرجع مقاطع صالحة | أعد المحاولة؛ راجع `CLIP_SELECTION_SYSTEM_PROMPT` |
| `Engine subprocess timed out` | حلقة طويلة جداً/معالج بطيء | زد مهلة `runEngineCli` أو قصّ الحلقة |

السجلات في `%APPDATA%\Lamha\logs` ويمكن فتحها من زر «فتح مجلد السجلات» في الإعدادات.

---

## الحدود المعروفة

- نسخة Windows x64 فقط حالياً؛ لا توجد حزمة macOS/Linux.
- النسخة الموزّعة لا تتضمن محرك ASR محلي — تحتاج مفتاح OpenAI (وضع Offline متاح للمطوّر فقط).
- المقطع الواحد بين 20 و60 ثانية، والحد الأقصى 5 مقاطع في الوضع المحلي و10 في وضع LLM.
- تعديل الترجمة يقتصر على النص؛ لا يوجد تحرير زمني أو قصّ يدوي بعد.
- شاشة «مشاريعي» الموعودة في رسائل الواجهة لم تُنفَّذ بعد؛ النتائج تُعرض مباشرة بعد المعالجة.
- `backend-proxy` و`workers/license-service` طبقة إرث محفوظة وليست مطلوبة للتشغيل الحالي.

### خارطة طويلة المدى المقترحة

- [ ] شاشة «مشاريعي» مع سجل المشاريع المحلية
- [ ] إعادة تصيير عند تغيير حدود المقطع (timeline editor)
- [ ] حزم macOS/Linux وتوقيع الكود
- [ ] دعم نماذج ASR/LLM بديلة قابلة للاختيار
- [ ] تقييم آلي مستمر لجودة المقاطع بالدارجة

---

## English overview

**Lamha** is a Windows desktop app that turns long Arabic podcast episodes into ready-to-post vertical clips (9:16) with burned-in animated Arabic captions.

It is a multi-layer system: a React 19/Vite renderer inside Electron 35 (AR/EN/FR with RTL support), a hardened IPC bridge, an Electron main process with SQLite state and OS-encrypted key storage, and a local Python engine (`lamha_engine`) that handles ingest (FFmpeg/yt-dlp), word-level transcription (OpenAI Whisper, `faster-whisper` offline, or a legacy HMAC proxy), LLM-driven clip selection, ASS caption generation, and FFmpeg rendering (1080×1920 H.264/AAC, EBU R128 loudness). An optional PHP proxy and Cloudflare license worker remain in the repo for enterprise deployments but are not required by the free build.

Quick start: `npm install` → `python -m pip install -e ./engine` → `npm run dev`. Build the installer with `node scripts/build-dist.mjs` or `build-exe.bat`. See the sections above for the full command reference, environment variables, architecture diagrams, and troubleshooting table.

---

## التواصل والترخيص

- المطور: **lamha Developer** — مطوّر تطبيقات الذكاء الاصطناعي.
- واتساب: [wa.me/212700979284](https://wa.me/212700979284?text=%D9%85%D8%B1%D8%AD%D8%A8%D8%A7%D9%8C%2C%20%D9%84%D8%AF%D9%8A%20%D8%A7%D8%B3%D8%AA%D9%81%D8%B3%D8%A7%D8%B1%20%D8%AD%D9%88%D9%84%20%D8%AA%D8%B7%D8%A8%D9%8A%D9%82%20%D9%84%D9%85%D8%AD%D8%A9.)
- المستودع: [github.com/theday01/lam7a](https://github.com/theday01/lam7a)
- خط Tajawal موزّع بموجب [SIL Open Font License](engine/fonts/OFL.txt). بقية المشروع: حقوق المطوّر محفوظة؛ لم يُضف ملف ترخيص بعد — أضف `LICENSE` عند تحديد نموذج الترخيص.

---

<div align="center">صُنع بـ Electron + Python + FFmpeg لصانعي المحتوى العربي.</div>
