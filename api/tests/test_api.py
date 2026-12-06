"""Offline tests for the Keepsake API, indexer and jobs.

DynamoDB, S3 and SSM run in moto; S3 Vectors, ECS, Lambda, WorkOS and the text model are faked in memory.

    pip install boto3 'moto[dynamodb,s3,ssm]' pytest && pytest api/tests
"""
import io
import json
import os
import sys
import urllib.parse

import boto3
import pytest
from moto import mock_aws

os.environ.update(AWS_DEFAULT_REGION="ap-southeast-2", AWS_REGION="ap-southeast-2", AWS_ACCESS_KEY_ID="x",
                  AWS_SECRET_ACCESS_KEY="x", TABLE="photos", ARCHIVE_BUCKET="archive", VECTOR_BUCKET="vec",
                  WORKOS_CLIENT_ID="client_123", WORKOS_API_KEY_PARAM="/keepsake/workos-api-key",
                  PUBLIC_URL="https://keepsake.example", OWNER_EMAILS="owner@x.com", DEFAULT_HOUSEHOLD="home",
                  CLUSTER="c", TASK_DEFINITION="keepsake-archiver", SUBNETS="s1,s2", SECURITY_GROUP="sg")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import api  # noqa: E402
import background  # noqa: E402
import routes.accounts  # noqa: E402
import auth  # noqa: E402
import indexer  # noqa: E402
import jobs  # noqa: E402
import purge  # noqa: E402
import query  # noqa: E402
import store  # noqa: E402
from services import backfill, cards, links  # noqa: E402
from web.router import Access, router  # noqa: E402

VOCAB = ["park", "beach", "snow", "birthday"]
FACE = {name: [1.0 if j == i else 0.0 for j in range(8)] for i, name in enumerate(["amir", "son", "partner", "stranger"])}
FACE["son_older"] = [0.0, 0.48, 0.0, 0.0, 0.0, 0.0, (1 - 0.48 ** 2) ** 0.5, 0.0]  # too unlike to be grouped, alike enough to ask


def vec_for(text, household=""):
    return [1.0 if w in text else 0.0 for w in VOCAB] + [0.01]


class FakeVectors:
    def __init__(self):
        self.idx = {}

    def put_vectors(self, indexName, vectors, **_):
        for x in vectors:
            self.idx.setdefault(indexName, {})[x["key"]] = (x["data"]["float32"], x.get("metadata", {}))

    def delete_vectors(self, indexName, keys, **_):
        for k in keys:
            self.idx.get(indexName, {}).pop(k, None)

    def get_vectors(self, indexName, keys, **_):
        v = self.idx.get(indexName, {})
        return {"vectors": [{"key": k, "data": {"float32": v[k][0]}} for k in keys if k in v]}

    def list_vectors(self, indexName, maxResults=1000, nextToken=None, **_):
        rows = list(self.idx.get(indexName, {}).items())
        start = int(nextToken or 0)
        page = rows[start:start + maxResults]
        out = {"vectors": [{"key": k, "data": {"float32": d}, "metadata": m} for k, (d, m) in page]}
        if start + maxResults < len(rows):
            out["nextToken"] = str(start + maxResults)
        return out

    def query_vectors(self, indexName, queryVector, topK, filter=None, **_):
        def ok(meta, f):
            if not f:
                return True
            if "$and" in f:
                return all(ok(meta, c) for c in f["$and"])
            (k, cond), = f.items()
            return meta.get(k) == cond["$eq"]
        res = [(k, 1 - store.cosine(queryVector["float32"], d)) for k, (d, m) in self.idx.get(indexName, {}).items() if ok(m, filter)]
        res.sort(key=lambda x: x[1])
        return {"vectors": [{"key": k, "distance": dist} for k, dist in res[:topK]]}


class FakeEcs:
    def __init__(self):
        self.calls = []
        self.stopped = set()

    def run_task(self, **kw):
        assert ("launchType" in kw) != ("capacityProviderStrategy" in kw)  # ECS takes one or the other
        self.calls.append({e["name"]: e["value"] for e in kw["overrides"]["containerOverrides"][0]["environment"]})
        self.capacity = kw.get("capacityProviderStrategy", [{"capacityProvider": kw.get("launchType")}])[0]["capacityProvider"]
        return {"tasks": [{"taskArn": f"arn:task/{len(self.calls)}"}], "failures": []}

    def describe_tasks(self, cluster, tasks):
        return {"tasks": [{"taskArn": t, "lastStatus": "STOPPED" if t in self.stopped else "RUNNING",
                           "stoppedReason": "Task stopped by user" if t in self.stopped else None} for t in tasks]}


class FakeSns:
    def __init__(self):
        self.sent = []

    def publish(self, TopicArn, Subject, Message):
        self.sent.append((TopicArn, Subject, Message))


class FakeLogs:
    def __init__(self):
        self.streams = {}

    def get_log_events(self, logGroupName, logStreamName, **_):
        if logStreamName not in self.streams:
            from botocore.exceptions import ClientError
            raise ClientError({"Error": {"Code": "ResourceNotFoundException", "Message": "no"}}, "GetLogEvents")
        return {"events": [{"timestamp": 1700000000000 + i * 1000, "message": m} for i, m in enumerate(self.streams[logStreamName])]}


class FakeSqs:
    """Runs queued work straight away: the tasks queue -> background jobs, the erase queue -> purge."""
    def __init__(self):
        self.sent = []

    def send_message(self, QueueUrl, MessageBody, **kw):
        self.sent.append((QueueUrl, json.loads(MessageBody), kw))
        if "erase" in QueueUrl:
            purge.handler({"Records": [{"messageId": "m", "body": MessageBody}]})
        else:
            assert kw.get("MessageGroupId") and kw.get("MessageDeduplicationId")  # FIFO
            background.run(json.loads(MessageBody))
        return {"MessageId": "m"}


class FakeWorkOS:
    def __init__(self):
        self.next_user = None
        self.invites = []

    def __call__(self, method, path, body=None):
        if path == "/user_management/authenticate":
            assert body["client_secret"] == "sk_test" and body["code"] == "good-code"
            return {"user": {"id": "user_" + self.next_user.split("@")[0], "email": self.next_user, "email_verified": True},
                    "access_token": "x.eyJzaWQiOiJzZXNzaW9uXzEifQ.y"}
        if path == "/user_management/invitations":
            self.invites.append(body["email"])
            return {"id": "inv_1"}
        raise AssertionError(path)


@pytest.fixture()
def env(monkeypatch):
    with mock_aws():
        boto3.client("dynamodb").create_table(
            TableName="photos", BillingMode="PAY_PER_REQUEST",
            AttributeDefinitions=[{"AttributeName": n, "AttributeType": "S"} for n in ("pk", "sk", "gsi1pk", "gsi1sk", "gsi2pk", "gsi2sk", "gsi3pk", "gsi3sk")],
            KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}, {"AttributeName": "sk", "KeyType": "RANGE"}],
            GlobalSecondaryIndexes=[
                {"IndexName": g, "KeySchema": [{"AttributeName": f"{g}pk", "KeyType": "HASH"}, {"AttributeName": f"{g}sk", "KeyType": "RANGE"}],
                 "Projection": {"ProjectionType": "ALL"}} for g in ("gsi1", "gsi2")] + [
                {"IndexName": "gsi3", "KeySchema": [{"AttributeName": "gsi3pk", "KeyType": "HASH"}, {"AttributeName": "gsi3sk", "KeyType": "RANGE"}],
                 "Projection": {"ProjectionType": "INCLUDE", "NonKeyAttributes": ["id", "lat", "lon", "taken_at", "member"]}}])
        boto3.client("s3").create_bucket(Bucket="archive", CreateBucketConfiguration={"LocationConstraint": "ap-southeast-2"})
        boto3.client("ssm").put_parameter(Name="/keepsake/workos-api-key", Value="sk_test", Type="SecureString")
        store.client.cache_clear()
        store.table.cache_clear()
        auth._api_key = None
        fakes = {"s3vectors": FakeVectors(), "ecs": FakeEcs(), "sns": FakeSns(), "logs": FakeLogs(), "sqs": FakeSqs()}
        real = store.client

        def client(name):
            return fakes[name] if name in fakes else real(name)
        monkeypatch.setenv("TASKS_QUEUE_URL", "https://sqs/keepsake-tasks.fifo")
        monkeypatch.setenv("ERASE_QUEUE_URL", "https://sqs/keepsake-erase")
        monkeypatch.setattr(store, "client", client)
        fakes["workos"] = FakeWorkOS()
        monkeypatch.setattr(auth, "workos", fakes["workos"])
        monkeypatch.setattr(store, "embed_text", vec_for)
        yield fakes


# ---------- helpers ----------
def call(method, path, qs=None, body=None, sid=None, cookies=None, csrf=True):
    headers = {"x-keepsake": "1"} if csrf else {}
    ev = {"requestContext": {"http": {"method": method}}, "rawPath": path, "queryStringParameters": qs,
          "headers": headers, "cookies": list(cookies or []) + ([f"__Host-keepsake={sid}"] if sid else []),
          "body": json.dumps(body) if body is not None else None}
    r = api.handler(ev, type("C", (), {"invoked_function_arn": "arn:fn"})())
    data = json.loads(r["body"]) if r.get("body") else None
    return r["statusCode"], data, r


def sign_in(fakes, email):
    fakes["workos"].next_user = email
    st, _, r = call("GET", "/api/auth/login", {"next": "/people"})
    assert st == 302 and "client_123" in r["headers"]["location"] and "provider=authkit" in r["headers"]["location"]
    state = urllib.parse.parse_qs(urllib.parse.urlparse(r["headers"]["location"]).query)["state"][0]
    st, _, r = call("GET", "/api/auth/callback", {"code": "good-code", "state": state}, cookies=[f"__Host-keepsake-state={state}"])
    assert st == 302
    sid = next((c.split(";")[0].split("=", 1)[1] for c in r["cookies"] if c.startswith("__Host-keepsake=")), None)
    return r["headers"]["location"], sid


