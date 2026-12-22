// ==== 3D RoyaL Lab languages: start (copied from _shared/i18n_block.js by _shared/apply_i18n.py; keep identical) ====
// The page is written in English. RL_I18N.pt is the plugin's Portuguese (Brazil) table (PT_BR in the Python
// file): English line -> Portuguese line, "{name}" marks a part that changes. Text is translated as it
// appears on the page, so the page's own code and the plugin keep working in English. Inside elements with
// translate="no" (names, files, codes) nothing is translated. An element with data-i18n="key" gets
// RL_I18N.html[key] whole (paragraphs with links or code inside).
// The Language box (id rlLangBox) shows Auto / English / Português; the plugin saves the choice.
const RL_I18N = __RL_I18N__;
let LANG = /^pt/i.test(navigator.language || "") ? "pt" : "en";
const RL_FIELD = /\{(\w+)\}/g;
const RL_SKIP = "script,style,textarea,code,pre,[translate=no],.notranslate,[contenteditable]";
const RL_ATTRS = ["title", "placeholder", "alt", "aria-label", "label"];
let rlPatterns = null;

function rlEsc(s) { return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"); }

function rlGetPatterns() {
    if (rlPatterns) return rlPatterns;
    const found = [];
    for (const en in RL_I18N.pt) {
        if (en.indexOf("{") < 0 || !/\{\w+\}/.test(en)) continue;
        let src = "", pos = 0; const names = [];
        en.replace(RL_FIELD, (m, name, at) => {
            src += rlEsc(en.slice(pos, at));
            src += names.includes(name) ? "\\k<" + name + ">" : "(?<" + name + ">[\\s\\S]+?)";
            if (!names.includes(name)) names.push(name);
            pos = at + m.length;
            return m;
        });
        src += rlEsc(en.slice(pos));
        found.push([en.replace(RL_FIELD, "").length, new RegExp("^" + src + "$"), RL_I18N.pt[en], names]);
    }
    found.sort((a, b) => b[0] - a[0]);
    rlPatterns = found.map(f => f.slice(1));
    return rlPatterns;
}

function rlTr(text, depth) {
    depth = depth || 0;
    const core = text.trim();
    if (!core) return text;
    const lead = text.slice(0, text.length - text.trimStart().length);
    const trail = text.slice(text.trimEnd().length);
    if (Object.prototype.hasOwnProperty.call(RL_I18N.pt, core)) return lead + RL_I18N.pt[core] + trail;
    for (const [rx, pt, names] of rlGetPatterns()) {
        const m = rx.exec(core);
        if (m) {
            let out = pt;
            for (const name of names) {
                const part = m.groups[name];
                out = out.split("{" + name + "}").join(depth < 2 ? rlTr(part, depth + 1) : part);
            }
            return lead + out + trail;
        }
    }
    if (depth < 2) {
        const bits = core.split(/(?<=[.!?])\s+/);
        if (bits.length > 1) {
            const done = bits.map(b => rlTr(b, depth + 1));
            if (done.some((d, i) => d !== bits[i])) return lead + done.join(" ") + trail;
        }
    }
    return text;
}

// T("English") -> the text in the language in use. L("Found {n}", {n: 3}) fills in the parts too.
function T(s) { return (LANG === "pt" && typeof s === "string") ? rlTr(s) : s; }
function L(s, vars) {
    let t = T(s);
    if (vars) for (const k in vars) t = t.split("{" + k + "}").join(String(vars[k]));
    return t;
}

const rlText = new WeakMap();   // text node -> {en, out}
const rlAttr = new WeakMap();   // element -> {attr: {en, out}}
const rlHtml = new WeakMap();   // data-i18n element -> {en, out}

function rlSkipped(el) { return !el || !!el.closest(RL_SKIP); }

function rlDoText(n) {
    if (rlSkipped(n.parentElement) || n.parentElement.closest("[data-i18n]")) return;
    const cur = n.nodeValue, rec = rlText.get(n);
    if (!rec && LANG === "en") return;
    const en = (rec && cur === rec.out) ? rec.en : cur;
    const out = LANG === "pt" ? rlTr(en) : en;
    rlText.set(n, {en, out});
    if (out === cur) return;
    // An <option> without a value uses its text as the value: keep the English one for the page's code.
    const opt = n.parentElement;
    if (opt.tagName === "OPTION" && !opt.hasAttribute("value")) opt.setAttribute("value", opt.text.trim());
    n.nodeValue = out;
}

function rlDoAttrs(el) {
    // a text box's own hint (placeholder, title) is translated, its contents are not
    if (el.tagName === "TEXTAREA" ? rlSkipped(el.parentElement) || el.matches("[translate=no],.notranslate")
                                  : rlSkipped(el)) return;
    let recs = rlAttr.get(el);
    for (const a of RL_ATTRS) {
        if (a === "label" && el.tagName !== "OPTGROUP" && el.tagName !== "OPTION") continue;
        const cur = el.getAttribute(a);
        if (cur === null || cur === "") continue;
        const rec = recs && recs[a];
        if (!rec && LANG === "en") continue;
        const en = (rec && cur === rec.out) ? rec.en : cur;
        const out = LANG === "pt" ? rlTr(en) : en;
        if (!recs) { recs = {}; rlAttr.set(el, recs); }
        recs[a] = {en, out};
        if (out !== cur) el.setAttribute(a, out);
    }
}

function rlDoHtml(el) {
    const key = el.getAttribute("data-i18n"), cur = el.innerHTML, rec = rlHtml.get(el);
    if (!rec && LANG === "en") return;
    const en = (rec && cur === rec.out) ? rec.en : cur;
    const out = (LANG === "pt" && RL_I18N.html[key]) ? RL_I18N.html[key] : en;
    rlHtml.set(el, {en, out});
    if (out !== cur) el.innerHTML = out;
}

function rlWalk(root) {
    if (!root) return;
    if (root.nodeType === 3) { rlDoText(root); return; }
    if (root.nodeType !== 1 && root.nodeType !== 9 && root.nodeType !== 11) return;
    if (root.nodeType === 1) {
        if (root.hasAttribute("data-i18n")) rlDoHtml(root);
        rlDoAttrs(root);
    }
    const tw = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT);
    for (let n = tw.nextNode(); n; n = tw.nextNode()) {
        if (n.nodeType === 3) rlDoText(n);
        else {
            if (n.hasAttribute("data-i18n")) rlDoHtml(n);
            rlDoAttrs(n);
        }
    }
}

