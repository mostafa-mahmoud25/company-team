#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
براند نونا — سيرفر بسيط (Python standard library only)

- بيقدّم الصفحة (index.html) من نفس الفولدر.
- API: /api/state, /api/people, /api/tasks, /api/messages
- التخزين: ملف JSON واحد على الديسك (data/state.json) بكتابة atomic.

متغيرات البيئة:
  PORT         البورت (افتراضي 8000)
  DATA_DIR     مكان ملف البيانات (افتراضي ./data)
  AGENT_TOKEN  توكن سرّي: اللي بيبعت الهيدر Authorization: Bearer <token>
               يقدر يكتب باسم أي موظف. من غيره الصفحة بتكتب باسم المدير بس.

تشغيل محلي:  python3 server.py
"""

import base64
import json
import mimetypes
import os
import re
import tempfile
import threading
import time
import urllib.request
import uuid
from collections import defaultdict, deque
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, unquote, urlparse

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("DATA_DIR") or os.path.join(ROOT, "data")
DATA_FILE = os.path.join(DATA_DIR, "state.json")
IMAGE_DIR = os.path.join(DATA_DIR, "images")
FILES_DIR = os.path.join(DATA_DIR, "files")
AGENT_TOKEN = (os.environ.get("AGENT_TOKEN") or "").strip()
# تخزين ثابت اختياري: أي KV REST متوافق مع Upstash (STATE_URL + STATE_TOKEN).
STATE_URL = (os.environ.get("STATE_URL") or "").strip().rstrip("/")
STATE_TOKEN = (os.environ.get("STATE_TOKEN") or "").strip()
STATE_KEY = (os.environ.get("STATE_KEY") or "nona_state").strip()
LOCK = threading.Lock()
KV_LOCK = threading.Lock()

MAX_TASK_LEN = 600
MAX_MSG_LEN = 2000
MAX_MESSAGES = 5000
MAX_IMAGE_BYTES = 4 * 1024 * 1024  # 4MB بعد فك التشفير
MAX_FILE_BYTES = 12 * 1024 * 1024  # 12MB لأي مرفق
FILE_MIME_OK = (
    "application/pdf", "application/zip", "application/x-zip-compressed",
    "application/msword", "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.ms-excel", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "text/plain", "text/csv",
)
FILE_EXT_OK = (".pdf", ".zip", ".doc", ".docx", ".xls", ".xlsx", ".txt", ".csv")

def safe_name(name):
    name = (name or "").strip().replace("\\", "/").split("/")[-1]
    name = re.sub(r"[^\w\u0600-\u06FF.\- ]+", "_", name).strip(" .")
    return (name or "file")[:80]
TEAM_ROOM = "team"

PEOPLE = [
    {
        "id": "mostafa", "name": "مصطفى محمود", "role": "المدير", "manager": True,
        "line": "بيمسك الصورة الكبيرة ويوزّع الشغل على الفريق.",
        "owns": "القرار النهائي، ومتابعة كل الأقسام",
        "duties": [
            "رسم خطة الشركة وتوزيع الشغل على الأقسام",
            "متابعة كل قسم ومراجعة الشغل قبل ما يطلع",
            "القرارات الكبيرة والاتفاقات مع الجهات الخارجية",
            "تقييم النتايج وشد الفريق في اتجاه واحد",
        ],
    },
    {
        "id": "hassan", "name": "حسن", "role": "التسويق",
        "line": "بيوصّل صوت الشركة للناس الصح.",
        "owns": "التسويق والحملات والسوق",
        "duties": [
            "خطة التسويق الشهرية",
            "إدارة الحملات والإعلانات المدفوعة",
            "دراسة السوق والمنافسين",
            "متابعة نتايج الحملات وتحسينها",
        ],
    },
    {
        "id": "mahmoud", "name": "محمود", "role": "التخطيط",
        "line": "بيحوّل الأهداف لأرقام وخطوات.",
        "owns": "الخطط والأرقام والمتابعة",
        "duties": [
            "خطة التشغيل والمواعيد",
            "تحليل أرقام الشغل والتقارير",
            "متابعة الأداء مقابل الخطة",
            "اقتراح تحسينات في طريقة الشغل",
        ],
    },
    {
        "id": "hussain", "name": "حسين", "role": "المبيعات",
        "line": "بيحوّل الاهتمام لتعاقدات.",
        "owns": "العملاء والتفاوض والأهداف",
        "duties": [
            "متابعة العملاء الجدد والفرص",
            "عروض الأسعار والتفاوض",
            "متابعة الهدف الشهري للمبيعات",
            "تقرير بالمبيعات وحالة كل عميل",
        ],
    },
    {
        "id": "sayed", "name": "سيد", "role": "السوشيال ميديا",
        "line": "بيخلي الشركة موجودة ومتفاعلة.",
        "owns": "المنصات والمحتوى والتفاعل",
        "duties": [
            "خطة المحتوى الشهرية وترتيب النشر",
            "إدارة حسابات الشركة والرد على الرسايل",
            "كتابة الكابشن واختيار الصور مع الديزاين",
            "متابعة التفاعل والأرقام وتقرير شهري",
        ],
    },
    {
        "id": "mohamed", "name": "محمد", "role": "الديزاينات",
        "line": "بيحوّل أي فكرة لشكل يليق بالشركة.",
        "owns": "الهوية والشكل البصري",
        "duties": [
            "هوية الشركة والمواد البصرية",
            "تصميم إعلانات السوشيال والمنشورات",
            "تصميم العروض والكتالوجات والبروشورات",
            "مراجعة الشكل النهائي لأي حاجة بتطلع للعميل",
        ],
    },
    {
        "id": "ahmed", "name": "أحمد", "role": "خدمة العملاء",
        "line": "أول واحد العميل بيكلمه، وآخر واحد بيطمنه.",
        "owns": "استفسارات العملاء والشكاوى",
        "duties": [
            "الرد على استفسارات العملاء بسرعة",
            "متابعة الشكاوى لحد ما تتحل",
            "تسجيل ملاحظات العملاء وتوصيلها للفريق",
            "متابعة رضا العميل بعد الخدمة",
        ],
    },
]

COMPANY = {"name": "براند نونا", "tagline": "فريق واحد، وشغل ماشي بنظام"}

PEOPLE_BY_ID = {p["id"]: p for p in PEOPLE}
PEOPLE_BY_NAME = {p["name"]: p for p in PEOPLE}
ROOMS = {TEAM_ROOM: {"id": TEAM_ROOM, "name": "غرفة الفريق", "kind": "group"}}
for _p in PEOPLE:
    ROOMS[_p["id"]] = {"id": _p["id"], "name": _p["name"], "kind": "dm"}

# حد بسيط لعدد الرسايل من غير توكن (في الذاكرة، لكل IP)
_POSTS = defaultdict(deque)
_POSTS_LOCK = threading.Lock()


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def empty_state():
    return {"version": 2, "updated_at": now_iso(), "company": COMPANY,
            "people": PEOPLE, "tasks": [], "messages": []}


def kv_enabled():
    return bool(STATE_URL and STATE_TOKEN)


def kv_get():
    """يرجّع الحالة المحفوظة في التخزين الثابت، أو None."""
    if not kv_enabled():
        return None
    try:
        req = urllib.request.Request(
            STATE_URL + "/get/" + STATE_KEY,
            headers={"Authorization": "Bearer " + STATE_TOKEN}, method="GET")
        with urllib.request.urlopen(req, timeout=15) as r:
            payload = json.load(r)
        raw = payload.get("result") if isinstance(payload, dict) else None
        if not raw:
            return None
        data = json.loads(raw) if isinstance(raw, str) else raw
        return data if isinstance(data, dict) else None
    except Exception as e:  # noqa: BLE001
        print("kv_get failed:", e, flush=True)
        return None


def kv_set(data):
    """يرفع الحالة على التخزين الثابت (في الخلفية، والفشل مايكسرش الكتابة)."""
    if not kv_enabled():
        return
    try:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
    except Exception:  # noqa: BLE001
        return

    def _push():
        if not KV_LOCK.acquire(blocking=False):
            return
        try:
            req = urllib.request.Request(
                STATE_URL + "/set/" + STATE_KEY, data=body,
                headers={"Authorization": "Bearer " + STATE_TOKEN,
                         "Content-Type": "text/plain; charset=utf-8"},
                method="POST")
            with urllib.request.urlopen(req, timeout=20) as r:
                r.read()
        except Exception as e:  # noqa: BLE001
            print("kv_set failed:", e, flush=True)
        finally:
            KV_LOCK.release()

    threading.Thread(target=_push, daemon=True).start()


def kv_bootstrap():
    """لو الديسك فاضي (ريستارت/ديبلوي) نرجّع الحالة من التخزين الثابت."""
    if not kv_enabled():
        return False
    local = None
    try:
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            local = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        local = None
    if local and (local.get("messages") or local.get("tasks")):
        return False
    remote = kv_get()
    if not remote or not (remote.get("messages") or remote.get("tasks")):
        return False
    os.makedirs(DATA_DIR, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=DATA_DIR, prefix=".state-", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(remote, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, DATA_FILE)
    print("state bootstrapped from remote KV: %d messages, %d tasks"
          % (len(remote.get("messages") or []), len(remote.get("tasks") or [])), flush=True)
    return True


def load_state():
    try:
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        data = empty_state()
    if not isinstance(data, dict):
        data = empty_state()
    data.setdefault("version", 2)
    data.setdefault("tasks", [])
    data.setdefault("messages", [])
    data["company"] = COMPANY
    data["people"] = PEOPLE
    return data


def save_state(data):
    os.makedirs(DATA_DIR, exist_ok=True)
    data["updated_at"] = now_iso()
    fd, tmp = tempfile.mkstemp(dir=DATA_DIR, prefix=".state-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, DATA_FILE)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    kv_set(data)


def stats_for(tasks):
    out = {}
    for p in PEOPLE:
        mine = [t for t in tasks if t.get("owner") == p["id"]]
        out[p["id"]] = {
            "open": sum(1 for t in mine if t.get("status") == "open"),
            "done": sum(1 for t in mine if t.get("status") == "done"),
        }
    return out


def public_state(data):
    return {
        "version": data.get("version", 2),
        "updated_at": data.get("updated_at"),
        "company": data["company"],
        "people": data["people"],
        "tasks": data["tasks"],
        "stats": stats_for(data["tasks"]),
        "rooms": list(ROOMS.values()),
        "messages_count": len(data["messages"]),
    }


def resolve_person(value):
    if not value:
        return None
    value = unquote(str(value)).strip()
    if value in PEOPLE_BY_ID:
        return PEOPLE_BY_ID[value]
    if value in PEOPLE_BY_NAME:
        return PEOPLE_BY_NAME[value]
    low = value.lower()
    for p in PEOPLE:
        if p["id"] == low or p["name"] == value or p["role"] == value:
            return p
    return None


def parse_ts(value):
    if not value:
        return None
    v = str(value).strip().replace("Z", "+00:00")
    try:
        d = datetime.fromisoformat(v)
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(timezone.utc)


def rate_ok(ip):
    now = time.time()
    with _POSTS_LOCK:
        q = _POSTS[ip]
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= 40:
            return False
        q.append(now)
        return True


class Handler(BaseHTTPRequestHandler):
    server_version = "NoorCompany/1.1"

    # ---------- helpers ----------
    def _send(self, code, payload, ctype="application/json; charset=utf-8", extra=None):
        body = payload if isinstance(payload, bytes) else json.dumps(
            payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PATCH, DELETE, OPTIONS")
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _json_body(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length <= 0 or length > 200_000:
            return None
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None
        return data if isinstance(data, dict) else None

    def _is_agent(self):
        """التوكن السرّي: بيسمح بالكتابة باسم أي موظف."""
        if not AGENT_TOKEN:
            return False
        header = self.headers.get("Authorization") or ""
        m = re.match(r"^\s*Bearer\s+(.+?)\s*$", header, re.I)
        if not m:
            return False
        import hmac
        return hmac.compare_digest(m.group(1), AGENT_TOKEN)

    def _ip(self):
        fwd = (self.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
        return fwd or self.client_address[0]

    def log_message(self, fmt, *args):
        print("%s - %s" % (self.address_string(), fmt % args), flush=True)

    # ---------- routes ----------
    def do_OPTIONS(self):
        self._send(204, b"")

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)

        if path in ("/", "/index.html"):
            return self._serve_file("index.html", "text/html; charset=utf-8")
        if path == "/favicon.svg":
            return self._serve_file("favicon.svg", "image/svg+xml") or self._send(204, b"")
        if path in ("/logo-ink.png", "/logo-cream.png", "/favicon.png"):
            if self._serve_file(path.lstrip("/"), "image/png"):
                return
            return self._send(204, b"")
        if path == "/healthz":
            return self._send(200, {"ok": True, "time": now_iso()})

        if path == "/api/state":
            with LOCK:
                data = load_state()
            return self._send(200, public_state(data))

        if path == "/api/people":
            return self._send(200, {"count": len(PEOPLE), "people": PEOPLE,
                                    "company": COMPANY, "rooms": list(ROOMS.values())})

        if path == "/api/tasks":
            owner_raw = (query.get("owner") or [None])[0]
            status = (query.get("status") or ["all"])[0]
            if status not in ("open", "done", "all"):
                status = "all"
            with LOCK:
                data = load_state()
            tasks = data["tasks"]
            person = None
            if owner_raw:
                person = resolve_person(owner_raw)
                if person is None:
                    return self._send(404, {"error": "owner_not_found",
                                            "message": "مفيش موظف بالاسم ده",
                                            "owner": owner_raw,
                                            "people": [p["name"] for p in PEOPLE]})
                tasks = [t for t in tasks if t.get("owner") == person["id"]]
            if status != "all":
                tasks = [t for t in tasks if t.get("status") == status]
            tasks = sorted(tasks, key=lambda t: t.get("created_at") or "")
            out = {"count": len(tasks), "status": status, "tasks": tasks}
            if person:
                out["owner"] = {"id": person["id"], "name": person["name"],
                                "role": person["role"]}
            return self._send(200, out)

        if path.startswith("/api/files/"):
            rest = unquote(path[len("/api/files/"):])
            if "/" not in rest:
                return self._send(400, {"error": "bad_file_path"})
            fid, fname = rest.split("/", 1)
            if not re.match(r"^[a-f0-9]{12}$", fid):
                return self._send(400, {"error": "bad_file_id"})
            fp = os.path.join(FILES_DIR, fid + "__" + safe_name(fname))
            if not os.path.isfile(fp):
                return self._send(404, {"error": "file_not_found"})
            ctype = mimetypes.guess_type(fp)[0] or "application/octet-stream"
            disp = "inline" if ctype == "application/pdf" or ctype.startswith("image/") else "attachment"
            with open(fp, "rb") as f:
                body_bytes = f.read()
            ascii_name = re.sub(r"[^\x20-\x7e]", "_", fname).replace('"', "") or "file"
            return self._send(200, body_bytes, ctype, extra={
                "Cache-Control": "max-age=86400",
                "Content-Disposition": "%s; filename=\"%s\"; filename*=UTF-8''%s"
                                        % (disp, ascii_name, quote(fname)),
            })

        if path.startswith("/api/images/"):
            name = unquote(path[len("/api/images/"):])
            if not re.match(r"^[a-f0-9]{12}\.(png|jpg|jpeg|webp)$", name):
                return self._send(400, {"error": "bad_image_name"})
            fp = os.path.join(IMAGE_DIR, name)
            if not os.path.isfile(fp):
                return self._send(404, {"error": "image_not_found"})
            ctype = ("image/png" if name.endswith(".png")
                     else "image/webp" if name.endswith(".webp") else "image/jpeg")
            with open(fp, "rb") as f:
                body_bytes = f.read()
            return self._send(200, body_bytes, ctype, extra={"Cache-Control": "max-age=86400"})

        if path == "/api/messages":
            room_raw = (query.get("room") or [None])[0]
            if not room_raw:
                return self._send(400, {"error": "room_required",
                                        "rooms": [r["id"] for r in ROOMS.values()]})
            room = str(room_raw).strip()
            all_rooms = room == "all"
            if not all_rooms and room not in ROOMS:
                p = resolve_person(room)
                if p is None:
                    return self._send(404, {"error": "room_not_found", "room": room,
                                            "rooms": [r["id"] for r in ROOMS.values()]})
                room = p["id"]
            since_raw = (query.get("since") or [None])[0]
            after_raw = (query.get("after") or [None])[0]
            try:
                limit = min(int((query.get("limit") or ["200"])[0]), 500)
            except ValueError:
                limit = 200

            with LOCK:
                data = load_state()
            msgs = [m for m in data["messages"] if all_rooms or m.get("room") == room]
            msgs.sort(key=lambda m: (m.get("seq", 0), m.get("created_at") or ""))

            if after_raw:
                idx = next((i for i, m in enumerate(msgs) if m.get("id") == after_raw), None)
                msgs = msgs[idx + 1:] if idx is not None else msgs[-limit:]
            elif since_raw:
                since = parse_ts(since_raw)
                if since is None:
                    return self._send(400, {"error": "bad_since", "since": since_raw})
                msgs = [m for m in msgs if (parse_ts(m.get("created_at")) or since) > since]
            else:
                msgs = msgs[-limit:]

            return self._send(200, {
                "room": room,
                "room_name": "كل الغرف" if all_rooms else ROOMS[room]["name"],
                "kind": "all" if all_rooms else ROOMS[room]["kind"],
                "count": len(msgs),
                "messages": msgs,
                "server_time": now_iso(),
            })

        return self._send(404, {"error": "not_found", "path": path})

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/tasks":
            body = self._json_body()
            if body is None:
                return self._send(400, {"error": "bad_json"})
            person = resolve_person(body.get("owner"))
            if person is None:
                return self._send(400, {"error": "owner_required",
                                        "message": "اختار الموظف: owner = id أو اسم",
                                        "people": [p["name"] for p in PEOPLE]})
            if not self._is_agent() and not person.get("manager"):
                return self._send(401, {"error": "agent_token_required",
                                        "message": "إنشاء مهمة لموظف محتاج توكن الوكيل"})
            text = (body.get("text") or "").strip()
            if not text:
                return self._send(400, {"error": "text_required"})
            if len(text) > MAX_TASK_LEN:
                return self._send(400, {"error": "text_too_long", "max": MAX_TASK_LEN})
            task = {
                "id": uuid.uuid4().hex[:10],
                "owner": person["id"],
                "owner_name": person["name"],
                "role": person["role"],
                "text": text,
                "status": "open",
                "created_by": ("agent" if self._is_agent() else (body.get("created_by") or "manager"))[:40],
                "created_at": now_iso(),
                "updated_at": now_iso(),
            }
            with LOCK:
                data = load_state()
                data["tasks"].append(task)
                save_state(data)
            return self._send(201, {"task": task, "stats": stats_for(data["tasks"])})

        if path == "/api/messages":
            body = self._json_body()
            if body is None:
                return self._send(400, {"error": "bad_json"})

            room_raw = body.get("room")
            if not room_raw:
                return self._send(400, {"error": "room_required",
                                        "rooms": [r["id"] for r in ROOMS.values()]})
            room = str(room_raw).strip()
            if room == "all":
                return self._send(400, {"error": "room_required",
                                        "message": "مينفعش تبعت لغرفة all — اختار غرفة",
                                        "rooms": [r["id"] for r in ROOMS.values()]})
            if room not in ROOMS:
                p = resolve_person(room)
                if p is None:
                    return self._send(404, {"error": "room_not_found", "room": room,
                                            "rooms": [r["id"] for r in ROOMS.values()]})
                room = p["id"]

            agent = self._is_agent()
            if not agent and not rate_ok(self._ip()):
                return self._send(429, {"error": "too_many", "message": "استنى شوية قبل ما تبعت تاني"})

            sender_raw = body.get("sender") or "mostafa"
            sender = resolve_person(sender_raw)
            if sender is None:
                return self._send(400, {"error": "sender_unknown", "sender": sender_raw,
                                        "people": [p["id"] for p in PEOPLE]})

            # الكتابة مفتوحة من غير توكن (الصفحة والمراقب) — التوكن بيوسّع مش بيقيّد.
            # لو التوكن مظبوط على السيرفر واتبعت غلط، بنرفض.
            if not agent and AGENT_TOKEN and self.headers.get("Authorization"):
                return self._send(401, {"error": "bad_token",
                                        "message": "التوكن اللي اتبعت غلط"})
            # انتحال صفة موظف/الوكيل محتاج التوكن. من غير توكن بنسمح بالمدير بس.
            if not agent and not sender.get("manager"):
                return self._send(401, {"error": "agent_token_required",
                                        "message": "الكتابة باسم موظف محتاجة توكن الوكيل"})

            text = (body.get("text") or "").strip()
            image = (body.get("image") or "").strip()
            filedata = (body.get("file") or "").strip()
            if not text and not image and not filedata:
                return self._send(400, {"error": "text_required"})
            if len(text) > MAX_MSG_LEN:
                return self._send(400, {"error": "text_too_long", "max": MAX_MSG_LEN})

            msg_id = uuid.uuid4().hex[:12]
            img_name = None
            if image:
                m = re.match(r"^data:(image/(?:png|jpeg|jpg|webp));base64,(.+)$", image, re.S)
                if not m:
                    return self._send(400, {"error": "bad_image",
                                            "message": "الصورة لازم تتبعت data URL من نوع png/jpeg/webp"})
                ext = "jpg" if m.group(1).endswith(("jpeg", "jpg")) else m.group(1).split("/")[1]
                try:
                    raw = base64.b64decode(m.group(2))
                except Exception:  # noqa: BLE001
                    return self._send(400, {"error": "bad_image_b64"})
                if len(raw) > MAX_IMAGE_BYTES:
                    return self._send(413, {"error": "image_too_big", "max": MAX_IMAGE_BYTES})
                os.makedirs(IMAGE_DIR, exist_ok=True)
                img_name = msg_id + "." + ext
                with open(os.path.join(IMAGE_DIR, img_name), "wb") as f:
                    f.write(raw)

            file_meta = None
            if filedata:
                fm = re.match(r"^data:([^;,]+);base64,(.+)$", filedata, re.S)
                if not fm:
                    return self._send(400, {"error": "bad_file",
                                            "message": "الملف لازم يتبعت data URL بـ base64"})
                fmime = fm.group(1).lower()
                fname = safe_name(body.get("file_name") or "file")
                ext = os.path.splitext(fname)[1].lower()
                if fmime not in FILE_MIME_OK and ext not in FILE_EXT_OK:
                    return self._send(415, {"error": "file_type_not_allowed",
                                            "message": "الأنواع المسموحة: PDF, ZIP, Word, Excel, TXT, CSV"})
                try:
                    fraw = base64.b64decode(fm.group(2))
                except Exception:  # noqa: BLE001
                    return self._send(400, {"error": "bad_file_b64"})
                if len(fraw) > MAX_FILE_BYTES:
                    return self._send(413, {"error": "file_too_big", "max": MAX_FILE_BYTES})
                os.makedirs(FILES_DIR, exist_ok=True)
                with open(os.path.join(FILES_DIR, msg_id + "__" + fname), "wb") as f:
                    f.write(fraw)
                file_meta = {
                    "file": "/api/files/%s/%s" % (msg_id, quote(fname)),
                    "file_name": fname,
                    "file_mime": fmime,
                    "file_size": len(fraw),
                }

            msg = {
                "id": msg_id,
                "room": room,
                "sender": sender["id"],
                "sender_name": sender["name"],
                "sender_role": sender["role"],
                "text": text,
                "via": "agent" if agent else "page",
                "via_open": (not agent),
                "created_at": now_iso(),
            }
            if img_name:
                msg["image"] = "/api/images/" + img_name
            if file_meta:
                msg.update(file_meta)
            with LOCK:
                data = load_state()
                data_seq = max([m.get("seq", 0) for m in data["messages"]] or [0])
                msg["seq"] = data_seq + 1
                data["messages"].append(msg)
                if len(data["messages"]) > MAX_MESSAGES:
                    data["messages"] = data["messages"][-MAX_MESSAGES:]
                save_state(data)
            return self._send(201, {"message": msg, "room": room})

        return self._send(404, {"error": "not_found", "path": path})

    def do_PATCH(self):
        path = urlparse(self.path).path
        parts = [p for p in path.split("/") if p]
        if len(parts) != 3 or parts[0] != "api" or parts[1] != "tasks":
            return self._send(404, {"error": "not_found", "path": path})
        task_id = parts[2]

        body = self._json_body()
        if body is None:
            return self._send(400, {"error": "bad_json"})

        with LOCK:
            data = load_state()
            task = next((t for t in data["tasks"] if t.get("id") == task_id), None)
            if task is None:
                return self._send(404, {"error": "task_not_found", "id": task_id})
            if "status" in body:
                status = body.get("status")
                if status not in ("open", "done"):
                    return self._send(400, {"error": "bad_status"})
                task["status"] = status
            if "text" in body:
                text = (body.get("text") or "").strip()
                if not text:
                    return self._send(400, {"error": "text_required"})
                task["text"] = text[:MAX_TASK_LEN]
            task["updated_at"] = now_iso()
            save_state(data)
            return self._send(200, {"task": task, "stats": stats_for(data["tasks"])})

    def do_DELETE(self):
        path = urlparse(self.path).path
        parts = [p for p in path.split("/") if p]
        if len(parts) == 3 and parts[0] == "api" and parts[1] == "messages":
            if not self._is_agent():
                return self._send(401, {"error": "token_required",
                                        "message": "حذف الرسايل محتاج التوكن"})
            msg_id = parts[2]
            with LOCK:
                data = load_state()
                before = len(data["messages"])
                gone = [m for m in data["messages"] if m.get("id") == msg_id]
                data["messages"] = [m for m in data["messages"] if m.get("id") != msg_id]
                if len(data["messages"]) == before:
                    return self._send(404, {"error": "message_not_found", "id": msg_id})
                save_state(data)
            for g in gone:
                fpath = g.get("file") or ""
                if fpath:
                    try:
                        os.remove(os.path.join(FILES_DIR, unquote(fpath).rsplit("/", 2)[-2] + "__" + safe_name(g.get("file_name") or "")))
                    except OSError:
                        pass
                ip = (g.get("image") or "").rsplit("/", 1)[-1]
                if ip:
                    try:
                        os.remove(os.path.join(IMAGE_DIR, ip))
                    except OSError:
                        pass
            return self._send(200, {"deleted": True, "id": msg_id})
        if len(parts) != 3 or parts[0] != "api" or parts[1] != "tasks":
            return self._send(404, {"error": "not_found", "path": path})
        task_id = parts[2]
        with LOCK:
            data = load_state()
            before = len(data["tasks"])
            data["tasks"] = [t for t in data["tasks"] if t.get("id") != task_id]
            if len(data["tasks"]) == before:
                return self._send(404, {"error": "task_not_found", "id": task_id})
            save_state(data)
            return self._send(200, {"deleted": True, "id": task_id,
                                    "stats": stats_for(data["tasks"])})

    # ---------- static ----------
    def _serve_file(self, name, ctype):
        path = os.path.join(ROOT, name)
        if not os.path.isfile(path):
            return False
        with open(path, "rb") as f:
            body = f.read()
        self._send(200, body, ctype, extra={"Cache-Control": "no-cache"})
        return True


def main():
    port = int(os.environ.get("PORT") or 8000)
    os.makedirs(DATA_DIR, exist_ok=True)
    kv_bootstrap()
    print("براند نونا — serving on 0.0.0.0:%d (data: %s, agent token: %s)"
          % (port, DATA_FILE, "set" if AGENT_TOKEN else "NOT set"), flush=True)
    httpd = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    httpd.daemon_threads = True
    httpd.serve_forever()


if __name__ == "__main__":
    main()
