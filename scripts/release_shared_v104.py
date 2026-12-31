"""Upgrade an existing light shared-cinema Compose service. Run from a fresh,
private directory containing source/. Use prepare, then apply with the same
container name. Keep this directory with the existing Compose overlays.
"""
import fcntl
import json
import os
from pathlib import Path
import secrets
import sqlite3
import subprocess as sp
import sys
import tempfile
import time

os.umask(0o077)
here = Path.cwd()
source = here / 'source'
mode, container = sys.argv[1:]
if mode not in ('prepare', 'apply') or Path(__file__).resolve() != source / 'scripts/release_shared_v104.py':
    raise SystemExit('Run from release directory: python3 source/scripts/release_shared_v104.py prepare|apply CONTAINER')
lock = open('.release.lock', 'a')
fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)


def run(*args, **kwargs):
    return sp.check_output(args, text=True, **kwargs).strip()


def inspect(name):
    return json.loads(run('docker', 'inspect', name))[0]


def require(ok, msg):
    if not ok:
        raise RuntimeError(msg)


original = inspect(container)
config = original['Config']
labels = config['Labels']
prefix = 'com.docker.compose.'
project = labels[prefix+'project']
workdir = labels[prefix+'project.working_dir']
files = labels[prefix+'project.config_files'].split(',')
old = original['Image']
require(labels[prefix+'service'] == 'emoi' and original['State']['Health']['Status'] == 'healthy', 'Expected healthy emoi service')
require(len(original['Mounts']) == 1, 'Unexpected mounts')
mount = original['Mounts'][0]
require(mount['Type'] == 'volume' and mount['Destination'] == '/data', 'Expected data volume')
data = Path(mount['Source'])
require((data/'emoi.db').is_file(), 'Live database missing')
compose = ['docker', 'compose', '--project-directory', workdir, '-p', project]
for path in files:
    compose.extend(['-f', path])
cfg = json.loads(run(*compose, 'config', '--format', 'json'))
service = cfg['services']['emoi']
require(inspect(service['image'])['Id'] == old, 'Image drift')
env = dict(item.split('=', 1) for item in config['Env'])
effective = {**dict(x.split('=', 1) for x in inspect(old)['Config']['Env']), **service['environment']}
require(env == effective and env.get('RELAY_DB') == '/data/emoi.db', 'Environment drift')
require(cfg['volumes']['emoi_data']['name'] == mount['Name'], 'Volume drift')
require({cfg['networks'][n]['name'] for n in service['networks']} == set(original['NetworkSettings']['Networks']), 'Network drift')
ports = original['HostConfig']['PortBindings']['8080/tcp']
require(len(ports) == len(service['ports']) == 1 and ports[0]['HostIp'] == service['ports'][0]['host_ip'] == '127.0.0.1'
        and str(service['ports'][0]['published']) == ports[0]['HostPort'], 'Port drift')
