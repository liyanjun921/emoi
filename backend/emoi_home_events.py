"""Persistent home events and owner notifications referencing existing records."""

from fastapi import HTTPException, Request, Response


def init(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS emoi_home_events (
            event_id INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT NOT NULL, source_id TEXT NOT NULL,
            event_type TEXT NOT NULL, owner TEXT NOT NULL DEFAULT 'user', contact_id TEXT,
            member_id TEXT, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            visibility TEXT NOT NULL, permission_scope TEXT NOT NULL,
            payload TEXT NOT NULL DEFAULT '{}', status TEXT NOT NULL DEFAULT 'recorded',
            dedupe_key TEXT NOT NULL, UNIQUE(source,source_id,event_type,dedupe_key)
        );
        CREATE TABLE IF NOT EXISTS emoi_home_notifications (
            event_id INTEGER PRIMARY KEY REFERENCES emoi_home_events(event_id), priority INTEGER NOT NULL DEFAULT 0,
            read_at TEXT
        );
        CREATE INDEX IF NOT EXISTS emoi_home_notifications_inbox ON emoi_home_notifications(read_at,event_id);

        CREATE TRIGGER IF NOT EXISTS emoi_home_notify_recorded AFTER INSERT ON emoi_home_events
        WHEN NEW.event_type IN ('wish_fulfilled','gift_opened','guest_note_received','routine_delivered')
        BEGIN
            INSERT INTO emoi_home_notifications(event_id,priority)
            VALUES(NEW.event_id, CASE NEW.event_type WHEN 'guest_note_received' THEN 1 ELSE 0 END);
        END;

        CREATE TRIGGER IF NOT EXISTS emoi_home_event_guest_note AFTER INSERT ON emoi_guest_notes
        WHEN NEW.author='guest'
        BEGIN
            INSERT OR IGNORE INTO emoi_home_events
                (source,source_id,event_type,member_id,visibility,permission_scope,payload,dedupe_key)
            VALUES('guestbook',NEW.invite_id,'guest_note_received','guest','private','owner',
                   json_object('note_seq',NEW.seq,'untrusted',json('true')),NEW.seq);
        END;

        CREATE TRIGGER IF NOT EXISTS emoi_home_event_wish_transition AFTER UPDATE OF data ON emoi_workspace
        WHEN NEW.kind='wish' AND NEW.deleted=0 AND json_extract(NEW.data,'$.status')='fulfilled'
          AND json_extract(OLD.data,'$.status') IS NOT 'fulfilled'
        BEGIN
            INSERT OR IGNORE INTO emoi_home_events
                (source,source_id,event_type,contact_id,member_id,visibility,permission_scope,dedupe_key)
            VALUES('wish',NEW.id,'wish_fulfilled',nullif(json_extract(NEW.data,'$.contact_id'),''),
                   NEW.author,'private','owner',NEW.version);
        END;

        CREATE TRIGGER IF NOT EXISTS emoi_home_event_routine_delivered AFTER UPDATE OF state ON emoi_schedule_reminders
        WHEN NEW.state='delivered' AND OLD.state<>'delivered'
        BEGIN
            INSERT OR IGNORE INTO emoi_home_events
                (source,source_id,event_type,visibility,permission_scope,payload,dedupe_key)
            VALUES('routine',NEW.routine_id,'routine_delivered','private','owner',
                   json_object('message_id',NEW.message_id),NEW.id);
        END;

        CREATE TRIGGER IF NOT EXISTS emoi_home_event_gift_open AFTER UPDATE OF data ON emoi_workspace
        WHEN NEW.kind='gift' AND NEW.deleted=0 AND json_extract(NEW.data,'$.opened_at') IS NOT NULL
          AND json_extract(OLD.data,'$.opened_at') IS NULL
        BEGIN
            INSERT OR IGNORE INTO emoi_home_events
                (source,source_id,event_type,contact_id,member_id,visibility,permission_scope,dedupe_key)
            VALUES('gift',NEW.id,'gift_opened',nullif(json_extract(NEW.data,'$.contact_id'),''),
                   NEW.author,'private','owner',NEW.version);
        END;
    """)


def register(app, relay, connect):
    base = "/emoi/workspace/notifications"

    @app.get(base)
    def notifications(request: Request, response: Response, before: int | None = None, unread: bool = False):
        relay["check_auth"](request)
        response.headers["Cache-Control"] = "no-store"
        with connect() as db:
            rows = db.execute("""
                SELECT e.event_id,e.source,e.source_id,e.event_type,e.created_at,e.contact_id,n.read_at,n.priority
                FROM emoi_home_notifications n JOIN emoi_home_events e USING(event_id)
                WHERE e.owner='user' AND e.permission_scope='owner'
                  AND (? IS NULL OR e.event_id<?) AND (NOT ? OR n.read_at IS NULL)
                ORDER BY e.event_id DESC LIMIT 31
            """, (before, before, unread)).fetchall()
        return {"items": [dict(row) for row in rows[:30]],
                "older": rows[29]["event_id"] if len(rows) > 30 else None}

    @app.put(base + "/{event_id}/read")
    def mark_read(event_id: int, request: Request):
        relay["check_auth"](request)
        with connect() as db:
            marked = db.execute("""
                UPDATE emoi_home_notifications SET read_at=coalesce(read_at,CURRENT_TIMESTAMP)
                WHERE event_id=? AND EXISTS (SELECT 1 FROM emoi_home_events
                    WHERE event_id=? AND owner='user' AND permission_scope='owner')
                RETURNING read_at
            """, (event_id, event_id)).fetchone()
        if not marked:
            raise HTTPException(404, "没有找到这条通知")
        return {"event_id": event_id, "read_at": marked["read_at"]}