def add_item(i, hid, account, taken, scene, faces="", gps=None, archived=True, video=False, **extra):
    s3 = boto3.client("s3")
    item_id = f"{i:020x}"
    base = f"households/{hid}/{account}"
    rel = f"{taken[:4]}/{taken[5:7]}/IMG_{i}.HEIC"
    if archived:
        s3.put_object(Bucket="archive", Key=f"{base}/photos/{rel}", Body=b"orig", StorageClass="DEEP_ARCHIVE")
    for kind in ("previews", "thumbs"):
        s3.put_object(Bucket="archive", Key=f"{base}/{kind}/{rel}.jpg", Body=b"p")
    item = {"v": 1, "id": item_id, "household": hid, "member": account, "type": "photo", "taken_at": taken,
            "width": 1600, "height": 1200, "duration": None, "gps": gps, "camera": None, "primary": f"{base}/photos/{rel}",
            "archived": archived, "video": f"{base}/videos/{rel}.mp4" if video else None,
            "files": [{"key": f"{base}/photos/{rel}", "size": 4}], "preview": f"{base}/previews/{rel}.jpg",
            "thumb": f"{base}/thumbs/{rel}.jpg", "embedding": vec_for(scene),
            "faces": [{"box": {"left": 0.1 * k, "top": 0.1, "width": 0.2, "height": 0.25}, "score": 0.9, "embedding": FACE[w]}
                      for k, w in enumerate(x for x in faces.split(",") if x)], **extra}
    key = f"{base}/items/{item_id}.item.json"
    s3.put_object(Bucket="archive", Key=key, Body=json.dumps(item).encode())
    msg = {"messageId": str(i), "body": json.dumps({"Records": [{"s3": {"object": {"key": key}}}]})}
    assert indexer.handler({"Records": [msg]}, None) == {"batchItemFailures": []}
    return item_id


# ---------- tests ----------
def test_parse_media_types():
    assert query.parse("selfies 2021", [], None).collection == "selfies"
    assert query.parse("my screenshots", [], None).collection == "screenshots"
    assert query.parse("slow motion videos", [], None).collection == "slomo"
    assert query.parse("live music", [], None).collection is None


def test_parse():
    people = [{"id": "p1", "name": "Aarav", "aliases": ["son", "my son"], "me_for": []},
              {"id": "p2", "name": "Amir", "aliases": [], "me_for": ["amir@x.com"]}]
    p = query.parse("me and my son in the park 2019", people, "amir@x.com")
    assert p.person_ids == ["p1", "p2"] and p.text == "in the park" and p.year == 2019
    p = query.parse("Aarav's birthday videos", people, "other@x.com")
    assert p.person_ids == ["p1"] and p.text == "birthday" and p.videos_only
    p = query.parse("me at the beach", people, "nobody@x.com")
    assert p.unknown_me and p.text == "at the beach" and p.person_ids == []


def test_sign_in_and_access(env):
    assert call("GET", "/api/me")[0] == 401
    nxt, sid = sign_in(env, "owner@x.com")
    assert nxt == "/people" and sid
    st, me, _ = call("GET", "/api/me", sid=sid)
    assert st == 200 and me["role"] == "owner" and me["setup_needed"] and me["household"]["id"] == "home"

    # strangers are turned away; bad state is rejected
    nxt, sid2 = sign_in(env, "stranger@y.com")
    assert nxt.startswith("/signin?error=no_access") and sid2 is None
    st, _, r = call("GET", "/api/auth/callback", {"code": "good-code", "state": "forged"}, cookies=["__Host-keepsake-state=forged"])
    assert r["headers"]["location"] == "/signin?error=expired"

    # CSRF header required for changes
    assert call("PATCH", "/api/household", body={"name": "Ojhas"}, sid=sid, csrf=False)[0] == 403
    assert call("PATCH", "/api/household", body={"name": "The Ojhas"}, sid=sid)[0] == 200
    assert call("GET", "/api/me", sid=sid)[1]["household"]["name"] == "The Ojhas"

    st, body, r = call("POST", "/api/auth/logout", sid=sid)
    assert "session_id=session_1" in body["logout_url"]
    assert call("GET", "/api/me", sid=sid)[0] == 401


def test_family_members(env):
    _, owner = sign_in(env, "owner@x.com")
    assert call("POST", "/api/members", body={"email": "Gran@Example.org", "role": "member"}, sid=owner)[0] == 200
    assert env["workos"].invites == ["gran@example.org"]
    assert call("POST", "/api/members", body={"email": "gran@example.org"}, sid=owner)[0] == 409
    assert call("POST", "/api/members", body={"email": "nope"}, sid=owner)[0] == 400

    _, gran = sign_in(env, "gran@example.org")
    st, me, _ = call("GET", "/api/me", sid=gran)
    assert me["role"] == "member" and not me["admin"] and not me["setup_needed"]
    assert call("GET", "/api/accounts", sid=gran)[0] == 403
    assert call("GET", "/api/members", sid=gran)[0] == 403

    st, r, _ = call("GET", "/api/members", sid=owner)
    assert [(m["email"], m["role"], m["status"]) for m in r["members"]] == [("owner@x.com", "owner", "active"), ("gran@example.org", "member", "active")]
    assert call("PATCH", "/api/members/owner%40x.com", body={"role": "member"}, sid=owner)[0] == 400
    assert call("PATCH", "/api/members/gran%40example.org", body={"role": "admin"}, sid=owner)[0] == 200
    assert call("GET", "/api/accounts", sid=gran)[0] == 200  # role checked on every request
    assert call("DELETE", "/api/members/gran%40example.org", sid=owner)[0] == 200
    assert call("GET", "/api/me", sid=gran)[0] == 401  # removed people are signed out


def test_icloud_accounts_flow(env):
    _, sid = sign_in(env, "owner@x.com")
    st, acc, _ = call("POST", "/api/accounts", body={"name": "Amir", "apple_id": "Amir@iCloud.com", "password": "pw1"}, sid=sid)
    assert st == 200 and acc["id"] == "amir" and acc["status"] == "linking" and "password" not in acc
    assert env["ecs"].calls[-1] == {"MODE": "link", "HOUSEHOLD_ID": "home", "ACCOUNT_ID": "amir", "ICLOUD_USERNAME": "amir@icloud.com",
                                    "KEEP_DAYS": "365", "DELETE_FROM_ICLOUD": "false", "PREVIEW_RECENT": "true", "RECENT_SINCE": "",
                                    "PREVIEWS_DONE": "0", "UPGRADE_THROUGH": ""}
    assert boto3.client("ssm").get_parameter(Name=store.password_param("home", "amir"), WithDecryption=True)["Parameter"]["Value"] == "pw1"
    assert call("POST", "/api/accounts", body={"name": "Amir 2", "apple_id": "amir@icloud.com", "password": "x"}, sid=sid)[0] == 409

    # code entry only when Apple is waiting for one
    assert call("POST", "/api/accounts/amir/code", body={"code": "123456"}, sid=sid)[0] == 409
    store.update_account("home", "amir", status="needs_code")  # what the archiver does when Apple asks
    assert call("POST", "/api/accounts/amir/code", body={"code": "12 34"}, sid=sid)[0] == 400
    st, acc, _ = call("POST", "/api/accounts/amir/code", body={"code": "123 456"}, sid=sid)
    assert acc["status"] == "verifying" and store.get_account("home", "amir")["pending_code"] == "123456"

    assert call("POST", "/api/accounts/amir/run", sid=sid)[0] == 409  # not linked yet
    store.update_account("home", "amir", status="linked", message="")
    st, acc, _ = call("PATCH", "/api/accounts/amir", body={"keep_days": 730, "delete_from_icloud": True}, sid=sid)
    assert acc["keep_days"] == 730 and acc["delete_from_icloud"]
    assert call("POST", "/api/accounts/amir/run", sid=sid)[0] == 200
    assert env["ecs"].calls[-1]["MODE"] == "archive" and env["ecs"].calls[-1]["DELETE_FROM_ICLOUD"] == "true"
    assert call("POST", "/api/accounts/amir/run", sid=sid)[0] == 409  # already running

    # monthly dispatch: only linked, unpaused accounts
    call("POST", "/api/accounts", body={"name": "Partner", "apple_id": "p@icloud.com", "password": "pw2"}, sid=sid)
    store.update_account("home", "amir", last_run={"state": "ok"})
    n = len(env["ecs"].calls)
    out = jobs.dispatch()
    assert out["started"] == ["home/amir"] and len(env["ecs"].calls) == n + 1

    st, me, _ = call("GET", "/api/me", sid=sid)
    assert [a["id"] for a in me["accounts"]] == ["amir", "partner"] and "apple_id" not in me["accounts"][0]
    assert call("DELETE", "/api/accounts/partner", sid=sid)[0] == 200
    assert [a["id"] for a in call("GET", "/api/accounts", sid=sid)[1]["accounts"]] == ["amir"]


def test_sign_in_expiry_warning(env, monkeypatch):
    monkeypatch.setattr(jobs, "ALERTS_TOPIC", "arn:topic")
    _, sid = sign_in(env, "owner@x.com")
    call("POST", "/api/accounts", body={"name": "Amir", "apple_id": "a@icloud.com", "password": "x"}, sid=sid)
    call("POST", "/api/accounts", body={"name": "Partner", "apple_id": "p@icloud.com", "password": "y"}, sid=sid)
    now = store.now()
    store.update_account("home", "amir", status="linked", session_expires=now + 5 * 86400)
    store.update_account("home", "partner", status="linked", session_expires=now + 40 * 86400)

    assert jobs.check_sessions() == {"warned": ["home/amir"]}
    (topic, subject, text), = env["sns"].sent
    assert topic == "arn:topic" and "Amir" in subject and "about 5 days" in text and "Reconnect" in text
    assert jobs.check_sessions() == {"warned": []}  # once per sign-in, not every day
    assert api.handler({"job": "check_sessions"}, None) == {"warned": []}

    store.update_account("home", "amir", session_expires=now + 60 * 86400)  # reconnected: new sign-in
    store.update_account("home", "partner", session_expires=now - 3600, status="linked")
    assert jobs.check_sessions() == {"warned": ["home/partner"]} and "has run out" in env["sns"].sent[-1][2]
    me = call("GET", "/api/me", sid=sid)[1]
    assert {a["id"]: a["session_expires"] for a in me["accounts"]} == {"amir": now + 60 * 86400, "partner": now - 3600}


