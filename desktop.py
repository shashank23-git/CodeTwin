"""CodeTwin Desktop. All project access happens in the local engine over stdio."""
import json
import os
from pathlib import Path
from queue import Empty, Queue
import shlex
import shutil
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
from datetime import datetime

APP = Path(__file__).resolve().parent
NAV, RAIL, BG, INK, MUTED = '#132338', '#213752', '#f1f5f9', '#142942', '#526881'
TEAL, LIME, WHITE, LINE = '#086858', '#7bf0c4', '#ffffff', '#dbe5ed'
FONT = 'Segoe UI' if sys.platform == 'win32' else 'Helvetica'
MONO = 'Consolas' if sys.platform == 'win32' else 'Courier'


def stamp(ms, date=False):
    return datetime.fromtimestamp(ms / 1000).strftime('%d %b %Y   %H:%M:%S' if date else '%H:%M:%S')


def box(parent, color=None, **kw):
    return tk.Frame(parent, bg=color or parent['bg'], **kw)


def label(parent, text, size=10, color=INK, bold=False, **kw):
    return tk.Label(parent, text=text, bg=parent['bg'], fg=color, anchor='w', bd=0,
                    font=(FONT, size, 'bold' if bold else 'normal'), **kw)


def button(parent, text, fn, bg=WHITE, fg=INK, pad=11):
    return tk.Button(parent, text=text, command=fn, fg=fg, bg=bg, relief='flat',
                     activebackground='#b8e4dd', activeforeground=INK, disabledforeground='#8395aa',
                     font=(FONT, 10, 'bold'), padx=pad, pady=7, cursor='hand2',
                     highlightthickness=0, bd=0)


