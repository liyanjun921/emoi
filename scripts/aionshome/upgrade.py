"""Upgrade the existing dedicated AionsHome, preserving volumes and bridge.
Run in a private release directory with verified Émoi sources and aion.tgz.
"""
import fcntl,hashlib,json,os,secrets,shutil,sqlite3,subprocess as sp,sys,tarfile,tempfile,time
from pathlib import Path
from contextlib import closing
os.umask(0o077)
lock=open('.native.lock','a')
fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
revision='53c090292ddd27316c687c52877defddfcc94ac6'
home=Path.cwd()
source=home/'source'
base=home/'aions'
state=home/'aions-prepared.json'
deploy=home/'aions-release.json'
previous=home/'aions-rollback.json'
backup=home/'aions-backup'
mode,container=sys.argv[1:]

def run(*args,**kwargs):
    return sp.check_output(args,text=True,**kwargs).strip()
def inspect(name):return json.loads(run('docker','inspect',name))[0]
def require(ok,why):
    if not ok:raise RuntimeError(why)

orig=inspect(container)
cfg=orig['Config']
labels=cfg['Labels']
prefix='com.docker.compose.project.'
require(labels['com.docker.compose.service']=='native' and orig['State']['Health']['Status']=='healthy' and cfg['User']=='aion','Expected live native instance')
paths={m['Destination']:Path(m['Source']) for m in orig['Mounts'] if m['Type']=='volume'}
target='/opt/aionshome/aion-chat/data'
require(set(paths)=={target,'/opt/aionshome/Connor-Codex/uploads','/opt/aionshome/public/wallpaper','/home/aion'},'Review volumes')
env=dict(v.split('=',1) for v in cfg['Env'])
keyfile=next(m['Source'] for m in orig['Mounts'] if m['Destination']=='/run/emoi-aions.key' and not m['RW'])
os.environ.update(AIONS_EMOI_ORIGIN=env['AIONS_EMOI_ORIGIN'],AIONS_PUBLIC_ORIGIN=env['AIONS_PUBLIC_ORIGIN'],AIONS_KEY_FILE=keyfile)
project=labels[prefix[:-1]]
compose=['docker','compose','--project-directory',labels[prefix+'working_dir'],'-p',project]
for f in labels[prefix+'config_files'].split(','):compose+=['-f',f]
conf=json.loads(run(*compose,'config','--format','json'))
service=conf['services']['native']
require(not service.get('ports') and {conf['networks'][n]['name'] for n in service['networks']}==set(orig['NetworkSettings']['Networks']),'Network drift')
require({v['target']:conf['volumes'][v['source']]['name'] for v in service['volumes'] if v['type']=='volume'}=={d:p.parent.name for d,p in paths.items()},'Volume drift')
require(all(env[k]==v for k,v in service['environment'].items()),'Environment drift')
def check_db(folder):
    count=0
    for db in folder.rglob('*'):
        if db.is_file() and db.suffix in ('.db','.sqlite','.sqlite3'):
            with closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)) as c:
                require(c.execute('pragma quick_check').fetchone()==('ok',),'Native DB check failed')
                count+=1
    require(count,'Native DB not found')
    print('Databases healthy',count)

probe="""
import json,urllib.request as u
r=json.load(u.urlopen('http://127.0.0.1:8080/__emoi/health',timeout=4))
assert r['ok']
print(r['revision'])
"""
def wait(c,live=False):
    for _ in range(42):
        if not inspect(c)['State']['Running']:break
        if not live or inspect(c)['State']['Health']['Status']=='healthy':
            try:
                if run('docker','exec',c,'python','-c',probe,stderr=sp.DEVNULL)==revision:return
            except sp.CalledProcessError:pass
        time.sleep(2)
    raise RuntimeError('Native startup failed')

