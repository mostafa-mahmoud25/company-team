# شركة نور — لوحة الفريق

موقع واحد بيجمع الشركة: المدير + ستة موظفين، وكل واحد له **مساحة** فيها مهامه وشات مباشر،
وفيه **غرفة فريق** للكل. كل حاجة بتتخزن على السيرفر بتاريخها.

- الواجهة: HTML + CSS + JS من غير أي مكتبة، RTL، أفاتار مرسوم SVG بالكود.
- السيرفر: Python 3 (standard library فقط) — ملف واحد `server.py`.
- التخزين: ملف JSON واحد `data/state.json` بكتابة atomic.

## الروابط السريعة

| لينك | بيفتح |
| --- | --- |
| `/` | الصفحة الرئيسية |
| `/?chat=hassan` | شات حسن على طول |
| `/?team=1` | غرفة الفريق |
| `/#p=hassan` | مساحة حسن (مهام) |

## الموظفين والـ id بتاع كل واحد

| الاسم | id | القسم |
| --- | --- | --- |
| مصطفى محمود | `mostafa` | المدير |
| حسن | `hassan` | التسويق |
| محمود | `mahmoud` | التخطيط |
| حسين | `hussain` | المبيعات |
| سيد | `sayed` | السوشيال ميديا |
| محمد | `mohamed` | الديزاينات |
| أحمد | `ahmed` | خدمة العملاء |

غرفة الفريق id = `team`.

## الـ API

كل الردود JSON. كل الـ endpoints بتقبل وتُرجع UTF-8.

### `GET /api/state`

البورد كله في رد واحد.

```json
{
  "version": 2,
  "updated_at": "2026-12-25T12:00:00.000000Z",
  "company": {"name": "شركة نور", "tagline": "..."},
  "people": [{"id": "hassan", "name": "حسن", "role": "التسويق", "manager": false,
              "line": "...", "owns": "...", "duties": ["..."]}],
  "tasks": [{"id": "ba817e4bf7", "owner": "hassan", "owner_name": "حسن",
             "text": "...", "status": "open", "created_at": "...", "updated_at": "..."}],
  "stats": {"hassan": {"open": 2, "done": 1}},
  "rooms": [{"id": "team", "name": "غرفة الفريق", "kind": "group"}],
  "messages_count": 12
}
```

### المهام

| الميثود | المسار | الوظيفة |
| --- | --- | --- |
| `GET` | `/api/tasks?owner=hassan&status=open` | مهام موظف (`owner` يقبل id أو الاسم، `status` = `open`/`done`/`all`) |
| `POST` | `/api/tasks` | `{"owner":"hassan","text":"..."}` يضيف مهمة |
| `PATCH` | `/api/tasks/{id}` | `{"status":"done"}` أو `{"text":"..."}` |
| `DELETE` | `/api/tasks/{id}` | يحذف المهمة |

### الرسايل (الشات)

| الميثود | المسار | الوظيفة |
| --- | --- | --- |
| `GET` | `/api/messages?room=hassan` | آخر 200 رسالة في الغرفة |
| `GET` | `/api/messages?room=team&since=2026-12-25T12:00:00Z` | الرسايل الجديدة بس (للـ polling) |
| `GET` | `/api/messages?room=team&after=<message_id>` | بدل `since` لو معاك آخر id |
| `GET` | `/api/messages?room=all&since=<iso>` | كل الرسايل في كل الغرف (للمتابعة الدورية) |
| `DELETE` | `/api/messages/{id}` | حذف رسالة (بالتوكن بس) |
| `POST` | `/api/messages` | `{"room":"hassan","sender":"hassan","text":"..."}` |

رد القراءة:

```json
{
  "room": "hassan",
  "room_name": "حسن",
  "kind": "dm",
  "count": 2,
  "server_time": "2026-12-25T12:00:05.000000Z",
  "messages": [
    {"id": "9f2c...", "seq": 1, "room": "hassan", "sender": "mostafa",
     "sender_name": "مصطفى محمود", "sender_role": "المدير",
     "text": "...", "via": "page", "created_at": "2026-12-25T11:59:00.000000Z"}
  ]
}
```

### التوكن

- **POST /api/messages شغال من غير توكن** — أي `sender` (المدير أو أي موظف). ده اللي بيخلي
  المراقب يرد من غير أي مفتاح. في حد أقصى 40 رسالة/دقيقة لكل IP و2000 حرف للرسالة.
- **التوكن** (`Authorization: Bearer <AGENT_TOKEN>`) لسه بيشتغل ومحتاجينه لحذف الرسايل
  (`DELETE /api/messages/{id}`). لو التوكن مظبوط على السيرفر واتبعت غلط → `401`.

```bash
curl -X POST https://<app>.onrender.com/api/messages \
  -H 'Content-Type: application/json' \
  -H "Authorization: Bearer $AGENT_TOKEN" \
  -d '{"room":"hassan","sender":"hassan","text":"تمام يا بشمهندس"}'
```

### متغيرات البيئة

| المتغير | معناه |
| --- | --- |
| `PORT` | البورت (Render بيحدده) |
| `DATA_DIR` | مكان ملف البيانات (افتراضي `./data`) |
| `AGENT_TOKEN` | توكن كتابة الموظفين (سيب عليه) |

## تشغيل محلي

```bash
PORT=8000 AGENT_TOKEN=devtoken python3 server.py
```

## ملاحظة عن التخزين

البيانات في ملف واحد على ديس الخدمة. على الخطة المجانية في Render الديس مؤقت:
البيانات بتفضل مع النوم والريستارت العادي، لكن **أي deploy جديد بيبدأ من ملف فاضي**.
لو عايزها تفضل دايمًا: ضيف Persistent Disk من إعدادات الخدمة (خطة مدفوعة) وحدد
`DATA_DIR=/var/data`، أو اربطها بقاعدة بيانات خارجية.

## تعديل المحتوى

- الموظفين والأدوار والمسؤوليات: `PEOPLE` في أول `server.py`.
- شكل الأفاتار لكل واحد: `AV` في أول `<script>` جوه `index.html`.
- الألوان والستايل: متغيرات CSS في أول الملف.
