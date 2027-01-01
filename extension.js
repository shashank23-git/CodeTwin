'use strict';
Object.defineProperty(exports, "__esModule", { value: true });
exports.activate = activate;
const vscode = require('vscode');
const { workspace: ws, window: ui, commands: cmd, Uri } = vscode;
const fs = require('node:fs');
const path = require('node:path');
const C = require('./core');
const engine = require('./engine');
const history_1 = require("./history");
const { run } = require('./worker');
const { ExerciseHistory } = require('./exercise-history');
const { checkout } = require('./example');
function activate(context) {
    const archive = new history_1.History(context.storageUri?.fsPath);
    const sub = (...entries) => context.subscriptions.push(...entries);
    const output = ui.createOutputChannel('CodeTwin');
    const signal = new vscode.EventEmitter();
    const bar = ui.createStatusBarItem(vscode.StatusBarAlignment.Left, 80);
    bar.command = 'codetwin.menu';
    bar.tooltip = 'CodeTwin • session controls';
    const views = new Map();
    let exerciseHistory = new ExerciseHistory();
    let exerciseSession;
    let session, root, chosen = [], nonce = 0, busy = false;
    const time = ms => Math.floor(ms / 60000) + 'm ' + Math.floor(ms / 1000 % 60) + 's';
    const showError = e => ui.showErrorMessage('CodeTwin · ' + e.message);
    const entry = (label, icon, command, args = [], desc = '') => {
        const row = new vscode.TreeItem(label);
        row.iconPath = new vscode.ThemeIcon(icon);
        row.description = desc;
        row.command = { title: label, command: 'codetwin.' + command, arguments: args };
        return row;
    };
    const rows = () => {
        const s = session;
        if (!s)
            return [entry('Record Python files', 'record', 'start'), entry('Explore checkout', 'play-circle', 'example'), entry('Saved sessions', 'history', 'history'), entry('Check exercise', 'lightbulb', 'exercise')];
        const active = s.state === 'recording';
        const r = [entry(s.example ? 'Checkout · fixture' : s.readonly ? 'Saved session' : 'Session · ' + s.state, 'pulse', 'summary', [], s.events.length + ' checkpoints')];
        if (s.state !== 'stopped')
            r.push(entry(active ? 'Pause capture' : 'Resume capture', active ? 'debug-pause' : 'debug-start', 'toggle'));
        if (active)
            r.push(entry('Capture checkpoint', 'bookmark', 'capture'));
        r.push(entry(busy ? 'Running checks…' : 'Preview recovery', 'beaker', 'preview'), entry('Compare checkpoints', 'diff', 'compare'), entry('Session controls', 'settings-gear', 'menu'));
        for (const e of [...s.events].reverse()) {
            const row = entry('#' + e.id + '  ' + e.reason, 'git-commit', 'inspect', [e.id], e.id ? e.origin : '');
            row.tooltip = new Date(e.at).toLocaleTimeString() + ' · ' + (e.changed.join(', ') || 'Snapshot');
            r.push(row);
        }
        return r;
    };
    function tick() {
        const s = session;
        bar.text = !s ? '$(history) CodeTwin' : s.state === 'recording' ? '$(record) CodeTwin  ' + time(C.times(s).active) :
            '$(history) CodeTwin · ' + (s.example ? 'Demo' : s.state);
        bar.show();
    }
    function refresh() {
        signal.fire(undefined);
        tick();
        if (session && !session.example && !session.readonly) {
            try {
                archive.save(session);
            }
            catch (err) {
                C.pause(session);
                tick();
                showError(err);
            }
        }
        if (session !== exerciseSession || session?.state !== 'recording') {
            exerciseHistory = new ExerciseHistory();
            exerciseSession = session;
        }
    }
    const timer = setInterval(tick, 5000);
    sub(bar, output, signal, { dispose: () => clearInterval(timer) }, ui.registerTreeDataProvider('codetwin.timeline', { onDidChangeTreeData: signal.event, getChildren: x => x ? [] : rows(), getTreeItem: x => x }), ws.registerTextDocumentContentProvider('codetwin', { provideTextDocumentContent: uri => views.get(uri.toString()) ?? 'Snapshot unavailable' }));
    function snapshot(name, content) {
        const u = Uri.parse('codetwin:/' + (++nonce) + '/' + name);
        views.set(u.toString(), content);
        return u;
    }
    function diff(a, b, label) {
        const name = label.name;
        return cmd.executeCommand('vscode.diff', snapshot(name, a[name]), snapshot(name, b[name]), label.text, { preview: true });
    }
    function folder() {
        const list = ws.workspaceFolders || [];
        if (!ws.isTrusted || list.length !== 1 || list[0].uri.scheme !== 'file' || ws.isVirtualWorkspace)
            throw Error('Open one trusted, local Python folder.');
        return list[0].uri.fsPath;
    }
    function read() {
        if (folder() !== root)
            throw Error('Workspace changed. Start a fresh session.');
        const files = {};
        let size = 0;
        for (const name of chosen) {
            const file = path.join(root, name);
            const st = fs.lstatSync(file);
            if (!st.isFile() || st.size > 128 * 1024)
                throw Error('Only regular .py files up to 128 KiB are supported.');
            const doc = ws.textDocuments.find(d => d.uri.scheme === 'file' && d.uri.fsPath === file);
            const value = doc ? doc.getText() : fs.readFileSync(file, 'utf8');
            size += Buffer.byteLength(value, 'utf8');
            if (Buffer.byteLength(value) > 128 * 1024 || size > 256 * 1024 || value.includes('\0') || value.includes('\ufffd'))
                throw Error('Select smaller UTF-8 files (256 KiB total).');
            files[name] = value;
        }
        return files;
    }
    async function pickEvent(pool, placeholder) {
        const value = await ui.showQuickPick([...pool].reverse().map(e => ({
            label: '#' + e.id + ' · ' + e.reason, description: e.changed.join(', '), event: e
        })), { placeHolder: placeholder });
        return value?.event;
    }
    async function compareEvents(a, b) {
        if (!a || !b)
            return;
        const names = Object.keys(a.files).filter(f => a.files[f] !== b.files[f]);
        if (!names.length)
            return ui.showInformationMessage('No differences between these versions.');
        const name = names.length === 1 ? names[0] : await ui.showQuickPick(names, { placeHolder: 'Choose a file to compare' });
        if (name)
            return diff(a.files, b.files, { name, text: name + ' · #' + a.id + ' ↔ #' + b.id });
    }
    function current() { if (!session)
        throw Error('Start a session or open the checkout example first.'); return session; }
    function capture(reason, force = false) {
        const s = current();
        if (s.state !== 'recording')
            return;
        if (s.events.length >= 120) {
            C.stop(s);
            refresh();
            throw Error('120 checkpoint limit reached. Recording stopped.');
        }
        try {
            const e = C.capture(s, read(), reason, Date.now(), force);
            if (e)
                refresh();
        }
        catch (e) {
            C.pause(s);
            refresh();
            throw e;
        }
    }
    async function confirmReplace() {
        return !session || await ui.showWarningMessage('Leave the current session and switch views? Saved checkpoints remain in this workspace.', { modal: true }, 'Replace') === 'Replace';
    }
    function openView() { refresh(); return cmd.executeCommand('codetwin.timeline.focus'); }
    let pending, undo;
    function clean(s) {
        if (s !== session || s.example || s.readonly || s.state !== 'recording' || folder() !== root)
            throw Error('Use a live recording to change files.');
        if (ws.textDocuments.some(d => d.isDirty && d.uri.scheme === 'file' && chosen.some(n => path.resolve(root, n).toLowerCase() === d.uri.fsPath.toLowerCase())))
            throw Error('Save the affected files before continuing.');
    }
    function pythonPath() { return ws.getConfiguration('codetwin').get('python', '') || 'python'; }
    const actions = {
        async scope() {
            const s = current();
            if (s.state === 'paused')
                throw Error('Resume the session first.');
            if (s.state === 'recording')
                capture('Scope review');
            const pool = s.events.filter(e => e.changed.length);
            if (!pool.length)
                throw Error('Record a change first.');
            const point = await pickEvent(pool, 'Review the changes in a checkpoint');
            if (!point)
                return;
            const scope = await ui.showInputBox({ prompt: 'Allowed file or function. Leave blank for an unscoped review.', placeHolder: 'pricing.py:coupon_discount' });
            if (scope === undefined)
                return;
            const before = s.events[point.id - 1];
            if (before.segment !== point.segment)
                throw Error('Cannot review across a recording gap.');
            const data = await new Promise((resolve, reject) => {
                const child = require('node:child_process').execFile(pythonPath(), ['-I', '-B', path.join(__dirname, 'scope_review.py')], { timeout: 15000, windowsHide: true }, (err, out) => {
                    if (err)
                        return reject(Error('Could not run scope review. Check your Python interpreter.'));
                    try {
                        resolve(JSON.parse(out));
                    }
                    catch (e) {
                        reject(e);
                    }
                });
                child.stdin.on('error', reject);
                child.stdin.end(JSON.stringify({ before: before.files, after: point.files, scope: scope.trim() }));
            });
            output.clear();
            output.appendLine('CHANGE REVIEW · #' + point.id + ' · ' + point.origin);
            for (const line of data.lines)
                output.appendLine(line);
            output.show(true);
        },
        async check() {
            const s = current();
            if (s.state !== 'recording')
                throw Error('Start or resume recording first.');
            C.activity(s);
            capture('Before test');
            const last = s.events.at(-1), python = pythonPath();
            if (!Object.keys(last.files).some(C.isTest))
                throw Error('Include test_*.py files in your recording.');
            const ok = await ui.showWarningMessage('Run trusted Python tests and keep this result locally?', { modal: true, detail: python + ' · ' + Object.keys(last.files).join(', ') + '\nTest code has access to your computer. Only run files you trust.' }, 'Run checks');
            if (ok !== 'Run checks')
                return;
            const r = await ui.withProgress({ location: vscode.ProgressLocation.Notification, cancellable: true, title: 'Testing #' + last.id }, async (_, token) => run(last.files, python, token));
            const entry = { at: Date.now(), checkpoint: last.id, status: r.status, tests: r.tests, failed: r.failed };
            (s.runs ??= []).push(entry);
            refresh();
            output.clear();
            output.appendLine('CHECKPOINT #' + last.id + ' · ' + r.status);
            for (const id of r.tests)
                output.appendLine((r.status === 'incomplete' ? 'UNKNOWN' : r.failed.includes(id) ? 'FAIL' : 'PASS') + ' · ' + id);
            if (r.message)
                output.appendLine(r.message);
            output.show(true);
        },
        async incidents() {
            folder();
            if (await ui.showInformationMessage('Group confirmed test failures across saved sessions in this workspace?', { modal: true, detail: 'Analysis runs locally. Preview candidates and checkout examples are excluded.' }, 'Review incidents') !== 'Review incidents')
                return;
            const groups = require('./incidents').summarize(archive.list().map(id => {
                const { start, runs } = archive.load(id);
                return { start, runs };
            }));
            output.clear();
            output.appendLine('INCIDENTS · ' + groups.length + ' total · ' + groups.filter(g => !g.resolved).length + ' open');
            if (!groups.length)
                output.appendLine('Record a session and use Run Checkpoint Tests to collect results.');
            const link = a => new Date(a.start).toLocaleString() + '  #' + a.checkpoint;
            for (const g of groups) {
                output.appendLine(g.test + ' · ' + g.attempts.length + ' failed attempts · ' + (g.resolved ? 'resolved ' + link(g.resolved) : 'open'));
                for (const a of g.attempts)
                    output.appendLine('    ' + link(a));
            }
            output.show(true);
        },
        reject() {
            pending = undefined;
            ui.showInformationMessage('Preview dismissed. No files changed.');
        },
        async apply() {
            const s = current(), p = pending;
            if (!p || p.s !== s || s.events.at(-1) !== p.last)
                throw Error('Run Preview Recovery again on the current checkpoint.');
            clean(s);
            const tx = require('./apply').prepare(root, p.last.files, p.files, context.storageUri.fsPath);
            if (await ui.showWarningMessage('Apply the reviewed change to ' + tx.name + ' and rerun trusted tests?', { modal: true, detail: 'A local restore point is saved before writing. CodeTwin will restore the original if verification fails.' }, 'Apply and verify') !== 'Apply and verify')
                return;
            clean(s);
            if (s.events.at(-1) !== p.last || pythonPath() !== p.python)
                throw Error('Preview is outdated. Run it again.');
            pending = undefined;
            await tx.apply(async () => {
                const r = await run(p.files, p.python);
                return r.status === 'pass' && JSON.stringify([...r.tests].sort()) === JSON.stringify([...p.tests].sort());
            });
            undo = { s, tx };
            C.capture(s, p.files, 'Verified recovery', Date.now(), true);
            refresh();
            ui.showInformationMessage('Recovery verified. Use CodeTwin: Undo Recovery while this recording remains active.');
        },
        async undo() {
            const s = current();
            if (!undo || s !== undo.s)
                throw Error('No recovery to undo in this active session.');
            clean(s);
            if (await ui.showWarningMessage('Restore the previous version of ' + undo.tx.name + '?', { modal: true }, 'Undo') !== 'Undo')
                return;
            clean(s);
            const name = undo.tx.name;
            undo.tx.undo();
            undo = undefined;
            const files = read();
            files[name] = fs.readFileSync(path.join(root, name), 'utf8');
            C.capture(s, files, 'Undo recovery', Date.now(), true);
            refresh();
            ui.showInformationMessage('Previous version restored.');
        },
        async exercise() {
            const dir = folder(), editor = ui.activeTextEditor, doc = editor?.document;
            if (!doc || doc.uri.scheme !== 'file' || path.dirname(doc.uri.fsPath) !== dir || !C.safeName(path.basename(doc.uri.fsPath)))
                throw Error('Open a trusted root-level .py exercise in this folder first.');
            if (session?.state === 'paused')
                throw Error('Resume the session before reviewing an exercise.');
            const source = doc.getText(), version = doc.version;
            if (Buffer.byteLength(source) > 128 * 1024)
                throw Error('Select a smaller exercise file.');
            const pick = await ui.showQuickPick([
                { label: 'Detect exercise', description: 'Test a supported exercise or inspect an unfamiliar algorithm', id: 'auto' },
                { label: 'Check patterns only', description: 'Review algorithm patterns and unfinished solutions without running student code', id: 'patterns' },
                { label: 'Second largest distinct value', description: 'second_largest(nums) · return None with fewer than two distinct values', id: 'second_largest' },
                { label: 'Two Sum', description: 'two_sum(nums, target) · return two distinct indices', id: 'two_sum' }
            ], { placeHolder: 'Choose the exercise in this file' });
            if (!pick)
                return;
            const python = ws.getConfiguration('codetwin').get('python', '') || 'python';
            const patterns = pick.id === 'patterns';
            const ok = await ui.showWarningMessage(patterns ? 'Check patterns without running your code?' : 'Execute this exercise in a temporary folder?', { modal: true,
                detail: patterns ? 'The Python analyzer reads the current text, including unsaved edits. No tests or grading.' : path.basename(doc.uri.fsPath) + ' · ' + python + ' · Includes unsaved changes. Only run trusted code. It can access your computer.' }, 'Check exercise');
            if (!ok || ok !== 'Check exercise' || doc.isClosed || doc.version !== version)
                return;
            if (tracked(doc)) {
                C.activity(session);
                capture('Exercise check');
            }
            const name = path.basename(doc.uri.fsPath);
            const recording = tracked(doc) ? session : undefined;
            const point = recording?.events.at(-1);
            const linked = point?.files[name] === source;
            if (!linked)
                exerciseHistory.reset();
            const raw = await ui.withProgress({ location: vscode.ProgressLocation.Notification, cancellable: true, title: 'Checking exercise' }, async (_, token) => run({ 'student.py': source }, python, token, pick.id));
            const current = () => !doc.isClosed && doc.version === version && (!linked || (tracked(doc) && session === recording && recording.segment === point.segment && recording.events.at(-1).files[name] === source));
            if (!current())
                return ui.showInformationMessage('Exercise changed. Check the latest version again.');
            const result = linked ? exerciseHistory.review(point, name, pick.id, raw) : raw;
            const change = result.trajectory;
            const message = change ? result.message + '\n' + change.summary : result.message;
            output.clear();
            output.appendLine(message);
            output.show(true);
            const before = change?.before != null ? recording.events[change.before] : undefined;
            const after = change?.after != null ? recording.events[change.after] : undefined;
            const compare = before && after && before.segment === point.segment && after.segment === point.segment;
            const options = result.hint ? ['Give me a hint'] : [];
            if (compare)
                options.push('Compare edits');
            const action = await ui.showInformationMessage(message, ...options);
            if (!current())
                return;
            if (action === 'Compare edits' && compare)
                return diff(before.files, after.files, { name, text: name + '  #' + before.id + ' to #' + after.id });
            if (action !== 'Give me a hint' || !result.hint)
                return;
            output.appendLine(result.hint);
            const next = result.hints?.[1];
            const actions = next ? ['Next hint', 'Show trace'] : ['Show trace'];
            let choice = await ui.showInformationMessage(result.hint, ...actions);
            if (choice === 'Next hint' && next && current()) {
                output.appendLine(next);
                choice = await ui.showInformationMessage(next, 'Show trace');
            }
            if (choice === 'Show trace' && current()) {
                const evidence = result.evidence;
                if (evidence && Number.isInteger(evidence.line) && evidence.line >= 1 && evidence.line <= doc.lineCount &&
                    [evidence.before, evidence.after, evidence.reason].every(value => typeof value === 'string')) {
                    output.appendLine('Review line ' + evidence.line);
                    output.appendLine('  Before  ' + evidence.before);
                    output.appendLine('  After   ' + evidence.after);
                    output.appendLine(evidence.reason);
                    output.appendLine('');
                    // Keep the student's cursor and focus where they left them.
                    if (ui.activeTextEditor === editor) {
                        editor.revealRange(doc.lineAt(evidence.line - 1).range, vscode.TextEditorRevealType.InCenterIfOutsideViewport);
                    }
                }
                if (Array.isArray(result.logicPath) && result.logicPath.length) {
                    output.appendLine(result.category === 'pattern_review' ? 'Modeled logic path' : 'Observed logic path');
                    for (const step of result.logicPath.slice(0, 8))
                        if (typeof step === 'string')
                            output.appendLine(step);
                    output.appendLine('');
                }
                if (Array.isArray(result.alternativePath) && result.alternativePath.length) {
                    output.appendLine('What if this decision changed? (modeled)');
                    for (const step of result.alternativePath.slice(0, 4))
                        if (typeof step === 'string')
                            output.appendLine(step);
                    output.appendLine('');
                }
                output.appendLine(result.category === 'pattern_review' ? 'Static example (no execution)' : 'Variables before each line and at return');
                for (const item of result.trace)
                    output.appendLine(item);
                output.show(true);
            }
        },
        async history() {
            const list = archive.list();
            if (!list.length)
                return ui.showInformationMessage('No saved sessions in this workspace.');
            const pick = await ui.showQuickPick(list.map(id => ({ label: new Date(id).toLocaleString(), id })), { placeHolder: 'Open a recorded session or delete its local history' });
            if (!pick)
                return;
            const action = await ui.showQuickPick(['Open read-only', 'Delete local history']);
            if (!action)
                return;
            if (action === 'Delete local history') {
                if (await ui.showWarningMessage('Delete this saved session and its code snapshots?', { modal: true }, 'Delete') !== 'Delete')
                    return;
                archive.delete(pick.id);
                if (session?.start === pick.id) {
                    session = undefined;
                    root = undefined;
                    chosen = [];
                    views.clear();
                    output.clear();
                    refresh();
                }
                return;
            }
            if (!await confirmReplace())
                return;
            const dir = folder(), restored = archive.load(pick.id);
            const names = Object.keys(restored.events[0].files);
            if (!names.every(C.safeName))
                throw Error('Stored paths are unsupported.');
            views.clear();
            output.clear();
            session = restored;
            session.readonly = true;
            root = dir;
            chosen = names;
            if (session.interrupted)
                ui.showInformationMessage('Reopened through the last completed checkpoint. Recording had been interrupted.');
            return openView();
        },
        async start() {
            const dir = folder();
            const options = fs.readdirSync(dir, { withFileTypes: true }).filter(f => f.isFile() && C.safeName(f.name))
                .map(f => ({ label: f.name, picked: false }));
            if (!options.length)
                throw Error('No supported .py files at folder root.');
            const picks = await ui.showQuickPick(options, { canPickMany: true, placeHolder: 'Select trusted Python files to record, including test_*.py for replay' });
            if (!picks?.length)
                return;
            if (!await confirmReplace())
                return;
            if (await ui.showInformationMessage('Save these files and unsaved edits locally in VS Code workspace storage? Exclude secrets. Remove records under Saved Sessions.', { modal: true, detail: picks.map(p => p.label).join(', ') }, 'Start session') !== 'Start session')
                return;
            const old = [root, chosen];
            root = dir;
            chosen = picks.map(p => p.label);
            try {
                session = C.begin(read());
                views.clear();
                output.clear();
            }
            catch (error) {
                [root, chosen] = old;
                throw error;
            }
            return openView();
        },
        async example() {
            const kind = await ui.showQuickPick(['separate', 'overlap', 'conflict'], { placeHolder: 'Controlled checkout fixture · original files stay untouched' });
            if (!kind || !await confirmReplace())
                return;
            const demo = require('./fixture.json');
            views.clear();
            output.clear();
            session = checkout(demo, kind);
            C.stop(session);
            chosen = [];
            root = undefined;
            await openView();
            return actions.preview();
        },
        async toggle() {
            const s = current();
            if (s.state === 'recording') {
                capture('Before pause');
                C.pause(s);
            }
            else if (s.state === 'paused') {
                if (await ui.showInformationMessage('Use current contents as a new baseline? Replay cannot cross this gap.', { modal: true }, 'Resume') !== 'Resume')
                    return;
                if (s.events.length >= 120) {
                    C.stop(s);
                    refresh();
                    throw Error('Checkpoint limit reached.');
                }
                C.resume(s, read());
            }
            refresh();
        },
        capture() { const s = current(); if (s.state !== 'recording')
            throw Error('Recording is not active.'); C.activity(s); capture('Manual', true); },
        stop() { const s = current(); if (s.state === 'recording')
            capture('Last change'); C.stop(s); refresh(); actions.summary(); },
        async clear() {
            if (!session)
                return;
            if (await ui.showWarningMessage('Close this view? Saved history remains under Saved Sessions.', { modal: true }, 'Clear') === 'Clear') {
                views.clear();
                output.clear();
                chosen = [];
                session = undefined;
                root = undefined;
                refresh();
            }
        },
        async inspect(id) {
            const s = current();
            if (!s.events[id])
                return;
            const e = s.events[id];
            if (id && s.events[id - 1].segment === e.segment)
                return compareEvents(s.events[id - 1], e);
            const name = await ui.showQuickPick(Object.keys(e.files), { placeHolder: 'Read-only baseline' });
            if (name)
                await ui.showTextDocument(snapshot(name, e.files[name]), { preview: true });
        },
        async compare() {
            const s = current();
            const a = await pickEvent(s.events, 'Choose earlier checkpoint');
            if (a)
                await compareEvents(a, await pickEvent(s.events.filter(e => e.id > a.id && e.segment === a.segment), 'Choose later checkpoint'));
        },
        async label() {
            const s = current();
            if (s.example || s.readonly)
                throw Error('Labels can only change in the original session.');
            const e = await pickEvent(s.events.filter(e => e.changed.length), 'Identify a recorded change');
            if (!e)
                return;
            const who = await ui.showQuickPick(['Human', 'AI', 'Unknown'], { placeHolder: 'Manual label only · does not change code' });
            if (who) {
                e.origin = who === 'Unknown' ? who : who + ' · labelled';
                refresh();
            }
        },
        summary() {
            const s = current(), t = C.times(s);
            output.clear();
            output.appendLine(s.example ? 'CHECKOUT · CONTROLLED FIXTURE' : 'SESSION · ' + s.state.toUpperCase());
            output.appendLine('Elapsed ' + time(t.elapsed) + '    Active ' + time(t.active) + '    Idle ' + time(t.idle) + '    Paused ' + time(t.paused));
            for (const e of s.events)
                output.appendLine('#' + e.id + '   ' + new Date(e.at).toLocaleTimeString() + '   ' + e.reason + '    ' + e.origin + '    ' + e.changed.join(', '));
            output.show(true);
        },
        async preview() {
            pending = undefined;
            const s = current();
            if (!ws.isTrusted)
                throw Error('Trusted folders only.');
            if (s.state === 'paused')
                throw Error('Resume before testing.');
            if (s.state === 'recording') {
                C.activity(s);
                capture('Before test');
            }
            const events = s.events.filter(e => e.segment === s.segment);
            if (events.length < 2)
                throw Error('Save a change after the baseline first.');
            const from = s.example ? events[0] : await pickEvent(events.slice(0, -1), 'Select the earlier checkpoint to replay from');
            if (!from)
                return;
            const history = events.slice(events.indexOf(from)), last = history.at(-1);
            engine.validate(history);
            const python = ws.getConfiguration('codetwin').get('python', '') || 'python';
            const ok = await ui.showWarningMessage('Run these Python files and unittest checks in temporary copies?', { modal: true,
                detail: python + ' -I -B · ' + Object.keys(last.files).join(', ') + '\nTrusted code only. Test code may access your computer. Copies are not a security sandbox.' }, 'Run checks');
            if (ok !== 'Run checks')
                return;
            busy = true;
            refresh();
            try {
                output.clear();
                output.show(true);
                output.appendLine((s.example ? 'CHECKOUT FIXTURE' : 'CHECKPOINTS') + '   #' + from.id + ' → #' + last.id + '   ·   Read-only preview');
                const result = await ui.withProgress({ location: vscode.ProgressLocation.Notification, cancellable: true, title: 'CodeTwin' }, async (progress, token) => {
                    let n = 0;
                    return engine.search(history, async (files) => {
                        progress.report({ message: 'Test run ' + (++n) });
                        const r = await run(files, python, token);
                        output.appendLine('Run ' + n + '   ' + r.status + '   ' + r.failed.join(', '));
                        return r;
                    }, () => token.isCancellationRequested, python);
                });
                for (const line of result.log)
                    output.appendLine(line);
                output.appendLine(result.reason);
                if (!s.example && !s.readonly && (s.events.at(-1) !== last || JSON.stringify(read()) !== JSON.stringify(last.files)))
                    throw Error('Workspace changed during checks. Preview is outdated. Re-run on the latest files.');
                if (result.files) {
                    const name = result.skip.name;
                    if (!s.example && !s.readonly && s.state === 'recording') {
                        pending = { s, last, files: result.files, tests: result.tests, python };
                        output.appendLine('Use CodeTwin: Apply Recovery or Reject Recovery after reviewing the diff.');
                    }
                    output.appendLine(result.tests.join('\n'));
                    await diff(last.files, result.files, { name, text: name + ' · #' + last.id + ' ↔ verified preview' });
                }
                ui.showInformationMessage('CodeTwin · ' + result.reason);
            }
            finally {
                busy = false;
                refresh();
            }
        },
        async menu() {
            const s = session;
            const names = ['start', 'example', 'history', 'exercise', 'incidents'];
            if (s) {
                names.push('scope');
                if (s.state === 'recording')
                    names.push('check');
                if (pending?.s === s)
                    names.push('apply', 'reject');
                if (undo?.s === s)
                    names.push('undo');
                if (s.state !== 'stopped')
                    names.push('toggle', 'stop');
                if (s.state === 'recording')
                    names.push('capture');
                names.push('compare', 'preview', 'summary', 'clear');
                if (!s.example && !s.readonly)
                    names.push('label');
            }
            const items = context.extension.packageJSON.contributes.commands.filter(c => names.includes(c.command.split('.')[1]));
            const pick = await ui.showQuickPick(items.map(c => ({ label: c.title, id: c.command })), { placeHolder: 'CodeTwin' });
            if (pick)
                await cmd.executeCommand(pick.id);
        }
    };
    let locked = false;
    for (const [key, fn] of Object.entries(actions)) {
        sub(cmd.registerCommand('codetwin.' + key, async (...args) => {
            if (busy || locked)
                return;
            try {
                if (key !== 'menu')
                    locked = true;
                await fn(...args);
            }
            catch (e) {
                showError(e);
            }
            finally {
                if (key !== 'menu')
                    locked = false;
            }
        }));
    }
    function tracked(d) {
        return session?.state === 'recording' && d.uri.scheme === 'file' &&
            path.dirname(d.uri.fsPath) === root && chosen.includes(path.basename(d.uri.fsPath));
    }
    sub(ws.onDidSaveTextDocument(d => {
        if (tracked(d))
            try {
                C.activity(session);
                capture('Save · ' + path.basename(d.uri.fsPath), true);
            }
            catch (e) {
                showError(e);
            }
    }), ws.onDidChangeTextDocument(e => { if (e.contentChanges.length && tracked(e.document))
        C.activity(session); }), ws.onDidCloseTextDocument(d => { if (d.uri.scheme === 'codetwin')
        views.delete(d.uri.toString()); }), ui.onDidChangeTextEditorSelection(e => {
        if (tracked(e.textEditor.document) && [vscode.TextEditorSelectionChangeKind.Keyboard, vscode.TextEditorSelectionChangeKind.Mouse].includes(e.kind))
            C.activity(session);
    }));
    tick();
}
