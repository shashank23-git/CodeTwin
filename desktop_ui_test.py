"""Exercise a fresh extraction using the real Tk window, worker and test suite."""
import importlib.util
import json
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from unittest.mock import patch
from zipfile import ZipFile

from pack_desktop import OUTPUT


def check():
    with TemporaryDirectory() as tmp:
        with ZipFile(OUTPUT) as package:
            assert package.testzip() is None
            package.extractall(tmp)
        folder = Path(tmp) / 'CodeTwin-Desktop'
        spec = importlib.util.spec_from_file_location('ct_desktop', folder / 'desktop.py')
        desktop = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(desktop)
        win = desktop.tk.Tk()
        failures = []
        win.report_callback_exception = lambda kind, value, tb: failures.append(str(value))
        with patch.dict(os.environ, CODETWIN_DESKTOP_DATA=str(Path(tmp)/'storage')):
            ui = desktop.Desktop(win)

        def wait(predicate, seconds=60):
            end = monotonic() + seconds
            while monotonic() < end:
                win.update()
                if failures:
                    raise AssertionError(failures)
                if predicate():
                    return
                sleep(.025)
            raise AssertionError((ui.busy, ui.heading['text'], ui.body.get('1.0', 'end')))

        try:
            win.geometry('960x620')
            win.update()
            for b in ui.tools.values():
                assert b.winfo_ismapped(), b['text']
                assert b.winfo_rootx()+b.winfo_width() <= win.winfo_rootx()+win.winfo_width()
            ui.demo()
            wait(lambda: 'member or subtotal > 500' in ui.body.get('1.0','end'))
            assert len(ui.current['events']) == 3
            with patch.object(desktop.messagebox,'askyesno',return_value=False):
                ui.tools['preview'].invoke()
                assert not ui.busy
            with patch.object(desktop.messagebox,'askyesno',return_value=True):
                ui.tools['preview'].invoke()
            wait(lambda: ui.showing_preview)
            assert 'member or subtotal >= 500' in ui.body.get('1.0','end')
            assert ui.tools['apply']['state']=='disabled'
            assert ui.body.get('1.0','end').count('PASS ×2')==3
            ui.tools['reject'].invoke()
            wait(lambda: not ui.showing_preview and not ui.client.pending)
            root = folder / 'demo'
            ui.request('start',root=str(root),names=sorted(f.name for f in root.glob('*.py')))
            wait(lambda: ui.current['state']=='recording')
            f = root / 'pricing.py'
            original = f.read_bytes()
            f.write_bytes(original.replace(b'>= 500', b'> 500'))
            wait(lambda: ui.events.size()==2 and '-     free' in ui.body.get('1.0','end'))
            assert 'Unknown' in ui.events.get(0)

            # Use the actual dialogs and launch the exact command shipped in the ZIP.
            # The Claude tool payload below is a fixture. No account is required.
            def find(parent, target):
                for widget in parent.winfo_children():
                    if target(widget):
                        return widget
                    found = find(widget, target)
                    if found is not None:
                        return found

            def button_named(name):
                return find(win, lambda widget: isinstance(widget, desktop.tk.Button)
                            and widget['text'] == name)

            assert ui.tools['claude']['state']=='normal'
            ui.tools['claude'].invoke()
            field = find(win, lambda widget: isinstance(widget,desktop.ttk.Combobox))
            field.set('pricing.py:coupon_discount')
            button_named('Create session link').invoke()
            wait(lambda: ui.current.get('claudeLinked') and button_named('Copy command'))
            settings = Path(ui.current['settings'])
            assert settings.is_file()
            button_named('Close').invoke()
            hooks = json.loads(settings.read_bytes())['hooks']
            for phase in ('PreToolUse','PostToolUse'):
                if phase=='PostToolUse':
                    f.write_bytes(original)
                handler = hooks[phase][0]['hooks'][0]
                payload = dict(hook_event_name=phase, session_id='demo', tool_use_id='call-1',
                               tool_name='Write', tool_input=dict(file_path=str(f),
                                                                  content=original.decode()))
                subprocess.run([handler['command'],*handler['args']],cwd=root,
                               input=json.dumps(payload).encode(),check=True,timeout=10)
            wait(lambda: 'Outside scope' in ui.heading['text'])
            assert 'AI · Claude' in ui.events.get(0)
            assert 'delivery_fee' in ui.body.get('1.0','end')
            ui.tools['pause'].invoke()
            wait(lambda: ui.current['state']=='paused')
            assert not settings.exists() and not ui.current['claudeLinked']
            ui.tools['stop'].invoke()
            wait(lambda: ui.current['state']=='stopped')
            print('Packaged UI passed: checkout, preview, real save, Claude link, Write attribution, scope, pause and stop.')
        finally:
            ui.shutdown()


if __name__ == '__main__':
    check()
