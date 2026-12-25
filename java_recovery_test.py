"""Run real Java checks against both extracted archives in a disposable workspace."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

RELEASES = Path(__file__).resolve().parent / 'releases'


def check(root):
    for name in ('Desktop', 'Claude-Skill'):
        with ZipFile(RELEASES / f'CodeTwin-{name}.zip') as archive:
            archive.extractall(root)
    app = root / 'CodeTwin-Desktop'
    project = app / 'java-demo'
    source = project / 'Pricing.java'
    suite = project / 'PricingTest.java'
    tests = suite.read_bytes()
    base = source.read_bytes()
    faulty = base.replace(b'return 0;', b'return enabled ? 50 : 0;').replace(b'>= 500', b'> 500')
    later = faulty.replace(b'return total', b'return member || total')
    correct = later.replace(b'> 500', b'>= 500')
    names = [source.name, suite.name]
    env = dict(os.environ, CODETWIN_DESKTOP_DATA=str(root / 'sessions'),
               CODETWIN_PYTHON=sys.executable, CODETWIN_DATA_DIR=str(root / 'manual'))
    desktop = subprocess.Popen(['node', str(app / 'desktop-backend.js')], cwd=app, env=env,
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding='utf8')

    def send(op, fail=False, **fields):
        desktop.stdin.write(json.dumps(dict(op=op, id=1, **fields)) + '\n')
        desktop.stdin.flush()
        response = json.loads(desktop.stdout.readline())
        assert response['ok'] != fail, (op, response)
        return response.get('data', response.get('error'))

    try:
        state = send('start', root=str(project), names=names)
        assert state['javaTestable'] and not state['pythonOnly']
        source.write_bytes(faulty)
        send('checkpoint')
        source.write_bytes(later)
        send('checkpoint')
        assert 'approval' in send('preview', fail=True)
        failed = send('test', approved=True)
        assert failed['failed'] == ['PricingTest'], failed
        preview = send('preview', approved=True)
        assert preview['verified'] and preview['canApply'], preview
        assert 'member || total >= 500' in preview['diff']
        assert any('passed twice' in line for line in preview['log'])
        assert any('regression at #1' in line for line in preview['log'])
        assert source.read_bytes() == later
        send('apply', fail=True)
        assert source.read_bytes() == later
        applied = send('apply', approved=True)
        assert applied['runs'][-1]['status'] == 'pass'
        assert Path(applied['backup']).read_bytes() == later
        assert source.read_bytes() == correct
        send('undo', approved=True)
        assert source.read_bytes() == later and suite.read_bytes() == tests
        send('stop')
        print('Java Desktop verified the boundary twice, preserved coupon and member edits, applied and undid.')
    finally:
        desktop.stdin.close()
        desktop.wait(timeout=10)

    def skill(*args, fail=False):
        process = subprocess.run(['node', str(root / 'codetwin' / 'codetwin.js'), *args],
                                 cwd=project, capture_output=True, env=env, timeout=360)
        assert (process.returncode != 0) == fail, (args, process.stderr)
        return json.loads(process.stderr if fail else process.stdout)

    source.write_bytes(base)
    assert skill('start', *names)['javaTestable']
    source.write_bytes(faulty)
    skill('checkpoint')
    source.write_bytes(later)
    skill('recover', fail=True)
    preview = skill('recover', '--run-tests')
    assert preview['previewOnly'] and preview['checkpoint'] == 1, preview
    assert preview['tests'] == ['PricingTest'] and 'member || total >= 500' in preview['diff'][0]['after']
    assert source.read_bytes() == later
    suite.write_bytes(tests + b'// changed\n')
    assert 'Tests changed' in skill('recover', '--run-tests', fail=True)['error']
    skill('forget', '--confirm')
    print('Packaged Claude command verified the Java preview and refused modified tests.')


if __name__ == '__main__':
    with TemporaryDirectory(prefix='ct java ') as temp:
        check(Path(temp))
