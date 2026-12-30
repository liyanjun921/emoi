import unittest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from backend.emoi_cinema_native import register_native
from backend.emoi_aionshome import DESTINATIONS


class NativeMount(unittest.TestCase):
    def test_cinema_session(self):
        app = FastAPI()
        api = FastAPI()
        app.mount('/relay', api)
        def owner(request):
            if request.headers.get('authorization') != 'Bearer owner':
                raise HTTPException(401)
        register_native(api,owner,'http://127.0.0.1:4182')
        with TestClient(app,base_url='https://testserver') as c:
            native='/relay/emoi/cinema/native/'
            session=native[:-1]+'-session'
            self.assertEqual(c.post(session).status_code,401)
            self.assertEqual(c.get(native).status_code,401)
            r=c.post(session,headers={'authorization':'Bearer owner'})
            self.assertEqual(r.json()['path'],native)
            self.assertIn('HttpOnly',r.headers['set-cookie'])
            self.assertIn('Secure',r.headers['set-cookie'])
            self.assertEqual(c.post(native+'api/rooms/open').status_code,403)
            self.assertEqual(c.get(native,headers={'sec-fetch-site':'cross-site'}).status_code,403)
            self.assertEqual(c.get(native+'api/watch-bridge/chat/transport').status_code,404)
            self.assertEqual(c.post(native+'_close',headers={'X-Emoi-Native':'1'}).status_code,204)
            self.assertEqual(c.get(native).status_code,401)

    def test_native_destinations(self):
        self.assertTrue({'/image-studio','/undercover','/toys/ankni','/toys/sosexy','/toys/svakom','/kitchen','/family-dynamics','/xhs-lite-logs'} <= DESTINATIONS)
