"use strict";
var __createBinding = (this && this.__createBinding) || (Object.create ? (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    var desc = Object.getOwnPropertyDescriptor(m, k);
    if (!desc || ("get" in desc ? !m.__esModule : desc.writable || desc.configurable)) {
      desc = { enumerable: true, get: function() { return m[k]; } };
    }
    Object.defineProperty(o, k2, desc);
}) : (function(o, m, k, k2) {
    if (k2 === undefined) k2 = k;
    o[k2] = m[k];
}));
var __setModuleDefault = (this && this.__setModuleDefault) || (Object.create ? (function(o, v) {
    Object.defineProperty(o, "default", { enumerable: true, value: v });
}) : function(o, v) {
    o["default"] = v;
});
var __importStar = (this && this.__importStar) || (function () {
    var ownKeys = function(o) {
        ownKeys = Object.getOwnPropertyNames || function (o) {
            var ar = [];
            for (var k in o) if (Object.prototype.hasOwnProperty.call(o, k)) ar[ar.length] = k;
            return ar;
        };
        return ownKeys(o);
    };
    return function (mod) {
        if (mod && mod.__esModule) return mod;
        var result = {};
        if (mod != null) for (var k = ownKeys(mod), i = 0; i < k.length; i++) if (k[i] !== "default") __createBinding(result, mod, k[i]);
        __setModuleDefault(result, mod);
        return result;
    };
})();
Object.defineProperty(exports, "__esModule", { value: true });
exports.History = void 0;
const fs = __importStar(require("node:fs"));
const path = __importStar(require("node:path"));
const valid = /^\d{10,16}\.json$/;
class History {
    root;
    constructor(root) {
        this.root = root;
    }
    file(id) {
        if (!this.root || !valid.test(id + '.json'))
            throw Error('Open one local workspace to use saved sessions.');
        return path.join(this.root, 'sessions', id + '.json');
    }
    list() {
        if (!this.root)
            return [];
        const dir = path.join(this.root, 'sessions');
        if (!fs.existsSync(dir))
            return [];
        return fs.readdirSync(dir).filter(n => valid.test(n)).map(n => Number(n.split('.')[0])).sort((a, b) => b - a);
    }
    save(s) {
        if (s.example)
            return;
        const file = this.file(s.start);
        fs.mkdirSync(path.dirname(file), { recursive: true });
        const temp = file + '.pending';
        fs.writeFileSync(temp, JSON.stringify({ saved: Date.now(), session: s }), { mode: 0o600 });
        fs.renameSync(temp, file);
    }
    load(id) {
        const { saved, session: s } = JSON.parse(fs.readFileSync(this.file(id), 'utf8'));
        if (!s || s.start !== id || !s.events?.length || s.events.some((e, i) => e.id !== i))
            throw Error('Incomplete session. Cannot open for replay.');
        if (s.state !== 'stopped') {
            require('./core').stop(s, saved);
            s.interrupted = true;
        }
        return s;
    }
    delete(id) {
        const file = this.file(id);
        fs.rmSync(file, { force: true });
        fs.rmSync(file + '.pending', { force: true });
    }
}
exports.History = History;