def test_activity_log(env, monkeypatch):
    monkeypatch.setattr(routes.accounts, "ARCHIVER_LOG_GROUP", "/ecs/keepsake-archiver")
    _, sid = sign_in(env, "owner@x.com")
    call("POST", "/api/accounts", body={"name": "Amir", "apple_id": "a@icloud.com", "password": "x"}, sid=sid)
    st, act, _ = call("GET", "/api/accounts/amir/activity", sid=sid)  # link task not started logging yet
    assert st == 200 and act == {"running": True, "lines": []}

    store.update_account("home", "amir", status="linked", message="")
    call("POST", "/api/accounts/amir/run", sid=sid)
    task = store.get_account("home", "amir")["last_run"]["task"].rsplit("/", 1)[-1]
    env["logs"].streams[f"run/archiver/{task}"] = [
        "2026-11-07T11:20:59Z [amir] Archiving photos & videos created before 2025-11-07",
        "2026-11-07 11:21:03 INFO     Downloading /root/staging/2019/06/IMG_0003.HEIC",       # old format, untagged
        "[amir] 2026-11-07 11:21:04 WARNING  Could not download /root/batch/2019/06/IMG_9.MOV",  # new, tagged
        "2026-11-07T11:22:00Z [amir] WARN: couldn't update status",
        "[amir] icloudpd --username a@icloud.com --password hunter2",                             # never shown
        "[amir] something with password in it",
        "Transferred:   1.2 GiB / 3 GiB, 40%, 12 MiB/s, ETA 2m",
    ]
    st, act, _ = call("GET", "/api/accounts/amir/activity", sid=sid)
    assert act["running"] is True
    assert [(x["level"], x["text"]) for x in act["lines"]] == [
        ("info", "Archiving photos & videos created before 2025-11-07"),
        ("info", "Downloading 2019/06/IMG_0003.HEIC"),
        ("warning", "Could not download 2019/06/IMG_9.MOV"),
        ("warning", "couldn't update status"),
        ("info", "Transferred:   1.2 GiB / 3 GiB, 40%, 12 MiB/s, ETA 2m"),
    ]
    assert "hunter2" not in json.dumps(act)
    # people outside the household can't read it
    _, other = sign_in(env, "stranger@y.com")
    assert call("GET", "/api/accounts/amir/activity", sid=other)[0] in (401, 403, 404)


def test_a_run_whose_task_stopped_is_not_stuck(env):
    _, sid = sign_in(env, "owner@x.com")
    call("POST", "/api/accounts", body={"name": "Amir", "apple_id": "a@icloud.com", "password": "x"}, sid=sid)
    store.update_account("home", "amir", status="linked", message="")
    assert call("POST", "/api/accounts/amir/run", sid=sid)[0] == 200
    task = store.get_account("home", "amir")["last_run"]["task"]
    assert call("POST", "/api/accounts/amir/run", sid=sid)[0] == 409  # really running

    # 10 minutes later the task is gone without having reported back
    run = {**store.get_account("home", "amir")["last_run"], "started": store.now() - 600}
    store.update_account("home", "amir", last_run=run)
    assert call("POST", "/api/accounts/amir/run", sid=sid)[0] == 409  # still running per ECS
    env["ecs"].stopped.add(task)
    acc = call("GET", "/api/accounts", sid=sid)[1]["accounts"][0]
    assert acc["last_run"]["state"] == "failed" and "Task stopped by user" in acc["last_run"]["message"]
    assert call("POST", "/api/accounts/amir/run", sid=sid)[0] == 200  # Archive now works again


def test_search_is_scoped_to_household(env):
    _, sid = sign_in(env, "owner@x.com")
    for name, apple in (("Amir", "a@icloud.com"), ("Partner", "p@icloud.com")):
        call("POST", "/api/accounts", body={"name": name, "apple_id": apple, "password": "x"}, sid=sid)
    a = add_item(1, "home", "amir", "2019-06-01T10:00:00Z", "park", "amir,son")
    b = add_item(2, "home", "amir", "2019-07-01T10:00:00Z", "beach", "amir,son")
    c = add_item(3, "home", "partner", "2020-01-01T10:00:00Z", "park", "son")
    add_item(3, "home", "partner", "2020-01-01T10:00:00Z", "park", "son")  # re-index is a no-op
    other = add_item(9, "otherfam", "x", "2019-06-02T10:00:00Z", "park", "son")  # another household entirely

    st, tl, _ = call("GET", "/api/timeline", sid=sid)
    assert [i["id"] for i in tl["items"]] == [c, b, a]
    st, ppl, _ = call("GET", "/api/people", {"all": "1"}, sid=sid)
    assert sorted(p["count"] for p in ppl["people"]) == [2, 3]  # the other family's "son" is not ours
    son = next(p for p in ppl["people"] if p["count"] == 3)["id"]
    me_ = next(p for p in ppl["people"] if p["count"] == 2)["id"]
    call("PATCH", f"/api/people/{son}", body={"name": "Aarav", "aliases": ["son", "my son"]}, sid=sid)
    call("PATCH", f"/api/people/{me_}", body={"me": True}, sid=sid)

    st, r, _ = call("GET", "/api/search", {"q": "me and my son in the park"}, sid=sid)
    assert [i["id"] for i in r["items"]][0] == a and r["parsed"]["text"] == "in the park"
    st, r, _ = call("GET", "/api/search", {"q": "park"}, sid=sid)
    assert other not in {i["id"] for i in r["items"]} and {a, c} <= {i["id"] for i in r["items"]}
    st, r, _ = call("GET", "/api/search", {"q": "park", "account": "partner"}, sid=sid)
    assert [i["id"] for i in r["items"]] == [c]
    st, r, _ = call("GET", "/api/search", {"q": "2019"}, sid=sid)
    assert {i["id"] for i in r["items"]} == {a, b}

    assert call("GET", f"/api/items/{other}", sid=sid)[0] == 404
    st, det, _ = call("GET", f"/api/items/{a}", sid=sid)
    assert det["files"][0]["status"] == "archived" and det["account"] == "amir"
    assert call("POST", f"/api/items/{a}/restore", sid=sid)[1]["started"] == 1

    newp = indexer.match_person("home", FACE["stranger"])
    assert call("POST", f"/api/people/{newp}/merge", body={"into": son}, sid=sid)[0] == 200
    assert len(call("GET", f"/api/people/{son}/items", sid=sid)[1]["items"]) == 3


def test_indexer_rejects_misplaced_items(env):
    s3 = boto3.client("s3")
    item = {"id": "f" * 20, "household": "victim", "member": "x", "taken_at": "2020-01-01T00:00:00Z", "type": "photo"}
    key = "households/attacker/x/items/ffff.item.json"
    s3.put_object(Bucket="archive", Key=key, Body=json.dumps(item).encode())
    msg = {"messageId": "1", "body": json.dumps({"Records": [{"s3": {"object": {"key": key}}}]})}
    assert indexer.handler({"Records": [msg]}, None) == {"batchItemFailures": [{"itemIdentifier": "1"}]}


def test_library_features(env):
    _, sid = sign_in(env, "owner@x.com")
    call("POST", "/api/accounts", body={"name": "Amir", "apple_id": "a@icloud.com", "password": "x"}, sid=sid)
    import datetime as dt
    today = dt.datetime.now(dt.timezone.utc).date()  # the memories call below asks for UTC (tz=0)
    two_years_ago = today.replace(year=today.year - 2, day=min(today.day, 28))
    a = add_item(1, "home", "amir", f"{two_years_ago.isoformat()}T02:00:00Z", "park", gps={"lat": -37.81, "lon": 144.96})
    b = add_item(2, "home", "amir", "2019-07-01T10:00:00Z", "beach", video=True)
    # a recent photo: previewed only, originals still in iCloud
    c = add_item(3, "home", "amir", "2026-10-01T10:00:00Z", "snow", archived=False)

    # map: only photos with a location
    st, m, _ = call("GET", "/api/map", sid=sid)
    assert m["points"] == [[a, -37.81, 144.96, two_years_ago.isoformat()]]

    # recent photo shows "still in iCloud"; once archived later, the same item is refreshed (no re-indexing)
    st, det, _ = call("GET", f"/api/items/{c}", sid=sid)
    assert det["archived"] is False and det["files"][0]["status"] == "in_icloud"
    add_item(3, "home", "amir", "2026-10-01T10:00:00Z", "snow", archived=True)
    st, det, _ = call("GET", f"/api/items/{c}", sid=sid)
    assert det["archived"] is True and det["files"][0]["status"] == "archived"

    # video preview link
    assert call("GET", f"/api/items/{b}", sid=sid)[1]["video_url"].startswith("https://")

    # favourites are per person
    assert call("PUT", f"/api/items/{b}/favorite", sid=sid)[0] == 200
    assert [i["id"] for i in call("GET", "/api/favorites", sid=sid)[1]["items"]] == [b]
    assert next(i for i in call("GET", "/api/timeline", sid=sid)[1]["items"] if i["id"] == b)["fav"] is True
    call("POST", "/api/members", body={"email": "gran@x.com"}, sid=sid)
    _, gran = sign_in(env, "gran@x.com")
    assert call("GET", "/api/favorites", sid=gran)[1]["items"] == []
    assert call("DELETE", f"/api/items/{b}/favorite", sid=sid)[0] == 200
    assert call("GET", "/api/favorites", sid=sid)[1]["items"] == []

    # albums are shared by the family
    st, alb, _ = call("POST", "/api/albums", body={"name": "Holidays", "item_ids": [a, b, "f" * 20]}, sid=sid)
    st, lst, _ = call("GET", "/api/albums", sid=gran)
    assert lst["albums"][0]["name"] == "Holidays" and lst["albums"][0]["count"] == 2 and lst["albums"][0]["cover_url"]
    assert call("POST", f"/api/albums/{alb['id']}/items", body={"item_ids": [a, c]}, sid=gran)[1]["added"] == 1
    st, got, _ = call("GET", f"/api/albums/{alb['id']}", sid=sid)
    assert [i["id"] for i in got["items"]] == [c, a, b] and got["album"]["count"] == 3
    assert call("DELETE", f"/api/albums/{alb['id']}/items/{a}", sid=sid)[0] == 200
    assert call("GET", f"/api/albums/{alb['id']}", sid=sid)[1]["album"]["count"] == 2
    assert call("PATCH", f"/api/albums/{alb['id']}", body={"name": "Trips"}, sid=sid)[0] == 200
    assert call("DELETE", f"/api/albums/{alb['id']}", sid=gran)[0] == 200
    assert call("GET", "/api/albums", sid=sid)[1]["albums"] == []

    # on this day
    st, mem, _ = call("GET", "/api/memories", {"tz": "0"}, sid=sid)
    if two_years_ago.day == today.day:
        assert mem["groups"][0]["years_ago"] == 2 and mem["groups"][0]["items"][0]["id"] == a

    # batch cards for map popups, own household only
    other = add_item(9, "otherfam", "x", "2019-06-02T10:00:00Z", "park")
    st, bat, _ = call("GET", "/api/items", {"ids": f"{a},{other}"}, sid=sid)
    assert [i["id"] for i in bat["items"]] == [a]

    # run history
    store.table().put_item(Item={"pk": "HH#home", "sk": "RUN#amir#000001700000000", "state": "ok", "started": 1700000000, "files": 12})
    st, runs, _ = call("GET", "/api/accounts/amir/runs", sid=sid)
    assert runs["runs"] == [{"state": "ok", "started": 1700000000, "files": 12}]

    # backfill adds older items to the map index
    store.table().update_item(Key={"pk": f"ITEM#{b}", "sk": "META"}, UpdateExpression="SET gps = :g",
                              ExpressionAttributeValues=store.to_dynamo({":g": {"lat": 1.5, "lon": 2.5}}))
    assert backfill.backfill()["updated"] == 1
    assert len(call("GET", "/api/map", sid=sid)[1]["points"]) == 2


