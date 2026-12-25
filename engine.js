"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.validate = validate;
exports.search = search;
const node_child_process_1 = require("node:child_process");
const node_path_1 = require("node:path");
const core_1 = require("./core");
function validate(h) {
    if (h.length < 2)
        throw Error('Save at least one change after the baseline.');
    const names = Object.keys(h[0].files).sort();
    if (!names.every(core_1.safeName) || !names.some(core_1.isTest) || names.every(core_1.isTest))
        throw Error('Select Python modules and test_*.py files.');
    for (const [i, e] of h.entries()) {
        if (e.id !== h[0].id + i || e.segment !== h[0].segment)
            throw Error('Recording gap. Choose another baseline.');
        if (names.join('|') !== Object.keys(e.files).sort().join('|'))
            throw Error('Tracked files changed.');
        if (names.some(n => (0, core_1.isTest)(n) && e.files[n] !== h[0].files[n]))
            throw Error('Tests changed. Choose a new baseline.');
    }
}
function plan(history, end, python) {
    return new Promise((resolve, reject) => {
        const child = (0, node_child_process_1.execFile)(python, ['-I', '-B', (0, node_path_1.join)(__dirname, 'bridge.py')], { windowsHide: true, timeout: 30000, maxBuffer: 16 * 1024 * 1024 }, (err, out) => {
            if (err)
                return reject(Error('Could not run the Python replay engine. Check the selected interpreter.'));
            try {
                const r = JSON.parse(out);
                if (r.error)
                    throw Error(r.error);
                resolve(r.options);
            }
            catch (e) {
                reject(e);
            }
        });
        child.stdin?.on('error', reject);
        child.stdin?.end(JSON.stringify({ history, end }));
    });
}
const ids = (values) => JSON.stringify([...values].sort());
async function search(h, run, cancelled = () => false, python = 'python', strategy = { validate, plan }) {
    strategy.validate(h);
    const log = [];
    function guard() { if (cancelled())
        throw Error('Cancelled'); }
    const check = async (files) => {
        guard();
        const r = await run({ ...files });
        guard();
        if (!r || !['pass', 'fail'].includes(r.status) || !r.tests?.length || !Array.isArray(r.failed) ||
            (r.status === 'pass') !== (!r.failed.length) || r.failed.some(id => !r.tests.includes(id)))
            throw Error('Test run incomplete. ' + (r?.message || 'Check test setup.'));
        return r;
    };
    const live = h[h.length - 1].files;
    const current = await check(live);
    if (current.status === 'pass')
        return { log, reason: 'All checks already pass.' };
    const same = (r) => ids(r.tests) === ids(current.tests);
    const matches = (a, b) => same(b) && ids(a.failed) === ids(b.failed);
    if (!matches(current, await check(live)))
        return { log, reason: 'Inconsistent failures. No recovery.' };
    const base = await check(h[0].files);
    if (!same(base) || !matches(base, await check(h[0].files)))
        return { log, reason: 'Baseline is unstable or has different tests.' };
    const regressions = current.failed.filter(t => !base.failed.includes(t));
    if (!regressions.length)
        return { log, reason: 'No comparable earlier pass for the failure.' };
    let end = h.length - 1;
    for (let i = 1; i < end; i++) {
        const r = await check(h[i].files);
        if (!same(r))
            return { log, reason: 'Test identities changed during replay.' };
        if (regressions.some(t => r.failed.includes(t))) {
            if (!matches(r, await check(h[i].files)))
                return { log, reason: 'Unstable intermediate checkpoint.' };
            end = i;
            break;
        }
    }
    log.push('First observed regression at #' + h[end].id + ' after #' + h[end - 1].id);
    const options = await strategy.plan(h, end, python);
    let best, minimum = Infinity;
    for (const { skip, text, conflict } of options) {
        guard();
        const label = '#' + skip.id + ' · ' + skip.name + ':' + (skip.line + 1) + ' · ' + skip.function;
        if (text === undefined) {
            log.push(label + ' — conflict: ' + conflict);
            continue;
        }
        if (text === live[skip.name]) {
            log.push(label + ' — no effect');
            continue;
        }
        const files = { ...live, [skip.name]: text };
        let ok = true;
        for (let n = 1; n <= 2; n++) {
            const r = await check(files);
            if (!same(r) || r.status !== 'pass') {
                log.push(label + ' — rejected on run ' + n);
                ok = false;
                break;
            }
        }
        if (ok) {
            log.push(label + ' — passed twice');
            const lines = live[skip.name].split('\n');
            const cost = text.split('\n').filter((line, i) => line !== lines[i]).length;
            if (cost < minimum) {
                minimum = cost;
                best = { log, skip, files, tests: current.tests, reason: 'Verified against ' + current.tests.length + ' checks, twice.' };
            }
        }
    }
    guard();
    return best ?? { log, reason: 'No verified recovery among ' + options.length + ' alternatives.' };
}
