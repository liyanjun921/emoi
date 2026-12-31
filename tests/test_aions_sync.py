"""Sync boundaries independent of the optional AionsHome development checkout."""
from contextlib import contextmanager
import json
import sqlite3
import unittest

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from backend import emoi_aions_sync as sync, workspace


class SyncBoundaries(unittest.TestCase):
    def setUp(self):
        self.c = sqlite3.connect(':memory:')
        self.addCleanup(self.c.close)
        self.c.row_factory = sqlite3.Row
        self.c.execute('''CREATE TABLE emoi_workspace(
            id,kind,title,content,data,author,scope,deleted,updated_at,version)''')
        sync.init(self.c)

    @contextmanager
    def db(self):
        yield self.c

    def add(self, ident, kind, data=None, deleted=0):
        self.c.execute("INSERT INTO emoi_workspace VALUES(?,?,?,?,?,?,?,?,?,?)",
                       (ident, kind, '旧标题', '相同内容', json.dumps(data or {}), 'user',
                        sync.SCOPES[kind], deleted, '2026-12-30', 1))

    def test_auth_before_read_or_apply(self):
        def reject(req):
            raise HTTPException(401)
        app = FastAPI()
        connect = sync.live.register(app, {'check_auth': reject}, lambda: None)
        sync.register(app, connect, self.db, workspace.validate, None, None)
        with TestClient(app) as client:
            for action in ('GET', 'POST'):
                self.assertEqual(client.request(action, '/emoi/aionshome/sync/memo').status_code, 401)

    def test_missing_sources_and_tombstones_never_recreated(self):
        self.add(sync.local_key('memo', 'gone'), 'memo', deleted=1)
        self.add('linked', 'memo')
        self.c.execute("INSERT INTO emoi_aions_pairs VALUES('memo','missing','linked','prior')")
        remote = [{'id': 'gone', 'content': '相同内容', 'status': 'active'}]
        plans, skipped = sync.compare('memo', remote, self.db, workspace.validate)
        self.assertEqual((plans, skipped), ([], 2))

    def test_no_contact_private_wish_or_story_leak(self):
        self.add('personal', 'wish', {'status':'active','contact_id':'private-id'})
        self.add('summary', 'journal', {'family_recap': {'id':'sensitive'}})
        remote = [{'author':'user','id':'w','visibility':'private','content':'相同内容','status':'active'}]
        self.assertFalse(sync.compare('wish', remote, self.db, workspace.validate)[0])
        self.assertFalse(sync.compare('journal', [], self.db, workspace.validate)[0])

    def test_ambiguous_stock_never_overwritten(self):
        for ident in ('a','b'):
            self.add(ident, 'ingredient', {'amount':'2','storage':'fridge','unit':'盒'})
        remote = [{'id':'k','name':'旧标题','amount':'5','storage':'fridge','unit':'盒'}]
        self.assertFalse(sync.compare('ingredient', remote, self.db, workspace.validate)[0])

    def test_existing_snapshot_conflict_and_match(self):
        self.add(sync.local_key('memo', 'old'), 'memo')
        remote = [{'id': 'old', 'content': '改动', 'status': 'completed'}]
        compare = lambda: sync.compare('memo', remote, self.db, workspace.validate)[0][0][0]
        previous = compare()
        self.assertEqual(previous['state'], 'conflict')
        remote[0].update(content='相同内容',status='active')
        updated = compare()
        self.assertEqual(updated['state'], 'link')
        self.assertNotEqual(updated['token'], previous['token'])