def test_thumbnail_focus():
    box = lambda left, top, w, h: {"box": {"left": left, "top": top, "width": w, "height": h}}  # noqa: E731
    assert cards.focus({"faces": []}) is None
    assert cards.focus({"faces": [box(0.1, 0.2, 0.2, 0.2)]}) == [0.2, 0.3]
    # two people side by side: between them; a tiny face in the background is ignored
    assert cards.focus({"faces": [box(0.1, 0.2, 0.2, 0.2), box(0.6, 0.2, 0.2, 0.2), box(0.95, 0.9, 0.02, 0.02)]}) == [0.45, 0.3]


def test_several_photos_at_once(env):
    _, sid = sign_in(env, "owner@x.com")
    call("POST", "/api/accounts", body={"name": "Amir", "apple_id": "a@icloud.com", "password": "x"}, sid=sid)
    a = add_item(11, "home", "amir", "2019-07-01T10:00:00Z", "park")
    b = add_item(12, "home", "amir", "2019-07-02T10:00:00Z", "beach", video=True)
    other = add_item(13, "elsewhere", "zed", "2019-07-03T10:00:00Z", "snow")

    assert call("POST", "/api/favorites", body={"item_ids": []}, sid=sid)[0] == 400
    st, r, _ = call("POST", "/api/favorites", body={"item_ids": [a, b, other, "bogus"], "fav": True}, sid=sid)
    assert r["count"] == 2  # never another household's photo
    assert {i["id"] for i in call("GET", "/api/favorites", sid=sid)[1]["items"]} == {a, b}
    call("POST", "/api/favorites", body={"item_ids": [a], "fav": False}, sid=sid)
    assert [i["id"] for i in call("GET", "/api/favorites", sid=sid)[1]["items"]] == [b]

    alb = call("POST", "/api/albums", body={"name": "Trip", "item_ids": [a, b]}, sid=sid)[1]
    st, r, _ = call("POST", f"/api/albums/{alb['id']}/items/remove", body={"item_ids": [a, b, other]}, sid=sid)
    assert r["removed"] == 2 and call("GET", f"/api/albums/{alb['id']}", sid=sid)[1]["album"]["count"] == 0

    store.table().update_item(Key={"pk": f"ITEM#{b}", "sk": "META"}, UpdateExpression="SET #t = :v",
                              ExpressionAttributeNames={"#t": "type"}, ExpressionAttributeValues={":v": "video"})
    st, d, _ = call("POST", "/api/items/download", body={"item_ids": [a, b, other]}, sid=sid)
    assert [(f["id"], f["name"]) for f in d["files"]] == [(a, "2019-07-01 IMG_11.jpg"), (b, "2019-07-02 IMG_12.mp4")]
    assert all(f["url"].startswith("https://") for f in d["files"])

    st, r, _ = call("POST", "/api/items/restore", body={"item_ids": [a, other]}, sid=sid)
    assert r["started"] == 1


def test_share_album_link(env):
    _, sid = sign_in(env, "owner@x.com")
    call("POST", "/api/accounts", body={"name": "Amir", "apple_id": "a@icloud.com", "password": "x"}, sid=sid)
    call("PATCH", "/api/household", body={"name": "The Smiths"}, sid=sid)
    a = add_item(21, "home", "amir", "2019-07-01T10:00:00Z", "park", faces="son", gps={"lat": -37.8, "lon": 144.9})
    b = add_item(22, "home", "amir", "2019-07-02T10:00:00Z", "beach", video=True)
    alb = call("POST", "/api/albums", body={"name": "Summer", "item_ids": [a, b]}, sid=sid)[1]

    assert call("POST", f"/api/albums/{alb['id']}/shares", body={"days": 3}, sid=sid)[0] == 400
    st, share, _ = call("POST", f"/api/albums/{alb['id']}/shares", body={"days": 7}, sid=sid)
    assert st == 200 and len(share["token"]) >= 20
    token = share["token"]

    # anyone with the link, no sign-in: pictures and dates only
    st, pub, r = call("GET", f"/api/public/shares/{token}")
    assert st == 200 and pub["album"] == {"name": "Summer", "count": 2} and pub["from"] == "The Smiths"
    assert [i["id"] for i in pub["items"]] == [b, a] and pub["items"][0]["video_url"]
    assert set(pub["items"][1]) == {"id", "type", "taken_at", "duration", "w", "h", "focus", "thumb_url", "preview_url", "video_url"}
    assert "gps" not in json.dumps(pub) and "people" not in json.dumps(pub) and r["headers"]["x-robots-tag"]
    assert call("GET", f"/api/albums/{alb['id']}/shares", sid=sid)[1]["shares"][0]["views"] == 1

    # wrong, expired and turned-off links
    assert call("GET", "/api/public/shares/" + "x" * 32)[0] == 404
    assert call("GET", "/api/public/shares/../../me")[0] in (401, 404)  # not the public route: needs sign-in
    store.table().update_item(Key={"pk": f"SHARE#{token}", "sk": "META"}, UpdateExpression="SET expires = :e",
                              ExpressionAttributeValues={":e": store.now() - 1})
    assert call("GET", f"/api/public/shares/{token}")[0] == 404
    token2 = call("POST", f"/api/albums/{alb['id']}/shares", body={"days": 30}, sid=sid)[1]["token"]
    assert call("GET", f"/api/public/shares/{token2}")[0] == 200
    assert call("DELETE", f"/api/albums/{alb['id']}/shares/{token2}", sid=sid)[0] == 200
    assert call("GET", f"/api/public/shares/{token2}")[0] == 404
    # deleting the album kills its links too
    token3 = call("POST", f"/api/albums/{alb['id']}/shares", body={"days": 1}, sid=sid)[1]["token"]
    call("DELETE", f"/api/albums/{alb['id']}", sid=sid)
    assert call("GET", f"/api/public/shares/{token3}")[0] == 404


def test_storage_and_savings(env, monkeypatch):
    _, sid = sign_in(env, "owner@x.com")
    call("POST", "/api/accounts", body={"name": "Amir", "apple_id": "a@icloud.com", "password": "x"}, sid=sid)
    add_item(31, "home", "amir", "2019-07-01T10:00:00Z", "park")
    add_item(32, "home", "amir", "2019-07-02T10:00:00Z", "park")
    st, s, _ = call("GET", "/api/storage", sid=sid)
    assert s["totals"]["originals_files"] == 0 and s["updated"] is None  # not counted yet

    assert api.handler({"job": "daily"}, None)["storage"] == {"accounts": 1}
    s = call("GET", "/api/storage", sid=sid)[1]
    acc = s["accounts"][0]
    assert acc["originals_files"] == 2 and acc["originals_bytes"] == 8 and acc["previews_bytes"] == 4 and acc["freed_bytes"] == 0

    # "free up iCloud space" counts once a run has finished with it on
    call("PATCH", "/api/accounts/amir", body={"delete_from_icloud": True}, sid=sid)
    assert call("GET", "/api/storage", sid=sid)[1]["accounts"][0]["freed_bytes"] == 0
    store.update_account("home", "amir", last_run={"state": "ok", "finished": store.now() + 5})
    assert call("GET", "/api/storage", sid=sid)[1]["totals"]["freed_bytes"] == 8

    call("POST", "/api/members", body={"email": "gran@x.com"}, sid=sid)
    _, gran = sign_in(env, "gran@x.com")
    assert call("GET", "/api/storage", sid=gran)[0] == 403


def test_timeline_months(env):
    _, sid = sign_in(env, "owner@x.com")
    call("POST", "/api/accounts", body={"name": "Amir", "apple_id": "a@icloud.com", "password": "x"}, sid=sid)
    call("POST", "/api/accounts", body={"name": "Partner", "apple_id": "p@icloud.com", "password": "y"}, sid=sid)
    add_item(41, "home", "amir", "2019-04-02T10:00:00Z", "park")
    add_item(42, "home", "amir", "2019-04-20T10:00:00Z", "park")
    add_item(43, "home", "partner", "2019-04-21T10:00:00Z", "park")
    add_item(44, "home", "amir", "2021-12-25T10:00:00Z", "snow")
    add_item(44, "home", "amir", "2021-12-25T10:00:00Z", "snow")  # delivered twice: counted once
    add_item(45, "elsewhere", "zed", "2019-04-02T10:00:00Z", "park")

    assert call("GET", "/api/timeline/months", sid=sid)[1] == {"months": [["2021-12", 1], ["2019-04", 3]]}
    assert call("GET", "/api/timeline/months", {"account": "partner"}, sid=sid)[1] == {"months": [["2019-04", 1]]}

    # jumping to a month: the timeline from there down
    st, tl, _ = call("GET", "/api/timeline", {"before": "2019-05"}, sid=sid)
    assert [i["taken_at"][:7] for i in tl["items"]] == ["2019-04"] * 3

    # ...and scrolling back up from there: newer photos, newest first
    st, newer, _ = call("GET", "/api/timeline", {"after": f"{tl['items'][0]['taken_at']}#{tl['items'][0]['id']}"}, sid=sid)
    assert [i["taken_at"][:7] for i in newer["items"]] == ["2021-12"] and newer["newer"] is False

    # backfill recounts from scratch (fixes drift, drops empty months)
    store.table().put_item(Item={"pk": "MONTHS#home", "sk": "amir#2001-01", "count": 5})
    store.table().put_item(Item={"pk": "MONTHS#home", "sk": "amir#2019-04", "count": 99})
    api.handler({"job": "backfill"}, None)
    assert call("GET", "/api/timeline/months", sid=sid)[1] == {"months": [["2021-12", 1], ["2019-04", 3]]}


def index_key(key, n=900):
    msg = {"messageId": str(n), "body": json.dumps({"Records": [{"s3": {"object": {"key": key}}}]})}
    assert indexer.handler({"Records": [msg]}, None) == {"batchItemFailures": []}


