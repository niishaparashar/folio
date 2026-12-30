"""End-to-end HTTP smoke tests for an isolated Folio Compose stack.

Creates synthetic accounts and posts. Run only against a disposable local stack
(e.g. GitHub Actions), never a production or personal-data database.
"""
import json
import os
from urllib import request, error
from uuid import uuid4

if os.getenv("FOLIO_DISPOSABLE_SMOKE") != "1":
    raise SystemExit("Only run against a disposable local database: set FOLIO_DISPOSABLE_SMOKE=1.")

port = int(os.getenv("FOLIO_PORT", "5173"))
base = f"http://127.0.0.1:{port}"


def call(method, path, expected=200, payload=None, token=None):
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode()
    req = request.Request(base + path, data=data, headers=headers, method=method)
    try:
        r = request.urlopen(req, timeout=15)
    except error.HTTPError as exc:
        r = exc
    with r:
        body = r.read()
        assert r.status == expected, f"{method} {path}: expected {expected}, got {r.status}"
        print(f"{method} {path} → {r.status}")
        if body and r.headers.get_content_type() == "application/json":
            return json.loads(body)
        return body


def user():
    suffix = uuid4().hex[:10]
    email = f"folio-smoke-{suffix}@example.test"
    password = "Disposable-test-password-" + suffix
    account = call("POST", "/api/auth/register/", 201, {
        "email": email, "username": f"smoke_{suffix}", "password": password,
    })["user"]
    tokens = call("POST", "/api/auth/login/", 200, {"email": email, "password": password})["tokens"]
    return account, tokens


assert b'<div id="root">' in call("GET", "/"), "Frontend was not served"
assert b'<div id="root">' in call("GET", "/posts"), "SPA routing failed"
alice, a = user()
bob, b = user()
at, bt = a["access"], b["access"]

profile = call("GET", "/api/auth/profile/", token=at)
assert profile["id"] == alice["id"]

draft = call("POST", "/api/posts/drafts/", 201, {"title": "Compose smoke", "content": ""}, at)
dp = f"/api/posts/drafts/{draft['id']}/"
call("GET", dp, 404, token=bt)
call("PATCH", dp, payload={"content": "Test post across independent services.", "tags": ["testing"]}, token=at)
post = call("POST", dp + "publish/", 201, {}, at)
pid = post["id"]
pp = f"/api/posts/{pid}/"
call("GET", dp, 404, token=at)
call("DELETE", pp, 401)
call("PATCH", pp, 405, {"title": "Not my post"}, bt)
call("PATCH", pp, 405, {"title": "Compose smoke edited"}, at)
call("PUT", pp, 405, {"title": "Compose smoke edited", "content": "Changed"}, at)
assert call("GET", pp, token=at)["title"] == "Compose smoke"
feed = call("GET", "/api/posts/?page=1&page_size=1&tag=testing", token=bt)
assert feed["count"] >= 1 and "content" not in feed["results"][0]
assert feed["results"][0]["id"] == pid

call("POST", pp + "like/", 200, {"liked": True}, bt)
call("POST", pp + "like/", 200, {"liked": True}, bt)
assert call("GET", pp, token=bt)["is_liked"] is True
call("POST", "/api/comments/", 201, {"post_id": pid, "content": "A real comment!", "post_author_id": bob["id"]}, bt)
call("POST", "/api/comments/", 404, {"post_id": 2147483647, "content": "Invalid post"}, bt)
comments = call("GET", f"/api/comments/{pid}/")
assert any(item["author_id"] == bob["id"] for item in comments)
auth_notifications = call("GET", "/api/auth/notifications/", token=at)
assert any(item["type"] == "comment" and item["post_id"] == pid for item in auth_notifications["notifications"])
likes = call("GET", "/api/posts/notifications/", token=at)
assert len([item for item in likes["notifications"] if item["post_id"] == pid and item["type"] == "like"]) == 1
call("POST", "/api/auth/notifications/read/", 200, {}, at)
call("POST", "/api/posts/notifications/read/", 200, {}, at)
assert call("GET", "/api/auth/notifications/", token=at)["unread_count"] == 0
assert call("GET", "/api/posts/notifications/", token=at)["unread_count"] == 0
call("POST", "/api/auth/notifications/internal/", 404, {"recipient_id": alice["id"]})
call("POST", "/api/ai/analyze-writing/", 400, {"content": "!" * 80})
analysis = call("POST", "/api/ai/analyze-writing/", 200, {
    "content": "A quiet garden encourages reflection. I often find that a little sunlight helps me focus. This example contains enough ordinary words to test a writing style analysis without claiming to measure authorship."
})
assert "metrics" in analysis and "not probabilities of authorship" in analysis["disclaimer"]
assert analysis["human_percent"] + analysis["ai_percent"] == 100 and len(analysis["criteria"]) == 6
new = call("POST", "/api/auth/token/refresh/", 200, {"refresh": a["refresh"]})
call("POST", "/api/auth/token/refresh/", 401, {"refresh": a["refresh"]})
call("POST", "/api/auth/logout/", 204, {"refresh": new["refresh"]})
call("POST", "/api/auth/token/refresh/", 401, {"refresh": new["refresh"]})
call("DELETE", pp, 204, token=at)
call("GET", f"/api/comments/{pid}/", 404)
print("Cross-service smoke tests passed.")
