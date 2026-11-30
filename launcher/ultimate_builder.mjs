// SOTN Ultimate's own disc builder, run without a browser (design/ultimate-coop.md, D238).
//
//   node ultimate_builder.mjs BUILDER.html PS1_TRACK1.bin SATURN_TRACK1.bin PSP.iso OUT.bin
//
// builder.html is Ultimate's release page, unchanged. It holds five scripts: the audio core and
// the Saturn converter (WebAssembly), the builder (SotnBuilder), the manifest (MANIFEST), and the
// page's own code with the patch (PATCH_B64). The first four run here in a vm context, as they
// would in a page; the patch is read out of the fifth. Progress goes to stdout, one JSON object
// a line: {"step": "...", "done": a, "of": b}, then {"ok": true, "md5": "..."} or {"error": "..."}
// (or to the file ULT_PROGRESS names).
// Runs in Node 22 (PCs) and nodejs-mobile 18 (Android), which has no full ICU and no global crypto.
import fs from "node:fs";
import vm from "node:vm";
import { webcrypto } from "node:crypto";

// ULT_PROGRESS: a file to append the lines to instead (in an Android app, stdout goes nowhere)
const say = (o) => (process.env.ULT_PROGRESS ? fs.appendFileSync(process.env.ULT_PROGRESS, JSON.stringify(o) + "\n")
    : process.stdout.write(JSON.stringify(o) + "\n"));

// "latin1" is WHATWG's windows-1252; nodejs-mobile has no full ICU, so it's done here
const W1252 = [0x20ac, 0x81, 0x201a, 0x192, 0x201e, 0x2026, 0x2020, 0x2021, 0x2c6, 0x2030, 0x160, 0x2039,
    0x152, 0x8d, 0x17d, 0x8f, 0x90, 0x2018, 0x2019, 0x201c, 0x201d, 0x2022, 0x2013, 0x2014, 0x2dc, 0x2122,
    0x161, 0x203a, 0x153, 0x9d, 0x17e, 0x178];
class Decoder {
    constructor(encoding = "utf-8", options) {
        this.latin1 = /^(latin1|iso-8859-1|windows-1252|ascii|us-ascii)$/i.test(encoding);
        if (!this.latin1) this.native = new TextDecoder(encoding, options);
    }
    decode(b) {
        if (!this.latin1) return this.native.decode(b);
        if (b === undefined) return "";
        const u = b instanceof Uint8Array ? b : ArrayBuffer.isView(b)
            ? new Uint8Array(b.buffer, b.byteOffset, b.byteLength) : new Uint8Array(b);
        let s = "";
        for (let i = 0; i < u.length; i += 8192) {
            const part = u.subarray(i, i + 8192);
            s += String.fromCharCode(...Array.from(part, (c) => (c >= 0x80 && c < 0xa0 ? W1252[c - 0x80] : c)));
        }
        return s;
    }
}

function source(path) {
    const fd = fs.openSync(path, "r");
    return {
        size: fs.fstatSync(fd).size,
        read: async (offset, length) => {
            const buf = new Uint8Array(length);
            fs.readSync(fd, buf, 0, length, offset);
            return buf;
        },
    };
}

async function main() {
    const [page, ps1, saturn, psp, out] = process.argv.slice(2);
    if (!out) throw new Error("usage: ultimate_builder.mjs BUILDER.html PS1.bin SATURN.bin PSP.iso OUT.bin");
    const html = fs.readFileSync(page, "utf8");
    const scripts = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map((m) => m[1]);
    // the first three scripts run as they are; the last holds the manifest (one line of JSON)
    // and the page's own code, with the patch
    const want = ["var AudioCore", "var SaturnAssets", "var SotnBuilder"];
    const parts = want.map((w) => scripts.find((s) => s.trimStart().startsWith(w) || s.includes("\n" + w)));
    const code = scripts.find((s) => s.includes("const PATCH_B64"));
    const manifest = code && /const MANIFEST = (\{.*\});?\s*\n/.exec(code);
    if (!manifest || parts.some((p) => !p)) throw new Error("this builder.html isn't laid out as Ultimate v1.5's is");
    const ctx = {
        console: { log() {}, warn() {}, error() {}, info() {} }, atob, TextDecoder: Decoder, TextEncoder,
        WebAssembly, performance, setTimeout, clearTimeout, URL, Uint8Array,
        crypto: globalThis.crypto ?? webcrypto,
    };
    ctx.globalThis = ctx;
    ctx.self = ctx;
    vm.createContext(ctx);
    vm.runInContext(parts.join("\n;\n") +
        "\n;globalThis.AudioCore = AudioCore; globalThis.SaturnAssets = SaturnAssets;" +
        "globalThis.SotnBuilder = SotnBuilder;", ctx);
    ctx.MANIFEST = JSON.parse(manifest[1]);
    const b64 = /const PATCH_B64 = "([^"]*)"/.exec(code)[1];
    const patch = new Uint8Array(Buffer.from(b64, "base64"));
    const { IsoFs } = ctx.SotnBuilder.disc;
    const { buildDisc } = ctx.SotnBuilder.build;
    const s = source(ps1);
    const discs = { ps1: s, ps1Fs: await IsoFs.open(s), saturn: await IsoFs.open(source(saturn)),
                    psp: await IsoFs.open(source(psp)) };
    const quiet = { print() {}, printErr() {} };
    const tools = {
        audio: () => ctx.AudioCore({ ...quiet }),
        satconv: () => ctx.SaturnAssets({ ...quiet, preRun: [(m) => { m.ENV.SOTN_MOD_UNCAPPED = "1"; }] }),
    };
    let last = "", lastPct = -1;
    const img = await buildDisc(discs, patch, ctx.MANIFEST, tools, (step, a, b) => {
        const pct = b ? Math.floor((100 * a) / b) : 0;
        if (step !== last || pct !== lastPct) {
            say({ step, done: a ?? 0, of: b ?? 0 });
            last = step;
            lastPct = pct;
        }
    });
    fs.writeFileSync(out, img);
    say({ ok: true, md5: ctx.MANIFEST.target.md5, size: img.length, name: ctx.MANIFEST.name });
}

main().catch((e) => {
    say({ error: String((e && e.message) || e) });
    process.exitCode = 1;
});
