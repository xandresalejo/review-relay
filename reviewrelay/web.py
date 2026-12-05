"""C6 Owner Queue screen, plus the public feed and demo website.

Built on Python's standard library (http.server) so the project runs with no
installs. Owner pages require a login (NFR-05). Public routes are only the
feed, the widget script, and the demo website page.

Owner routes (login required)
  GET  /queue?status=PENDING|APPROVED|REJECTED|REMOVED
  POST /action/<review_id>/<approve|reject|keep_off|remove|save_reply|copied>
  POST /demo/<sync1|sync2|outage|screen|reminders>   demo controls
  POST /settings                                      display threshold
  GET  /audit, /outbox
Public routes
  GET  /feed.json   approved 3+ star reviews only (I8)
  GET  /widget.js   the website widget
  GET  /site        demo of Carolina's website with the widget
"""

from __future__ import annotations

import hmac
import html
import json
import secrets
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

from . import intake
from .config import DATA_DIR, PROJECT_ROOT
from .service import ReviewRelay
from .store import APPROVED, PENDING, REJECTED, REMOVED, STATUSES, TransitionError

WIDGET_DIR = PROJECT_ROOT / "widget"
SESSIONS: set[str] = set()

CSS = """
*{box-sizing:border-box}body{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;
margin:0;background:#f6f4f1;color:#222}a{color:#7a4b2a}
header{background:#1f1b18;color:#fff;padding:14px 20px;display:flex;flex-wrap:wrap;gap:12px;align-items:center;justify-content:space-between}
header h1{font-size:18px;margin:0}header .meta{font-size:13px;opacity:.85}
main{max-width:860px;margin:0 auto;padding:16px}
nav.tabs{display:flex;gap:6px;flex-wrap:wrap;margin:8px 0 16px}
nav.tabs a{padding:6px 12px;border-radius:16px;background:#fff;text-decoration:none;color:#333;border:1px solid #ddd;font-size:14px}
nav.tabs a.on{background:#1f1b18;color:#fff;border-color:#1f1b18}
.card{background:#fff;border-radius:10px;padding:14px 16px;margin-bottom:14px;border:1px solid #e5e0da}
.card.urgent{border-left:5px solid #c0392b}
.top{display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap;font-size:14px}
.stars{color:#c9932b;font-size:16px;letter-spacing:1px}
.text{margin:10px 0;line-height:1.45}
.badge{display:inline-block;font-size:12px;padding:2px 8px;border-radius:10px;margin-right:6px;font-weight:600}
.b-ok{background:#e4f3e8;color:#1e6b34}.b-flag{background:#fdecea;color:#a12a1d}
.b-urgent{background:#c0392b;color:#fff}.b-warn{background:#fff4d6;color:#7a5800}.b-status{background:#eee;color:#444}
.reason{font-size:13px;color:#a12a1d;margin:4px 0}
textarea{width:100%;min-height:70px;font:inherit;font-size:14px;padding:8px;border-radius:6px;border:1px solid #ccc}
.actions{display:flex;gap:8px;flex-wrap:wrap;margin-top:8px}
button{font:inherit;font-size:14px;padding:8px 14px;border-radius:6px;border:1px solid #bbb;background:#fff;cursor:pointer}
button.primary{background:#1e6b34;color:#fff;border-color:#1e6b34}
button.danger{background:#fff;color:#a12a1d;border-color:#a12a1d}
.demo{background:#fff;border:1px dashed #bbb;border-radius:10px;padding:10px 14px;margin-bottom:14px;font-size:13px}
.demo form{display:inline}.demo button{font-size:13px;padding:5px 10px;margin:3px 2px}
.flash{background:#e8f1fb;border:1px solid #b6d0ef;padding:8px 12px;border-radius:8px;margin-bottom:12px;font-size:14px}
.flash.err{background:#fdecea;border-color:#f1b5ae}
table{border-collapse:collapse;width:100%;font-size:13px;background:#fff}
td,th{border-bottom:1px solid #eee;padding:6px;text-align:left;vertical-align:top}
.small{font-size:12px;color:#666}
"""


def esc(value) -> str:
    return html.escape("" if value is None else str(value))


def stars(n: int) -> str:
    return "★" * n + "☆" * (5 - n)


