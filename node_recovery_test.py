"""Exercise both portable packages on plain JavaScript and erasable TypeScript."""
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile


def check(folder, ext):
    app = folder / 'CodeTwin-Desktop'
    project = app / (ext + '-demo')
    source = project / ('pricing.' + ext)
    suite = project / ('pricing.test.' + ext)
    names = [source.name, suite.name]
    tests = suite.read_bytes()
    original = source.read_bytes()
    faulty = original.replace(b'return 0;', b'return enabled ? 50 : 0;').replace(b'>= 500', b'> 500')
    live = faulty.replace(b'return total', b'return member || total')
    expected = live.replace(b'> 500', b'>= 500')
    env = dict(os.environ, CODETWIN_DESKTOP_DATA=str(folder / 'history'),
               CODETWIN_DATA_DIR=str(folder / 'cli'))
    desktop = subprocess.Popen(['node', str(app / 'desktop-backend.js')], cwd=app, env=env,
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding='utf8')

    def send(op, fail=False, **args):
        desktop.stdin.write(json.dumps(dict(id=1, op=op, **args)) + '\n')
        desktop.stdin.flush()
        response = json.loads(desktop.stdout.readline())
        assert response['ok'] != fail, (op, response)
        return response.get('data', response.get('error'))

    try:
        state = send('start', root=str(project), names=names)
        assert state['nodeTestable'] and state['nodeLanguage'] == ('JavaScript' if ext == 'js' else 'TypeScript')
        source.write_bytes(faulty)
        send('checkpoint')
        source.write_bytes(live)
        send('checkpoint')
        assert 'approval' in send('preview', fail=True)
        r = send('test', approved=True)
        assert len(r['tests']) == 4 and len(r['failed']) == 1, r
        assert 'free delivery starts at 500' in r['failed'][0]
        preview = send('preview', approved=True)
        assert preview['verified'] and preview['canApply'], preview
        assert 'member || total >= 500' in preview['diff']
        assert any('regression at #1' in entry for entry in preview['log'])
        assert any('passed twice' in entry for entry in preview['log'])
        assert 'approval' in send('apply', fail=True)
        assert source.read_bytes() == live
        applied = send('apply', approved=True)
        assert Path(applied['backup']).read_bytes() == live
        assert applied['runs'][-1]['status'] == 'pass' and applied['canUndo']
        assert source.read_bytes() == expected and suite.read_bytes() == tests
        # Independently check behavior added after the original passing baseline.
        subprocess.run(['node', '--input-type=module', '-e',
                        "import assert from 'node:assert/strict';"
                        "import {coupon,delivery} from './pricing." + ext + "';"
                        "assert.equal(coupon(true),50); assert.equal(delivery(499,true),0);"
                        "assert.equal(delivery(500,false),0);"], cwd=project, check=True, timeout=30)
        send('undo', approved=True)
        assert source.read_bytes() == live and suite.read_bytes() == tests
        send('stop')
        print(ext, 'desktop verified twice, preserved coupon and member pricing, applied and undid.')
    finally:
        desktop.stdin.close()
        desktop.wait(timeout=10)

    def skill(*args, fail=False):
        r = subprocess.run(['node', str(folder / 'codetwin' / 'codetwin.js'), *args],
                           cwd=project, capture_output=True, env=env, timeout=180)
        assert (r.returncode != 0) == fail, (args, r.stderr)
        return json.loads(r.stderr if fail else r.stdout)

    source.write_bytes(original)
    assert skill('start', *names)['nodeTestable']
    source.write_bytes(faulty)
    skill('checkpoint')
    source.write_bytes(live)
    skill('recover', fail=True)
    preview = skill('recover', '--run-tests')
    assert preview['previewOnly'] and preview['checkpoint'] == 1, preview
    assert len(preview['tests']) == 4 and 'member || total >= 500' in preview['diff'][0]['after']
    assert source.read_bytes() == live
    suite.write_bytes(tests + b'// changed\n')
    assert 'Tests changed' in skill('recover', '--run-tests', fail=True)['error']
    suite.write_bytes(tests)
    skill('forget', '--confirm')
    print(ext, 'portable command preview verified, changed tests refused.')


if __name__ == '__main__':
    with TemporaryDirectory(prefix='ct node ') as tmp:
        root = Path(tmp)
        for name in ('Desktop', 'Claude-Skill'):
            with ZipFile(Path(__file__).resolve().parent / 'releases' / f'CodeTwin-{name}.zip') as archive:
                archive.extractall(root)
        for extension in ('js', 'ts'):
            check(root, extension)