def test_media_types(env):
    _, sid = sign_in(env, "owner@x.com")
    call("POST", "/api/accounts", body={"name": "Amir", "apple_id": "a@icloud.com", "password": "x"}, sid=sid)
    call("POST", "/api/accounts", body={"name": "Partner", "apple_id": "p@icloud.com", "password": "y"}, sid=sid)
    video = add_item(51, "home", "amir", "2020-01-02T10:00:00Z", "beach", type="video", tags=["slomo"])
    live = add_item(52, "home", "amir", "2020-02-02T10:00:00Z", "park", type="live")
    selfie = add_item(53, "home", "partner", "2021-03-02T10:00:00Z", "park", tags=["selfies"])
    pano = add_item(54, "home", "amir", "2021-04-02T10:00:00Z", "mountain", width=1600, height=420)
    plain = add_item(55, "home", "amir", "2022-05-02T10:00:00Z", "park")
    add_item(56, "elsewhere", "zed", "2022-05-02T10:00:00Z", "park", tags=["selfies"])

    cols = call("GET", "/api/collections", sid=sid)[1]["collections"]
    assert [(c["id"], c["count"]) for c in cols] == [("videos", 1), ("selfies", 1), ("live", 1), ("panoramas", 1), ("slomo", 1)]
    assert all(c["cover_url"] for c in cols)
    assert [c["id"] for c in call("GET", "/api/collections", {"account": "partner"}, sid=sid)[1]["collections"]] == ["selfies"]
    st, d, _ = call("GET", "/api/collections/selfies", sid=sid)
    assert st == 200 and d["collection"]["name"] == "Selfies" and [i["id"] for i in d["items"]] == [selfie]
    assert call("GET", "/api/collections/nonsense", sid=sid)[0] == 404
    assert [c["name"] for c in call("GET", f"/api/items/{video}", sid=sid)[1]["collections"]] == ["Videos", "Slo-mo"]

    # Apple's media types for photos already in Keepsake (written by the archiver), applied without re-indexing
    key = "households/home/amir/meta/apple.tags.json"
    tags = {plain: ["screenshots"], pano: ["panoramas"], selfie: ["bursts"]}  # selfie is Partner's: ignored here
    boto3.client("s3").put_object(Bucket="archive", Key=key, Body=json.dumps({"v": 1, "items": tags}).encode())
    index_key(key)
    index_key(key)  # delivered twice: counted once
    counts = {c["id"]: c["count"] for c in call("GET", "/api/collections", sid=sid)[1]["collections"]}
    assert counts == {"videos": 1, "selfies": 1, "live": 1, "panoramas": 1, "slomo": 1, "screenshots": 1}
    assert [i["id"] for i in call("GET", "/api/collections/screenshots", sid=sid)[1]["items"]] == [plain]

    # search understands media types
    st, r, _ = call("GET", "/api/search", {"q": "selfies 2021"}, sid=sid)
    assert [i["id"] for i in r["items"]] == [selfie] and r["parsed"]["collection"] == "Selfies"
    assert [i["id"] for i in call("GET", "/api/search", {"q": "live photos"}, sid=sid)[1]["items"]] == [live]
    assert call("GET", "/api/search", {"q": "selfies 2019"}, sid=sid)[1]["items"] == []

    # backfill files older items and repairs the counts
    store.table().put_item(Item={"pk": "COLLS#home", "sk": "amir#raw", "count": 7})
    store.table().update_item(Key={"pk": f"ITEM#{plain}", "sk": "META"}, UpdateExpression="REMOVE collections")
    api.handler({"job": "backfill"}, None)
    counts2 = {c["id"]: c["count"] for c in call("GET", "/api/collections", sid=sid)[1]["collections"]}
    assert counts2 == counts

    # a tags file can't touch another household's photos
    bad = "households/home/amir/meta/apple.tags.json"
    boto3.client("s3").put_object(Bucket="archive", Key=bad, Body=json.dumps({"items": {f"{56:020x}": ["raw"]}}).encode())
    index_key(bad)
    assert "raw" not in (store.get_item(f"{56:020x}").get("collections") or [])


def ids_of(path, sid, qs=None):
    st, d, _ = call("GET", path, qs, sid=sid)
    assert st == 200, d
    return [i["id"] for i in d["items"]]


def test_hide_and_recover_photos(env, monkeypatch):
    _, sid = sign_in(env, "owner@x.com")
    call("POST", "/api/accounts", body={"name": "Amir", "apple_id": "a@icloud.com", "password": "x"}, sid=sid)
    call("POST", "/api/members", body={"email": "kid@x.com", "role": "member"}, sid=sid)
    _, kid = sign_in(env, "kid@x.com")
    a = add_item(61, "home", "amir", "2020-01-02T10:00:00Z", "beach", gps={"lat": -37.8, "lon": 144.9}, type="video")
    b = add_item(62, "home", "amir", "2020-01-03T10:00:00Z", "beach")
    album = call("POST", "/api/albums", body={"name": "Trip", "item_ids": [a, b]}, sid=sid)[1]["id"]

    # hiding (anyone in the family): gone from the timeline, months, media types, map, albums and search
    assert call("POST", "/api/items/hide", body={"item_ids": [a]}, sid=kid)[1]["changed"] == 1
    assert ids_of("/api/timeline", sid) == [b]
    assert call("GET", "/api/timeline/months", sid=sid)[1] == {"months": [["2020-01", 1]]}
    assert "videos" not in {c["id"] for c in call("GET", "/api/collections", sid=sid)[1]["collections"]}
    assert call("GET", "/api/map", sid=sid)[1]["points"] == []
    assert ids_of(f"/api/albums/{album}", sid) == [b]
    assert ids_of("/api/search", sid, {"q": "beach"}) == [b]
    assert ids_of("/api/hidden", sid) == [a]
    assert call("GET", "/api/places", sid=sid)[1] == {"hidden": 1, "deleted": 0}
    assert call("GET", f"/api/items/{a}", sid=sid)[1]["place"] == "hidden"
    # ...and back, exactly as it was
    call("POST", "/api/items/hide", body={"item_ids": [a], "hidden": False}, sid=kid)
    assert ids_of("/api/timeline", sid) == [b, a]
    assert ids_of(f"/api/albums/{album}", sid) == [b, a]
    assert len(call("GET", "/api/map", sid=sid)[1]["points"]) == 1
    assert {c["id"] for c in call("GET", "/api/collections", sid=sid)[1]["collections"]} == {"videos"}

    # deleting is for admins; it goes to Recently Deleted and can be recovered
    assert call("POST", "/api/items/trash", body={"item_ids": [a]}, sid=kid)[0] == 403
    assert call("POST", "/api/items/trash", body={"item_ids": [a]}, sid=sid)[1] == {"changed": 1, "days": 30}
    assert ids_of("/api/timeline", sid) == [b]
    trash = call("GET", "/api/trash", sid=sid)[1]
    assert [i["id"] for i in trash["items"]] == [a] and trash["items"][0]["days_left"] == 30
    call("POST", "/api/items/untrash", body={"item_ids": [a]}, sid=sid)
    assert ids_of("/api/timeline", sid) == [b, a]
    # a hidden photo that's deleted and recovered goes back to Hidden
    call("POST", "/api/items/hide", body={"item_ids": [b]}, sid=sid)
    call("POST", "/api/items/trash", body={"item_ids": [b]}, sid=sid)
    call("POST", "/api/items/untrash", body={"item_ids": [b]}, sid=sid)
    assert ids_of("/api/hidden", sid) == [b]
    # another household can't touch these
    _, other = sign_in(env, "stranger@y.com")
    if other:
        assert call("POST", "/api/items/hide", body={"item_ids": [a]}, sid=other)[1]["changed"] == 0


def test_recently_deleted_is_erased_for_good(env, monkeypatch):
    s3 = boto3.client("s3")
    s3.put_bucket_versioning(Bucket="archive", VersioningConfiguration={"Status": "Enabled"})
    _, sid = sign_in(env, "owner@x.com")
    call("POST", "/api/accounts", body={"name": "Amir", "apple_id": "a@icloud.com", "password": "x"}, sid=sid)
    a = add_item(71, "home", "amir", "2020-01-02T10:00:00Z", "beach", faces="amir")
    b = add_item(72, "home", "amir", "2020-01-03T10:00:00Z", "beach")
    keep = add_item(73, "home", "amir", "2020-01-04T10:00:00Z", "park")
    album = call("POST", "/api/albums", body={"name": "Trip", "item_ids": [a, keep]}, sid=sid)[1]["id"]
    call("PUT", f"/api/items/{a}/favorite", sid=sid)
    store.table().put_item(Item={"pk": "ASSET#home#amir", "sk": "APPLE-A", "files": {"original": {"key": "2020/01/IMG_71.HEIC", "size": 4}},
                                 "archived_at": 1})
    item_a = store.get_item(a)
    s3.put_object(Bucket="archive", Key=item_a["primary"], Body=b"orig v2")  # a second version of the original

    call("POST", "/api/items/trash", body={"item_ids": [a, b]}, sid=sid)
    # the daily job only erases what's been deleted for 30 days
    api.handler({"job": "daily"}, None)
    assert len(ids_of("/api/trash", sid)) == 2
    store.table().update_item(Key={"pk": f"ITEM#{b}", "sk": "META"}, UpdateExpression="SET trashed_at = :t",
                              ExpressionAttributeValues={":t": 1})
    api.handler({"job": "daily"}, None)
    assert ids_of("/api/trash", sid) == [a]
    # emptying now (an admin): a is erased too, every version of every file
    assert call("POST", "/api/trash/empty", body={}, sid=sid)[0] == 200
    assert ids_of("/api/trash", sid) == []
    left = s3.list_object_versions(Bucket="archive", Prefix="households/home/amir/")
    names = {v["Key"] for v in left.get("Versions", []) + left.get("DeleteMarkers", [])}
    assert not any("IMG_71" in n or "IMG_72" in n or a in n or b in n for n in names)
    assert any("IMG_73" in n for n in names)
    assert a not in env["s3vectors"].idx.get("photos", {})
    assert ids_of(f"/api/albums/{album}", sid) == [keep]
    assert call("GET", f"/api/albums/{album}", sid=sid)[1]["album"]["count"] == 1
    assert ids_of("/api/favorites", sid) == []
    assert call("GET", f"/api/items/{a}", sid=sid)[0] == 404
    assert store.get("ASSET#home#amir", "APPLE-A").get("erased_at")
    # the archiver uploading its item file again doesn't bring it back
    add_item(71, "home", "amir", "2020-01-02T10:00:00Z", "beach")
    assert ids_of("/api/timeline", sid) == [keep]
    assert call("GET", "/api/timeline/months", sid=sid)[1] == {"months": [["2020-01", 1]]}
    # only photos in Recently Deleted can ever be erased
    assert purge.handler({"household": "home", "item_ids": [keep], "now": True}, None) == {"erased": 0}
    assert ids_of("/api/timeline", sid) == [keep]


