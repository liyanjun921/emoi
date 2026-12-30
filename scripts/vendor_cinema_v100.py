"""Copy original Open Watch Cinema with the fork's message nonce support."""
import hashlib
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

UPSTREAM='4640e60c59bb4ee1fb765354c80e1f5214974ec0'
FORK='3b5f49e9fd0f3021b08777a952ca7a57728594bd'
SOURCES=[
    ('wynsyl1014',UPSTREAM,'dd08bd826310a366439f6680cb796e185e685f11784bfbd3160b415175f176b1'),
    ('liyanjun921',FORK,'f4b750b3d8586eb17161a280cc52132020ed34ac5f22a09e660e78fd628f1959')
]


def automatic_audio_fallback(server):
    """Allow one automatic job to proceed visually if the optional audio engine is absent."""
    text=server.read_text()
    for match, replacement in [
        ('profile, { upgrading = false } = {})', 'profile, { upgrading = false, automatic = false } = {})'),
        ('if (upgrading && !settings.configured) return { ...settings, includeAudio: false };',
         'if (automatic || (upgrading && !settings.configured)) return { ...settings, includeAudio: false };'),
        ('body.storyboardProfile, { upgrading });', 'body.storyboardProfile, { upgrading, automatic: body.emoiAutoFollow === true });')
    ]:
        if text.count(match)!=1:
            raise ValueError('Upstream automatic preparation route changed')
        text=text.replace(match,replacement)
    server.write_text(text)


def vendor(out, cache=None):
    with tempfile.TemporaryDirectory() as work:
        roots=[]
        for name,rev,digest in SOURCES:
            archive=Path(cache or work)/(name+'.tgz')
            if not archive.exists():
                subprocess.run(['curl','--max-time','150','--retry','2','-fsSL',
                    'https://codeload.github.com/'+name+'/open-watch-cinema/tar.gz/'+rev,'-o',str(archive)],check=True)
            if hashlib.sha256(archive.read_bytes()).hexdigest()!=digest:
                raise RuntimeError('Cinema release digest mismatch')
            root=Path(work)/name
            with tarfile.open(archive) as tar:
                for member in tar:
                    if not member.isfile(): continue
                    target=root/Path(*Path(member.name).parts[1:])
                    if not target.resolve().is_relative_to(root): raise ValueError('Invalid archive path')
                    target.parent.mkdir(parents=True,exist_ok=True)
                    target.write_bytes(tar.extractfile(member).read())
            roots.append(root)
        upstream,fork=roots
        # At the two locked revisions database.mjs differs only by nonce support.
        for rel in ['src/storage/database.mjs','tests/storage/message-nonce.test.mjs']:
            shutil.copyfile(fork/rel,upstream/rel)
        server=upstream/'server.mjs'
        ref=(fork/'server.mjs').read_text()
        start=ref.index('      nonce: body.nonce || null')
        prefix=ref[start-88:start]
        base=prefix.rstrip().removesuffix(',')+'\n'
        text=server.read_text()
        if text.count(base)!=1: raise ValueError('Upstream message route changed')
        server.write_text(text.replace(base,prefix+'      nonce: body.nonce || null\n'))
        automatic_audio_fallback(server)
        (upstream/'SOURCE_COMMIT').write_text('upstream_commit='+UPSTREAM+'\nfork_commit='+FORK+'\n')
        shutil.copytree(upstream,out)


if __name__=='__main__':
    import sys
    vendor(Path(sys.argv[1]),sys.argv[2] if len(sys.argv)>2 else None)
