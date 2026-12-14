#!/usr/bin/env python3
"""Cronograma compartilhado: servidor mínimo, só biblioteca padrão do Python.

Serve index.html e uma API JSON com login por usuário e senha.
Dados em DATA_DIR/state.json; usuários em DATA_DIR/users.json (crie com add_user.py).
"""
import hashlib
import hmac
import json
import os
import re
import secrets
import threading
import time
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

BASE = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("DATA_DIR", BASE / "data"))
USERS = DATA_DIR / "users.json"
STATE = DATA_DIR / "state.json"
SEED = BASE / "tasks.json"
INDEX = BASE / "index.html"
DETAILS = DATA_DIR / "detalhes.json"  # explicação de cada tarefa; fica fora do git
PORT = int(os.environ.get("PORT", "8090"))
COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "1") == "1"
SESSION_TTL = 30 * 24 * 3600
MAX_BODY = 16 * 1024
MAX_NOTE = 2000

lock = threading.Lock()
sessions = {}  # token -> (username, expires)
failures = {}  # chave -> lista de horários de tentativas erradas


def load(path, default):
    try:
        return json.loads(path.read_text("utf-8"))
    except FileNotFoundError:
        return default


def save(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), "utf-8")
    os.replace(tmp, path)


def hash_pw(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 200_000).hex()
    return f"{salt}${digest}"


def check_pw(password, stored):
    salt = stored.split("$", 1)[0]
    return hmac.compare_digest(hash_pw(password, salt), stored)


def get_state():
    state = load(STATE, None)
    if state is None:
        tasks = load(SEED, [])
        for t in tasks:
            t.update(done=False, doneBy=None, doneAt=None, notes=[])
        state = {"tasks": tasks}
        save(STATE, state)
    return state


def load_details():
    """Lido a cada pedido: para mudar o texto basta editar o arquivo, sem reiniciar."""
    try:
        details = load(DETAILS, {})
    except ValueError:
        print(f"{DETAILS} não é JSON válido; explicações ignoradas", flush=True)
        return {}
    return details if isinstance(details, dict) else {}


def now_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


class Handler(BaseHTTPRequestHandler):
    server_version = "cronograma"

    # ---------- utilidades ----------
    def send_json(self, status, obj, extra_headers=()):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        for k, v in extra_headers:
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def read_json(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            return None
        try:
            return json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            return None

    def client_ip(self):
        fwd = self.headers.get("X-Forwarded-For")
        return fwd.split(",")[0].strip() if fwd else self.client_address[0]

    def current_user(self):
        raw = self.headers.get("Cookie")
        if not raw:
            return None
        jar = cookies.SimpleCookie()
        try:
            jar.load(raw)
        except cookies.CookieError:
            return None
        morsel = jar.get("sid")
        if not morsel:
            return None
        with lock:
            entry = sessions.get(morsel.value)
            if not entry or entry[1] < time.time():
                sessions.pop(morsel.value, None)
                return None
            return entry[0]

    def cookie_header(self, token, max_age):
        parts = [f"sid={token}", "Path=/", "HttpOnly", "SameSite=Strict", f"Max-Age={max_age}"]
        if COOKIE_SECURE:
            parts.append("Secure")
        return ("Set-Cookie", "; ".join(parts))

    def log_message(self, fmt, *args):  # sem log de corpo ou senha
        print("%s %s" % (self.client_ip(), fmt % args), flush=True)

    # ---------- GET ----------
    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path in ("/", "/index.html"):
            body = INDEX.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; frame-ancestors 'none'")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if path == "/api/me":
            user = self.current_user()
            users = load(USERS, {})
            name = users.get(user, {}).get("name") if user else None
            return self.send_json(200, {"user": user, "name": name})
        if path == "/api/tasks":
            if not self.current_user():
                return self.send_json(401, {"error": "login"})
            users = load(USERS, {})
            with lock:
                state = get_state()
            names = {u: v.get("name", u) for u, v in users.items()}
            details = load_details()
            tasks = [dict(t, details=details[t["id"]]) if t["id"] in details else t for t in state["tasks"]]
            return self.send_json(200, {"tasks": tasks, "names": names})
        self.send_json(404, {"error": "not found"})

    # ---------- POST ----------
    def do_POST(self):
        # Proteção simples contra CSRF: o front sempre manda este cabeçalho.
        if self.headers.get("X-Requested-With") != "cronograma":
            return self.send_json(403, {"error": "forbidden"})
        path = self.path.split("?", 1)[0]
        body = self.read_json()
        if body is None:
            return self.send_json(400, {"error": "json"})

        if path == "/api/login":
            username = str(body.get("user", "")).strip().lower()
            password = str(body.get("password", ""))
            key = f"{self.client_ip()}|{username}"
            with lock:
                recent = [t for t in failures.get(key, []) if t > time.time() - 600]
                failures[key] = recent
                if len(recent) >= 8:
                    return self.send_json(429, {"error": "Muitas tentativas. Aguarde 10 minutos."})
            users = load(USERS, {})
            rec = users.get(username)
            if not rec or not check_pw(password, rec["hash"]):
                with lock:
                    failures.setdefault(key, []).append(time.time())
                return self.send_json(401, {"error": "Usuário ou senha incorretos."})
            token = secrets.token_urlsafe(32)
            with lock:
                sessions[token] = (username, time.time() + SESSION_TTL)
                failures.pop(key, None)
            return self.send_json(200, {"user": username, "name": rec.get("name", username)},
                                  [self.cookie_header(token, SESSION_TTL)])

        if path == "/api/logout":
            raw = self.headers.get("Cookie") or ""
            jar = cookies.SimpleCookie()
            try:
                jar.load(raw)
                if jar.get("sid"):
                    with lock:
                        sessions.pop(jar["sid"].value, None)
            except cookies.CookieError:
                pass
            return self.send_json(200, {"ok": True}, [self.cookie_header("", 0)])

        user = self.current_user()
        if not user:
            return self.send_json(401, {"error": "login"})

        m = re.fullmatch(r"/api/tasks/([a-z0-9]{1,16})/(done|notes|notes-delete)", path)
        if not m:
            return self.send_json(404, {"error": "not found"})
        task_id, action = m.groups()
        with lock:
            state = get_state()
            task = next((t for t in state["tasks"] if t["id"] == task_id), None)
            if not task:
                return self.send_json(404, {"error": "tarefa"})
            if action == "done":
                done = bool(body.get("done"))
                task.update(done=done, doneBy=user if done else None, doneAt=now_iso() if done else None)
            elif action == "notes":
                text = str(body.get("text", "")).strip()
                if not text or len(text) > MAX_NOTE:
                    return self.send_json(400, {"error": f"Observação vazia ou com mais de {MAX_NOTE} caracteres."})
                task["notes"].append({"id": secrets.token_hex(6), "by": user, "at": now_iso(), "text": text})
            else:
                note_id = str(body.get("id", ""))
                before = len(task["notes"])
                task["notes"] = [n for n in task["notes"] if not (n["id"] == note_id and n["by"] == user)]
                if len(task["notes"]) == before:
                    return self.send_json(403, {"error": "Só quem escreveu pode apagar a observação."})
            save(STATE, state)
            return self.send_json(200, {"task": task})


if __name__ == "__main__":
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with lock:
        get_state()
    print(f"Cronograma em http://0.0.0.0:{PORT}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
