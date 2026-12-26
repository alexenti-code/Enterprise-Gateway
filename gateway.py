#!/usr/bin/env python3
"""Шлюз Enterprise Gateway для Google Antigravity.

Маленький локальный OpenAI-совместимый шлюз (только стандартная библиотека Python 3):
  - слушает только 127.0.0.1 (по умолчанию порт 8444), снаружи не доступен;
  - проверяет локальный токен шлюза из Связки ключей macOS;
  - отдаёт каталог моделей из models.json в формате OpenAI;
  - пересылает POST /v1/chat/completions в RouterAI (или другой OpenAI-совместимый API)
    с ключом провайдера из Связки ключей и отдаёт ответ потоком.

Имена исходных моделей RouterAI сохраняются. Варианты усилия из models.list
(-low, -high) переводятся картой effort-models.json обратно в обычный id;
reasoning_effort берётся из выбранного варианта. Остальные поля запроса не меняются.
Секреты берутся только из Связки ключей (`security find-generic-password`) и в файлы не пишутся.
"""
import http.client
import http.server
import json
import os
import subprocess
import time
import urllib.parse

PORT = int(os.environ.get("EGW_PORT", "8444"))
UPSTREAM_BASE = os.environ.get("EGW_UPSTREAM_BASE", "https://routerai.ru/api/v1").rstrip("/")
MODELS_FILE = os.environ.get(
    "EGW_MODELS_FILE", os.path.join(os.path.dirname(os.path.abspath(__file__)), "models.json")
)
EFFORT_MODELS_FILE = os.environ.get(
    "EGW_EFFORT_MODELS_FILE", os.path.join(os.path.dirname(os.path.abspath(__file__)), "effort-models.json")
)
LOG_FILE = os.environ.get(
    "EGW_LOG_FILE", os.path.join(os.path.dirname(os.path.abspath(__file__)), "gateway.log")
)
PROVIDER_KEY_TAG = os.environ.get("EGW_PROVIDER_KEY_TAG", "enterprise-gateway/routerai-key")
GATEWAY_TOKEN_TAG = os.environ.get("EGW_GATEWAY_TOKEN_TAG", "enterprise-gateway/local-token")
CONNECT_TIMEOUT = 30
IDLE_TIMEOUT = 900


def log(line):
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), line))
    except OSError:
        pass


def keychain_secret(tag):
    res = subprocess.run(
        ["/usr/bin/security", "find-generic-password", "-s", tag, "-w"],
        capture_output=True, text=True, timeout=10,
    )
    if res.returncode != 0 or not res.stdout.strip():
        raise RuntimeError("секрет не найден в Связке ключей: %s" % tag)
    return res.stdout.strip()


def models_payload():
    with open(MODELS_FILE, encoding="utf-8") as f:
        data = json.load(f)
    items = data.get("models") if isinstance(data, dict) and "models" in data else data.get("data") if isinstance(data, dict) else data
    out = []
    seen = set()
    for item in items or []:
        if not isinstance(item, dict):
            continue
        mid = item.get("id")
        if not mid or mid in seen:
            continue
        seen.add(mid)
        label = item.get("name") or item.get("display_name") or mid
        entry = {
            "id": mid,
            "object": "model",
            "created": 0,
            "owned_by": mid.split("/", 1)[0] if "/" in mid else "routerai",
            "name": label,
            "display_name": label,
        }
        ctx = item.get("contextWindow") or item.get("context_length")
        if ctx:
            entry["context_length"] = ctx
            entry["max_input_tokens"] = ctx
        out.append(entry)
    return {"object": "list", "data": out}


