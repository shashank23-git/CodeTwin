"""Run the portable CLI from outside the CodeTwin checkout."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import pack_skill


def test_checkout_skill():
    entry = pack_skill.ROOT / '.claude' / 'skills' / 'codetwin'
    instructions = (pack_skill.SKILL / 'SKILL.md').read_text(encoding='utf8')
    assert (entry / 'SKILL.md').read_text(encoding='utf8') == instructions, (
        'Keep the Claude discovery copy of SKILL.md in sync with claude-skill/SKILL.md.')
    with TemporaryDirectory() as tmp:
        for folder in (entry, pack_skill.SKILL):
            result = subprocess.check_output(['node', str(folder / 'codetwin.js'), 'help'],
                                             cwd=tmp, timeout=15)
            assert 'checkpoint' in json.loads(result)['commands']


def test_portable_skill():
    pack_skill.main()
    with TemporaryDirectory() as tmp:
        directory = Path(tmp)
        with ZipFile(pack_skill.OUTPUT) as archive:
            assert archive.testzip() is None
            archive.extractall(directory)
        script = directory / 'codetwin' / 'codetwin.js'
        assert 'disable-model-invocation: true' in script.with_name('SKILL.md').read_text(encoding='utf8')
        project = directory / 'sample project'
        project.mkdir()
        env = dict(os.environ, CODETWIN_PYTHON=sys.executable, CODETWIN_DATA_DIR=str(directory / 'stored'))

        def invoke(*args, fail=False):
            result = subprocess.run(['node', str(script), *args], cwd=project, env=env,
                                    capture_output=True, timeout=90)
            assert (result.returncode != 0) == fail, (args, result.stdout, result.stderr)
            return json.loads(result.stderr if fail else result.stdout)

        files = json.loads((script.parent / 'runtime' / 'fixture.json').read_bytes())
        for name, source in files.items():
            (project / name).write_bytes(source.encode())
        invoke('start', '../outside.py', fail=True)
        invoke('start', '.env', fail=True)
        invoke('start', *files)
        invoke('start', *files, fail=True)
        pricing = project / 'pricing.py'
        v1 = files['pricing.py'].replace('return 0\n','return 50 if coupon else 0\n').replace('>= 500','> 500')
        pricing.write_bytes(v1.encode())
        review = invoke('review', 'pricing.py:coupon_discount')
        assert any('Outside scope' in line and 'delivery_fee' in line for line in review['lines'])
        assert len(invoke('status')['checkpoints']) == 1
        assert len(invoke('checkpoint')['checkpoints']) == 2
        assert len(invoke('checkpoint')['checkpoints']) == 2
        v2 = v1.replace('subtotal >','member or subtotal >')
        pricing.write_bytes(v2.encode())
        invoke('recover', fail=True)
        preview = invoke('recover','--run-tests')
        assert preview['previewOnly'] and len(preview['tests']) == 3
        assert 'member or subtotal >= 500' in preview['diff'][0]['after']
        assert pricing.read_bytes() == v2.encode()
        assert len(invoke('status')['checkpoints']) == 2
        (project / 'test_checkout.py').write_bytes(b'# changed\n')
        assert 'Tests changed' in invoke('recover','--run-tests',fail=True)['error']
        invoke('forget',fail=True)
        invoke('forget','--confirm')
        invoke('status',fail=True)
        assert pricing.read_bytes() == v2.encode()
        assert not list((directory/'stored').glob('*.json'))
        print('Portable skill passed: scope, snapshots, approvals, replay, unchanged files and deletion.')

        # A mixed recording supports static review. Even approved recovery must
        # stop before invoking a Python test from this project.
        marker = directory / 'test-was-executed'
        mixed = {
            'Pricing.java': ('class Pricing {\n'
                             '    int coupon(int n) { return 50; }\n'
                             '    int delivery(int n) { return n >= 500 ? 0 : 40; }\n}\n'),
            'price-helper.js': 'export function fee(total) { return total; }\n',
            'app.test.ts': 'const result: number = fee(500);\n',
            'tax.py': 'def tax(total):\n    return total * 0.1\n',
            'test_probe.py': f'from pathlib import Path\nPath({str(marker)!r}).touch()\n',
        }
        for name, source in mixed.items():
            (project / name).write_bytes(source.encode())
        assert set(invoke('start', *mixed)['files']) == set(mixed)
        invoke('review', '../Pricing.java:coupon', fail=True)
        (project / 'Pricing.java').write_bytes(mixed['Pricing.java'].replace('>=', '>').encode())
        review = invoke('review', 'Pricing.java:coupon')
        assert any('Outside scope' in line and 'Pricing.java:delivery' in line for line in review['lines'])
        assert invoke('checkpoint')['checkpoints'][-1]['changed'] == ['Pricing.java']
        (project / 'tax.py').write_bytes(mixed['tax.py'].replace('0.1', '0.2').encode())
        review = invoke('review', 'price-helper.js:fee')
        assert any('Outside scope' in line and 'tax.py' in line for line in review['lines'])
        assert 'Python' in invoke('recover', '--run-tests', fail=True)['error']
        assert not marker.exists()
        assert len(invoke('status')['checkpoints']) == 2
        invoke('forget', '--confirm')
        invoke('status', fail=True)
        assert not list((directory/'stored').glob('*.json'))
        print('Mixed portable skill passed: Java and Python scope, checkpoints, execution limits and deletion.')


if __name__ == '__main__':
    test_checkout_skill()
    test_portable_skill()
