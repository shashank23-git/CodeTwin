"""Exercise a fresh extraction using the real Tk window, worker and test suite."""
import importlib.util
import os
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
            ui.tools['pause'].invoke()
            wait(lambda: ui.current['state']=='paused')
            ui.tools['stop'].invoke()
            wait(lambda: ui.current['state']=='stopped')
            print('Packaged desktop UI passed: window, checkout, preview, decline, dismiss, real save, pause and stop.')
        finally:
            ui.shutdown()


if __name__ == '__main__':
    check()