function rlApply(lang) {
    LANG = lang === "pt" ? "pt" : "en";
    document.documentElement.lang = LANG === "pt" ? "pt-BR" : "en";
    rlWalk(document.body);
}

new MutationObserver(list => {
    for (const m of list) {
        if (m.type === "characterData") rlDoText(m.target);
        else if (m.type === "attributes") rlDoAttrs(m.target);
        else m.addedNodes.forEach(rlWalk);
    }
}).observe(document.documentElement, {subtree: true, childList: true, characterData: true,
                                       attributes: true, attributeFilter: RL_ATTRS});

// Browser pop-ups from the page's own code.
(function () {
    const a = window.alert, c = window.confirm, p = window.prompt;
    window.alert = m => a.call(window, T(String(m)));
    window.confirm = m => c.call(window, T(String(m)));
    window.prompt = (m, d) => p.call(window, T(String(m)), d);
})();

function rlLangBox() {
    const box = document.getElementById("rlLangBox");
    if (!box || box.firstChild) return;
    box.innerHTML = '<select id="RL_LANG" translate="no" title="Language / Idioma" '
        + 'style="width:auto;flex:none;padding:3px 6px;font-size:12px;margin:0;">'
        + '<option value="auto">🌐 Auto</option><option value="en">English</option>'
        + '<option value="pt">Português</option></select>';
    document.getElementById("RL_LANG").onchange = e => orca.postMessage(
        {rl_i18n: "set_language", language: e.target.value, lang_hint: navigator.language || ""});
}

// Call first thing in the page's orca.onMessage: true means the message was the language block's.
function rlI18nMessage(msg) {
    if (!msg || msg.type !== "rl_language") return false;
    const sel = document.getElementById("RL_LANG");
    if (sel) sel.value = msg.setting || "auto";
    if ((msg.lang === "pt" ? "pt" : "en") !== LANG) rlApply(msg.lang);
    return true;
}

function rlStart() {
    rlLangBox();
    rlApply(LANG);
    orca.postMessage({rl_i18n: "hello", lang_hint: navigator.language || ""});
}
if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", rlStart);
else setTimeout(rlStart, 0);
// ==== 3D RoyaL Lab languages: end ====