def test_photos_through_cloudfront_with_household_cookies(env, monkeypatch):
    import base64 as b64

    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding, rsa

    import media
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    boto3.client("ssm").put_parameter(Name="/keepsake/media-signing-key", Value=pem, Type="SecureString")
    monkeypatch.setattr(media, "KEY_ID", "K2TESTKEY")
    monkeypatch.setattr(media, "KEY_PARAM", "/keepsake/media-signing-key")
    monkeypatch.setattr(auth, "PUBLIC_URL", "https://d123.cloudfront.net")
    media._private_key.cache_clear()

    _, sid = sign_in(env, "owner@x.com")
    call("POST", "/api/accounts", body={"name": "Amir", "apple_id": "a@icloud.com", "password": "x"}, sid=sid)
    a = add_item(51, "home", "amir", "2019-07-01T10:00:00Z", "park")

    st, _, r = call("GET", "/api/me", sid=sid)
    jar = {c.split("=", 1)[0]: c.split("=", 1)[1].split(";")[0] for c in r["cookies"]}
    assert set(jar) == {"CloudFront-Policy", "CloudFront-Signature", "CloudFront-Key-Pair-Id"} and jar["CloudFront-Key-Pair-Id"] == "K2TESTKEY"
    assert all("Path=/media/" in c and "HttpOnly" in c and "Secure" in c for c in r["cookies"])
    unb64 = lambda s: b64.b64decode(s.replace("-", "+").replace("_", "=").replace("~", "/"))  # noqa: E731
    policy = unb64(jar["CloudFront-Policy"])
    assert json.loads(policy)["Statement"][0]["Resource"] == "https://d123.cloudfront.net/media/households/home/*"
    key.public_key().verify(unb64(jar["CloudFront-Signature"]), policy, padding.PKCS1v15(), hashes.SHA1())  # raises if wrong

    # the app's photos use stable /media/ addresses; downloads of originals and shared albums use signed S3 links
    card = call("GET", "/api/timeline", sid=sid)[1]["items"][0]
    assert card["thumb_url"] == "/media/households/home/amir/thumbs/2019/07/IMG_51.HEIC.jpg"
    assert card["preview_url"] == "/media/households/home/amir/previews/2019/07/IMG_51.HEIC.jpg"
    assert call("POST", "/api/items/download", body={"item_ids": [a]}, sid=sid)[1]["files"][0]["url"].startswith("/media/")
    alb = call("POST", "/api/albums", body={"name": "Trip", "item_ids": [a]}, sid=sid)[1]
    token = call("POST", f"/api/albums/{alb['id']}/shares", body={"days": 7}, sid=sid)[1]["token"]
    assert call("GET", f"/api/public/shares/{token}")[1]["items"][0]["thumb_url"].startswith("https://")

    # signing out clears them
    _, _, r = call("POST", "/api/auth/logout", sid=sid)
    assert any(c.startswith("CloudFront-Policy=;") and "Max-Age=0" in c for c in r["cookies"])


def test_sign_in_only_returns_to_this_site():
    for bad in ["https://evil.com", "//evil.com", "/\\evil.com", "/\\\\evil.com", "\\evil.com", "/a\r\nSet-Cookie: x=1", "", None, "evil.com"]:
        assert auth._safe_next(bad) == "/", bad
    assert auth._safe_next("/people?x=1#y") == "/people?x=1#y"


def test_download_names_cannot_break_the_header(env):
    url = links.signed("households/home/amir/photos/2019/07/x.HEIC", 'evil"\r\nX-Injected: 1\\.HEIC')
    disposition = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)["response-content-disposition"][0]
    assert disposition == 'attachment; filename="evil___X-Injected: 1_.HEIC"'


# ---------- every route goes through the middleware ----------
SAMPLE = {"item": "0" * 20, "album": "0" * 12, "person": "0" * 12, "account": "amir", "email": "x@y.com",
          "token": "t" * 24, "collection": "videos", "trip": "0" * 12}
PUBLIC = {("GET", "/api/auth/login"), ("GET", "/api/auth/callback"), ("POST", "/api/auth/logout"),
          ("GET", "/api/public/shares/{token}")}


def sample_path(path):
    import re
    return re.sub(r"\{(\w+)\}", lambda m: SAMPLE[m.group(1)], path)


def test_only_sign_in_and_share_links_are_public():
    assert {(r.method, r.path) for r in router.routes if r.access is Access.PUBLIC} == PUBLIC


def test_every_other_route_needs_a_signed_in_member(env):
    _, member = sign_in(env, "owner@x.com")
    call("POST", "/api/members", body={"email": "kid@x.com", "role": "member"}, sid=member)
    _, kid = sign_in(env, "kid@x.com")
    checked = 0
    for r in router.routes:
        if r.access is Access.PUBLIC:
            continue
        path = sample_path(r.path)
        st, body, _ = call(r.method, path, body={})
        assert st == 401, f"{r.method} {r.path} answered {st} without a session"
        st, _, _ = call(r.method, path, body={}, sid="forged-session-id")
        assert st == 401, f"{r.method} {r.path} accepted a made-up session"
        if r.access is Access.ADMIN:
            st, _, _ = call(r.method, path, body={}, sid=kid)
            assert st == 403, f"{r.method} {r.path} let a non-admin in ({st})"
        checked += 1
    assert checked >= 50


def test_changes_need_the_csrf_header_even_before_sign_in(env):
    _, sid = sign_in(env, "owner@x.com")
    for r in router.routes:
        if r.method != "GET":
            st, _, _ = call(r.method, sample_path(r.path), body={}, sid=sid, csrf=False)
            assert st == 403, f"{r.method} {r.path} skipped the CSRF check"


def test_unknown_routes_and_bad_bodies(env):
    _, sid = sign_in(env, "owner@x.com")
    assert call("GET", "/api/nope", sid=sid)[0] == 404
    assert call("DELETE", "/api/me", sid=sid)[0] == 405
    ev = {"requestContext": {"http": {"method": "PATCH"}}, "rawPath": "/api/household", "headers": {"x-keepsake": "1"},
          "cookies": [f"__Host-keepsake={sid}"], "body": "{not json"}
    r = api.handler(ev, None)
    assert r["statusCode"] == 400 and r["headers"]["x-content-type-options"] == "nosniff"


def test_routes_must_declare_access():
    from web.router import Router
    with pytest.raises(TypeError):
        Router().get("/api/x", access="member")
    with pytest.raises(ValueError):
        Router().get("/api/x/{nope}", access=Access.MEMBER)(lambda req: None)


def test_big_batches_and_slow_work_go_through_the_queue(env):
    _, sid = sign_in(env, "owner@x.com")
    call("POST", "/api/accounts", body={"name": "Amir", "apple_id": "a@icloud.com", "password": "x"}, sid=sid)
    ids = [add_item(800 + i, "home", "amir", f"2021-01-{i + 1:02d}T10:00:00Z", "park") for i in range(25)]
    env["sqs"].sent.clear()
    r = call("POST", "/api/items/hide", body={"item_ids": ids}, sid=sid)[1]
    assert r["queued"] is True
    (queue, job, kw), = env["sqs"].sent
    assert queue.endswith(".fifo") and job == {"job": "move_photos", "household": "home", "item_ids": ids, "action": "hide"}
    assert kw["MessageGroupId"] == "home"  # one family's jobs run in order
    assert call("GET", "/api/places", sid=sid)[1]["hidden"] == 25  # the (fake) worker has run it
    # a few photos are moved straight away
    env["sqs"].sent.clear()
    assert call("POST", "/api/items/hide", body={"item_ids": ids[:2], "hidden": False}, sid=sid)[1] == {"changed": 2, "days": 30}
    assert env["sqs"].sent == []
    # erasing is only ever queued for the purge Lambda
    call("POST", "/api/items/trash", body={"item_ids": ids[:1]}, sid=sid)
    call("POST", "/api/trash/empty", body={}, sid=sid)
    assert [q for q, *_ in env["sqs"].sent] == ["https://sqs/keepsake-erase"]


def test_worker_retries_a_failed_job_and_what_follows_it(env, monkeypatch):
    import worker
    seen = []

    def flaky(job):
        seen.append(job["n"])
        if job["n"] == 2:
            raise RuntimeError("boom")
    monkeypatch.setitem(background.JOBS, "flaky", flaky)
    recs = [{"messageId": f"m{n}", "body": json.dumps({"job": "flaky", "n": n})} for n in (1, 2, 3)]
    assert worker.handler({"Records": recs}) == {"batchItemFailures": [{"itemIdentifier": "m2"}, {"itemIdentifier": "m3"}]}
    assert seen == [1, 2]  # 3 waits behind 2, in order
    with pytest.raises(ValueError):
        background.run({"job": "nope"})


def test_archive_runs_use_spot_and_resume_when_interrupted(env, monkeypatch):
    monkeypatch.setattr(jobs, "SPOT", True)
    _, sid = sign_in(env, "owner@x.com")
    call("POST", "/api/accounts", body={"name": "Amir", "apple_id": "a@icloud.com", "password": "x"}, sid=sid)
    ecs = env["ecs"]
    assert ecs.capacity == "FARGATE"  # connecting (2FA) never runs on Spot
    store.update_account("home", "amir", status="linked")
    call("POST", "/api/accounts/amir/run", sid=sid)
    assert ecs.capacity == "FARGATE_SPOT"
    task = store.get_account("home", "amir")["last_run"]["task"]

    # AWS takes the capacity back: EventBridge calls the API Lambda, which starts the run again
    for n in (1, 2):
        assert api.handler({"job": "resume_interrupted", "task": task}, None) == {"resumed": "amir", "spot": True}
        acc = store.get_account("home", "amir")
        assert ecs.capacity == "FARGATE_SPOT" and acc["spot_interruptions"] == n and acc["last_run"]["task"] != task
        task = acc["last_run"]["task"]
    # the third time in a row it carries on with regular capacity
    assert api.handler({"job": "resume_interrupted", "task": task}, None) == {"resumed": "amir", "spot": False}
    assert ecs.capacity == "FARGATE" and store.get_account("home", "amir")["spot_interruptions"] == 0
    # an old task (or someone else's) starts nothing
    n_calls = len(ecs.calls)
    assert api.handler({"job": "resume_interrupted", "task": "arn:task/elsewhere"}, None) == {"resumed": None}
    assert len(ecs.calls) == n_calls


