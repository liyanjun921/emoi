"""Exercise both apps' real HTTP handlers on two disposable SQLite databases.

Run in a separate process with EMOI_AIONS_SOURCE pointing at a verified
AionsHome checkout. No model, hardware, push or external account is used.
"""
import asyncio
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

import aiosqlite
from fastapi import FastAPI
from fastapi.testclient import TestClient
import httpx

from tests import test_emoi as fixtures
from backend import emoi_aionshome, emoi_aions_live

ROOT = Path(os.environ['EMOI_AIONS_SOURCE']) / 'aion-chat'
folder = Path(fixtures.FIXTURE.name)
native_db = folder / 'native.db'
sys.path.insert(0, str(ROOT))
sys.modules.update({
    'database': SimpleNamespace(get_db=lambda: aiosqlite.connect(str(native_db))),
    'config': SimpleNamespace(SETTINGS={}, save_settings=lambda: None, DEFAULT_MODEL='',
                              DIARY_TTS_CACHE_DIR=folder, load_worldbook=dict),
    'tts': SimpleNamespace(synthesize_text_to_mp3=AsyncMock()),
    'ws': SimpleNamespace(manager=SimpleNamespace(broadcast=AsyncMock())),
    'chatroom': SimpleNamespace(get_chatroom_names=lambda: ('user', 'one', 'two')),
})
import kitchen
from routes import diary, private_memos, wishes, kitchen as kitchen_routes

native = FastAPI()
for module in (diary, private_memos, wishes, kitchen_routes):
    native.include_router(module.router)


class NativeWrites(unittest.TestCase):
    def setUp(self):
        if native_db.exists():
            native_db.unlink()
        with sqlite3.connect(native_db) as db:
            ddl = (ROOT / 'database.py').read_text()
            for table in ('private_memos', 'diary_entries'):
                db.execute(re.search(r'CREATE TABLE IF NOT EXISTS ' + table + r' \(.*?\n +\)', ddl, re.S)[0])
            for table in ('messages', 'chatroom_messages'):
                db.execute(f'CREATE TABLE {table}(id text, attachments text)')
        asyncio.run(kitchen.ensure_schema())
        fixtures.OwnerDataTests.setUp(self)
        self.addCleanup(fixtures.OwnerDataTests.tearDown, self)
        with fixtures.relay.db() as db:
            db.execute('DELETE FROM emoi_aions_pairs')
        (folder / 'aionshome.json').write_text('{"origin":"https://native.invalid"}')
        cls = httpx.AsyncClient

        async def check(request):
            assert request.headers['origin'] == 'https://native.invalid'
            assert request.headers['host'] == 'native.invalid'
            assert 'authorization' not in request.headers
            assert emoi_aionshome.verify(emoi_aionshome.key_from_relay(fixtures.relay.SECRET),
                                         request.headers['cookie'].split('=', 1)[1], 'session',
                                         'https://native.invalid')
        mock = patch.object(emoi_aions_live.httpx, 'AsyncClient',
                            lambda **kw: cls(transport=httpx.ASGITransport(app=native),
                                             event_hooks={'request': [check]}, **kw))
        mock.start()
        self.addCleanup(mock.stop)
        self.original = TestClient(native)

    def preview(self, kind):
        result = self.client.get('/emoi/aionshome/sync/' + kind)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertIn('no-store', result.headers['cache-control'])
        return result.json()

    def apply(self, kind, row, op, expected=200):
        result = self.client.post('/emoi/aionshome/sync/' + kind, json={'token': row['token'], 'action': op})
        self.assertEqual(result.status_code, expected, result.text)

    def create(self, kind, title, content, data):
        r = self.client.post('/emoi/workspace', json={'kind': kind, 'title': title, 'content': content,
                             'data': data, 'scope': 'private' if kind == 'memo' else 'shared'})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()['item']

    def test_journal_conflict(self):
        payload = {'title': '一天', 'content': '原文', 'mood': '开心'}
        r = self.original.post('/api/diaries', json=payload).json()
        self.apply('journal', self.preview('journal')['items'][0], 'pull')
        row = self.client.get('/emoi/workspace?kind=journal').json()['items'][0]
        row['content'] = '本地修改'
        self.client.patch('/emoi/workspace/' + row['id'], json=row).raise_for_status()
        old = self.preview('journal')['items'][0]
        self.assertEqual(old['state'], 'push')
        self.original.put('/api/diaries/' + r['id'], json={**payload, 'content': '原版修改'}).raise_for_status()
        self.apply('journal', old, 'push', 409)
        new = self.preview('journal')['items'][0]
        self.assertEqual(new['state'], 'conflict')
        self.apply('journal', new, 'push')
        synced = self.original.get('/api/diaries').json()['items'][0]
        self.assertEqual((synced['content'], synced['mood']), ('本地修改', '开心'))
        self.assertEqual(self.preview('journal')['matched'], 1)

    def test_memo_two_way_and_replay(self):
        self.create('memo', '保留标题', '买菜', {})
        row = self.preview('memo')['items'][0]
        self.apply('memo', row, 'push')
        self.apply('memo', row, 'push', 409)
        memo, = self.original.get('/api/private-memos').json()
        self.original.patch('/api/private-memos/' + memo['id'], json={'status': 'completed'}).raise_for_status()
        change, = self.preview('memo')['items']
        self.assertEqual(change['state'], 'pull')
        self.apply('memo', change, 'pull')
        item, = self.client.get('/emoi/workspace?kind=memo').json()['items']
        self.assertEqual((item['scope'], item['title'], item['data']['done']), ('private', '保留标题', True))
        packet = {'format': emoi_aionshome.SNAPSHOT_FORMAT, 'records': [
                  {'kind': 'memo', 'id': memo['id'], 'content': '买菜', 'title': '旧标题'}]}
        self.assertEqual(self.client.post('/emoi/aionshome/import', json=packet).json()['duplicates'], 1)

    def test_inventory(self):
        self.create('ingredient', '牛奶', '', {'amount': '2', 'storage': 'fridge', 'unit': '瓶'})
        self.apply('ingredient', self.preview('ingredient')['items'][0], 'push')
        source = self.original.get('/api/kitchen').json()['items'][0]
        self.original.post('/api/kitchen/items', json={**source, 'amount': '半'}).raise_for_status()
        change, = self.preview('ingredient')['items']
        self.apply('ingredient', change, 'pull')
        row, = self.client.get('/emoi/workspace?kind=ingredient').json()['items']
        self.assertEqual(row['data']['amount'], '半')
        self.assertEqual(self.preview('ingredient')['matched'], 1)

    def test_wish_visibility(self):
        self.original.post('/api/wishes', json={'content': '私密', 'visibility': 'private'}).raise_for_status()
        self.original.post('/api/wishes', json={'content': '他人', 'author': 'aion'}).raise_for_status()
        self.create('wish', '愿望', '看海', {'progress': 68, 'status': 'fulfilled'})
        row, = self.preview('wish')['items']
        self.apply('wish', row, 'push')
        self.assertEqual(self.preview('wish')['matched'], 1)
        wish = next(w for w in self.original.get('/api/wishes').json()['items'] if w['content'] == '看海')
        self.assertEqual(wish['status'], 'fulfilled')
        self.original.patch('/api/wishes/' + wish['id'], json={'content': '看日落'}).raise_for_status()
        self.apply('wish', self.preview('wish')['items'][0], 'pull')
        row, = self.client.get('/emoi/workspace?kind=wish').json()['items']
        self.assertEqual((row['data']['progress'], row['content']), (68, '看日落'))


if __name__ == '__main__':
    unittest.main()
