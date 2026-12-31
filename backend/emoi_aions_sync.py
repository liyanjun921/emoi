"""Compare owner records and reconcile explicitly selected changes via native APIs."""
import asyncio
from datetime import datetime, timedelta, timezone
import hashlib
import json
import re

import httpx
from fastapi import HTTPException, Request, Response

try:
    from . import emoi_aions_live as live, home_reading
except ImportError:
    import emoi_aions_live as live, home_reading

API = {"journal": "diaries", "memo": "private-memos", "wish": "wishes", "ingredient": "kitchen/items"}
SCOPES = {k: "private" if k == "memo" else "shared" for k in API}


def init(c):
    # A baseline stores only the digest of the fields common to both apps.
    c.execute("""CREATE TABLE IF NOT EXISTS emoi_aions_pairs(
        kind TEXT NOT NULL, native_id TEXT NOT NULL, local_id TEXT NOT NULL UNIQUE,
        baseline TEXT NOT NULL, PRIMARY KEY(kind,native_id))""")


def local_key(kind, ident):
    return "aions-" + hashlib.sha256(f"AionsHome:{kind}:{ident}".encode()).hexdigest()[:40]


def digest(*values):
    return hashlib.sha256(json.dumps(values, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def value(kind, row, native=False):
    data = row if native else row["data"]
    content = (row.get("content") or "").strip()
    title = (row.get("title") or "").strip()
    if kind == "journal":
        if not title and native:
            stamp = datetime.fromtimestamp(row["created_at"], timezone(timedelta(hours=8)))
            title = stamp.date().isoformat() + " · user"
        if not content or len(title) > 160 or len(content) > 24000:
            raise ValueError
        return {"title": title, "content": content}
    if kind == "memo":
        if not content or len(content) > 6000:
            raise ValueError
        done = row.get("status") == "completed" if native else data.get("done")
        return {"content": content, "status": "completed" if done else "active"}
    if kind == "wish":
        content = re.sub(r"\s+", " ", content or title)
        if not content or len(content) > 600 or data.get("status") not in ("active", "fulfilled", "released"):
            raise ValueError
        return {"content": content, "status": data["status"]}
    name = row["name"] if native else title
    if not name or len(name) > 60 or len(data["unit"]) > 12 or len(data["amount"]) > 24:
        raise ValueError
    return {"name": name, **{k: data[k] for k in ("amount", "unit", "storage")}}


def as_local(kind, remote, fields, local):
    meta = dict(local["data"]) if local else {}
    title = local["title"] if local else ""
    content = fields.get("content", "")
    if kind == "journal":
        title = fields["title"]
        if not local:
            stamp = datetime.fromtimestamp(remote["created_at"], timezone(timedelta(hours=8)))
            meta["date"] = stamp.date().isoformat()
    elif kind == "ingredient":
        title, content = fields["name"], local["content"] if local else ""
        meta.update({k: fields[k] for k in ("amount", "unit", "storage")})
    else:
        if not title or title == local["content"].strip().split("\n")[0][:50]:
            title = content.splitlines()[0][:50]
        if kind == "memo":
            meta["done"] = fields["status"] == "completed"
        else:
            meta["status"] = fields["status"]
    return {"kind": kind, "scope": SCOPES[kind], "title": title, "content": content, "data": meta}


async def read_source(client, kind):
    if kind == "memo":
        result = []
        for status in ("active", "completed"):
            rows = live.rows_of((await live.fetch(client, f"private-memos?limit=500&status={status}"))[0])
            if len(rows) >= 500:
                raise HTTPException(413, "原版备忘过多，暂不能安全核对，请使用原版记录")
            result.extend(rows)
        return result
    if kind == "journal":
        result, remaining = [], live.LIMIT
        for page in range(1, 11):
            data, size = await live.fetch(client, f"diaries?author=user&page_size=100&page={page}", remaining)
            remaining -= size
            result.extend(live.rows_of(data, "items"))
            if len(result) == data.get("total"):
                return result
        raise HTTPException(409, "原版日记超过 1000 条或读取期间发生变化，请使用分批导入")
    return live.rows_of((await live.fetch(client, live.SOURCES[kind][0]))[0], "items")


def permitted(kind, row, native):
    if native:
        if not home_reading.valid_id(row.get("id")):
            return False
        if kind in ("wish", "journal") and row.get("author") != "user":
            return False
        if kind == "wish" and row.get("visibility") != "shared":
            return False
        if kind == "ingredient" and row.get("uncertain"):
            return False
        return True
    return (not row["deleted"] and row["scope"] == SCOPES[kind] and row["author"] == "user"
            and not any(row["data"].get(k) for k in ("contact_id", "family_recap", "emoi_story", "activity_source")))


def kitchen_key(fields):
    return tuple(fields.get(k) for k in ("name", "storage", "unit"))


def compare(kind, remote, db, validate):
    with db() as c:
        local = {r["id"]: {**dict(r), "data": json.loads(r["data"])} for r in c.execute(
            "SELECT * FROM emoi_workspace WHERE kind=? ORDER BY updated_at DESC", (kind,))}
        links = {r["native_id"]: dict(r) for r in c.execute("SELECT * FROM emoi_aions_pairs WHERE kind=?", (kind,))}
    claimed = {r["local_id"] for r in links.values()}
    by_key, plans, seen, inventory = {}, [], set(), set()
    skipped = 0
    for row in local.values():
        if row["id"] in claimed or row["id"].startswith("aions-") or not permitted(kind, row, False):
            continue
        try:
            fields = value(kind, row)
            key = kitchen_key(fields) if kind == "ingredient" else digest(fields)
            by_key.setdefault(key, []).append(row)
        except (KeyError, ValueError, TypeError):
            skipped += 1

    def plan(left, right, basis=None):
        a = value(kind, left) if left else None
        b = value(kind, right, True) if right else None
        if b and value(kind, validate(as_local(kind, right, b, left))) != b:
            raise ValueError
        if a == b:
            state = "same" if basis == digest(a) else "link"
        elif left and right:
            state = "pull" if basis == digest(a) else "push" if basis == digest(b) else "conflict"
        else:
            state = "local" if left else "native"
        token = digest(kind, left and (left["id"], left["version"]), right and right["id"], a, b, basis, state)
        plans.append(({"state": state, "token": token, "local": a, "native": b,
                       "title": left["title"] if left else (b.get("title") or b.get("name") or b["content"][:50])},
                      left, right))

    for row in remote:
        ident = row.get("id")
        if kind == "ingredient":
            inventory.add(kitchen_key(row))
        if not permitted(kind, row, True):
            skipped += 1
            continue
        if ident in seen:
            raise HTTPException(409, "原版记录在读取期间变化，请刷新")
        seen.add(ident)
        pair = links.get(ident)
        lid = pair["local_id"] if pair else local_key(kind, ident)
        left = local.get(lid)
        if (pair and not left) or (left and not permitted(kind, left, False)):
            skipped += 1
            continue
        try:
            b = value(kind, row, True)
            if not left:
                key = kitchen_key(b) if kind == "ingredient" else digest(b)
                matches = by_key.get(key, [])
                if len(matches) > 1:
                    claimed.update(r["id"] for r in matches)
                    skipped += 1
                    continue
                if matches:
                    left = matches[0]
                    del by_key[key]
            if left:
                claimed.add(left["id"])
            plan(left, row, pair and pair["baseline"])
        except (ValueError, KeyError, TypeError, HTTPException, OverflowError, OSError):
            skipped += 1
    for rows in by_key.values():
        for row in rows:
            if row["id"] in claimed:
                continue
            if kind == "ingredient" and (len(rows) > 1 or kitchen_key(value(kind, row)) in inventory):
                skipped += 1
                continue
            plan(row, None)
    return plans, skipped + len(set(links) - seen)


async def write_source(client, kind, fields, right):
    path, payload, method = API[kind], dict(fields), "POST"
    if right and kind != "ingredient":
        method = "PUT" if kind == "journal" else "PATCH"
        path += "/" + right["id"]
    if kind == "journal":
        payload["mood"] = (right or {}).get("mood") or ""
    if kind == "ingredient" and right:
        payload["id"] = right["id"]
    if kind == "wish":
        if not right:
            payload.update(author="user", visibility="shared")
            payload.pop("status")
        elif payload["status"] == right["status"]:
            payload.pop("status")
    try:
        result = await client.request(method, "/api/" + path, json=payload)
        result.raise_for_status()
        saved = result.json()
        if not isinstance(saved, dict) or not permitted(kind, saved, True) or (right and saved["id"] != right["id"]):
            raise ValueError
        if kind == "wish" and not right and fields["status"] != "active":
            return await write_source(client, kind, fields, saved)
        if value(kind, saved, True) != fields:
            raise ValueError
        return saved
    except (ValueError, KeyError, TypeError, httpx.HTTPError):
        raise HTTPException(502, "未能确认原版保存结果，请刷新后核对，避免重复写入") from None


ACTIONS = {"native": ("pull",), "local": ("push",), "pull": ("pull",), "push": ("push",),
           "conflict": ("pull", "push"), "link": ("link",), "same": ()}


def register(app, connect, db, validate, save, publish):
    locks = {kind: asyncio.Lock() for kind in API}

    @app.get("/emoi/aionshome/sync/{kind}")
    async def preview(kind: str, request: Request, response: Response):
        async with connect(request, response) as client:
            if kind not in API:
                raise HTTPException(404, "没有这个同步项目")
            plans, skipped = compare(kind, await read_source(client, kind), db, validate)
            return {"items": [p for p, _, _ in plans if p["state"] != "same"],
                    "matched": sum(p["state"] == "same" for p, _, _ in plans), "skipped": skipped}

    @app.post("/emoi/aionshome/sync/{kind}")
    async def apply(kind: str, request: Request, response: Response):
        async with connect(request, response) as client:
            if kind not in API:
                raise HTTPException(404, "没有这个同步项目")
            data = await request.json()
            if not isinstance(data, dict) or not isinstance(data.get("token"), str):
                raise HTTPException(422, "请选择预览中的一条记录")
            async with locks[kind]:
                plans, _ = compare(kind, await read_source(client, kind), db, validate)
                found = next((p for p in plans if p[0]["token"] == data["token"]), None)
                if not found:
                    raise HTTPException(409, "内容已经变化，请刷新后重新核对")
                item, left, right = found
                op = data.get("action")
                if op not in ACTIONS[item["state"]]:
                    raise HTTPException(422, "该记录不支持此操作")
                if op == "push":
                    right = await write_source(client, kind, item["local"], right)
                if op == "pull":
                    body = as_local(kind, right, item["native"], left)
                    left = (save(body, mid=left["id"], version=left["version"]) if left
                            else save(body, create_id=local_key(kind, right["id"])))
                with db() as c:
                    existing = c.execute("SELECT local_id FROM emoi_aions_pairs WHERE kind=? AND native_id=?",
                                         (kind, right["id"])).fetchone()
                    if existing and existing["local_id"] != left["id"]:
                        raise HTTPException(409, "关联已变化，请刷新核对")
                    c.execute("""INSERT INTO emoi_aions_pairs VALUES(?,?,?,?)
                        ON CONFLICT(kind,native_id) DO UPDATE SET baseline=excluded.baseline""",
                              (kind, right["id"], left["id"], digest(value(kind, left))))
                if op == "pull":
                    await publish(kind)
                return {"ok": True, "action": op}