class Handler(BaseHTTPRequestHandler):
    app: ReviewRelay  # set by make_server
    password: str

    # ---------- helpers ----------
    def log_message(self, fmt, *args):  # keep the console readable
        pass

    def _send(self, body: str | bytes, status=HTTPStatus.OK, ctype="text/html; charset=utf-8",
              headers: dict | None = None):
        data = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _redirect(self, location: str, headers: dict | None = None):
        self.send_response(HTTPStatus.SEE_OTHER)
        self.send_header("Location", location)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()

    def _form(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length).decode("utf-8") if length else ""
        return {k: v[0] for k, v in parse_qs(raw, keep_blank_values=True).items()}

    def _logged_in(self) -> bool:
        cookie = SimpleCookie(self.headers.get("Cookie", ""))
        token = cookie.get("rr_session")
        return bool(token and token.value in SESSIONS)

    def _page(self, title: str, body: str) -> str:
        cfg, store = self.app.cfg, self.app.store
        synced = store.get_setting("last_synced") or "never"
        err = store.get_setting("last_sync_error")
        sync_line = f"Last synced: {esc(synced[:16].replace('T', ' '))} UTC"
        if err:
            sync_line += f" · <b>Last sync failed</b>, will retry"
        return f"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)} · Review Relay</title><style>{CSS}</style></head><body>