print('Existing image, database, environment, networks and port verified')
up = ['up','-d','--no-build','--pull','never','--no-deps','--force-recreate','emoi']
overlay = here / 'release.json'
state = here / 'prepared.json'
backup = here / 'backup'
probe = """
import json, os, urllib.request as u, urllib.error
def get(path, auth=False):
    req=u.Request('http://127.0.0.1:8080'+path)
    if auth: req.add_header('Authorization','Bearer '+os.environ['RELAY_SECRET'])
    with u.urlopen(req, timeout=5) as r: return r.read()
assert json.loads(get('/readyz'))['ok']
assert json.loads(get('/relay/emoi/cinema/status',True))['connected']
assert b'emoi-v104-aions-sync' in get('/sw.js')
for device in ('ankni','sosexy','svakom'):
    assert b'<html' in get('/aionshome/toy-'+device+'.html').lower()
path='/relay/emoi/reality/devices'
try: get(path)
except urllib.error.HTTPError as exc: assert exc.code==401
else: raise RuntimeError('Missing auth')
json.loads(get(path,True))
json.loads(get('/relay/emoi/cinema/access-tokens',True))
assert 'policy' in json.loads(get('/relay/app/loop/usage',True))
assert b'EmoiUsage' in get('/emoi-usage.js')
assert b'EmoiUsage' in get('/emoi-imessage.js')
assert b'ep-fast' in get('/emoi-phone.js')
assert b'ep-native' in get('/emoi-aionshome.js')
assert b'livePanel' in get('/emoi-aionshome.js')
assert b'function openSync' in get('/emoi-aionshome.js')
assert b'EmoiAionsCatalog' in get('/aionshome/catalog.js')
assert b'native-session' in get('/cinema.js')
assert b'drawPartner' in get('/cinema.js')
assert b'/site-link' in get('/cinema.js')
assert 'enabled' in json.loads(get('/relay/emoi/cinema/site-link',True))
assert 'enabled' in json.loads(get('/relay/emoi/cinema/partner',True))
import cv2, numpy
req=u.Request('http://127.0.0.1:8080/relay/emoi/cinema/native-session',data=b'{}',headers={'Authorization':'Bearer '+os.environ['RELAY_SECRET']})
with u.urlopen(req,timeout=6) as r:
    cookie=r.headers['Set-Cookie'].split(';')[0]
    base='http://127.0.0.1:8080'+json.load(r)['path']
for suffix,match in [('',b'theme-manager'),('api/themes',b'activeThemeId'),('api/library',b'{'),('api/rooms',b'rooms'),('playback-controls.js',b'play')]:
    # theme-manager is imported by app.js; HTML references theme-switcher.css
    if not suffix:match=b'theme-switcher'
    assert match in u.urlopen(u.Request(base+suffix,headers={'Cookie':cookie}),timeout=6).read()
try: get('/relay/emoi/cinema/native/api/media')
except urllib.error.HTTPError as exc:assert exc.code==401
else:raise RuntimeError('No owner session required')
"""


def wait(name, upgraded=True, health=False):
    for _ in range(50):
        try:
            if health and inspect(name)['State']['Health']['Status'] != 'healthy':
                time.sleep(2)
                continue
            run('docker','exec',name,'python','-c',probe if upgraded else probe.split('assert b')[0],stderr=sp.DEVNULL,timeout=16)
            return
        except (sp.CalledProcessError, sp.TimeoutExpired):
            time.sleep(2)
    raise RuntimeError('Service verification failed')


def counts(folder):
    db = sqlite3.connect((folder/'emoi.db').as_uri()+'?mode=ro', uri=True, timeout=15)
    try:
        require(db.execute('pragma quick_check').fetchall() == [('ok',)], 'SQLite integrity failure')
        names = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        return {k:db.execute('SELECT count(*) FROM '+k).fetchone()[0]
                for k in ('messages','emoi_v2_contacts','emoi_v2_conversations','emoi_v2_messages','emoi_workspace') if k in names}
    finally:
        db.close()


def compare(before, directory):
    after = counts(directory)
    require(all(after.get(k,-1) >= v for k,v in before.items()), 'Data counts changed unexpectedly')
    print('SQLite integrity and record counts verified for', len(before), 'tables')


