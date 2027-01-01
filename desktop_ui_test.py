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

            def check_exercise_guide():
                picker = button_named('Auto-detect exercise').winfo_toplevel()
                assert button_named('Check patterns only').winfo_toplevel() == picker
                wait(picker.winfo_ismapped)
                assert picker.winfo_reqwidth() <= 960 and picker.winfo_reqheight() <= 620
                for signature in ('daily_temperatures(temperatures)', 'length_of_longest_substring(s)'):
                    entry = find(picker, lambda widget: isinstance(widget, desktop.tk.Label)
                                 and widget['text'] == signature)
                    assert entry is not None and entry.winfo_width() >= entry.winfo_reqwidth(), signature

            def live_at(point, status):
                live = ui.current.get('live') or {}
                return live.get('point')==point and live.get('status')==status

            # Rejecting the prompt must leave live checks off.
            ui.tools['live'].invoke()
            with patch.object(desktop.messagebox,'askyesno',return_value=False) as ask:
                button_named('Watch project tests').invoke()
                assert ask.call_args.kwargs['default']=='no'
                assert 'future saves' in ask.call_args.args[1]
                assert 'account permissions' in ask.call_args.args[1]
                assert not ui.busy and not ui.current.get('live')
            with patch.object(desktop.messagebox,'askyesno',return_value=True):
                button_named('Watch project tests').invoke()
            wait(lambda: live_at(1, 'failed') and ui.live_panel.winfo_ismapped())
            assert ui.current['live']['failed'] and not ui.live_trace.winfo_ismapped()
            ui.tools['live'].invoke()
            wait(lambda: not ui.current.get('live') and not ui.client.pending)
            assert not ui.live_panel.winfo_ismapped()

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
            # A pass after the fee fix should offer a read-only link to that edit.
            with patch.object(desktop.messagebox, 'askyesno', return_value=True):
                ui.tools['test'].invoke()
                wait(lambda: ui.heading['text'].startswith('Tests') and not ui.client.pending)
                ui.tools['incidents'].invoke()
                wait(lambda: ui.heading['text']=='Failure history' and ui.incident_links)
            history = ui.body.get('1.0','end')
            assert 'test_boundary' in history and 'View changes before the pass' in history, history
            fix_line = next(n for n,link in ui.incident_links.items()
                            if link['before']==1 and link['point']==2)
            ui.body.see(f'{fix_line}.0')
            win.update()
            x,y,_,_ = ui.body.bbox(f'{fix_line}.2')
            ui.body.event_generate('<Button-1>', x=x+1, y=y+1)
            wait(lambda: button_named('Close') and not ui.client.pending)
            earlier = find(win, lambda widget: isinstance(widget,desktop.tk.Text) and widget is not ui.body
                           and widget is not ui.live_text)
            assert earlier['state']=='disabled' and 'subtotal >= 500' in earlier.get('1.0','end')
            button_named('Close').invoke()
            assert ui.current['state']=='recording' and ui.current['claudeLinked']
            ui.select()
            wait(lambda: 'Outside scope' in ui.heading['text'] and not ui.client.pending)
            # A change to the test itself can hide a delivery regression.
            test_file = root / 'test_checkout.py'
            f.write_bytes(original.replace(b'>= 500', b'> 500'))
            test_file.write_bytes(test_file.read_bytes().replace(b'total(500), 500', b'total(500), 540'))
            wait(lambda: ui.events.size()>=4 and not ui.client.pending and
                 'total(500), 540' in ui.body.get('1.0','end'))
            ui.tools['impact'].invoke()
            with patch.object(desktop.messagebox, 'askyesno', return_value=False) as ask:
                button_named('Run comparison').invoke()
                assert ask.call_args.kwargs['default']=='no'
                assert 'account permissions' in ask.call_args.args[1]
                assert not ui.busy
            ui.tools['impact'].invoke()
            source = find(win, lambda widget: isinstance(widget,desktop.ttk.Combobox))
            assert source.current()==0 and source.get().startswith('#0 ')
            with patch.object(desktop.messagebox, 'askyesno', return_value=True):
                button_named('Run comparison').invoke()
                assert ui.busy=='impact' and ui.cancel['state']=='normal'
            wait(lambda: ui.heading['text']=='Updated tests no longer flag a regression')
            report = ui.body.get('1.0','end')
            for detail in ('test_boundary', 'test_member', 'Outside scope',
                           'total(500), 500', 'total(500), 540', 'Earlier code with earlier tests'):
                assert detail in report, report
            assert b'total(500), 540' in test_file.read_bytes()
            assert ui.tools['preview']['text']=='Preview repair'
            with patch.object(desktop.messagebox,'askyesno',return_value=False) as ask:
                ui.tools['preview'].invoke()
                assert not ui.busy and ask.call_args.kwargs['default']=='no'
                assert 'original and latest tests' in ask.call_args.args[1]

            # Preserve a later coupon and membership edit in the repair.
            latest = f.read_bytes().replace(b'return 0\n', b'return 50 if coupon else 0\n', 1)
            latest = latest.replace(b'free = subtotal', b'free = member or subtotal')
            f.write_bytes(latest)
            wait(lambda: 'member or subtotal > 500' in ui.body.get('1.0','end')
                 and ui.tools['preview']['text']=='Preview recovery' and not ui.client.pending)

            def compare_and_repair():
                ui.tools['impact'].invoke()
                source = find(win, lambda widget: isinstance(widget,desktop.ttk.Combobox))
                source.current(2)  # After Claude restored the original threshold.
                with patch.object(desktop.messagebox, 'askyesno', return_value=True):
                    button_named('Run comparison').invoke()
                    wait(lambda: ui.tools['preview']['text']=='Preview repair')
                    ui.tools['preview'].invoke()
                    assert ui.busy=='repair' and ui.cancel['state']=='normal'
                    wait(lambda: ui.showing_preview and not ui.busy, 120)
                return ui.body.get('1.0','end')

            report = compare_and_repair()
            assert 'Conflicting tests' in report and 'test_boundary' in report, report
            assert 'member or subtotal >= 500' in report and ui.tools['apply']['state']=='disabled'
            assert latest==f.read_bytes() and b'total(500), 540' in test_file.read_bytes()
            current_tests = test_file.read_bytes().replace(b'total(500), 540', b'total(501), 501')
            test_file.write_bytes(current_tests)
            wait(lambda: 'total(501), 501' in ui.body.get('1.0','end') and not ui.client.pending)
            report = compare_and_repair()
            assert 'Original tests' in report and 'Latest tests' in report, report
            assert ui.tools['apply']['state']=='normal'
            with patch.object(desktop.messagebox, 'askyesno', return_value=True) as ask:
                ui.tools['apply'].invoke()
                assert 'original and latest tests' in ask.call_args.args[1]
                wait(lambda: ui.tools['undo']['state']=='normal' and not ui.client.pending)
                assert f.read_bytes()==latest.replace(b'> 500', b'>= 500')
                ui.tools['undo'].invoke()
                wait(lambda: ui.tools['undo']['state']=='disabled' and not ui.busy and not ui.client.pending)
            assert latest==f.read_bytes() and current_tests==test_file.read_bytes()
            ui.tools['pause'].invoke()
            wait(lambda: ui.current['state']=='paused')
            assert not settings.exists() and not ui.current['claudeLinked']
            ui.tools['stop'].invoke()
            wait(lambda: ui.current['state']=='stopped')

            # Opt in to prior fixes on a fresh recording with the original tests.
            with ZipFile(OUTPUT) as package:
                test_file.write_bytes(package.read('CodeTwin-Desktop/demo/test_checkout.py'))
            ui.request('start', root=str(root), names=sorted(path.name for path in root.glob('*.py')))
            wait(lambda: ui.current['state']=='recording' and not ui.client.pending)
            ui.tools['live'].invoke()
            history_box = find(win,lambda w:isinstance(w,desktop.tk.Checkbutton) and w['text']=='Show earlier fixes')
            assert not win.getboolean(win.getvar(history_box['variable']))
            history_box.invoke()
            with patch.object(desktop.messagebox,'askyesno',return_value=True) as ask:
                button_named('Watch project tests').invoke()
                assert 'earlier sessions' in ask.call_args.args[1]
            wait(lambda: live_at(0, 'failed') and ui.live_hint.winfo_ismapped())
            assert 'Previously fixed' in ui.live_text.get('1.0','end')
            ui.live_hint.invoke()
            assert 'pricing.py' in ui.live_text.get('1.0','end')
            ui.tools['stop'].invoke()
            wait(lambda: ui.current['state']=='stopped')

            student = folder / 'exercises' / 'student.py'
            ui.request('start',root=str(student.parent),names=[student.name])
            wait(lambda: ui.current['state']=='recording' and not ui.client.pending)
            ui.tools['live'].invoke()
            assert not button_named('Watch project tests')
            check_exercise_guide()
            with patch.object(desktop.messagebox,'askyesno',return_value=True):
                button_named('Watch second_largest(nums)').invoke()
            wait(lambda: live_at(0, 'failed') and ui.live_hint.winfo_ismapped())
            first, second = ui.current['live']['hints']
            evidence = ui.current['live']['evidence']
            assert evidence['line']==7 and evidence['before'] not in ui.live_text.get('1.0','end')
            # One-time feedback should expose both questions in order, independently of live hints.
            result = dict(message='Failed case', hint=first, hints=[first, second], trace=['line 7'],
                          logicPath=['Line 6 sets second'])
            with patch.object(desktop.messagebox, 'askyesno', side_effect=[True, False, False]):
                ui.result('exercise',dict(result, evidence=evidence))
                assert first in ui.body.get('1.0','end') and second not in ui.body.get('1.0','end')
                assert evidence['before'] not in ui.body.get('1.0','end')
                assert result['logicPath'][0] not in ui.body.get('1.0','end')
            with patch.object(desktop.messagebox, 'askyesno', side_effect=[True, True, True]):
                ui.result('exercise',result)
                shown = ui.body.get('1.0','end')
                assert shown.index(first)<shown.index(second)<shown.rindex('line 7')
            with patch.object(desktop.messagebox, 'askyesno', side_effect=[True, False, True]):
                ui.result('exercise',dict(result, evidence=evidence))
                shown = ui.body.get('1.0','end')
                assert shown.index(evidence['before'])<shown.index(evidence['after'])<shown.rindex('line 7')
                assert 'State change' in shown
                assert shown.index('Observed logic path') < shown.index(result['logicPath'][0]) < shown.index('Variable trace')
            with patch.object(desktop.messagebox, 'askyesno', side_effect=[True, False, True]):
                repeated = dict(line=4, before='left = 1', after='left = 1', reason='The bound repeats.')
                ui.result('exercise',dict(result, evidence=repeated))
                assert 'Values unchanged' in ui.body.get('1.0','end')
            assert first not in ui.live_text.get('1.0','end')
            ui.live_hint.invoke()
            assert first in ui.live_text.get('1.0','end')
            assert second not in ui.live_text.get('1.0','end')
            ui.live_hint.invoke()
            assert second in ui.live_text.get('1.0','end')
            ui.live_trace.invoke()
            trace = find(button_named('Close').winfo_toplevel(),lambda w:isinstance(w,desktop.tk.Text))
            shown = trace.get('1.0','end')
            assert trace['state']=='disabled' and 'Line 7' in shown
            assert evidence['reason'] in shown and evidence['before'] in shown and evidence['after'] in shown
            assert shown.index('Variable trace')<shown.index(ui.current['live']['trace'][0])
            button_named('Close').invoke()
            student.write_bytes(student.read_bytes()+b'\n# another attempt\n')
            wait(lambda: live_at(1, 'failed'))
            assert ui.hints_seen==0 and first not in ui.live_text.get('1.0','end')
            ui.events.selection_clear(0,'end')
            ui.events.selection_set(1)
            ui.select()
            wait(lambda: ui.point()['id']==0 and not ui.client.pending)
            previous = ui.body.get('1.0','end')
            student.write_text('def second_largest(nums):\n    values = sorted(set(nums))\n'
                               '    return values[-2] if len(values) >= 2 else None\n',encoding='utf8')
            wait(lambda: live_at(2, 'passed') and not ui.client.pending)
            assert ui.point()['id']==0 and previous==ui.body.get('1.0','end')
            assert not ui.live_hint.winfo_ismapped() and not ui.live_trace.winfo_ismapped()

            # Keep the pinned baseline intact while reviewing a regression on a later save.
            correct = student.read_bytes()
            student.write_bytes(correct.replace(b'values[-2]', b'values[-1]'))
            wait(lambda: live_at(3, 'failed') and ui.live_compare.winfo_ismapped() and not ui.client.pending)
            live = ui.current['live']
            change = live['trajectory']
            assert (change['before'], change['after']) == (2, 3)
            summary = ui.live_text.get('1.0','end')
            assert change['summary'] in summary and live['hints'][0] not in summary
            assert ui.live_compare.winfo_width() >= ui.live_compare.winfo_reqwidth()
            ui.live_compare.invoke()
            wait(lambda: button_named('Close') is not None)
            popup = button_named('Close').winfo_toplevel()
            assert find(popup,lambda w:isinstance(w,desktop.tk.Label) and '#2 to #3' in w['text'])
            diff = find(popup,lambda w:isinstance(w,desktop.tk.Text))
            shown = diff.get('1.0','end')
            assert diff['state']=='disabled' and 'values[-2]' in shown and 'values[-1]' in shown
            assert diff.tag_ranges('add') and diff.tag_ranges('del')
            button_named('Close').invoke()
            assert ui.hints_seen==0 and ui.point()['id']==0 and previous==ui.body.get('1.0','end')

            # An old comparison must not pop up after the next review has arrived.
            with patch.object(ui.client, 'send') as delayed:
                ui.live_compare.invoke()
                callback = delayed.call_args.args[1]
            student.write_bytes(correct)
            wait(lambda: live_at(4, 'passed') and ui.live_compare.winfo_ismapped() and not ui.client.pending)
            assert ui.current['live']['trajectory']['summary'] in ui.live_text.get('1.0','end')
            callback({'diff':'outdated'})
            assert button_named('Close') is None
            ui.tools['pause'].invoke()
            wait(lambda: ui.current['state']=='paused')
            assert not ui.current.get('live') and not ui.live_panel.winfo_ismapped()
            with patch.object(desktop.messagebox,'askyesno',return_value=True):
                ui.tools['pause'].invoke()
            wait(lambda: ui.current['state']=='recording')
            assert not ui.current.get('live')

            ui.tools['exercise'].invoke()
            check_exercise_guide()
            with patch.object(desktop.messagebox,'askyesno',return_value=True) as ask:
                button_named('Auto-detect exercise').invoke()
                assert 'entire Python file' in ask.call_args.args[1]
                wait(lambda: ui.heading['text']=='Exercise review')
            assert 'second_largest' in ui.body.get('1.0','end') and not ui.current.get('live')

            # Auto mode follows the exercise in the same file without a second prompt.
            current_id = ui.current['events'][-1]['id']
            ui.tools['live'].invoke()
            with patch.object(desktop.messagebox,'askyesno',return_value=True) as ask:
                button_named('Auto-detect exercise').invoke()
                assert ask.call_args.kwargs['default']=='no'
                warning = ask.call_args.args[1]
                assert student.name in warning and 'entire Python file' in warning
                assert 'future saves' in warning and 'account permissions' in warning
                wait(lambda: live_at(current_id, 'passed'))
                assert ui.current['live']['task']=='auto'
                assert ui.current['live']['detected']=='second_largest'
                assert 'Detected second_largest' in ui.live_text.get('1.0','end')
                student.write_text('class Solution:\n    def twoSum(self, nums, target):\n'
                                   '        return [0, 0]\n', encoding='utf8')
                wait(lambda: live_at(current_id+1, 'failed') and ui.live_trace.winfo_ismapped())
                ask.assert_called_once()
            assert ui.current['live']['detected']=='two_sum'
            assert 'Detected Solution.twoSum' in ui.live_text.get('1.0','end')
            ui.live_trace.invoke()
            assert find(win, lambda widget: isinstance(widget, desktop.tk.Label)
                        and 'Solution.twoSum' in widget['text'])
            button_named('Close').invoke()
            ui.tools['stop'].invoke()
            wait(lambda: ui.current['state']=='stopped')

            # Select all four languages through the real project picker. A Python
            # test file in this mix must never enable tests or recovery.
            mixed = Path(tmp) / 'mixed project'
            mixed.mkdir()
            sources = {
                'test_checkout.py': 'def test_total(): pass\n',
                'Checkout.java': 'class Checkout { int total() { return 500; } }\n',
                'cart.js': 'function total() { return 500; }\n',
                'pricing.ts': 'export function total(): number { return 500; }\n',
            }
            for name, source in sources.items():
                (mixed / name).write_text(source, encoding='utf8')
            with patch.object(desktop.filedialog, 'askdirectory', return_value=str(mixed)):
                ui.choose()
            wait(lambda: button_named('Start recording'))
            picker = find(win, lambda widget: isinstance(widget, desktop.tk.Listbox)
                          and widget is not ui.events)
            assert set(picker.get(0, 'end')) == set(sources)
            picker.selection_set(0, 'end')
            button_named('Start recording').invoke()
            wait(lambda: ui.current['state']=='recording' and not ui.client.pending)
            assert not ui.current['pythonOnly'] and ui.review_note.winfo_ismapped()
            assert not ui.recovery_bar.winfo_ismapped()
            for name, source in sources.items():
                if name.endswith('.py'):
                    continue
                updated = source.replace('500', '540')
                (mixed / name).write_text(updated, encoding='utf8')
                wait(lambda: '@@ '+name in ui.body.get('1.0','end'))
                diff = ui.body.get('1.0','end')
                assert '- '+source.strip() in diff and '+ '+updated.strip() in diff
            for action in ('test','exercise','preview','apply','undo','live'):
                assert ui.tools[action]['state']=='disabled', action
            for action in ('scope','label','claude','checkpoint'):
                assert ui.tools[action]['state']=='normal', action
            with patch.object(desktop.simpledialog, 'askstring', return_value='Checkout.java:total'):
                ui.tools['scope'].invoke()
            wait(lambda: 'Scope review' in ui.heading['text'])
            assert 'Outside scope' in ui.body.get('1.0','end')
            ui.tools['stop'].invoke()
            wait(lambda: ui.current['state']=='stopped')

            # Exercise Java controls and decline every execution request.
            ui.request('start', root=str(mixed), names=['Checkout.java'])
            wait(lambda: ui.current['state']=='recording' and not ui.client.pending)
            assert ui.current['javaOnly'] and not ui.current['javaTestable']
            assert '*Test.java' in ui.review_note['text']
            assert ui.tools['test']['state']=='disabled'
            ui.tools['stop'].invoke()
            wait(lambda: ui.current['state']=='stopped')
            (mixed/'CheckoutTest.java').write_text(
                'class CheckoutTest { public static void main(String[] args) { '
                'assert new Checkout().total() == 500; } }\n', encoding='utf8')
            ui.request('start', root=str(mixed), names=['Checkout.java','CheckoutTest.java'])
            wait(lambda: ui.current['state']=='recording' and not ui.client.pending)
            assert ui.current['javaOnly'] and ui.current['javaTestable']
            assert ui.recovery_bar.winfo_ismapped() and not ui.review_note.winfo_ismapped()
            assert ui.tools['test']['state']=='normal'
            assert ui.tools['preview']['state']=='disabled'
            assert ui.tools['exercise']['state']=='disabled'
            (mixed/'Checkout.java').write_text(sources['Checkout.java'],encoding='utf8')
            wait(lambda: '@@ Checkout.java' in ui.body.get('1.0','end') and not ui.client.pending)
            assert ui.tools['preview']['state']=='normal'
            assert ui.tools['apply']['state']=='disabled'
            assert ui.tools['undo']['state']=='disabled'

            def decline_recovery(language, test_file):
                with patch.object(desktop.messagebox,'askyesno',return_value=False) as ask, \
                        patch.object(ui,'request') as request:
                    for action in ('test','preview','apply'):
                        if action=='apply':
                            ui.result('preview',dict(diff='@@ '+ui.current['files'][0],log=[],verified=True,
                                      tests=[test_file],canApply=True,reason='Verified'))
                        assert ui.tools[action]['state']=='normal'
                        ui.tools[action].invoke()
                        ask.assert_called_once()
                        message = ask.call_args.args[1]
                        assert ask.call_args.kwargs['default']=='no'
                        assert test_file in message and 'account permissions' in message
                        if language=='Java':
                            assert 'JDK 17+' in message and 'assertions enabled' in message
                        else:
                            assert language in message and 'node:test' in message
                            assert 'Node.js 22.18+' in message and 'JDK' not in message
                            assert ('without type checking' in message)==(language=='TypeScript')
                        assert 'Python' not in message
                        ask.reset_mock()
                    ui.current.update(canApply=False,canUndo=True)
                    ui.enable()
                    assert ui.tools['undo']['state']=='normal'
                    ui.tools['undo'].invoke()
                    ask.assert_called_once()
                    assert 'Restore' in ask.call_args.args[1] and 'compile' not in ask.call_args.args[1]
                    assert 'node:test' not in ask.call_args.args[1]
                    request.assert_not_called()
                ui.tools['stop'].invoke()
                wait(lambda: ui.current['state']=='stopped')
                assert ui.tools['undo']['state']=='disabled'

            decline_recovery('Java','CheckoutTest.java')
            for language,ext in [('JavaScript','js'),('TypeScript','ts')]:
                name, test_file = f'order.{ext}', f'order.test.{ext}'
                source = 'export function total() { return 500; }\n'
                (mixed/name).write_text(source, encoding='utf8')
                (mixed/test_file).write_text(
                    "import test from 'node:test'\nimport assert from 'node:assert/strict'\n"
                    f"import {{total}} from './{name}'\n"
                    "test('checkout', () => assert.equal(total(), 500))\n", encoding='utf8')
                ui.request('start', root=str(mixed), names=[name])
                wait(lambda: ui.current['state']=='recording' and not ui.client.pending)
                assert ui.current['nodeLanguage']==language and not ui.current['nodeTestable']
                assert ui.review_note.winfo_ismapped() and f'*.test.{ext}' in ui.review_note['text']
                assert ui.tools['test']['state']=='disabled'
                ui.tools['stop'].invoke()
                wait(lambda: ui.current['state']=='stopped')
                ui.request('start', root=str(mixed), names=[name,test_file])
                wait(lambda: ui.current['state']=='recording' and not ui.client.pending)
                assert ui.current['nodeLanguage']==language and ui.current['nodeTestable']
                assert ui.recovery_bar.winfo_ismapped() and not ui.review_note.winfo_ismapped()
                assert ui.tools['test']['state']=='normal' and ui.tools['exercise']['state']=='disabled'
                assert ui.tools['preview']['state']=='disabled'
                (mixed/name).write_text(source.replace('500','540'), encoding='utf8')
                wait(lambda: '@@ '+name in ui.body.get('1.0','end') and not ui.client.pending)
                assert ui.tools['preview']['state']=='normal'
                assert ui.tools['apply']['state']=='disabled' and ui.tools['undo']['state']=='disabled'
                decline_recovery(language,test_file)

            # Both languages have tests, but combining them still permits review only.
            ui.request('start', root=str(mixed),
                       names=['order.js','order.test.js','order.ts','order.test.ts'])
            wait(lambda: ui.current['state']=='recording' and not ui.client.pending)
            assert not ui.current['nodeTestable'] and ui.review_note.winfo_ismapped()
            assert ui.tools['test']['state']=='disabled' and not ui.recovery_bar.winfo_ismapped()
            ui.tools['stop'].invoke()
            wait(lambda: ui.current['state']=='stopped')

            # Test runner discovery and consent only. The placeholder packages are
            # deliberately missing executable code. Actual runs use the framework suite.
            project = Path(tmp)/'react project'
            project.mkdir()
            deps = {'vitest':'3.2.6','jest':'29.7.0'}
            (project/'package.json').write_text(json.dumps({'devDependencies':deps}),encoding='utf8')
            for package, version in deps.items():
                dep = project/'node_modules'/package
                dep.mkdir(parents=True)
                (dep/'package.json').write_text(json.dumps(dict(name=package,version=version)),encoding='utf8')
                (dep/'ignored.js').write_text('',encoding='utf8')
            card = 'src/components/checkout/order/summary/discounts/promotions/MemberOffer.tsx'
            spec = 'tests/checkout/MemberOffer.spec.tsx'
            for name in (card,spec,'src/other/MemberOffer.tsx'):
                path = project/name
                path.parent.mkdir(parents=True,exist_ok=True)
                path.write_text('export const total = 500;\n',encoding='utf8')
            for package in deps:
                with patch.object(desktop.filedialog,'askdirectory',return_value=str(project)):
                    ui.choose()
                wait(lambda: button_named('Start recording') and not ui.client.pending)
                picker = find(win,lambda w: isinstance(w,desktop.tk.Listbox) and w is not ui.events)
                assert set(picker.get(0,'end')) == {card,spec,'src/other/MemberOffer.tsx'}
                runner = find(win,lambda w: isinstance(w,desktop.ttk.Combobox))
                assert runner.get()=='Built-in'
                runner.set(package.capitalize())
                runner.event_generate('<<ComboboxSelected>>')
                field = find(win,lambda w: type(w) is desktop.ttk.Entry)
                for term,path in [('PROMOTIONS',card),('tests\\checkout',spec)]:
                    field.delete(0,'end')
                    field.insert(0,term)
                    assert picker.get(0,'end')==(path,)
                    picker.selection_set(0)
                field.delete(0,'end')
                selected = find(win,lambda w: isinstance(w,desktop.ttk.Checkbutton))
                selected.invoke()
                assert set(picker.get(0,'end'))=={card,spec} and len(picker.curselection())==2
                button_named('Start recording').invoke()
                wait(lambda: ui.current['state']=='recording' and not ui.client.pending)
                assert set(ui.current['files'])=={card,spec}
                assert ui.current['runner']==package and ui.current['nodeTestable']
                assert ui.tools['test']['state']=='normal' and ui.tools['exercise']['state']=='disabled'
                with patch.object(desktop.messagebox,'askyesno',return_value=False) as ask, \
                        patch.object(ui,'request') as request:
                    ui.tools['test'].invoke()
                    ask.assert_called_once()
                    warning = ask.call_args.args[1]
                    assert package.capitalize() in warning and 'installed dependencies' in warning
                    assert 'account permissions' in warning and 'temporary copies' in warning
                    assert 'node:test' not in warning and ask.call_args.kwargs['default']=='no'
                    request.assert_not_called()
                ui.tools['stop'].invoke()
                wait(lambda: ui.current['state']=='stopped')

            ui.demo()
            wait(lambda: ui.current.get('example') and not ui.client.pending)
            assert ui.recovery_bar.winfo_ismapped() and not ui.review_note.winfo_ismapped()
            assert ui.tools['preview']['state']=='normal'
            print('Packaged UI passed: checkout, preview, Claude link, mixed saves, scope, nested selection and runner consent.')
        finally:
            ui.shutdown()


if __name__ == '__main__':
    check()