def load_effort_models(path=EFFORT_MODELS_FILE):
    """Карта вариантных id models.list -> обычный id модели и уровень усилия."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    result = {}
    for variant_id, item in data.items():
        if not isinstance(item, dict):
            continue
        model = item.get("model")
        level = item.get("reasoning_effort")
        if isinstance(model, str) and model and level in ("low", "medium", "high"):
            result[variant_id] = (model, level)
    return result


def rewrite_upstream_body(body, raw, effort_models=None):
    """Вариантный id Antigravity переводит шлюз в обычный id RouterAI.

    В запросе сохраняются messages, инструменты и остальные поля. reasoning_effort
    записывается из выбранного варианта только при наличии записи в карте; обычная
    модель без суффикса проходит без изменений.
    """
    if not isinstance(body, dict):
        return raw
    mapping = effort_models if effort_models is not None else load_effort_models()
    item = mapping.get(body.get("model"))
    if not item:
        return raw
    model, level = item
    body = dict(body)
    body["model"] = model
    body["reasoning_effort"] = level
    return json.dumps(body, ensure_ascii=False).encode("utf-8")


def upstream_connection():
    parsed = urllib.parse.urlsplit(UPSTREAM_BASE)
    if parsed.scheme == "https":
        return http.client.HTTPSConnection(parsed.hostname, parsed.port or 443, timeout=CONNECT_TIMEOUT)
    return http.client.HTTPConnection(parsed.hostname, parsed.port or 80, timeout=CONNECT_TIMEOUT)


def upstream_path(suffix):
    parsed = urllib.parse.urlsplit(UPSTREAM_BASE)
    return (parsed.path or "/").rstrip("/") + suffix


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def _send_json(self, status, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.close_connection = True
        self.end_headers()
        self.wfile.write(body)

    def _auth_ok(self):
        auth = self.headers.get("Authorization", "")
        token = auth[7:].strip() if auth.lower().startswith("bearer ") else self.headers.get("x-api-key", "")
        if not token:
            return False, "нет токена"
        try:
            expected = keychain_secret(GATEWAY_TOKEN_TAG)
        except RuntimeError as exc:
            return False, str(exc)
        return token == expected, ""

    def do_GET(self):
        path = urllib.parse.urlsplit(self.path).path.rstrip("/") or "/"
        if path == "/health":
            return self._send_json(200, {"ok": True, "service": "enterprise-gateway"})
        if path != "/v1/models":
            return self._send_json(404, {"error": {"message": "not found"}})
        ok, why = self._auth_ok()
        if not ok:
            log("GET /v1/models 401 (%s)" % why)
            return self._send_json(401, {"error": {"message": "unauthorized", "type": "authentication_error"}})
        try:
            payload = models_payload()
        except Exception as exc:
            log("GET /v1/models 500 (%s)" % exc)
            return self._send_json(500, {"error": {"message": "models file error: %s" % exc}})
        log("GET /v1/models 200 (%d models)" % len(payload["data"]))
        return self._send_json(200, payload)

    def do_POST(self):
        path = urllib.parse.urlsplit(self.path).path.rstrip("/")
        if path != "/v1/chat/completions":
            return self._send_json(404, {"error": {"message": "not found"}})
        ok, why = self._auth_ok()
        if not ok:
            log("POST /v1/chat/completions 401 (%s)" % why)
            return self._send_json(401, {"error": {"message": "unauthorized", "type": "authentication_error"}})
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        model = None
        try:
            body = json.loads(raw.decode("utf-8") or "{}")
        except Exception:
            body = {}
        model = body.get("model") if isinstance(body, dict) else None
        self._proxy(rewrite_upstream_body(body, raw), model)

    def _proxy(self, raw, model):
        started = time.time()
        try:
            provider_key = keychain_secret(PROVIDER_KEY_TAG)
            conn = upstream_connection()
            conn.request(
                "POST", upstream_path("/chat/completions"), body=raw,
                headers={"Authorization": "Bearer " + provider_key, "Content-Type": "application/json"},
            )
            resp = conn.getresponse()
        except Exception as exc:
            log("POST /v1/chat/completions 502 model=%s (%s)" % (model, exc))
            return self._send_json(502, {"error": {"message": "upstream connection failed: %s" % exc, "type": "upstream_error"}})

        status = resp.status
        ctype = resp.getheader("Content-Type") or "application/json"
        log("POST /v1/chat/completions %d model=%s" % (status, model))
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.close_connection = True
        self.end_headers()
        total = 0
        try:
            conn.sock.settimeout(IDLE_TIMEOUT) if conn.sock else None
            while True:
                chunk = resp.read(8192)
                if not chunk:
                    break
                total += len(chunk)
                self.wfile.write(chunk)
                self.wfile.flush()
        except Exception as exc:
            log("stream interrupted model=%s (%s)" % (model, exc))
        finally:
            try:
                conn.close()
            except Exception:
                pass
        log("done model=%s status=%d bytes=%d sec=%.1f" % (model, status, total, time.time() - started))


def main():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    log("start on 127.0.0.1:%d upstream=%s" % (PORT, UPSTREAM_BASE))
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
