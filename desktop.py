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
RUNNERS = {'auto': 'Built-in', 'vitest': 'Vitest', 'jest': 'Jest'}


def stamp(ms, date=False):
    return datetime.fromtimestamp(ms / 1000).strftime('%d %b %Y   %H:%M:%S' if date else '%H:%M:%S')


def insert_review(output, text):
    for tag, fg, bg in [('add', '#07614b','#dff7ec'), ('del','#a02d3e','#ffedf0'),
                        ('file','#365680','#eff4fd'), ('hint',TEAL,WHITE)]:
        output.tag_configure(tag, foreground=fg, background=bg)
    for line in text.split('\n'):
        tag = {'+ ':'add','- ':'del','@@':'file','PA':'hint'}.get(line[:2],'')
        output.insert('end',line+'\n',tag)


def insert_trace(output, result):
    evidence = result.get('evidence')
    path = result.get('logicPath')
    steps = [s for s in path[:8] if isinstance(s, str)] if isinstance(path, list) else []
    if evidence or steps:
        output.tag_configure('trace_title', foreground=TEAL, font=(FONT, 11, 'bold'), spacing3=5)
    if evidence:
        output.tag_configure('trace_value', background='#eff4fd', foreground=INK, spacing1=3, spacing3=3)
        output.tag_configure('trace_reason', font=(FONT, 10), foreground=INK, spacing1=5)
        title = 'Values unchanged' if evidence['before'] == evidence['after'] else 'State change'
        if result.get('category') == 'pattern_review':
            title = 'Static example'
        output.insert('end', f"Line {evidence['line']}   /   {title}\n", 'trace_title')
        output.insert('end', f"Before   {evidence['before']}\nAfter    {evidence['after']}\n", 'trace_value')
        output.insert('end', evidence['reason']+'\n\n', 'trace_reason')
    if steps:
        title = 'Modeled logic path' if result.get('category') == 'pattern_review' else 'Observed logic path'
        output.insert('end', title+'\n', 'trace_title')
        output.insert('end', '\n'.join(steps)+'\n\n')
    alternative = result.get('alternativePath')
    if isinstance(alternative, list) and alternative:
        output.insert('end', 'What if this decision changed? (modeled)\n', 'trace_title')
        output.insert('end', '\n'.join(s for s in alternative[:4] if isinstance(s, str))+'\n\n')
    if evidence or steps:
        heading = 'Illustrative path' if result.get('category') == 'pattern_review' else 'Variable trace'
        output.insert('end', heading+'\n', 'trace_title')
    output.insert('end', '\n'.join(result['trace']))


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
        self.repair_range = None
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
        self.tools['live'] = button(side, 'Live review', self.live_review, TEAL, WHITE)
        self.tools['live'].pack(fill='x', padx=14, pady=(14, 6))
        self.tools['impact'] = button(side, 'Review changes', self.impact, RAIL, WHITE)
        self.tools['impact'].pack(fill='x', padx=14, pady=(0, 6))
        self.live_panel = box(side, WHITE)
        self.live_status = label(self.live_panel, '', 10, TEAL, True)
        self.live_status.pack(fill='x', padx=10, pady=(8, 4))
        feedback = box(self.live_panel)
        feedback.pack(fill='x', pady=(0, 6))
        self.live_text = tk.Text(feedback, height=6, width=12, wrap='word', state='disabled',
            fg=INK, bg=WHITE, bd=0, highlightthickness=0, padx=10, font=(FONT, 10))
        scroll = ttk.Scrollbar(feedback, command=self.live_text.yview)
        scroll.pack(side='right', fill='y')
        self.live_text.configure(yscrollcommand=scroll.set)
        self.live_text.pack(fill='x', expand=True)
        self.live_hint = button(self.live_panel, 'Hint', self.next_hint, RAIL, WHITE)
        self.live_trace = button(self.live_panel, 'Trace', self.show_trace, BG)
        self.live_compare = button(self.live_panel, 'Compare edits', self.compare_edits, TEAL, WHITE)
        self.hints_seen = 0
        self.checkpoint_title = label(side, 'CHECKPOINTS', 10, MUTED, True)
        self.checkpoint_title.pack(fill='x', padx=17, pady=(12, 10))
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
        tool(actions,'preview','Preview recovery',self.preview,TEAL,WHITE)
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
        self.body.tag_configure('incident_link', foreground=TEAL, underline=True)
        self.body.tag_configure('incident_focus', background='#dff7ec')
        self.body.tag_bind('incident_link','<Enter>',lambda _:self.body.configure(cursor='hand2'))
        self.body.tag_bind('incident_link','<Leave>',lambda _:self.body.configure(cursor='xterm'))
        self.body.bind('<Button-1>', self.open_incident)
        self.body.bind('<Return>', self.open_incident)
        self.body.bind('<Tab>', lambda _:self.next_incident(1))
        self.body.bind('<Shift-Tab>', lambda _:self.next_incident(-1))
        self.show('Start with the checkout example',
                  'A shopper spends ₹500. The checkout charges ₹540.\n\n'
                  '1   Choose Try checkout to open three recorded versions.\n'
                  '2   Inspect the coupon and membership changes.\n'
                  '3   Choose Preview recovery to test a correction in copies.\n\n'
                  'Or use Open folder to record your own project.\n'
                  'Choose .py, .java, .js, .ts, .jsx or .tsx files across folders.\n'
                  'Review changes with Scope or use Link Claude to track AI edits.\n'
                  'For recovery, include your source files and their tests.\n'
                  'Use the built-in runner or choose an installed Jest or Vitest runner.')
        self.timer = window.after(700, self.poll)

    def show(self, title, text, preview=False, repair_range=None, trace_result=None):
        self.showing_preview = preview
        self.repair_range = repair_range
        self.heading.configure(text=title)
        self.incident_links = None
        self.body.configure(state='normal', cursor='xterm')
        self.body.delete('1.0','end')
        insert_review(self.body, text)
        if trace_result:
            self.body.insert('end', '\n')
            insert_trace(self.body, trace_result)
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
            if s.get('runner') in ('jest','vitest'):
                note = ('Select JavaScript, TypeScript or React sources with .test or .spec files '
                        'for '+RUNNERS[s['runner']]+'.')
            elif any(n.endswith(('.jsx','.tsx')) for n in s['files']):
                note = 'For React tests, select Jest or Vitest when opening the project.'
            elif java_only:
                note = 'Select Java sources and a *Test.java class with a main method in the default package.'
            elif node_language:
                ext = 'ts' if node_language == 'TypeScript' else 'js'
                if len(s['files']) > 32:
                    note = f'Select up to 32 {node_language} files, including the tests.'
                elif any(n.lower().endswith('.spec.'+ext) for n in s['files']):
                    note = f'For .spec files, choose Jest or Vitest. The built-in runner uses *.test.{ext}.'
                else:
                    note = (f'Select {node_language} source files and a *.test.{ext} file '
                            'using node:test with assertions. Requires Node.js 22.18+.')
            elif any('/' in n and n.endswith(('.java','.py')) for n in s['files']):
                note = 'Review only. Python and Java recovery requires files directly in the project folder.'
            else:
                note = 'Review only. For tests and recovery, record one language with its tests.'
            self.review_note.configure(text=note)
            self.recovery_bar.pack_forget()
            self.review_note.pack(fill='x')
        else:
            self.review_note.pack_forget()
            self.recovery_bar.pack(fill='x')
        events = s['events']
        allowed = dict(checkpoint=recording,pause=recording or paused,stop=recording or paused,
            impact=testable and len(events)>1 and events[-2]['segment']==events[-1]['segment'],
            apply=recovery and recording and self.showing_preview and s.get('canApply'),
            reject=recovery and self.showing_preview,
            undo=recovery and recording and s.get('canUndo'),test=testable,preview=testable and len(s['events'])>1,
            scope=active and len(s['events'])>1,label=recording,exercise=active and python_only,
            live=recording and (testable or python_only or s.get('live')),
            incidents=bool(s.get('root')),claude=recording)
        for key, control in self.tools.items():
            control.configure(state='normal' if not self.busy and allowed[key] else 'disabled')
        self.tools['preview'].configure(text='Preview repair' if self.repair_range else 'Preview recovery')
        self.tools['live'].configure(text='Stop live review' if s.get('live') else 'Live review')
        self.tools['pause'].configure(text='Resume' if paused else 'Pause')
        self.tools['claude'].configure(text='Claude link' if s.get('claudeLinked') else 'Link Claude',
                                       fg=LIME if s.get('claudeLinked') else WHITE)
        self.cancel.configure(state='normal' if self.busy in ('preview','test','exercise','impact','repair') else 'disabled')

    def request(self, op, fn=None, **data):
        if self.busy or self.client.closed:
            return
        self.busy = op
        self.enable()
        self.note.configure(text='Comparing tests in temporary copies…' if op=='impact'
                            else 'Working locally   /   '+op.capitalize()+'…')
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
        selection = self.events.curselection()
        # Follow new saves only while the newest checkpoint is selected.
        pinned = (self.point() if selection and selection[0] > 0 and
                  previous.get('start') == s.get('start') and previous.get('root') == s.get('root')
                  else None)
        self.current = s
        self.enable()
        if previous.get('live') != s.get('live'):
            self.hints_seen = 0
            self.display_live()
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
        runner = RUNNERS.get(s.get('runner'))
        prefix = runner+'   /   ' if runner and runner!='Built-in' else ''
        self.subtitle.configure(text=prefix+'   /   '.join(s['files']))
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
        if (previous.get('start')!=s['start'] or previous.get('root')!=s.get('root')
                or previous['events']!=s['events']):
            self.events.delete(0,'end')
            for e in reversed(s['events']):
                self.events.insert('end',f"  #{e['id']:02}    {stamp(e['at'])}    {e['origin']}")
            index = len(s['events']) - 1 - pinned['id'] if pinned else 0
            self.events.selection_set(index)
            self.events.see(index)
            # Keep the report snapshot visible while the same recording continues.
            if (self.incident_links is not None and previous.get('start')==s['start']
                    and previous.get('root')==s.get('root')):
                return
            if pinned != self.point() or self.repair_range:
                self.select()
        elif previous['state']!=s['state'] and (self.showing_preview or self.repair_range):
            self.dismiss()

    def point(self):
        sel = self.events.curselection()
        return self.current['events'][-1-(sel[0] if sel else 0)]

    def select(self, event=None):
        if self.busy or not self.current['events']:
            return
        e = self.point()
        self.incident_links = None
        self.repair_range = None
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
        head = box(w)
        head.pack(fill='x')
        runners = ['auto'] + [r for r in ('vitest','jest') if r in data.get('runners',[])]
        runner = ttk.Combobox(head,state='readonly',width=12,values=[RUNNERS[r] for r in runners])
        runner.current(0)
        runner.pack(side='right')
        label(head,'Test runner',10,MUTED).pack(side='right',padx=8)
        label(head,Path(root).name,15,INK,True,width=20).pack(side='left',fill='x',expand=True)
        help_text = label(w,'',10,MUTED,justify='left',wraplength=595)
        help_text.pack(fill='x',pady=8)

        def explain(event=None):
            if runner.current()==0:
                hint = ('Use test_*.py or *Test.java in the root, or .test.js / .test.ts with node:test.\n'
                        'Built-in checks use selected files only. Choose installed Jest or Vitest for React.')
            else:
                hint = (runner.get()+' runs .test and .spec files in Node using your installed dependencies.\n'
                        'Include imported files. Checks use temporary copies and skip project configuration.')
            help_text.configure(text=hint)
        runner.bind('<<ComboboxSelected>>',explain)
        explain()

        search = box(w)
        search.pack(fill='x',pady=(0,6))
        label(search,'Find files',10,INK,True).pack(side='left')
        query = tk.StringVar(w)
        field = ttk.Entry(search,textvariable=query)
        field.pack(side='left',fill='x',expand=True,padx=10)
        field.focus_set()
        only_selected = tk.BooleanVar(w)
        ttk.Checkbutton(search,text='Selected only',variable=only_selected).pack(side='right')
        panel = box(w,WHITE)
        panel.pack(fill='both',expand=True)
        items = tk.Listbox(panel,selectmode='multiple',height=10,width=67,exportselection=False,
                           relief='flat',bg=WHITE,fg=INK,font=(MONO,11),selectbackground=TEAL)
        horizontal = ttk.Scrollbar(panel,orient='horizontal',command=items.xview)
        horizontal.pack(side='bottom',fill='x')
        vertical = ttk.Scrollbar(panel,command=items.yview)
        vertical.pack(side='right',fill='y')
        items.configure(xscrollcommand=horizontal.set,yscrollcommand=vertical.set)
        items.pack(fill='both',expand=True)
        counts = label(w,'',9,TEAL,True)
        counts.pack(fill='x',pady=(5,0))
        chosen = set()
        visible = []

        def remember(event=None):
            chosen.difference_update(visible)
            chosen.update(visible[i] for i in items.curselection())
            text = f'{len(chosen)} selected   /   {len(visible)} shown   /   {len(data["files"])} files'
            counts.configure(text=text if data['files'] else 'No supported files found in this folder.')

        def filter_files(*_):
            remember()
            term = query.get().strip().replace('\\','/').casefold()
            selected = only_selected.get()
            visible[:] = [n for n in data['files'] if (not selected or n in chosen) and term in n.casefold()]
            items.delete(0,'end')
            if visible:
                items.insert('end',*visible)
            for i,name in enumerate(visible):
                if name in chosen:
                    items.selection_set(i)
            items.xview_moveto(0)
            remember()

        items.bind('<<ListboxSelect>>',remember)
        query.trace_add('write',filter_files)
        only_selected.trace_add('write',filter_files)
        filter_files()
        label(w,'Selected source is saved in ~/.codetwin/desktop. Exclude secrets. Fast saves may merge.\n'
                'Limits   128 KiB per file   /   256 KiB total   /   120 checkpoints',
                9,MUTED,justify='left').pack(fill='x',pady=(4,9))

        def start():
            remember()
            names = [n for n in data['files'] if n in chosen]
            if not names:
                messagebox.showinfo('Select files','Select at least one source file.',parent=w)
                return
            selected_runner = runners[runner.current()]
            w.destroy()
            self.request('start',root=root,names=names,runner=selected_runner)
        button(w,'Start recording',start,TEAL,WHITE).pack(fill='x')
        if not data['sessions']:
            return
        row = box(w)
        row.pack(fill='x',pady=(12,0))
        label(row,'Saved sessions',9,MUTED,True).pack(side='left')
        past = ttk.Combobox(row,state='readonly',values=[stamp(s,True) for s in data['sessions']])
        past.current(0)
        past.pack(side='left',fill='x',expand=True,padx=8)
        def pick(delete=False):
            index = past.current()
            if delete and not messagebox.askyesno('Delete recording?',
                    'Remove this saved history? Project files and separate recovery backups will stay intact.',parent=w):
                return
            w.destroy()
            self.request('delete' if delete else 'open',root=root,start=data['sessions'][index],approved=delete)
        button(row,'Open read-only',pick).pack(side='left',padx=(0,8))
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
        folder = self.current['root']
        warning = (f"Compare test results from saved sessions for this folder?\n\n{folder}\n\n"
                   "Comparisons stay local. Open a linked checkpoint to inspect its changes. "
                   "CodeTwin won't run tests or edit files.")
        if not messagebox.askyesno('Review failure history?', warning, parent=self.win, default='no'):
            return

        def results(r):
            self.show('Failure history', '\n'.join(r['lines']))
            self.incident_links = {link['line']: link for link in r['links']}
            for line in self.incident_links:
                self.body.tag_add('incident_link', f'{line}.0', f'{line}.end')
            if self.incident_links:
                self.body.mark_set('insert', '1.0')
                self.body.focus_set()
                self.note.configure(text='Select an underlined change or use Tab and Enter to open it.')

        self.request('incidents', results, approved=True)

    def next_incident(self, step):
        if not self.incident_links:
            return
        here = int(self.body.index('insert').split('.')[0])
        self.body.tag_remove('incident_focus','1.0','end')
        for line in sorted(self.incident_links, reverse=step<0):
            if (line-here)*step>0:
                self.body.mark_set('insert',f'{line}.0')
                self.body.tag_add('incident_focus',f'{line}.0',f'{line}.end')
                self.body.see('insert')
                break
        else:
            target = self.body.tk_focusNext() if step>0 else self.body.tk_focusPrev()
            if target:
                target.focus_set()
        return 'break'

    def open_incident(self, event):
        if not self.incident_links or self.busy:
            return
        index = self.body.index(f'@{event.x},{event.y}' if event.num==1 else 'insert')
        line = int(index.split('.')[0])
        if line not in self.incident_links or (event.num==1 and 'incident_link' not in self.body.tag_names(index)):
            return
        link = self.incident_links[line]
        self.body.mark_set('insert', f'{line}.0')
        self.body.tag_remove('incident_focus','1.0','end')
        self.body.tag_add('incident_focus',f'{line}.0',f'{line}.end')

        def display(r):
            w = self.dialog('Earlier checkpoint changes')
            title = f"{stamp(link['start'],True)}   /   #{link['before']} to #{link['point']}   /   Read only"
            label(w, title, 11, INK, True).pack(fill='x', pady=6)
            button(w, 'Close', w.destroy).pack(side='bottom', pady=8)
            output = tk.Text(w, height=20, width=78, wrap='word', font=(MONO,10), fg=INK, bg=WHITE)
            scroll = ttk.Scrollbar(w, command=output.yview)
            scroll.pack(side='right', fill='y')
            output.configure(yscrollcommand=scroll.set)
            output.pack(fill='both', expand=True)
            output.insert('end', r['diff'])
            output.configure(state='disabled')
            output.focus_set()

        self.request('incidentDiff', display, approved=True, start=link['start'],
                     before=link['before'], point=link['point'])
        return 'break'

    def live_review(self):
        if self.current.get('live'):
            self.request('liveStop')
            return
        w = self.dialog('Live review')
        label(w, 'Check now and after every save', 12, INK, True).pack(fill='x', pady=8)

        history = tk.BooleanVar(w, value=False)

        def start(mode, **options):
            target = (options['name']+' / '+options['task'] if mode=='exercise'
                      else 'Project tests / '+RUNNERS.get(self.current.get('runner'), 'Built-in'))
            action = 'CodeTwin will run the selected code now and on future saves, including AI edits.'
            if options.get('task')=='auto':
                target = options['name']+' / Auto-detect exercise'
                action = ('CodeTwin will check this file now and on future saves, including AI edits. '
                          'It will run the entire Python file when it recognizes an exercise. '
                          'Changing exercises in this file needs no further approval.')
            warning = (target+'\n'+self.current['root']+'\n\n'
                       'Run only trusted code. '+action+' Code and dependencies run with your '
                       'account permissions and can access files outside the project.\n\n'
                       'Pausing or stopping turns off live review. Resume requires separate '
                       'approval to turn it back on.')
            if options.get('task')=='patterns':
                warning = (options['name']+' / Check patterns only\n'+self.current['root']+
                           '\n\nCodeTwin will inspect this file now and on future saves without '
                           'running your code or grading it. Pausing or stopping turns off live review.')
            if mode=='tests' and history.get():
                options['historyHints'] = True
                warning += ('\n\nShow earlier fixes is on. CodeTwin will compare failures with saved '
                            'test results from earlier sessions for this folder on this computer.')
            if messagebox.askyesno('Enable live review?', warning, parent=w, default='no'):
                w.destroy()
                self.request('liveStart', approved=True, mode=mode, **options)

        if self.current['pythonOnly']:
            self.exercise_picker(w, lambda name,task:start('exercise', name=name, task=task), live=True)
        if self.tools['test']['state']=='normal':
            color, text = (WHITE, INK) if self.current['pythonOnly'] else (TEAL, WHITE)
            tk.Checkbutton(w, text='Show earlier fixes', variable=history, bg=BG, fg=INK,
                           activebackground=BG, font=(FONT,10), anchor='w').pack(fill='x', pady=(6,0))
            button(w, 'Watch project tests', lambda:start('tests'), color, text).pack(fill='x', pady=6)
        button(w, 'Cancel', w.destroy, BG).pack(pady=(8, 0))

    def display_live(self):
        live = self.current.get('live')
        self.live_hint.pack_forget()
        self.live_trace.pack_forget()
        self.live_compare.pack_forget()
        if not live:
            self.live_panel.pack_forget()
            return
        self.live_panel.pack(before=self.checkpoint_title, fill='x', padx=14)
        failed = live['status']=='failed'
        self.live_status.configure(text=f"#{live['point']}   /   {live['status'].capitalize()}",
            fg='#a02d3e' if failed else TEAL if live['status']=='passed' else MUTED)
        lines = [live['message']]
        change = live.get('trajectory')
        if change:
            lines.insert(0, change['summary'])
            if change.get('before') is not None and change.get('after') is not None:
                self.live_compare.pack(side='bottom', fill='x', padx=8, pady=(0,8))
        if live.get('detected'):
            symbol = live.get('symbol') or live['detected']
            task = live['detected'].replace('_', ' ').title()
            lines.insert(0, 'Detected '+symbol+(' / '+task if symbol!=live['detected'] else ''))
        if live['streak'] > 1:
            lines.append(f"Repeated on {live['streak']} checks.")
        if len(live['failed']) > 1:
            lines.extend(live['failed'])
        if failed or live['status']=='advisory':
            lines.extend(f'\nHint {n}   {hint}' for n,hint in enumerate(live['hints'][:self.hints_seen],1))
            if self.hints_seen < len(live['hints']):
                self.live_hint.configure(text='Next hint' if self.hints_seen else 'Hint')
                self.live_hint.pack(side='left', padx=8, pady=(0,8))
            if live['trace']:
                self.live_trace.pack(side='left', padx=8, pady=(0,8))
        self.live_text.configure(state='normal')
        self.live_text.delete('1.0', 'end')
        self.live_text.insert('end', '\n'.join(lines))
        self.live_text.yview('end' if self.hints_seen else '1.0')
        self.live_text.configure(state='disabled')

    def next_hint(self):
        self.hints_seen += 1
        self.display_live()

    def exercise_output(self, title, heading):
        w = self.dialog(title)
        label(w, heading, 11, INK, True, wraplength=530, justify='left').pack(fill='x', pady=6)
        button(w, 'Close', w.destroy).pack(side='bottom', pady=8)
        output = tk.Text(w, height=18, width=68, wrap='word', font=(MONO, 10), fg=INK, bg=WHITE,
                         padx=12, pady=10, bd=0, highlightthickness=0)
        scroll = ttk.Scrollbar(w, command=output.yview)
        scroll.pack(side='right', fill='y')
        output.configure(yscrollcommand=scroll.set)
        output.pack(fill='both', expand=True)
        return output

    def compare_edits(self):
        live = self.current.get('live')
        if self.busy or not live or not self.live_compare.winfo_ismapped():
            return
        start = self.current['start']
        change = live['trajectory']
        before, after = change['before'], change['after']

        def show_diff(result):
            if (self.client.closed or self.busy or self.current.get('start') != start or
                    self.current.get('live') != live or self.win.grab_current()):
                return
            heading = f"{live['name']}   /   #{before} to #{after}   /   Read-only"
            output = self.exercise_output('Compare edits', heading)
            insert_review(output, result['diff'])
            output.configure(state='disabled')

        self.client.send('exerciseDiff', show_diff, point=live['point'], before=before, after=after)

    def show_trace(self):
        live = self.current['live']
        symbol = live.get('symbol') or live.get('detected') or live['task']
        output = self.exercise_output('Exercise trace', f"#{live['point']}   /   {live['name']}   /   {symbol}")
        insert_trace(output, live)
        output.configure(state='disabled')

    def exercise_picker(self, w, check, live=False):
        label(w, 'Choose a self-contained Python file', 10, MUTED).pack(fill='x')
        files = ttk.Combobox(w, values=self.current['files'], state='readonly', width=42)
        files.pack(fill='x', pady=6)
        files.current(0)
        actions = box(w, WHITE)
        actions.pack(fill='x', pady=4)
        auto = button(actions, 'Auto-detect exercise',
                      lambda:check(files.get(), 'auto'), TEAL, WHITE)
        auto.pack(side='left', expand=True, fill='x')
        button(actions, 'Check patterns only', lambda:check(files.get(), 'patterns')).pack(
            side='left', expand=True, fill='x', padx=(5, 0))
        auto.focus_set()
        label(w, 'Review algorithm patterns and unfinished solutions without running code.', 10, MUTED).pack(
            fill='x', pady=(6, 4))
        guide = box(w, WHITE)
        guide.pack(fill='x', pady=(0, 6))
        signatures = ('second_largest(nums)', 'two_sum(nums, target)',
                      'binary_search(nums, target)', 'valid_parentheses(s)',
                      'is_palindrome(s)', 'max_subarray(nums)',
                      'move_zeroes(nums)', 'contains_duplicate(nums)',
                      'daily_temperatures(temperatures)', 'length_of_longest_substring(s)')
        for i, signature in enumerate(signatures):
            label(guide, signature, 9).grid(row=i//2, column=i%2, sticky='w', padx=10, pady=2)
        label(w, 'Or choose a specific exercise', 10, MUTED).pack(fill='x')
        for title, task, args in [('Two Sum','two_sum','nums, target'),
                                  ('Second largest','second_largest','nums')]:
            prefix = 'Watch ' if live else title+'   /   '
            button(w, f'{prefix}{task}({args})',
                   lambda t=task:check(files.get(), t)).pack(fill='x', pady=3)

    def exercise(self):
        w = self.dialog('Check an exercise')
        def check(name, task):
            w.destroy()
            self.run('exercise', name=name, task=task)
        self.exercise_picker(w, check)
        button(w, 'Cancel', w.destroy, BG).pack(pady=(8, 0))

    def impact(self):
        events = self.current['events']
        latest = events[-1]
        earlier = [e for e in events[:-1] if e['segment']==latest['segment']]
        if not earlier:
            return
        w = self.dialog('Review changes')
        label(w, 'Did earlier tests catch a regression?', 13, INK, True).pack(fill='x')
        label(w, 'Compare from', 10, MUTED).pack(fill='x', pady=(14, 3))

        def describe(e):
            return f"#{e['id']}    {stamp(e['at'])}    {e['origin']}    /    {e['reason']}"

        source = ttk.Combobox(w, state='readonly', width=58, values=[describe(e) for e in earlier])
        source.current(0)
        source.pack(fill='x')
        label(w, 'Through the latest checkpoint', 10, MUTED).pack(fill='x', pady=(10, 3))
        label(w, describe(latest), 10, INK, True).pack(fill='x')
        label(w, 'Run both versions with their own tests. If the tests changed, also check '
                 'the latest code against the earlier tests. CodeTwin leaves project files unchanged.',
              10, MUTED, wraplength=430, justify='left').pack(fill='x', pady=14)
        row = box(w)
        row.pack(fill='x')

        def compare():
            baseline = earlier[source.current()]['id']
            w.destroy()
            if self.current['events'][-1] != latest:
                self.error('The latest checkpoint changed. Open Review changes again.')
                return
            self.run('impact', baseline=baseline, latest=latest['id'])

        button(row, 'Run comparison', compare, TEAL, WHITE).pack(side='left')
        button(row, 'Cancel', w.destroy, BG).pack(side='right')

    def preview(self):
        if self.repair_range:
            self.run('repair', **self.repair_range)
        else:
            self.run('preview')

    def run(self, op, **extra):
        s = self.current
        explanation = {
          'test':'Run tests on the latest recorded version.',
          'impact':'Compare saved versions.',
          'exercise':'Execute the selected exercise from the latest recorded version.',
          'repair':'Try a source repair in temporary copies using the original and latest tests.',
          'preview':'Replay from the first checkpoint of the current segment and verify a repair in temporary copies.',
          'apply':'Write the proposed change to disk and rerun tests. A restore point is saved before writing.',
          'undo':'Restore the previous file on disk if it still matches the last repair.'}
        message = explanation[op]+'\n\n'+', '.join(s['files'])
        if op=='impact':
            message = (f"Run up to three test suites using code and tests from checkpoints "
                       f"#{extra['baseline']} and #{extra['latest']} in temporary copies?\n\n"
                       "Only continue if you trust both versions. They run with your account permissions "
                       "and can access files outside the project.\n\n"+', '.join(s['files']))
        if op=='repair':
            message += (f"\n\nReplay saved code from #{extra['baseline']} through #{extra['latest']}. "
                        "CodeTwin will leave test files unchanged. Run only trusted code. "
                        "Each version runs with your account permissions and can access files outside the project.")
        if op=='apply' and self.repair_range:
            message += '\n\nVerify the repair with the original and latest tests. Test files stay unchanged.'
        if op=='exercise' and extra.get('task')=='auto':
            message = ('Auto-detect an exercise in '+extra['name']+' at the latest checkpoint. '
                       'If recognized, the entire Python file will run once with your account permissions.')
        if op in ('apply','undo'):
            message += '\n\nSave all editor buffers first. CodeTwin cannot see unsaved changes. Reload the editor after this operation.'
        if op!='undo' and s.get('runner') in ('jest','vitest'):
            runner = RUNNERS[s['runner']]
            message += (f'\n\n{runner} will run the selected tests in Node with your installed '
                        'dependencies. CodeTwin uses temporary copies and skips project configuration. '
                        'Run only trusted code. Tests and dependencies run with your account permissions '
                        'and can access files outside those folders.')
        elif op!='undo' and s.get('nodeLanguage'):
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
        elif op=='exercise' and extra.get('task')=='patterns':
            message = ('Check patterns in '+extra['name']+' at the latest checkpoint? '
                       'CodeTwin will inspect the source without running or grading it.')
        elif op not in ('undo','impact','repair'):
            message += '\n\nRun only trusted code. Python can access this computer even from temporary copies.'
        if not messagebox.askyesno('Confirm action',message,parent=self.win,default='no'):
            return
        self.request(op,lambda value:self.result(op,value),approved=True,**extra)

    def result(self,op,r):
        if op=='repair':
            conflicts = r['conflicts']
            verified = r['verified'] and not conflicts
            sections = []
            if conflicts:
                sections.append('Conflicting tests\n'+'\n'.join(conflicts)+
                                '\n\nInspect these tests and confirm the expected behavior before trying another repair. '
                                'This change cannot be applied.')
            if r['diff']:
                sections.append(r['diff'])
            if r['log']:
                sections.append('\n'.join(r['log']))
            if verified:
                for title, tests in [('Original tests',r['originalTests']), ('Latest tests',r['tests'])]:
                    sections.append(title+'\n'+'\n'.join('PASS x2   '+test for test in tests))
                sections.append('Review the diff before applying. Test files stay unchanged.' if r['canApply']
                                else 'Review only. No files were changed.')
            self.current['canApply'] = verified and r['canApply']
            self.show(r['reason'], '\n\n'.join(sections), True, self.repair_range)
        elif op=='preview':
            text = r['diff']+'\n\n' if r['diff'] else ''
            text += '\n'.join(r['log'])
            if r['verified']:
                text += '\n\n'+'\n'.join('PASS ×2   '+test for test in r['tests'])
                text += '\n\n'+('Review only. No files were changed.' if not r['canApply'] else
                                     'Check the diff above before applying. Only saved files can be verified.')
            self.current['canApply'] = r['canApply']
            self.show(r['reason'],text,True)
        elif op=='impact':
            summary = f"Changes   /   #{r['baseline']} to #{r['checkpoint']}"
            repair_range = None
            if r['status'] in ('masked','regression') and r['regressions'] and r['testEdits']:
                repair_range = dict(baseline=r['baseline'], latest=r['checkpoint'])
                summary += '\nChoose Preview repair to check a source change against both test suites.'
            self.show(r['headline'], summary+'\n\n'+'\n'.join(r['lines']), repair_range=repair_range)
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
                latest = r['hint']
                for hint in r.get('hints', [])[1:]:
                    if not messagebox.askyesno('Hint',latest+'\n\nShow the next hint?',parent=self.win,default='no'):
                        break
                    latest = hint
                    text += '\n\n'+hint
                    self.show('Exercise review',text)
                if r.get('trace') and messagebox.askyesno('Hint',latest+'\n\nShow the variable trace?',parent=self.win):
                    self.show('Exercise review',text,trace_result=r)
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