class Client:
    def __init__(self, window, error):
        node = shutil.which('node')
        if not node:
            raise RuntimeError('Install Node.js 18 or later and restart CodeTwin.')
        self.window, self.error = window, error
        self.serial, self.pending, self.queue = 0, {}, Queue()
        self.proc = subprocess.Popen([node, str(APP / 'desktop-backend.js')], cwd=APP,
            env={**os.environ, 'CODETWIN_PYTHON': sys.executable}, text=True, encoding='utf8',
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=1,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        self.closed = False
        threading.Thread(target=self.receive, daemon=True).start()
        self.timer = window.after(50, self.dispatch)

    def receive(self):
        try:
            for line in self.proc.stdout:
                self.queue.put(json.loads(line))
        finally:
            self.queue.put(None)

    def send(self, op, callback, **params):
        if self.closed:
            return
        self.serial += 1
        self.pending[self.serial] = callback
        msg = dict(id=self.serial, op=op, **params)
        try:
            self.proc.stdin.write(json.dumps(msg) + '\n')
            self.proc.stdin.flush()
        except (BrokenPipeError, OSError):
            self.queue.put(None)

    def dispatch(self):
        try:
            while True:
                r = self.queue.get_nowait()
                if r is None:
                    self.closed = True
                    self.error('The local engine stopped. Reopen CodeTwin to load completed checkpoints.')
                    break
                cb = self.pending.pop(r['id'], None)
                if not r['ok']:
                    self.error(r['error'])
                elif cb:
                    cb(r['data'])
        except Empty:
            pass
        finally:
            if not self.closed:
                self.timer = self.window.after(50, self.dispatch)

    def close(self):
        self.closed = True
        self.window.after_cancel(self.timer)
        self.proc.stdin.close()
        try:
            self.proc.wait(timeout=4)
        except subprocess.TimeoutExpired:
            # The worker finishes a pending verification before it exits.
            pass


class Desktop:
    def __init__(self, window):
        self.win = window
        window.title('CodeTwin Desktop')
        window.configure(bg=BG)
        window.geometry('1110x700')
        window.minsize(960, 620)
        window.protocol('WM_DELETE_WINDOW', self.close)
        self.current = {'state': 'idle', 'events': []}
        self.busy, self.polling, self.showing_preview = '', False, False
        self.client = Client(window, self.error)
        self.tools = {}
        top = box(window, NAV)
        top.pack(fill='x')
        mark = tk.Canvas(top, width=36, height=38, bg=NAV, highlightthickness=0)
        mark.pack(side='left', padx=(20, 6), pady=11)
        for pos, fill in [(4, WHITE), (13, LIME)]:
            mark.create_line(pos+12, 5, pos, 5, pos, 30, pos+12, 30, fill=fill, width=3)
        label(top, 'CodeTwin', 16, WHITE, True).pack(side='left')
        label(top, 'DESKTOP', 9, LIME, True).pack(side='left', padx=12)
        button(top, 'Open folder', self.choose, LIME).pack(side='right', padx=(8, 20))
        button(top, 'Try checkout', self.demo, RAIL, WHITE).pack(side='right')
        self.tools['claude'] = button(top, 'Link Claude', self.claude, RAIL, WHITE)
        self.tools['claude'].pack(side='right', padx=8)
        self.status = label(top, 'Ready', 10, WHITE, True)
        self.status.pack(side='right', padx=20)
        foot = box(window, '#e2eaf2')
        foot.pack(side='bottom', fill='x')
        self.note = label(foot, 'Local workspace   /   No recording in progress', 9, MUTED)
        self.note.pack(fill='x', padx=20, pady=7)
        side = box(window, '#e7eef5', width=263)
        side.pack(side='left', fill='y')
        side.pack_propagate(False)
        label(side, 'CHECKPOINTS', 10, MUTED, True).pack(fill='x', padx=17, pady=(22, 12))
        self.side_info = label(side, 'Only selected files are tracked.', 9, MUTED)
        self.side_info.pack(side='bottom', fill='x', padx=16, pady=15)
        self.events = tk.Listbox(side, bg=side['bg'], fg=INK, font=(FONT, 10),
            selectbackground='#c0e9df', selectforeground=TEAL, exportselection=False,
            activestyle='none', bd=0, highlightthickness=0)
        self.events.pack(fill='both', expand=True, padx=10)
        self.events.bind('<<ListboxSelect>>', self.select)
        main = box(window)
        main.pack(side='left', fill='both', expand=True, padx=22, pady=(18, 16))
        header = box(main)
        header.pack(fill='x')
        self.title = label(header, 'Review a coding session', 18, INK, True)
        controls = box(header)
        controls.pack(side='right')
        self.title.pack(side='left', fill='x', expand=True)
        self.subtitle = label(main, 'Track Python, Java, JavaScript and TypeScript saves from any editor.', 10, MUTED)
        self.subtitle.pack(fill='x', pady=(4, 16))

        def tool(parent, key, text, fn, bg=WHITE, fg=INK):
            self.tools[key] = button(parent, text, fn, bg, fg, 9)
            self.tools[key].pack(side='left', padx=(0, 6))

        tool(controls,'checkpoint','Capture',lambda: self.request('checkpoint'))
        tool(controls,'pause','Pause',self.toggle)
        tool(controls,'stop','Stop',lambda: self.request('stop'))
        actions = box(main)
        actions.pack(fill='x', pady=(0, 12))
        tool(actions,'test','Run tests',lambda: self.run('test'))
        tool(actions,'scope','Scope',self.scope)
        tool(actions,'label','Label',self.label_change)
        tool(actions,'exercise','Exercise',self.exercise)
        tool(actions,'incidents','Incidents',self.incidents)
        tool(actions,'preview','Preview recovery',lambda: self.run('preview'),TEAL,WHITE)
        panel = box(main, WHITE, highlightbackground=LINE, highlightthickness=1)
        panel.pack(fill='both', expand=True)
        self.heading = label(panel, 'Get started', 12, INK, True)
        self.heading.pack(fill='x', padx=17, pady=13)
        box(panel, LINE, height=1).pack(fill='x')
        footer = box(panel)
        footer.pack(side='bottom', fill='x', padx=14, pady=12)
        self.review_note = label(footer, '', 10, MUTED, justify='left', wraplength=550)
        self.recovery_bar = bar = box(footer)
        tool(bar,'apply','Apply and verify',lambda: self.run('apply'),TEAL,WHITE)
        tool(bar,'reject','Dismiss',self.dismiss)
        tool(bar,'undo','Undo recovery',lambda: self.run('undo'))
        self.cancel = button(bar,'Cancel checks',lambda: self.client.send('cancel',None))
        self.cancel.pack(side='right')
        self.body = tk.Text(panel, wrap='word', bg=WHITE, fg=INK, font=(MONO, 11),
            width=30, height=10, bd=0, highlightthickness=0, padx=17, pady=14,
            spacing1=2, spacing3=3, state='disabled')
        scroll = ttk.Scrollbar(panel, command=self.body.yview)
        scroll.pack(side='right', fill='y')
        self.body.configure(yscrollcommand=scroll.set)
        self.body.pack(fill='both', expand=True)
        for tag, fg, bg in [('add', '#07614b','#dff7ec'), ('del','#a02d3e','#ffedf0'),
                            ('file','#365680','#eff4fd'), ('hint',TEAL,WHITE)]:
            self.body.tag_configure(tag, foreground=fg, background=bg)
        self.show('Start with the checkout example',
                  'A shopper spends ₹500. The checkout charges ₹540.\n\n'
                  '1   Choose Try checkout to open three recorded versions.\n'
                  '2   Inspect the coupon and membership changes.\n'
                  '3   Choose Preview recovery to test a correction in copies.\n\n'
                  'Or use Open folder to record your own project.\n'
                  'Choose .py, .java, .js or .ts files, including a mix of languages.\n'
                  'Review changes with Scope or use Link Claude to track AI edits.\n'
                  'For recovery, record one language with its tests.\n'
                  'Use test_*.py for Python or *Test.java for Java (JDK 17+).\n'
                  'Use *.test.js or *.test.ts with node:test (Node.js 22.18+).')
        self.timer = window.after(700, self.poll)

    def show(self, title, text, preview=False):
        self.showing_preview = preview
        self.heading.configure(text=title)
        self.body.configure(state='normal')
        self.body.delete('1.0','end')
        for line in text.split('\n'):
            tag = {'+ ':'add','- ':'del','@@':'file','PA':'hint'}.get(line[:2],'')
            self.body.insert('end',line+'\n',tag)
        self.body.configure(state='disabled')
        self.enable()

    def enable(self):
        s = self.current
        recording = s['state']=='recording'
        paused = s['state']=='paused'
        active = bool(s['events']) and not paused
        python_only = s.get('pythonOnly', False)
        java_only = s.get('javaOnly', False)
        java_ready = java_only and s.get('javaTestable', False)
        node_language = s.get('nodeLanguage')
        node_ready = bool(node_language and s.get('nodeTestable'))
        recovery = python_only or java_ready or node_ready
        testable = active and (java_ready or node_ready or
                               (python_only and any(n.startswith('test_') for n in s['files'])))
        if s['events'] and not recovery:
            if java_only:
                note = 'Select Java sources and a *Test.java class with a main method in the default package.'
            elif node_language:
                ext = 'ts' if node_language == 'TypeScript' else 'js'
                if len(s['files']) > 32:
                    note = f'Select up to 32 {node_language} files, including the tests.'
                elif any(n.lower().endswith('.spec.'+ext) for n in s['files']):
                    note = f'Record without *.spec.{ext} files. Use *.test.{ext} files with node:test.'
                else:
                    note = (f'Select {node_language} source files and a *.test.{ext} file '
                            'using node:test with assertions. Requires Node.js 22.18+.')
            else:
                note = 'Review only. For tests and recovery, record one language with its tests.'
            self.review_note.configure(text=note)
            self.recovery_bar.pack_forget()
            self.review_note.pack(fill='x')
        else:
            self.review_note.pack_forget()
            self.recovery_bar.pack(fill='x')
        allowed = dict(checkpoint=recording,pause=recording or paused,stop=recording or paused,
            apply=recovery and recording and self.showing_preview and s.get('canApply'),
            reject=recovery and self.showing_preview,
            undo=recovery and recording and s.get('canUndo'),test=testable,preview=testable and len(s['events'])>1,
            scope=active and len(s['events'])>1,label=recording,exercise=active and python_only,
            incidents=bool(s.get('root')),claude=recording)
        for key, control in self.tools.items():
            control.configure(state='normal' if not self.busy and allowed[key] else 'disabled')
        self.tools['pause'].configure(text='Resume' if paused else 'Pause')
        self.tools['claude'].configure(text='Claude link' if s.get('claudeLinked') else 'Link Claude',
                                       fg=LIME if s.get('claudeLinked') else WHITE)
        self.cancel.configure(state='normal' if self.busy in ('preview','test','exercise') else 'disabled')

    def request(self, op, fn=None, **data):
        if self.busy or self.client.closed:
            return
        self.busy = op
        self.enable()
        self.note.configure(text='Working locally   /   '+op.capitalize()+'…')
        def done(value):
            self.busy = ''
            self.note.configure(text='Ready   /   Saved files only')
            self.enable()
            (fn or self.update)(value)
        self.client.send(op,done,**data)

    def error(self, message):
        self.busy = ''
        self.note.configure(text='Action stopped   /   '+message)
        self.show('Action stopped',message)

    def poll(self):
        if not self.polling and not self.busy and not self.client.closed:
            self.polling = True
            def sync(s):
                self.polling = False
                if not self.busy and s!=self.current:
                    self.update(s)
            self.client.send('state',sync)
        self.timer = self.win.after(700,self.poll)

    def update(self, s):
        previous = self.current
        self.current = s
        self.enable()
        if not s['events']:
            self.status.configure(text='Ready')
            self.events.delete(0,'end')
            self.side_info.configure(text='Only selected files are tracked.')
            self.title.configure(text='Open a project')
            self.subtitle.configure(text='No recording selected.')
            self.show('No recording selected','Use Open folder to start a session.')
            return
        demo = s.get('example')
        self.title.configure(text='Checkout example' if demo else Path(s['root']).name)
        self.status.configure(text='Example   /   Read-only' if demo else s['state'].capitalize())
        if s.get('claudeLinked'):
            self.status.configure(text='Recording   /   Claude hooks ready')
        self.subtitle.configure(text='   /   '.join(s['files']))
        counts = f"{len(s['events'])} checkpoints"
        if s['pythonOnly'] or s.get('javaTestable') or s.get('nodeTestable'):
            counts += f"   ·   {len(s['runs'])} test runs"
        else:
            counts += f"   ·   {len(s['files'])} files"
        self.side_info.configure(text=counts)
        if s.get('error'):
            self.note.configure(text=s['state'].capitalize()+'   /   '+s['error'])
        elif s.get('interrupted'):
            self.note.configure(text='Recovered through the last complete checkpoint.')
        else:
            self.note.configure(text='Built-in example   /   No project files changed' if demo else s['root'])
        if previous.get('start')!=s['start'] or previous['events']!=s['events']:
            self.events.delete(0,'end')
            for e in reversed(s['events']):
                self.events.insert('end',f"  #{e['id']:02}    {stamp(e['at'])}    {e['origin']}")
            self.events.selection_set(0)
            self.select()
        elif previous['state']!=s['state'] and self.showing_preview:
            self.dismiss()

    def point(self):
        sel = self.events.curselection()
        return self.current['events'][-1-(sel[0] if sel else 0)]

    def select(self, event=None):
        if self.busy or not self.current['events']:
            return
        e = self.point()
        self.showing_preview = False
        self.enable()
        def result(r):
            if not self.busy and self.current['events'] and self.point()==e:
                heading = f"#{e['id']}   /   {e['reason']}"
                details = r['diff']
                if e.get('claude'):
                    review = e['claude']
                    lines = review.get('lines', [])
                    heading += '   /   Claude '+review['tool']
                    flagged = any('Outside scope' in row for row in lines)
                    if flagged:
                        heading += '   /   Outside scope'
                    details = '\n'.join(lines)+'\n\n'+details
                self.show(heading,details)
        self.client.send('compare',result,point=e['id'])

    def dismiss(self):
        self.showing_preview = False
        self.select()

    def available(self):
        if self.busy:
            return False
        if self.current['state'] in ('recording','paused'):
            messagebox.showinfo('Recording active','Stop recording before switching projects.',parent=self.win)
            return False
        return True

    def demo(self):
        if self.available():
            self.request('demo')

    def choose(self):
        if not self.available():
            return
        folder = filedialog.askdirectory(title='Choose a project folder',parent=self.win)
        if folder:
            self.request('list',self.choose_files,root=folder)

    def dialog(self,title):
        w = tk.Toplevel(self.win)
        w.title(title)
        w.configure(bg=BG,padx=18,pady=16)
        w.transient(self.win)
        w.grab_set()
        w.bind('<Escape>',lambda e:w.destroy())
        return w

    def choose_files(self, data):
        w = self.dialog('Open folder')
        root = data['root']
        label(w, Path(root).name, 15, INK, True).pack(fill='x')
        label(w, 'Select files in this folder (.py, .java, .js or .ts).\n'
                 'For recovery, choose one language with its tests.\n'
                 'Python uses test_*.py. Java uses *Test.java with a main method\n'
                 'and assertions in the default package (JDK 17+).\n'
                 'Use *.test.js or *.test.ts with node:test (Node.js 22.18+).',
              10,MUTED,justify='left').pack(fill='x',pady=8)
        items = tk.Listbox(w,selectmode='multiple',height=9,width=62,exportselection=False,
                           relief='flat',bg=WHITE,fg=INK,font=(MONO,11),selectbackground=TEAL)
        items.pack(fill='x')
        for name in data['files']:
            items.insert('end',name)
        if not data['files']:
            label(w,'No eligible files in this folder.',10,'#a02d3e').pack()
        label(w,'Stores the selected source locally under ~/.codetwin/desktop.\n'
                'Exclude secrets. Fast saves may merge into one checkpoint.\n'
                'Limit per file 128 KiB, total 256 KiB. Recording stops at 120 checkpoints.',
                9, MUTED, justify='left').pack(fill='x',pady=10)

        def start():
            names = [items.get(i) for i in items.curselection()]
            if not names:
                messagebox.showinfo('Select files','Select at least one source file.',parent=w)
                return
            w.destroy()
            self.request('start',root=root,names=names)
        button(w,'Start recording',start,TEAL,WHITE).pack(fill='x')
        if not data['sessions']:
            return
        label(w,'SAVED SESSIONS',9,MUTED,True).pack(fill='x',pady=(16,6))
        past = ttk.Combobox(w,state='readonly',values=[stamp(s,True) for s in data['sessions']])
        past.current(0)
        past.pack(fill='x')
        def pick(delete=False):
            index = past.current()
            if delete and not messagebox.askyesno('Delete recording?',
                    'Remove this saved history? Project files and separate recovery backups will stay intact.',parent=w):
                return
            w.destroy()
            self.request('delete' if delete else 'open',root=root,start=data['sessions'][index],approved=delete)
        row = box(w)
        row.pack(fill='x',pady=(8,0))
        button(row,'Open read-only',pick).pack(side='left')
        button(row,'Delete recording',lambda:pick(True)).pack(side='right')

    def scope_example(self, changed=()):
        name = (changed or self.current['files'])[0]
        return name + (':coupon_discount' if name.endswith('.py') else ':calculateTotal')

    def claude(self):
        if self.current.get('claudeLinked'):
            self.claude_info(self.current)
            return
        w = self.dialog('Link Claude Code')
        label(w,'Attribute Claude edits in this recording',13,INK,True).pack(fill='x')
        label(w,'CodeTwin matches successful Edit and Write calls to saved changes in\n'
                'the selected files. Unmatched saves stay Unknown. Prompts and chat\n'
                'transcripts are excluded. Pause or Stop removes this temporary link.',
                10,MUTED,justify='left').pack(fill='x',pady=12)
        label(w,'Allowed file, function or method (optional)',10,INK,True).pack(fill='x')
        field = ttk.Combobox(w,values=self.current['files'],width=50)
        field.pack(fill='x',pady=(6,0))
        label(w,'Example   '+self.scope_example(),9,MUTED,wraplength=450).pack(fill='x',pady=(4,14))
        row = box(w)
        row.pack(fill='x')
        def create():
            scope = field.get().strip()
            w.destroy()
            self.request('claudeConnect',self.claude_info,approved=True,scope=scope)
        button(row,'Create session link',create,TEAL,WHITE).pack(side='left')
        button(row,'Cancel',w.destroy).pack(side='right')

    def claude_info(self, state):
        self.update(state)
        w = self.dialog('Claude Code session')
        location = state['settings']
        if sys.platform=='win32':
            shell = 'PowerShell'
            setting = "'" + location.replace("'", "''") + "'"
        else:
            shell = 'your terminal'
            setting = shlex.quote(location)
        command = 'claude --settings '+setting
        label(w,'Start a new Claude Code session',13,INK,True).pack(fill='x')
        label(w,'Use '+shell+' in this project folder',10,MUTED).pack(fill='x',pady=(12,3))
        label(w,state['root'],10,INK,True,wraplength=490,justify='left').pack(fill='x')
        if not shutil.which('claude'):
            label(w,'Claude Code was not found on PATH. The command requires Claude Code.',
                  9,'#9c4d0d',wraplength=490,justify='left').pack(fill='x',pady=(10,0))
        label(w,command,10,TEAL,wraplength=490,justify='left').pack(fill='x',pady=14)
        label(w,'Scope   /   '+(state.get('claudeScope') or 'Unspecified'),10,INK,True).pack(fill='x')
        label(w,'Keep CodeTwin open. Only this launch uses these hooks.\n'
                'Reconnect after pausing or to change scope. Existing Claude sessions\n'
                'and your project settings are unchanged.',10,MUTED,justify='left').pack(fill='x',pady=12)
        row = box(w)
        row.pack(fill='x')
        def copy():
            self.win.clipboard_clear()
            self.win.clipboard_append(command)
            copy_button.configure(text='Copied')
        def disconnect():
            w.destroy()
            self.request('claudeDisconnect')
        copy_button = button(row,'Copy command',copy,TEAL,WHITE)
        copy_button.pack(side='left')
        button(row,'Disconnect',disconnect).pack(side='left',padx=8)
        button(row,'Close',w.destroy).pack(side='right')

    def toggle(self):
        if self.current['state']=='recording':
            self.request('pause')
        elif messagebox.askyesno('Resume recording?',
                'Use current files as a fresh baseline? Changes during the pause will be skipped.',parent=self.win):
            self.request('resume')

    def scope(self):
        e = self.point()
        scope = simpledialog.askstring('Review scope',
            'Enter a filename or add a function or method name.\n'
            'Example   '+self.scope_example(e['changed'])+'\nLeave blank to list changes only.',
            initialvalue='pricing.py:coupon_discount' if self.current.get('example') else '',parent=self.win)
        if scope is not None:
            self.request('scope',lambda r:self.show(f"Scope review   /   #{e['id']}",'\n'.join(r['lines'])),
                         point=e['id'],scope=scope.strip())

    def label_change(self):
        e = self.point()
        if not e['changed']:
            self.error('Select a checkpoint that contains an edit.')
            return
        w = self.dialog('Label change')
        label(w,f"Who made change #{e['id']}?",12,INK,True).pack(pady=10)
        def choose(origin):
            w.destroy()
            self.request('label',point=e['id'],origin=origin)
        for name in ('Human','AI','Unknown'):
            button(w,name,lambda n=name:choose(n)).pack(fill='x',pady=3)

    def incidents(self):
        if not messagebox.askyesno('Review recurring errors?',
                'Group recorded test failures across saved sessions for this folder?',parent=self.win):
            return
        def results(r):
            lines = []
            for g in r['groups']:
                state = 'Resolved' if g['resolved'] else 'Open'
                lines.append(f"@@ {state}   /   {g['test']}")
                for attempt in g['attempts']:
                    lines.append(f"   {stamp(attempt['start'],True)}   #{attempt['checkpoint']}")
                if g['resolved']:
                    lines.append(f"PASS   {stamp(g['resolved']['start'],True)}   #{g['resolved']['checkpoint']}")
            self.show(f"{len(r['groups'])} incidents",'\n'.join(lines) or 'No confirmed failures in saved test runs.')
        self.request('incidents',results,approved=True)

    def exercise(self):
        w = self.dialog('Check an exercise')
        label(w,'Choose a self-contained exercise file',11,INK,True).pack(fill='x',pady=8)
        files = ttk.Combobox(w,values=self.current['files'],state='readonly',width=42)
        files.pack(fill='x',pady=6)
        files.current(0)
        def check(task):
            name = files.get()
            w.destroy()
            self.run('exercise',name=name,task=task)
        for title,task in [('Two Sum   /   two_sum(nums, target)','two_sum'),
                           ('Second largest   /   second_largest(nums)','second_largest')]:
            button(w,title,lambda t=task:check(t)).pack(fill='x',pady=4)

    def run(self, op, **extra):
        s = self.current
        explanation = {
          'test':'Run tests on the latest recorded version.',
          'exercise':'Execute the selected exercise from the latest recorded version.',
          'preview':'Replay from the first checkpoint of the current segment and verify a repair in temporary copies.',
          'apply':'Write the proposed change to disk and rerun tests. A restore point is saved before writing.',
          'undo':'Restore the previous file on disk if it still matches the last repair.'}
        message = explanation[op]+'\n\n'+', '.join(s['files'])
        if op in ('apply','undo'):
            message += '\n\nSave all editor buffers first. CodeTwin cannot see unsaved changes. Reload the editor after this operation.'
        if op!='undo' and s.get('nodeLanguage'):
            language = s['nodeLanguage']
            message += (f'\n\nCodeTwin will run your {language} files with node:test in temporary '
                        'folders using Node.js 22.18+. Run only trusted code. Tests run with your '
                        'account permissions and can access files outside those folders.')
            if language=='TypeScript':
                message += ('\n\nTypeScript requires erasable types and explicit .ts imports. '
                            'Node.js removes types without type checking.')
        elif op!='undo' and s.get('javaOnly'):
            message += ('\n\nCodeTwin will compile these files with JDK 17+ in temporary folders '
                        'and run each *Test.java main method with assertions enabled. '
                        'Run only trusted code. Java runs with your account permissions '
                        'and can access files outside those folders.')
        elif op!='undo':
            message += '\n\nRun only trusted code. Python can access this computer even from temporary copies.'
        if not messagebox.askyesno('Confirm action',message,parent=self.win,default='no'):
            return
        self.request(op,lambda value:self.result(op,value),approved=True,**extra)

    def result(self,op,r):
        if op=='preview':
            text = r['diff']+'\n\n' if r['diff'] else ''
            text += '\n'.join(r['log'])
            if r['verified']:
                text += '\n\n'+'\n'.join('PASS ×2   '+test for test in r['tests'])
                text += '\n\n'+('Review only. No files were changed.' if not r['canApply'] else
                                     'Check the diff above before applying. Only saved files can be verified.')
            self.current['canApply'] = r['canApply']
            self.show(r['reason'],text,True)
        elif op=='test':
            tests = [f"{'UNKNOWN' if r['status']=='incomplete' else 'FAIL' if t in r['failed'] else 'PASS'}   {t}"
                     for t in r['tests']]
            self.show(f"Tests   /   #{r['checkpoint']}   /   {r['status']}",'\n'.join(tests+[r.get('message','')]))
        elif op=='exercise':
            text = r['message']
            self.show('Exercise review',text)
            if r.get('hint') and messagebox.askyesno('Exercise',text+'\n\nWould you like a hint?',parent=self.win):
                text += '\n\n'+r['hint']
                self.show('Exercise review',text)
                if messagebox.askyesno('Hint',r['hint']+'\n\nShow the variable trace?',parent=self.win):
                    self.show('Exercise review',text+'\n\n'+'\n'.join(r['trace']))
        else:
            self.update(r)
            if op=='apply':
                self.note.configure(text='Verified and applied. Restore point   /   '+r['backup'])
            else:
                self.note.configure(text='Previous file restored. Reload it in your editor.')

    def close(self):
        if self.busy:
            messagebox.showinfo('Operation in progress','Wait for completion or cancel the checks first.',parent=self.win)
            return
        if self.current['state'] in ('recording','paused') and not self.client.closed:
            if messagebox.askyesno('Stop recording?', 'Save the last checkpoint and close CodeTwin?',parent=self.win):
                self.request('stop',lambda _:self.shutdown())
            return
        self.shutdown()

    def shutdown(self):
        self.win.after_cancel(self.timer)
        self.client.close()
        self.win.destroy()


if __name__=='__main__':
    window = tk.Tk()
    try:
        app = Desktop(window)
    except Exception as error:
        messagebox.showerror('CodeTwin could not start',str(error),parent=window)
        window.destroy()
        raise
    window.mainloop()