<header><h1>Review Relay · {esc(cfg.business_name)}</h1>
<div class="meta">{sync_line} · AI mode: <b>{esc(cfg.ai_mode)}</b> ·
<a style="color:#fff" href="/audit">Audit log</a> · <a style="color:#fff" href="/outbox">Emails</a> ·
<a style="color:#fff" href="/site" target="_blank">Website</a> ·
<form method="post" action="/logout" style="display:inline"><button style="padding:2px 8px;font-size:12px">Log out</button></form></div>
</header><main>{body}</main>
<script>
function copyReply(id, url){{
  const t=document.getElementById('reply-'+id); navigator.clipboard.writeText(t.value);
  fetch('/action/'+id+'/copied',{{method:'POST'}}); window.open(url,'_blank');
}}
</script></body></html>"""

    # ---------- routing ----------
    def do_GET(self):
        url = urlparse(self.path)
        path = url.path
        if path == "/feed.json":
            feed_path: Path = self.app.cfg.feed_path
            if not feed_path.exists():
                self.app.publish()
            return self._send(feed_path.read_bytes(), ctype="application/json",
                              headers={"Access-Control-Allow-Origin": "*",
                                       "Cache-Control": "no-store"})
        if path == "/widget.js":
            return self._send((WIDGET_DIR / "reviews-widget.js").read_bytes(),
                              ctype="application/javascript")
        if path == "/site":
            return self._send((WIDGET_DIR / "demo-site.html").read_bytes())
        if path == "/login":
            return self._send(self._login_page())
        if not self._logged_in():
            return self._redirect("/login")
        if path in ("/", "/queue"):
            q = parse_qs(url.query)
            status = q.get("status", [PENDING])[0]
            flash = q.get("msg", [""])[0]
            return self._send(self._queue_page(status if status in STATUSES else PENDING, flash))
        if path == "/audit":
            return self._send(self._audit_page())
        if path == "/outbox":
            return self._send(self._outbox_page())
        self._send("Not found", HTTPStatus.NOT_FOUND, "text/plain")

    def do_POST(self):
        path = urlparse(self.path).path
        if path == "/login":
            form = self._form()
            if hmac.compare_digest(form.get("password", ""), self.password):
                token = secrets.token_urlsafe(32)
                SESSIONS.add(token)
                self.app.store.log(None, "owner", "LOGIN", "")
                return self._redirect("/queue", {
                    "Set-Cookie": f"rr_session={token}; HttpOnly; SameSite=Strict; Path=/"})
            self.app.store.log(None, "system", "LOGIN_FAILED", "")
            return self._send(self._login_page("Wrong password."), HTTPStatus.UNAUTHORIZED)
        if not self._logged_in():
            return self._send("Login required", HTTPStatus.UNAUTHORIZED, "text/plain")
        if path == "/logout":
            cookie = SimpleCookie(self.headers.get("Cookie", ""))
            if "rr_session" in cookie:
                SESSIONS.discard(cookie["rr_session"].value)
            return self._redirect("/login")
        if path.startswith("/action/"):
            return self._action(path)
        if path.startswith("/demo/"):
            return self._demo(path.split("/")[-1])
        if path == "/settings":
            form = self._form()
            try:
                self.app.set_threshold(int(form.get("threshold", "3")))
                msg = f"Display threshold set to {form.get('threshold')} stars."
            except ValueError as exc:
                msg = str(exc)
            return self._redirect(f"/queue?msg={quote(msg)}")
        self._send("Not found", HTTPStatus.NOT_FOUND, "text/plain")

    # ---------- actions ----------
    def _action(self, path: str):
        parts = path.strip("/").split("/")
        if len(parts) != 3:
            return self._send("Bad request", HTTPStatus.BAD_REQUEST, "text/plain")
        _, rid, verb = parts
        form = self._form()
        reply = form.get("reply")
        back = form.get("back", PENDING)
        app = self.app
        if app.store.get(rid) is None:
            return self._send("Unknown review", HTTPStatus.NOT_FOUND, "text/plain")
        try:
            if verb == "approve":
                app.approve(rid, reply)
                msg = "Approved. It is now on the website."
            elif verb == "reject":
                app.reject(rid)
                msg = "Rejected. It will not appear on the website."
            elif verb == "keep_off":
                app.keep_off_site(rid, reply)
                msg = "Kept off the website. Your reply was saved."
            elif verb == "remove":
                app.remove(rid)
                msg = "Removed from the website."
            elif verb == "save_reply":
                app.save_reply(rid, reply or "")
                msg = "Reply saved."
            elif verb == "copied":
                app.reply_copied(rid)
                return self._send("ok", ctype="text/plain")
            else:
                return self._send("Unknown action", HTTPStatus.BAD_REQUEST, "text/plain")
        except TransitionError as exc:
            msg = f"Not allowed: {exc}"
        return self._redirect(f"/queue?status={back}&msg={quote(msg)}")

    def _demo(self, verb: str):
        app = self.app
        if verb == "sync1":
            r = app.sync_file(DATA_DIR / "reviews_week1.json")
            msg = f"Synced week 1: {r.get('new', 0)} new, {r.get('edited', 0)} edited, {r.get('removed', 0)} removed."
        elif verb == "sync2":
            r = app.sync_file(DATA_DIR / "reviews_week2.json")
            msg = f"Synced week 2: {r.get('new', 0)} new, {r.get('edited', 0)} edited, {r.get('removed', 0)} removed."
        elif verb == "outage":
            r = app.sync(intake.FailingAdapter())
            msg = f"Simulated Google outage: sync failed ({r['error']}). Nothing changed."
        elif verb == "screen":
            r = app.screen()
            msg = (f"Screened {r['SCREENED']}; without draft {r['SCREENED_NO_DRAFT']}; "
                   f"not screened {r['NOT_SCREENED']}.")
        elif verb == "reminders":
            msg = f"Reminder sent for {app.send_reminders()} review(s)."
        else:
            msg = "Unknown demo action."
        return self._redirect(f"/queue?msg={quote(msg)}")

    # ---------- pages ----------
    def _login_page(self, error: str = "") -> str:
        err = f'<div class="flash err">{esc(error)}</div>' if error else ""
        return f"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Log in · Review Relay</title>
<style>{CSS}</style></head><body><main style="max-width:360px;margin-top:60px">
<div class="card"><h2 style="margin-top:0">Review Relay</h2><p class="small">Owner login</p>{err}
<form method="post" action="/login"><input type="password" name="password" placeholder="Password" autofocus
style="width:100%;padding:10px;font-size:15px;border:1px solid #ccc;border-radius:6px;margin-bottom:10px">
<button class="primary" style="width:100%">Log in</button></form></div></main></body></html>"""

    def _queue_page(self, status: str, flash: str) -> str:
        app, store = self.app, self.app.store
        counts = {s: len(store.all(s)) for s in STATUSES}
        tabs = "".join(
            f'<a class="{"on" if s == status else ""}" href="/queue?status={s}">'
            f'{s.title()} ({counts[s]})</a>' for s in STATUSES
        )
        threshold = store.display_threshold
        opts = "".join(
            f'<option value="{n}" {"selected" if n == threshold else ""}>{n}+ stars</option>'
            for n in range(1, 6)
        )
        demo = f"""<div class="demo"><b>Demo controls</b> (synthetic data; the real Google connection is not set up yet)<br>
<form method="post" action="/demo/sync1"><button>1. Load week 1 (30 reviews)</button></form>
<form method="post" action="/demo/screen"><button>2. Run AI screening</button></form>
<form method="post" action="/demo/sync2"><button>3. Load week 2 (2 edits, 1 deletion, 1 new)</button></form>
<form method="post" action="/demo/outage"><button>Simulate Google outage</button></form>
<form method="post" action="/demo/reminders"><button>Send 3-day reminders</button></form>
<form method="post" action="/settings" style="margin-left:8px">Show on website:
<select name="threshold" onchange="this.form.submit()">{opts}</select></form></div>"""
        msg = f'<div class="flash">{esc(flash)}</div>' if flash else ""
        rows = app.queue(status)
        cards = "".join(self._card(r, threshold, status) for r in rows) or (
            '<p class="small">Nothing here.</p>')
        return self._page("Queue", f"{demo}{msg}<nav class='tabs'>{tabs}</nav>{cards}")

    def _card(self, r, threshold: int, status: str) -> str:
        rid = esc(r["review_id"])
        badges = []
        if r["screening_urgent"]:
            badges.append('<span class="badge b-urgent">Urgent</span>')
        if r["screening_result"] == "NOT_SCREENED":
            badges.append('<span class="badge b-warn">Not screened</span>')
        elif r["screening_label"] == "FLAGGED":
            badges.append(f'<span class="badge b-flag">Flagged: '
                          f'{esc((r["screening_category"] or "").replace("_", " ").title())}</span>')
        elif r["screening_label"] == "RECOMMENDED" and r["source_rating"] < threshold:
            badges.append('<span class="badge b-ok">AI found no content problems</span>')
        elif r["screening_label"] == "RECOMMENDED":
            badges.append('<span class="badge b-ok">Recommended to show</span>')
        else:
            badges.append('<span class="badge b-warn">Waiting for AI screening</span>')
        if r["screening_note"] == "Draft didn't pass checks":
            badges.append('<span class="badge b-warn">Draft didn\'t pass checks</span>')
        if r["source_rating"] < threshold:
            badges.append(f'<span class="badge b-status">Below {threshold} stars: stays off site</span>')
        reason = (f'<div class="reason">{esc(r["screening_reason"])}</div>'
                  if r["screening_reason"] else "")
        reply = r["decision_reply"] if r["decision_reply"] is not None else (r["screening_draft"] or "")
        can_show = r["source_rating"] >= threshold and r["on_google"]
        b = []
        if r["status"] in (PENDING, REJECTED, REMOVED) and can_show:
            label = "Approve" if r["status"] != REMOVED else "Put back on site"
            b.append(f'<button class="primary" formaction="/action/{rid}/approve">{label}</button>')
        if r["status"] == PENDING and can_show:
            b.append(f'<button class="danger" formaction="/action/{rid}/reject">Reject</button>')
        if r["status"] == PENDING and not can_show and r["on_google"]:
            b.append(f'<button formaction="/action/{rid}/keep_off">Keep off site</button>')
        if r["status"] == APPROVED:
            b.append(f'<button class="danger" formaction="/action/{rid}/remove">Remove from site</button>')
        b.append(f'<button formaction="/action/{rid}/save_reply">Save reply</button>')
        if r["source_google_url"] and r["on_google"]:
            b.append(f'<button type="button" onclick="copyReply(\'{rid}\', '
                     f'\'{esc(r["source_google_url"])}\')">Copy reply &amp; open on Google</button>')
        gone = "" if r["on_google"] else '<div class="reason">Deleted on Google.</div>'
        meta = (f'{esc(r["screening_model"] or "")} · prompt {esc(r["screening_prompt"] or "")}'
                if r["screening_model"] else "")
        return f"""<div class="card {'urgent' if r['screening_urgent'] else ''}">
<div class="top"><div><span class="stars">{stars(r['source_rating'])}</span> <b>{esc(r['source_name'])}</b>
<span class="small">· {esc(r['source_posted_at'][:10])} · {rid}</span></div>
<div><span class="badge b-status">{esc(r['status'].title())}</span></div></div>
<div class="text">{esc(r['source_text'])}</div>{gone}
<div>{''.join(badges)}</div>{reason}
<form method="post"><input type="hidden" name="back" value="{esc(status)}">
<label class="small">Reply draft (you post it on Google yourself)</label>
<textarea id="reply-{rid}" name="reply">{esc(reply)}</textarea>
<div class="actions">{''.join(b)}</div></form>
<div class="small" style="margin-top:6px">{meta}</div></div>"""

    def _audit_page(self) -> str:
        rows = self.app.store.audit()[-300:][::-1]
        trs = "".join(
            f"<tr><td>{esc(a['at'][5:16].replace('T', ' '))}</td><td>{esc(a['review_id'] or '')}</td>"
            f"<td>{esc(a['actor'])}</td><td>{esc(a['action'])}</td><td class='small'>{esc(a['detail'])}</td></tr>"
            for a in rows
        )
        return self._page("Audit log", "<h2>Audit log (newest first)</h2><table><tr><th>When (UTC)</th>"
                          f"<th>Review</th><th>Who</th><th>Action</th><th>Detail</th></tr>{trs}</table>")

    def _outbox_page(self) -> str:
        rows = self.app.store.emails()[::-1]
        items = "".join(
            f"<div class='card'><b>{esc(e['subject'])}</b><div class='small'>{esc(e['at'])} · "
            f"{esc(e['review_id'] or '')}</div><pre style='white-space:pre-wrap'>{esc(e['body'])}</pre></div>"
            for e in rows
        ) or "<p class='small'>No emails yet.</p>"
        return self._page("Emails", "<h2>Emails to Carolina</h2><p class='small'>In the prototype, "
                          f"alerts are saved here and in the outbox/ folder instead of being sent.</p>{items}")


def make_server(app: ReviewRelay, password: str) -> ThreadingHTTPServer:
    handler = type("BoundHandler", (Handler,), {"app": app, "password": password})
    return ThreadingHTTPServer((app.cfg.host, app.cfg.port), handler)