def test_runs_that_failed_for_a_passing_reason_are_retried_daily(env):
    _, sid = sign_in(env, "owner@x.com")
    call("POST", "/api/accounts", body={"name": "Amir", "apple_id": "a@icloud.com", "password": "x"}, sid=sid)
    ecs = env["ecs"]
    store.update_account("home", "amir", status="linked")
    long_ago = store.now() - 7 * 3600
    failed = lambda code, ago=long_ago: store.update_account(  # noqa: E731
        "home", "amir", last_run={"state": "failed", "exit_code": code, "finished": ago})

    failed(2)  # needs Reconnect: retrying won't help
    assert jobs.retry_failed() == {"retried": []}
    failed(143)  # someone stopped it
    assert jobs.retry_failed() == {"retried": []}
    failed(3, store.now() - 60)  # just failed: give Apple a few hours
    assert jobs.retry_failed() == {"retried": []}
    for n in (1, 2, 3):
        failed(3)
        calls = len(ecs.calls)
        assert jobs.retry_failed() == {"retried": ["home/amir"]} and len(ecs.calls) == calls + 1
        assert store.get_account("home", "amir")["auto_retries"] == n
    failed(3)
    assert jobs.retry_failed() == {"retried": []}  # three tries, then it waits for next month (or Archive now)
    store.update_account("home", "amir", last_run={"state": "ok", "exit_code": 0, "finished": long_ago})
    jobs.retry_failed()
    assert store.get_account("home", "amir")["auto_retries"] == 0  # a good run starts the count again


def test_month_covers_for_years_and_months(env):
    _, sid = sign_in(env, "owner@x.com")
    call("POST", "/api/accounts", body={"name": "Amir", "apple_id": "a@icloud.com", "password": "x"}, sid=sid)
    call("POST", "/api/accounts", body={"name": "Partner", "apple_id": "p@icloud.com", "password": "y"}, sid=sid)
    first = add_item(91, "home", "amir", "2019-04-02T10:00:00Z", "park")
    with_people = add_item(92, "home", "amir", "2019-04-20T10:00:00Z", "park", faces="amir,son")
    add_item(93, "home", "partner", "2019-04-21T10:00:00Z", "park", type="video")
    add_item(94, "home", "amir", "2021-12-25T10:00:00Z", "snow")
    covers = lambda qs=None: call("GET", "/api/timeline/months", {"covers": "1", **(qs or {})}, sid=sid)[1]["covers"]  # noqa: E731

    c = covers()
    assert set(c) == {"2019-04", "2021-12"} and c["2019-04"]["id"] == first  # the first photo, until backfill picks
    assert covers({"account": "partner"})["2019-04"]["type"] == "video"     # only that account's photos
    assert "covers" not in call("GET", "/api/timeline/months", sid=sid)[1]

    api.handler({"job": "backfill"}, None)
    assert covers()["2019-04"]["id"] == with_people                        # backfill: the best photo (people in it)

    # hiding the cover: the month shows its newest photo instead, never a hidden one
    call("POST", "/api/items/hide", body={"item_ids": [with_people]}, sid=sid)
    assert covers()["2019-04"]["id"] not in (with_people,)
    assert call("GET", "/api/timeline/months", sid=sid)[1]["months"] == [["2021-12", 1], ["2019-04", 2]]


def test_backfill_gives_photos_their_real_date(env):
    """Photos archived before downloads kept iCloud's date were filed under the day they were downloaded."""
    _, sid = sign_in(env, "owner@x.com")
    call("POST", "/api/accounts", body={"name": "Amir", "apple_id": "a@icloud.com", "password": "x"}, sid=sid)
    wrong = "2026-11-02T03:00:00Z"
    beach = add_item(81, "home", "amir", wrong, "beach", faces="amir", gps={"lat": -33.8, "lon": 151.2}, tags=["selfies"])
    hidden = add_item(82, "home", "amir", wrong, "park")
    right = add_item(83, "home", "amir", "2026-11-01T09:00:00Z", "snow")
    call("POST", "/api/items/hide", body={"item_ids": [hidden]}, sid=sid)
    rel = lambda i: f"2026/11/IMG_{i}.HEIC"  # noqa: E731  (add_item files them by the date it was given)
    with store.table().batch_writer() as w:
        w.put_item(Item={"pk": "ASSET#home#amir", "sk": "A81", "created": "2018-07-14T05:30:00+00:00",
                         "files": {"original": {"key": rel(81), "size": 4}}})
        w.put_item(Item={"pk": "ASSET#home#amir", "sk": "A82", "created": "2017-01-02T00:00:00",
                         "files": {"original": {"key": rel(82), "size": 4}}})
        w.put_item(Item={"pk": "ASSET#home#amir", "sk": "A83", "created": "2026-11-01T09:00:00+00:00",
                         "files": {"original": {"key": rel(83), "size": 4}}})

    # out of time straight away: it queues itself to carry on in the worker, which finishes the job
    assert api.handler({"job": "backfill", "budget": 0}, None) == {"updated": 0, "continues": True}
    assert [m["job"] for _, m, _ in env["sqs"].sent] == ["backfill"]

    assert store.get_item(beach)["taken_at"] == "2018-07-14T05:30:00Z"
    assert store.get_item(hidden)["taken_at"] == "2017-01-02T00:00:00Z"   # hidden photos too
    assert store.get_item(right)["taken_at"] == "2026-11-01T09:00:00Z"
    assert call("GET", "/api/timeline/months", sid=sid)[1]["months"] == [["2026-11", 1], ["2018-07", 1]]
    st, tl, _ = call("GET", "/api/timeline", {"before": "2019"}, sid=sid)
    assert [i["id"] for i in tl["items"]] == [beach]
    # everything else that's sorted by date follows: the person, the media type, search by year
    person = store.get_item(beach)["people"][0]
    assert [i["id"] for i in call("GET", f"/api/people/{person}/items", sid=sid)[1]["items"]] == [beach]
    assert [i["id"] for i in call("GET", "/api/collections/selfies", sid=sid)[1]["items"]] == [beach]
    assert [i["id"] for i in call("GET", "/api/search", {"q": "beach 2018"}, sid=sid)[1]["items"]] == [beach]
    api.handler({"job": "backfill"}, None)  # running it again changes nothing
    assert store.get_item(beach)["taken_at"] == "2018-07-14T05:30:00Z"


def test_places_search_and_trips(env):
    """Photos get the town and country they were taken in, can be searched by them, and runs of photos away
    from home become trips."""
    _, sid = sign_in(env, "owner@x.com")
    call("POST", "/api/accounts", body={"name": "Amir", "apple_id": "a@icloud.com", "password": "x"}, sid=sid)
    sydney, tokyo, kyoto = {"lat": -33.87, "lon": 151.21}, {"lat": 35.68, "lon": 139.69}, {"lat": 35.01, "lon": 135.77}
    n = 300
    for day in range(1, 21):  # home: Sydney
        add_item(n := n + 1, "home", "amir", f"2024-03-{day:02d}T01:00:00Z", "park", gps=sydney)
    japan = [add_item(n := n + 1, "home", "amir", f"2024-04-{day:02d}T0{h}:00:00Z", "temple", gps=g)
             for day in range(2, 6) for h, g in ((1, tokyo), (2, kyoto))]
    add_item(n := n + 1, "home", "amir", "2024-04-07T01:00:00Z", "park", gps=sydney)  # back home
    no_gps = add_item(n := n + 1, "home", "amir", "2024-04-03T09:00:00Z", "food")    # on the trip, no location

    detail = call("GET", f"/api/items/{japan[0]}", sid=sid)[1]
    assert detail["location"]["label"] == "Tokyo, Japan" and detail["where"] == "Tokyo, Japan"
    assert detail["location"]["country"] == {"id": "in:jp", "name": "Japan"}

    ids = lambda q: [i["id"] for i in call("GET", "/api/search", {"q": q}, sid=sid)[1]["items"]]  # noqa: E731
    assert sorted(ids("Japan")) == sorted(japan)
    assert len(ids("me in kyoto")) == 4 and set(ids("me in kyoto")) < set(japan)
    assert ids("Kyoto 2023") == []
    assert call("GET", "/api/search", {"q": "Tokyo"}, sid=sid)[1]["parsed"]["place"] == "Tokyo"
    locations = call("GET", "/api/locations", sid=sid)[1]["places"]
    assert [p["name"] for p in locations][:2] == ["Australia", "Sydney"] and {"Japan", "Tokyo", "Kyoto"} <= {p["name"] for p in locations}

    # photos indexed before places existed get theirs from backfill, even when it runs out of time and carries on
    store.table().update_item(Key={"pk": f"ITEM#{japan[1]}", "sk": "META"}, UpdateExpression="REMOVE place")
    assert api.handler({"job": "backfill", "budget": 0}, None)["continues"] is True
    assert store.get_item(japan[1])["place"]["city"] == "Kyoto"

    api.handler({"job": "trips"}, None)
    trips = call("GET", "/api/trips", sid=sid)[1]["trips"]
    assert len(trips) == 1 and trips[0]["title"] == "Japan" and trips[0]["towns"] == ["Tokyo", "Kyoto"] and trips[0]["count"] == 8
    trip = call("GET", f"/api/trips/{trips[0]['id']}", sid=sid)[1]
    got = [i["id"] for i in trip["items"]]
    assert set(got) == set(japan) | {no_gps} and got[0] == japan[0]  # every photo of those days, oldest first
    assert call("GET", "/api/trips/" + "f" * 12, sid=sid)[0] == 404

    # hiding a photo takes it out of its places (and back when it's unhidden)
    call("POST", "/api/items/hide", body={"item_ids": [japan[0]]}, sid=sid)
    assert japan[0] not in ids("Japan")
    call("POST", "/api/items/hide", body={"item_ids": [japan[0]], "hidden": False}, sid=sid)
    assert japan[0] in ids("Japan")


def test_search_shows_real_matches_or_says_there_are_none(env):
    _, sid = sign_in(env, "owner@x.com")
    call("POST", "/api/accounts", body={"name": "Amir", "apple_id": "a@icloud.com", "password": "x"}, sid=sid)
    beach = add_item(301, "home", "amir", "2020-01-02T10:00:00Z", "beach")
    add_item(302, "home", "amir", "2020-01-03T10:00:00Z", "snow")
    r = call("GET", "/api/search", {"q": "beach"}, sid=sid)[1]
    assert [i["id"] for i in r["items"]] == [beach] and not r["note"]  # the snow photo isn't a match
    r = call("GET", "/api/search", {"q": "zebra"}, sid=sid)[1]  # nothing like it: the closest, and a note saying so
    assert r["items"] and "No clear matches" in r["note"]