test_pages="""
import os,json,httpx
from pathlib import Path
from emoi_aionshome import signed, CAPABILITIES
url=os.environ['AIONS_PUBLIC_ORIGIN']
key=bytes.fromhex(Path(os.environ['AIONS_BRIDGE_KEY']).read_text().strip())
with httpx.Client(base_url='http://127.0.0.1:8080',headers={'Host':url[8:]},timeout=12) as c:
    assert c.get('/chat').status_code==401
    r=c.post('/__emoi/session',data={'ticket':signed(key,'embed-ticket',url,45,'/kitchen')},headers={'Origin':os.environ['AIONS_EMOI_ORIGIN']})
    assert r.status_code==200
    cookie=r.headers['set-cookie'].split(';')[0]
    paths=[p for g in CAPABILITIES.values() for p in g]+['/']
    for p in paths:
        res=c.get(p,headers={'cookie':cookie})
        if res.status_code==307 and res.headers.get('location')=='/lounge-board':continue
        if res.status_code!=200 or 'text/html' not in res.headers.get('content-type',''):
            raise RuntimeError('Unavailable '+p+' '+str(res.status_code))
    print('Native HTML, authentication and redirects checked',len(paths))
"""
if mode=='prepare':
    require(not backup.exists() and not state.exists(),'Already prepared')
    with open('aion.tgz','rb') as f:
        digest=hashlib.sha256()
        for part in iter(lambda:f.read(1048576),b''):digest.update(part)
    require(digest.hexdigest()=='da878ae534b727da17ba87d08587e2025e2d08130b0b5d9ed5227f70c6ee8431','Native digest mismatch')
    print('Original downloaded source verified')
    base.mkdir(exist_ok=True)
    with tarfile.open('aion.tgz') as archive:
        for member in archive:
            parts=Path(member.name).parts[1:]
            if not member.isfile() or not parts or parts[0] not in {'LICENSE','public','aion-chat','AionsHome-Visitor-Lounge','Connor-Codex','Connor-BrowserTool','AionPet'}:continue
            out=base/'tree'/Path(*parts)
            require(out.resolve().is_relative_to(base/'tree'),'Invalid path')
            out.parent.mkdir(parents=True,exist_ok=True)
            out.write_bytes(archive.extractfile(member).read())
    for file in ['gateway.py','export_snapshot.py','fused.js','fused.css','fuse_pages.py']:
        shutil.copy(source/'scripts/aionshome'/file,base)
    shutil.copy(source/'backend/emoi_aionshome.py',base)
    shutil.copy(source/'web/assets/emoi-white-lilies.webp',base)
    tag='emoi-native:v100-'+secrets.token_hex(5)
    old=tag+'-previous'
    run('docker','tag',orig['Image'],old)
    for overlay,image in [(deploy,tag),(previous,old)]:
        overlay.write_text(json.dumps({'services':{'native':{'image':image}}}))
    (base/'Dockerfile').write_text('FROM '+old+"""
USER root
COPY --chown=aion:aion tree/ /opt/aionshome/
COPY gateway.py export_snapshot.py emoi_aionshome.py fuse_pages.py /opt/emoi-bridge/
COPY fused.js fused.css emoi-white-lilies.webp /opt/aionshome/aion-chat/static/
RUN cp /opt/aionshome/aion-chat/static/emoi-white-lilies.webp /opt/aionshome/aion-chat/static/emoi-lilies.webp && python /opt/emoi-bridge/fuse_pages.py /opt/aionshome/aion-chat/static
USER aion
""")
    sp.run(['docker','build','--pull=false','--network=none','-t',tag,str(base)],check=True)
    with tempfile.TemporaryDirectory(dir=home) as tmp:
        folder=Path(tmp)
        (folder/'key').write_text(secrets.token_hex(32))
        (folder/'key').chmod(0o444)
        args=['docker','run','-d','--init','--network','none','--memory','950m','-e','AIONS_EMOI_ORIGIN','-e','AIONS_PUBLIC_ORIGIN','-e','AIONS_BRIDGE_KEY=/run/emoi-aions.key','-v',tmp+'/key:/run/emoi-aions.key:ro']
        # Snapshot the dedicated data on disk. Test with no external connectivity.
        check_db(paths[target])
        for i,(dst,src) in enumerate(paths.items()):
            clone=folder/str(i)
            run('cp','-a',str(src),str(clone))
            args+=['-v',str(clone)+':'+dst]
        test=run(*args,tag)
        try:
            wait(test)
            print(run('docker','exec',test,'python','-c',test_pages))
        except Exception:
            (home/'aions-rehearsal.log').write_text(run('docker','logs','--tail','60',test,stderr=sp.STDOUT))
            raise
        finally:run('docker','rm','-f',test)
    state.write_text(json.dumps([orig['Id'],tag,inspect(tag)['Id'],old]))
    print('PREPARED native runtime')
elif mode=='apply':
    ident,tag,image,old=json.loads(state.read_text())
    require(ident==orig['Id'] and inspect(tag)['Id']==image and inspect(old)['Id']==orig['Image'] and not backup.exists(),'State changed')
    def up(file):run(*compose,'-f',str(file),'up','-d','--no-build','--pull','never','--no-deps','--force-recreate','native')
    backup.mkdir()
    try:
        run('docker','stop','-t','40',container)
        for dst,src in paths.items():run('cp','-a',str(src),str(backup/dst.strip('/').replace('/','_')))
        check_db(backup/target.strip('/').replace('/','_'))
        print('All four volume backups ready')
        up(deploy)
        wait(container,True)
        require(inspect(container)['Image']==image,'Unexpected image')
        check_db(paths[target])
    except BaseException:
        print('Restore original image, retaining native backup')
        up(previous)
        raise
    print('LIVE original AionsHome',revision)
else:raise ValueError('Expected prepare or apply')