if mode == 'prepare':
    require(not backup.exists() and not state.exists(), 'Use fresh release directory')
    run('docker','exec',container,'grep','-q','fork_commit=3b5f49e9fd0f3021b08777a952ca7a57728594bd','/app/backend/vendor/open_watch_cinema/SOURCE_COMMIT')
    run('docker','exec',container,'grep','-q','emoiAutoFollow','/app/backend/vendor/open_watch_cinema/server.mjs')
    tag = 'emoi-v104:'+secrets.token_hex(6)
    rollback = 'emoi-v104:previous-'+tag.split(':')[1]
    run('docker','tag',old,rollback)
    (here/'rollback.json').write_text(json.dumps({'services':{'emoi':{'image':rollback}}}))
    overlay.write_text(json.dumps({'services':{'emoi':{'image':tag}}}))
    build = source/'Dockerfile.upgrade'
    build.write_text('FROM '+rollback+'\nWORKDIR /app\nCOPY backend backend\nCOPY examples examples\nCOPY web web\nCOPY scripts scripts\nCOPY docs docs\nCOPY LICENSE NOTICE README.md ./\nRUN python -c "import cryptography;from cryptography.fernet import Fernet;print(cryptography.__version__)"\n')
    # Only the checked upstream and shared fork overlay enter this image.
    ignore = source / '.dockerignore'
    previous = ignore.read_bytes()
    exclusions = previous + b'\nbackend/vendor/open_watch_cinema\n'
    (source/'Dockerfile.upgrade.dockerignore').write_bytes(exclusions)
    try:
        ignore.write_bytes(exclusions)
        sp.run(['docker','build','--network=none','--pull=false','-f',str(build),'-t',tag,str(source)],check=True)
    finally:
        ignore.write_bytes(previous)
    run('docker','run','--rm','--network','none','--entrypoint','grep',tag,
        '-q','fork_commit=3b5f49e9fd0f3021b08777a952ca7a57728594bd','/app/backend/vendor/open_watch_cinema/SOURCE_COMMIT')
    run('docker','run','--rm','--network','none','--entrypoint','grep',tag,
        '-q','upstream_commit=4640e60c59bb4ee1fb765354c80e1f5214974ec0','/app/backend/vendor/open_watch_cinema/SOURCE_COMMIT')
    print('Built candidate',tag)
    with tempfile.TemporaryDirectory(dir=here) as temp:
        folder = Path(temp)
        src = sqlite3.connect((data/'emoi.db').as_uri()+'?mode=ro',uri=True)
        dst = sqlite3.connect(folder/'emoi.db')
        src.backup(dst)
        dst.close()
        src.close()
        before = counts(folder)
        test = run('docker','run','-d','--network','none','--memory','768m','--init','-v',temp+':/data',
                   '-e','RELAY_SECRET','-e','RELAY_DEFAULT_BRAIN=loop',tag,env={**os.environ,'RELAY_SECRET':secrets.token_hex(32)})
        try:
            wait(test)
            run('docker','exec',test,'grep','-q','fork_commit=3b5f49e9fd0f3021b08777a952ca7a57728594bd','/app/backend/vendor/open_watch_cinema/SOURCE_COMMIT')
            compare(before,folder)
        except Exception:
            (here/'rehearsal.log').write_text(run('docker','logs','--tail','80',test,stderr=sp.STDOUT))
            raise
        finally:
            run('docker','rm','-f',test)
    state.write_text(json.dumps([original['Id'],tag,inspect(tag)['Id'],files]))
    print('PREPARED isolated rehearsal passed')
else:
    prev, tag, image, previous_files = json.loads(state.read_text())
    require(original['Id'] == prev and image == inspect(tag)['Id'] and files == previous_files, 'Deployment changed')
    require(json.loads(overlay.read_text()) == {'services':{'emoi':{'image':tag}}}, 'Unexpected overlay change')
    require(not backup.exists(), 'Backup already exists')
    before = counts(data)
    backup.mkdir()
    print('Stopping only emoi for consistent volume backup')
    try:
        run('docker','stop','-t','40',container)
        run('cp','-a',str(data)+'/.',str(backup))
        compare(before,backup)
        print('Cold backup verified')
        run(*compose,'-f',str(overlay),*up)
        require(inspect(container)['Image'] == image, 'Wrong image')
        wait(container,health=True)
        compare(before,data)
        require(inspect(container)['Mounts'][0]['Name'] == mount['Name'], 'Unexpected volume')
    except BaseException:
        print('Rolling back to previous image on original volume. Cold backup retained separately.')
        run(*compose,'-f',str(here/'rollback.json'),*up)
        wait(container,upgraded=False,health=True)
        print('ROLLBACK healthy')
        raise
    print('LIVE healthy, cinema connected, authentication and controls verified')