def test_search_words_are_cached_and_the_model_runs_in_its_own_lambda(env, monkeypatch):
    import struct

    from store import embeddings

    monkeypatch.setattr(store, "embed_text", embeddings.embed_text)
    calls = []

    class FakeLambda:
        def invoke(self, FunctionName, Payload):
            calls.append((FunctionName, json.loads(Payload)))
            return {"Payload": io.BytesIO(json.dumps({"vector": [0.6, 0.8]}).encode())}

    monkeypatch.setattr(embeddings, "_lambda_client", FakeLambda)
    monkeypatch.setattr(embeddings, "EMBED_FUNCTION", "keepsake-search")
    assert embeddings.embed_text("at  the beach", "home") == pytest.approx([0.6, 0.8])
    assert embeddings.embed_text("At the beach ", "home") == pytest.approx([0.6, 0.8])  # cached: no second call
    assert calls == [("keepsake-search", {"text": "at the beach"})]
    rows = [r for r in store.table().scan()["Items"] if r["pk"].startswith("QVEC#")]
    assert len(rows) == 1 and set(rows[0]) == {"pk", "sk", "v", "ttl"} and "beach" not in rows[0]["pk"]  # never the words
    assert struct.unpack("<2f", bytes(rows[0]["v"].value)) == pytest.approx((0.6, 0.8))
    embeddings.embed_text("at the beach", "another-family")  # each household has its own cache
    assert len(calls) == 2


def test_the_search_lambda_warms_up_and_embeds(monkeypatch):
    import embedder
    from store import embeddings

    monkeypatch.setattr(embeddings, "load", lambda: "model")
    monkeypatch.setattr(embeddings, "embed_local", lambda t: [1.0, 0.0])
    assert embedder.handler({"warm": True}) == {"warm": True}
    assert embedder.handler({"text": "beach"}) == {"vector": [1.0, 0.0]}
    assert embedder.handler({"text": " "}) == {"error": "no text"}


def test_sessions_are_stored_hashed(env):
    _, sid = sign_in(env, "owner@x.com")
    keys = [r["pk"] for r in store.table().scan()["Items"] if r["pk"].startswith("SESSION#")]
    assert keys and all(sid not in k for k in keys)  # the table never holds the cookie itself
    assert call("GET", "/api/me", sid=sid)[0] == 200
    # a row keyed by the raw cookie value (how sessions were kept before) is no longer accepted
    store.table().put_item(Item={"pk": "SESSION#old-raw-sid", "sk": "META", "email": "owner@x.com", "household": "home",
                                 "ttl": store.now() + 3600})
    assert call("GET", "/api/me", sid="old-raw-sid")[0] == 401


def test_sign_out_everywhere(env):
    _, phone = sign_in(env, "owner@x.com")
    _, laptop = sign_in(env, "owner@x.com")
    assert call("POST", "/api/auth/logout-all", sid=phone, csrf=False)[0] == 403  # needs the CSRF header
    status, body, _ = call("POST", "/api/auth/logout-all", sid=phone)
    assert status == 200 and body["ended"] == 2
    assert call("GET", "/api/me", sid=phone)[0] == 401 and call("GET", "/api/me", sid=laptop)[0] == 401


def test_removing_someone_ends_their_sessions_at_once(env):
    _, owner = sign_in(env, "owner@x.com")
    call("POST", "/api/members", body={"email": "kid@x.com", "role": "member"}, sid=owner)
    _, kid = sign_in(env, "kid@x.com")
    assert call("GET", "/api/me", sid=kid)[0] == 200
    call("DELETE", "/api/members/kid@x.com", sid=owner)
    assert not [r for r in store.table().scan()["Items"] if r["pk"] == "USERSESS#kid@x.com"]
    assert call("GET", "/api/me", sid=kid)[0] == 401


def test_getting_originals_back_has_a_daily_allowance(env, monkeypatch):
    from services import originals

    _, sid = sign_in(env, "owner@x.com")
    call("POST", "/api/accounts", body={"name": "Amir", "apple_id": "a@icloud.com", "password": "x"}, sid=sid)
    a = add_item(401, "home", "amir", "2020-01-02T10:00:00Z", "beach")
    b = add_item(402, "home", "amir", "2020-01-03T10:00:00Z", "snow")
    monkeypatch.setattr(originals, "RESTORE_GB_PER_DAY", 6e-9)  # 6 bytes a day; each test original is 4
    assert call("POST", f"/api/items/{a}/restore", sid=sid)[0] == 200
    status, body, _ = call("POST", "/api/items/restore", body={"item_ids": [b]}, sid=sid)
    assert status == 429 and "in one day" in body["error"]


def test_last_months_aws_bill_is_fetched_once_a_month(env):
    import datetime as dt

    from services import billing

    class FakeCE:
        calls = []

        def get_cost_and_usage(self, **kw):
            self.calls.append(kw["TimePeriod"])
            groups = [("Amazon Elastic Container Service", "6.14"), ("Amazon Simple Storage Service", "4.78"),
                      ("Tax", "1.19"), ("Amazon API Gateway", "0.004")]
            return {"ResultsByTime": [{"Groups": [{"Keys": [k], "Metrics": {"UnblendedCost": {"Amount": v, "Unit": "USD"}}}
                                                  for k, v in groups]}]}

    ce = FakeCE()
    assert billing.update(dt.date(2026, 12, 2), ce) == {"month": "2026-11", "fetched": False}  # not final yet
    assert billing.update(dt.date(2026, 12, 3), ce) == {"month": "2026-11", "fetched": True}
    assert billing.update(dt.date(2026, 12, 4), ce)["fetched"] is False and len(ce.calls) == 1  # once a month
    assert ce.calls == [{"Start": "2026-11-01", "End": "2026-12-01"}]
    _, sid = sign_in(env, "owner@x.com")
    bill = call("GET", "/api/storage", sid=sid)[1]["bill"]
    assert bill["month"] == "2026-11" and bill["total"] == 12.11
    assert [line["service"] for line in bill["lines"]] == ["Archive runs (Fargate)", "Storage (S3)", "Tax"]


def test_same_person_suggestions(env):
    _, sid = sign_in(env, "owner@x.com")
    for i in range(4):
        add_item(10 + i, "home", "amir", f"2015-0{i + 1}-01T10:00:00Z", "park", "son")
    for i in range(3):
        add_item(20 + i, "home", "amir", f"2022-0{i + 1}-01T10:00:00Z", "beach", "son_older")
    for i in range(2):
        add_item(30 + i, "home", "amir", f"2023-0{i + 1}-01T10:00:00Z", "snow", "partner")
    add_item(90, "otherfam", "x", "2023-05-01T10:00:00Z", "snow", "son_older")
    ppl = {p["count"]: p["id"] for p in call("GET", "/api/people", {"all": "1"}, sid=sid)[1]["people"]}
    son, older, partner = ppl[4], ppl[3], ppl[2]
    call("PATCH", f"/api/people/{son}", body={"name": "Adrian"}, sid=sid)

    st, r, _ = call("GET", "/api/faces/suggestions", sid=sid)
    assert st == 200 and r["state"] == "working"  # the first look runs in the background
    st, r, _ = call("GET", "/api/faces/suggestions", sid=sid)
    assert r["state"] == "ready" and len(r["pairs"]) == 1
    pair = r["pairs"][0]
    assert pair["into"]["id"] == son and pair["into"]["name"] == "Adrian" and pair["from"]["id"] == older  # into the named one
    assert 0.45 <= pair["score"] < 0.5 and pair["from"]["count"] == 3
    assert partner not in (pair["into"]["id"], pair["from"]["id"])  # different people aren't suggested

    # "Not the same" is remembered; merging makes the suggestion go away too.
    assert call("POST", f"/api/people/{older}/not-same", body={"other": son}, sid=sid)[0] == 200
    assert call("GET", "/api/faces/suggestions", sid=sid)[1]["pairs"] == []
    assert call("POST", f"/api/people/{older}/not-same", body={"other": "nobody00000"}, sid=sid)[0] == 404


def test_same_person_follows_merges(env):
    _, sid = sign_in(env, "owner@x.com")
    for i in range(2):
        add_item(10 + i, "home", "amir", f"2015-0{i + 1}-01T10:00:00Z", "park", "son")
        add_item(20 + i, "home", "amir", f"2022-0{i + 1}-01T10:00:00Z", "beach", "son_older")
    call("GET", "/api/faces/suggestions", sid=sid)
    pair = call("GET", "/api/faces/suggestions", sid=sid)[1]["pairs"][0]
    assert call("POST", f"/api/people/{pair['from']['id']}/merge", body={"into": pair["into"]["id"]}, sid=sid)[0] == 200
    assert call("GET", "/api/faces/suggestions", sid=sid)[1]["pairs"] == []
    assert len(call("GET", f"/api/people/{pair['into']['id']}/items", sid=sid)[1]["items"]) == 4


def test_possible_duplicates(env):
    _, sid = sign_in(env, "owner@x.com")
    a = add_item(1, "home", "amir", "2019-06-01T10:00:00Z", "beach")
    b = add_item(2, "home", "amir", "2019-06-01T10:00:02Z", "beach", width=4000, height=3000)
    c = add_item(3, "home", "amir", "2019-06-01T10:00:04Z", "beach")
    add_item(4, "home", "amir", "2019-06-02T10:00:00Z", "park")  # different scene
    d = add_item(5, "home", "amir", "2021-01-01T10:00:00Z", "snow")
    e = add_item(6, "home", "amir", "2021-01-01T10:00:01Z", "snow")
    add_item(7, "otherfam", "x", "2021-01-01T10:00:01Z", "snow")  # another household's copy

    st, r, _ = call("GET", "/api/duplicates", sid=sid)
    assert st == 200 and r["state"] == "working"
    st, r, _ = call("GET", "/api/duplicates", sid=sid)
    assert r["state"] == "ready" and r["total"] == 2 and r["extra"] == 3 and r["next"] is None
    groups = [[i["id"] for i in g["items"]] for g in r["groups"]]
    assert groups == [[d, e], [a, b, c]]  # newest first, each in the order taken
    assert r["groups"][1]["keep"] == b  # the biggest

    # Delete the others: the group is gone. "Not duplicates" is remembered.
    assert call("POST", "/api/items/trash", body={"item_ids": [a, c]}, sid=sid)[0] == 200
    assert [len(g["items"]) for g in call("GET", "/api/duplicates", sid=sid)[1]["groups"]] == [2]
    assert call("POST", "/api/duplicates/dismiss", body={"item_ids": [d, e]}, sid=sid)[0] == 200
    assert call("GET", "/api/duplicates", sid=sid)[1]["groups"] == []
    assert call("POST", "/api/duplicates/dismiss", body={"item_ids": [d]}, sid=sid)[0] == 400


def test_duplicates_pages_and_groups():
    import numpy as np

    from services import duplicates
    m = np.array([[1, 0, 0], [0.999, 0.04, 0], [0, 1, 0], [0.03, 0.999, 0], [0, 0, 1]], dtype=np.float32)
    m /= np.linalg.norm(m, axis=1, keepdims=True)
    assert sorted(map(sorted, duplicates.find_groups(list("abcde"), m))) == [["a", "b"], ["c", "d"]]
    assert duplicates.group_key(["x", "y"]) == duplicates.group_key(["y", "x"])
