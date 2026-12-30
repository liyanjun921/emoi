"""Identity assertions from the private Site never carry Émoi admin authority."""
import base64
import tempfile
import time
import unittest

import jwt
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.emoi_cinema import register, SITE
from backend.emoi_cinema_site import AUD


class SiteAccess(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        app=FastAPI()
        register(app,{'DB_PATH':self.tmp.name+'/test.db','SECRET':'local-owner'})
        self.api=TestClient(app)
        self.owner={'Authorization':'Bearer local-owner'}
        self.key=ec.generate_private_key(ec.SECP256R1())
        self.public=base64.b64encode(self.key.public_key().public_bytes(Encoding.DER,PublicFormat.SubjectPublicKeyInfo)).decode()
        self.settings='/emoi/cinema/site-link'
        self.tickets='/emoi/cinema/resource-tickets'
        self.content={'path':'media/'+'a'*24+'/stream'}
        self.assertTrue(self.api.post(self.settings,headers=self.owner,json=dict(enabled=True,public_key=self.public)).json()['enabled'])

    def headers(self,key=None,origin=SITE,**patch):
        now=int(time.time())
        claims=dict(iss=SITE,aud=AUD,sub='one',iat=now,exp=now+300)
        claims.update(patch)
        return {'Origin':origin,'Authorization':'Bearer '+jwt.encode(claims,key or self.key,algorithm='ES256')}

    def test_site_is_cinema_only(self):
        for sub in ('one','two'):
            headers=self.headers(sub=sub)
            self.assertEqual(self.api.post(self.tickets,headers=headers,json=self.content).status_code,200)
            for path in [self.settings,'/emoi/cinema/access-tokens','/emoi/cinema/api/mcp-connection-info']:
                self.assertIn(self.api.get(path,headers=headers).status_code,(401,403))
            self.assertEqual(self.api.post('/emoi/cinema/api/viewing-settings',headers=headers,json={}).status_code,403)
        self.assertIn(self.api.post(self.settings,headers={**self.owner,'Origin':SITE},json={'enabled':False}).status_code,(401,403))

    def test_wrong_source_or_signature(self):
        for headers in [self.headers(origin='https://elsewhere.invalid'),self.headers(iss='elsewhere'),
                        self.headers(aud='elsewhere'),self.headers(exp=int(time.time())+600),
                        self.headers(iat=1,exp=200),self.headers(key=ec.generate_private_key(ec.SECP256R1()))]:
            self.assertIn(self.api.post(self.tickets,headers=headers,json=self.content).status_code,(401,403))

    def test_pause_revokes_playback_and_preserves_owner(self):
        headers=self.headers()
        url=self.api.post(self.tickets,headers=headers,json=self.content).json()['url'].removeprefix('/relay')
        for enabled in (False,True):
            self.assertEqual(self.api.post(self.settings,headers=self.owner,json=dict(enabled=enabled)).json()['enabled'],enabled)
            self.assertEqual(self.api.get(url,headers=headers).status_code,403)
            self.assertEqual(self.api.post(self.tickets,headers=headers,json=self.content).status_code,200 if enabled else 403)
            self.assertEqual(self.api.post(self.tickets,headers=self.owner,json=self.content).status_code,200)
