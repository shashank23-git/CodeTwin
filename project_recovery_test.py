"""Run a real React regression through both portable archives in a test npm project."""
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from zipfile import ZipFile


def check(tmp, project, case):
    app = tmp / 'CodeTwin-Desktop'
    sample = app / 'react-demo'
    for name in ('src', 'tests'):
        shutil.copytree(sample / name, case / name)
    source = case / 'src/checkout/Delivery.tsx'
    test = case / 'tests/delivery.spec.tsx'
    names = [p.relative_to(project).as_posix() for p in (source, test)]
    tests = test.read_bytes()
    base = source.read_bytes()
    faulty = base.replace(b'return 0;', b'return enabled ? 50 : 0;').replace(b'>= 500', b'> 500')
    later = faulty.replace(b'fee = total', b'fee = member || total')
    correct = later.replace(b'> 500', b'>= 500')
    env = dict(os.environ, CODETWIN_DESKTOP_DATA=str(tmp / 'sessions'), CODETWIN_DATA_DIR=str(tmp / 'cli'))
    desktop = subprocess.Popen(['node', str(app / 'desktop-backend.js')], cwd=app, env=env,
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding='utf8')

    def send(op, fail=False, **args):
        desktop.stdin.write(json.dumps(dict(id=1, op=op, **args)) + '\n')
        desktop.stdin.flush()
        result = json.loads(desktop.stdout.readline())
        assert result['ok'] != fail, (op, result)
        return result.get('data', result.get('error'))

    try:
        listing = send('list', root=str(project))
        assert set(listing['runners']) == {'auto', 'jest', 'vitest'}, listing['runners']
        assert set(names).issubset(listing['files'])
        assert not any(n.startswith('node_modules/') for n in listing['files'])
        state = send('start', root=str(project), names=names, runner='jest')
        assert state['runner'] == 'jest' and state['nodeTestable']
        source.write_bytes(faulty)
        send('checkpoint')
        source.write_bytes(later)
        send('checkpoint')
        assert 'approval' in send('test', fail=True)
        r = send('test', approved=True)
        assert len(r['failed']) == 1 and 'free delivery starts at 500' in r['failed'][0], r
        preview = send('preview', approved=True)
        assert preview['verified'] and preview['canApply'] and len(preview['tests']) == 3, preview
        assert 'member || total >= 500' in preview['diff']
        assert source.read_bytes() == later
        applied = send('apply', approved=True)
        assert applied['runs'][-1]['status'] == 'pass'
        assert source.read_bytes() == correct and test.read_bytes() == tests
        assert Path(applied['backup']).read_bytes() == later
        send('undo', approved=True)
        assert source.read_bytes() == later
        send('stop')
        saved = send('open', root=str(project), start=state['start'])
        assert saved['runner'] == 'jest' and saved['state'] == 'stopped'
        print('Desktop Jest verified the rendered price twice, applied the fix and undid it.')
    finally:
        desktop.stdin.close()
        desktop.wait(timeout=15)

    def skill(*args, fail=False):
        result = subprocess.run(['node', str(tmp / 'codetwin/codetwin.js'), *args],
                                cwd=project, capture_output=True, timeout=360, env=env)
        assert (result.returncode != 0) == fail, (args, result.stderr)
        return json.loads(result.stderr if fail else result.stdout)

    source.write_bytes(base)
    assert skill('start', '--runner', 'vitest', *names)['runner'] == 'vitest'
    source.write_bytes(faulty)
    review = skill('review', names[0] + ':coupon')
    assert any('Delivery' in line and 'Outside scope' in line for line in review['lines'])
    skill('checkpoint')
    source.write_bytes(later)
    skill('recover', fail=True)
    preview = skill('recover', '--run-tests')
    assert preview['previewOnly'] and preview['checkpoint'] == 1, preview
    assert len(preview['tests']) == 3 and 'member || total >= 500' in preview['diff'][0]['after']
    assert source.read_bytes() == later
    test.write_bytes(tests + b'// test changed\n')
    assert 'Tests changed' in skill('recover', '--run-tests', fail=True)['error']
    skill('forget', '--confirm')
    print('Portable Vitest recovery preserved subsequent work, kept the source intact and rejected changed tests.')


if __name__ == '__main__':
    project = Path(os.environ['CODETWIN_TEST_PROJECT']).resolve(strict=True)
    with TemporaryDirectory(prefix='ct-archives-') as tmp, TemporaryDirectory(prefix='case-',dir=project) as case:
        for name in ('Desktop','Claude-Skill'):
            with ZipFile(Path(__file__).resolve().parent / 'releases' / f'CodeTwin-{name}.zip') as package:
                package.extractall(tmp)
        check(Path(tmp),project,Path(case))
