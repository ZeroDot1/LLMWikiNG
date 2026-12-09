/* ============================================================================
   LLMWikiNG – Syntax Highlighter (Native ES-Module)
   Copyright (C) 2026 ZeroDot1 — AGPL v3

   Client-side fallback highlighter. The server already produces Pygments/
   `codehilite` HTML for fenced code blocks (see backend/services/markdown.py),
   which is styled via the `.codehilite` rules in tailwind-build.css. This
   module only steps in for code blocks that were NOT pre-highlighted by the
   server (e.g. editor preview, dynamically injected content) and applies the
   same token classes so the CSS colours them consistently.

   It assigns functions to `window` for backward compatibility with classic
   script consumers (e.g. prompt_editor.html).
   ========================================================================== */

const rxStrings = /"""[\s\S]*?"""|'''[\s\S]*?'''|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`/g;
const rxNumbers = /\b\d+(\.\d+)?\b/g;

const languages = {
    python: [
        { type: 'comment', regex: /#.*/g },
        { type: 'string', regex: rxStrings },
        { type: 'keyword', regex: /\b(def|class|return|if|elif|else|for|while|break|continue|try|except|finally|with|as|lambda|pass|import|from|in|is|not|and|or|True|False|None|self|nonlocal|global|yield|await|async|assert|print)\b/g },
        { type: 'number', regex: rxNumbers },
        { type: 'function', regex: /\b[a-zA-Z_]\w*(?=\()/g },
        { type: 'decorator', regex: /@[a-zA-Z_]\w*/g }
    ],
    py: 'python',
    javascript: [
        { type: 'comment', regex: /\/\/.*|\/\*[\s\S]*?\*\//g },
        { type: 'string', regex: rxStrings },
        { type: 'keyword', regex: /\b(const|let|var|function|return|if|else|for|while|do|break|continue|switch|case|default|class|constructor|extends|super|import|export|from|as|new|this|typeof|instanceof|void|yield|await|async|true|false|null|undefined|static|get|set|try|catch|finally|throw)\b/g },
        { type: 'number', regex: rxNumbers },
        { type: 'function', regex: /\b[a-zA-Z_]\w*(?=\()/g }
    ],
    js: 'javascript',
    typescript: 'javascript',
    ts: 'javascript',
    jsx: 'javascript',
    tsx: 'javascript',
    java: [
        { type: 'comment', regex: /\/\/.*|\/\*[\s\S]*?\*\//g },
        { type: 'string', regex: /"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'/g },
        { type: 'keyword', regex: /\b(abstract|assert|boolean|break|byte|case|catch|char|class|const|continue|default|do|double|else|enum|extends|final|finally|float|for|if|implements|import|instanceof|int|interface|long|native|new|package|private|protected|public|return|short|static|strictfp|super|switch|synchronized|this|throw|throws|transient|try|void|volatile|while|true|false|null|var|record|sealed|permits|yield)\b/g },
        { type: 'number', regex: rxNumbers },
        { type: 'function', regex: /\b[a-zA-Z_$][\w$]*(?=\s*\()/g },
        { type: 'type', regex: /\b(String|Object|Integer|Boolean|List|Map|Set|Optional|System|Override|Deprecated)\b/g }
    ],
    csharp: [
        { type: 'comment', regex: /\/\/.*|\/\*[\s\S]*?\*\//g },
        { type: 'string', regex: /\$@"(?:""|[^"])*"|@\$"(?:""|[^"])*"|@"(?:""|[^"])*"|\$"(?:\\.|[^"\\])*"|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])'/g },
        { type: 'keyword', regex: /\b(abstract|as|async|await|base|bool|break|byte|case|catch|char|checked|class|const|continue|decimal|default|delegate|do|double|else|enum|event|explicit|extern|false|finally|fixed|float|for|foreach|goto|if|implicit|in|int|interface|internal|is|lock|long|namespace|new|null|object|operator|out|override|params|private|protected|public|readonly|ref|return|sbyte|sealed|short|sizeof|stackalloc|static|string|struct|switch|this|throw|true|try|typeof|uint|ulong|unchecked|unsafe|ushort|using|virtual|void|volatile|while|var|record|required|init|yield|global|partial|where)\b/g },
        { type: 'number', regex: rxNumbers },
        { type: 'function', regex: /\b[a-zA-Z_]\w*(?=\s*\()/g },
        { type: 'type', regex: /\b(Console|String|Int32|Boolean|Task|List|Dictionary|DateTime|Guid|HttpClient)\b/g },
        { type: 'decorator', regex: /\[[A-Za-z_]\w*(?:\([^\]]*\))?\]/g }
    ],
    cs: 'csharp',
    'c#': 'csharp',
    'c-sharp': 'csharp',
    dotnet: 'csharp',
    kotlin: [
        { type: 'comment', regex: /\/\/.*|\/\*[\s\S]*?\*\//g },
        { type: 'string', regex: /"""[\s\S]*?"""|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])'/g },
        { type: 'keyword', regex: /\b(as|break|class|continue|do|else|false|for|fun|if|in|interface|is|null|object|package|return|super|this|throw|true|try|typealias|typeof|val|var|when|while|by|catch|constructor|delegate|dynamic|field|file|finally|get|import|init|param|property|receiver|set|where|abstract|annotation|companion|const|crossinline|data|enum|external|final|infix|inline|inner|internal|lateinit|noinline|open|operator|out|override|private|protected|public|reified|sealed|suspend|tailrec|vararg|expect|actual)\b/g },
        { type: 'number', regex: rxNumbers },
        { type: 'function', regex: /\b[a-zA-Z_]\w*(?=\s*\()/g }
    ],
    go: [
        { type: 'comment', regex: /\/\/.*|\/\*[\s\S]*?\*\//g },
        { type: 'string', regex: /`[^`]*`|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])'/g },
        { type: 'keyword', regex: /\b(break|case|chan|const|continue|default|defer|else|fallthrough|for|func|go|goto|if|import|interface|map|package|range|return|select|struct|switch|type|var|true|false|nil|iota)\b/g },
        { type: 'number', regex: rxNumbers },
        { type: 'function', regex: /\b[a-zA-Z_]\w*(?=\s*\()/g },
        { type: 'type', regex: /\b(bool|byte|complex64|complex128|error|float32|float64|int|int8|int16|int32|int64|rune|string|uint|uint8|uint16|uint32|uint64|uintptr)\b/g }
    ],
    golang: 'go',
    ruby: [
        { type: 'comment', regex: /#.*/g },
        { type: 'string', regex: /%[qQwWiIxr]?\{[\s\S]*?\}|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'/g },
        { type: 'keyword', regex: /\b(alias|and|begin|break|case|class|def|defined|do|else|elsif|end|ensure|false|for|if|in|module|next|nil|not|or|redo|rescue|retry|return|self|super|then|true|undef|unless|until|when|while|yield|puts|require)\b/g },
        { type: 'number', regex: rxNumbers },
        { type: 'function', regex: /\b[a-zA-Z_]\w*[!?]?(?=\s*\()/g },
        { type: 'decorator', regex: /@[a-zA-Z_]\w*/g }
    ],
    rb: 'ruby',
    swift: [
        { type: 'comment', regex: /\/\/.*|\/\*[\s\S]*?\*\//g },
        { type: 'string', regex: /"""[\s\S]*?"""|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])'/g },
        { type: 'keyword', regex: /\b(associatedtype|class|deinit|enum|extension|fileprivate|func|import|init|inout|internal|let|open|operator|private|protocol|public|rethrows|static|struct|subscript|typealias|var|break|case|continue|default|defer|do|else|fallthrough|for|guard|if|in|repeat|return|switch|where|while|as|Any|catch|false|is|nil|super|self|Self|throw|throws|true|try|async|await|actor|nonisolated|some)\b/g },
        { type: 'number', regex: rxNumbers },
        { type: 'function', regex: /\b[a-zA-Z_]\w*(?=\s*\()/g }
    ],
    html: [
        { type: 'comment', regex: /<!--[\s\S]*?-->/g },
        { type: 'string', regex: rxStrings },
        { type: 'tag', regex: /<\/?[a-zA-Z0-9\-]+(?:>|\s)?/g },
        { type: 'attribute', regex: /\s[a-zA-Z0-9\-]+(?=\s*=)/g }
    ],
    xml: 'html',
    htm: 'html',
    css: [
        { type: 'comment', regex: /\/\*[\s\S]*?\*\//g },
        { type: 'string', regex: rxStrings },
        { type: 'selector', regex: /([a-zA-Z0-9\-\.\#\:\,\s\+\[\]\=\"\']+)(?=\s*\{)/g },
        { type: 'property', regex: /[a-zA-Z\-]+(?=\s*\:)/g },
        { type: 'value', regex: /\:\s*([^\;\}]+)/g }
    ],
    scss: 'css',
    sass: 'css',
    less: 'css',
    json: [
        { type: 'string', regex: rxStrings },
        { type: 'number', regex: rxNumbers },
        { type: 'keyword', regex: /\b(true|false|null)\b/g },
        { type: 'property', regex: /"(?:\\.|[^"\\])*"(?=\s*\:)/g }
    ],
    bash: [
        { type: 'comment', regex: /#.*/g },
        { type: 'string', regex: rxStrings },
        { type: 'keyword', regex: /\b(if|then|else|elif|fi|case|esac|for|while|in|do|done|exit|return|function|echo|local|export|alias|sudo)\b/g },
        { type: 'number', regex: rxNumbers }
    ],
    sh: 'bash',
    shell: 'bash',
    zsh: 'bash',
    rust: [
        { type: 'comment', regex: /\/\/.*|\/\*[\s\S]*?\*\//g },
        { type: 'string', regex: rxStrings },
        { type: 'keyword', regex: /\b(fn|let|mut|match|if|else|loop|while|for|in|return|break|continue|struct|enum|impl|trait|use|pub|mod|crate|self|Self|static|const|unsafe|extern|async|await|type|as|where|true|false)\b/g },
        { type: 'number', regex: rxNumbers },
        { type: 'decorator', regex: /\b[a-zA-Z_]\w*\!/g }
    ],
    rs: 'rust',
    cpp: [
        { type: 'comment', regex: /\/\/.*|\/\*[\s\S]*?\*\//g },
        { type: 'string', regex: rxStrings },
        { type: 'keyword', regex: /\b(int|float|double|char|void|bool|if|else|for|while|do|switch|case|default|break|continue|return|class|struct|union|enum|public|private|protected|virtual|override|inline|constexpr|const|static|extern|template|typename|namespace|using|new|delete|try|catch|throw|true|false|NULL)\b/g },
        { type: 'number', regex: rxNumbers },
        { type: 'decorator', regex: /#(include|define|ifdef|ifndef|endif|pragma|if|else|elif)\b.*/g }
    ],
    'c++': 'cpp', 'c+': 'cpp', c: 'cpp', h: 'cpp', hpp: 'cpp', cc: 'cpp', cxx: 'cpp', 'c-header': 'cpp',
    php: [
        { type: 'comment', regex: /\/\/.*|\/\*[\s\S]*?\*\/|#.*/g },
        { type: 'string', regex: rxStrings },
        { type: 'keyword', regex: /\b(echo|print|class|function|public|private|protected|static|return|if|else|elseif|foreach|for|while|do|switch|case|break|continue|try|catch|finally|throw|new|clone|global|namespace|use|extends|implements|trait|array|list|empty|isset|true|false|null)\b/g },
        { type: 'decorator', regex: /\$[a-zA-Z_]\w*/g },
        { type: 'number', regex: rxNumbers }
    ],
    phtml: 'php',
    sql: [
        { type: 'comment', regex: /--.*|\/\*[\s\S]*?\*\//g },
        { type: 'string', regex: rxStrings },
        { type: 'keyword', regex: /\b(SELECT|FROM|WHERE|INSERT|INTO|UPDATE|SET|DELETE|CREATE|TABLE|DROP|ALTER|ADD|INDEX|JOIN|INNER|LEFT|RIGHT|FULL|ON|GROUP|BY|ORDER|HAVING|LIMIT|UNION|ALL|AND|OR|NOT|IN|LIKE|BETWEEN|IS|NULL|TRUE|FALSE)\b/gi },
        { type: 'number', regex: rxNumbers }
    ],
    mysql: 'sql',
    postgresql: 'sql',
    yaml: [
        { type: 'comment', regex: /#.*/g },
        { type: 'string', regex: rxStrings },
        { type: 'property', regex: /^[ \t-]*[a-zA-Z0-9_.-]+(?=\s*:)/gm },
        { type: 'keyword', regex: /\b(true|false|null|yes|no)\b/gi },
        { type: 'number', regex: rxNumbers }
    ],
    yml: 'yaml',
    dockerfile: [
        { type: 'comment', regex: /#.*/g },
        { type: 'string', regex: rxStrings },
        { type: 'keyword', regex: /^\s*(FROM|RUN|CMD|LABEL|MAINTAINER|EXPOSE|ENV|ADD|COPY|ENTRYPOINT|VOLUME|USER|WORKDIR|ARG|ONBUILD|STOPSIGNAL|HEALTHCHECK|SHELL)\b/gmi }
    ],
    markdown: [
        { type: 'keyword', regex: /^#{1,6}\s+.*$/gm },
        { type: 'string', regex: /`[^`]+`/g },
        { type: 'decorator', regex: /\[[^\]]+\]\([^)]+\)/g }
    ],
    md: 'markdown'
};

const GENERIC_RULES = [
    { type: 'comment', regex: /(\/\/.*|\/\*[\s\S]*?\*\/|#.*)/g },
    { type: 'string', regex: rxStrings },
    { type: 'keyword', regex: /\b(class|def|function|return|if|else|elif|for|while|break|continue|import|export|from|const|let|var|true|false|null|None|public|private|static|new|try|catch|throw)\b/g },
    { type: 'number', regex: rxNumbers }
];

export function highlightCode(code, lang) {
    if (!code) return "";
    lang = (lang || "").toLowerCase().trim();

    let rules = languages[lang] || [];
    if (typeof rules === 'string') rules = languages[rules] || [];
    if (rules.length === 0) rules = GENERIC_RULES;

    const escape = (str) => str.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

    // Collect all matches
    let matches = [];
    rules.forEach(rule => {
        let rx = rule.regex;
        if (!rx.global) rx = new RegExp(rx.source, rx.flags + 'g');
        rx.lastIndex = 0;
        let match;
        while ((match = rx.exec(code)) !== null) {
            if (match[0].length === 0) { rx.lastIndex++; continue; }
            let start = match.index;
            let text = match[0];
            if (rule.type === 'value' && text.startsWith(':')) {
                const prefixMatch = text.match(/^\:\s*/);
                if (prefixMatch) {
                    const skipLen = prefixMatch[0].length;
                    start += skipLen;
                    text = text.substring(skipLen);
                }
            }
            if (text.length === 0) continue;
            matches.push({
                type: rule.type,
                start: start,
                end: start + text.length,
                text: text
            });
        }
    });

    // Sort by start ascending, then by length descending (longer wins on ties)
    matches.sort((a, b) => {
        if (a.start !== b.start) return a.start - b.start;
        return (b.end - b.start) - (a.end - a.start);
    });

    // Resolve overlaps (keep first non-overlapping)
    let nonOverlapping = [];
    let lastEnd = 0;
    for (let m of matches) {
        if (m.start >= lastEnd) {
            nonOverlapping.push(m);
            lastEnd = m.end;
        }
    }

    // Build HTML
    let result = [];
    let currentIdx = 0;
    for (let m of nonOverlapping) {
        if (m.start > currentIdx) {
            result.push(escape(code.substring(currentIdx, m.start)));
        }
        result.push(`<span class="hl-${m.type}">${escape(m.text)}</span>`);
        currentIdx = m.end;
    }
    if (currentIdx < code.length) {
        result.push(escape(code.substring(currentIdx)));
    }

    return result.join('');
}

/**
 * Highlight code blocks that do not already contain Pygments tokens. The
 * server wraps every fenced block in `.codehilite`, including blocks for
 * which it could not select a lexer, so the wrapper alone is not proof that
 * syntax highlighting happened.
 */
function _attachCopyButton(pre) {
    if (!pre || pre.dataset.hlCopyAttached) return;
    pre.dataset.hlCopyAttached = '1';
    const wrapper = pre.closest('.codehilite') || pre;
    if (getComputedStyle(wrapper).position === 'static') {
        wrapper.style.position = 'relative';
    }
    const btn = document.createElement('button');
    btn.type = 'button';
    const labels = window.LLMWIKI_COPY_LABELS || {
        copy: 'Copy', copied: 'Copied!', error: 'Error'
    };
    btn.textContent = labels.copy;
    btn.className = 'hl-copy-btn';
    btn.style.cssText = 'position:absolute;top:6px;right:8px;font-size:11px;padding:2px 8px;border-radius:6px;border:1px solid rgba(148,163,184,0.35);background:rgba(15,23,42,0.65);color:#e2e8f0;cursor:pointer;z-index:5;opacity:0.8;';
    btn.addEventListener('click', async () => {
        const text = pre.textContent || '';
        try {
            if (navigator.clipboard && navigator.clipboard.writeText) {
                await navigator.clipboard.writeText(text);
            }
            btn.textContent = labels.copied;
            setTimeout(() => { btn.textContent = labels.copy; }, 1400);
        } catch (e) {
            btn.textContent = labels.error;
            setTimeout(() => { btn.textContent = labels.copy; }, 1400);
        }
    });
    wrapper.appendChild(btn);
}

export function highlightAllPending(root = document) {
    codeBlocks(root).forEach(highlightOne);
}

function codeBlocks(root) {
    const selector = 'pre > code, pre code, pre:not(:has(code))';
    const blocks = Array.from(root.querySelectorAll(selector));
    if (root.matches && root.matches(selector)) blocks.unshift(root);
    return blocks;
}

function highlightOne(codeEl) {
        const pre = codeEl.closest('pre');
        if (pre) _attachCopyButton(pre);
        // Preserve server-side Pygments (.codehilite) or already-processed blocks
        if (
            codeEl.classList.contains('hl-processed') ||
            codeEl.querySelector('span[class]') ||
            (pre && pre.classList.contains('hl-processed'))
        ) {
            return;
        }
        
        // Mark as processed immediately to prevent recursive loops
        codeEl.classList.add('hl-processed');
        if (pre) {
            pre.classList.add('hl-processed');
        }

        // Determine language from class="language-xxx" or class="xxx"
        let lang = '';
        const cls = (codeEl.className || '');
        const m = cls.match(/language-([\w+#-]+)/) || cls.match(/^([\w+#-]+)$/);
        if (m) lang = m[1];
        const rawText = codeEl.textContent;
        if (!rawText.trim()) return;
        codeEl.innerHTML = highlightCode(rawText, lang);
}

let lazyCodeObserver;

function observePending(root = document) {
    const blocks = codeBlocks(root);
    if (!('IntersectionObserver' in window)) {
        blocks.forEach(highlightOne);
        return;
    }
    lazyCodeObserver ||= new IntersectionObserver((entries) => {
        for (const entry of entries) {
            if (!entry.isIntersecting) continue;
            lazyCodeObserver.unobserve(entry.target);
            highlightOne(entry.target);
        }
    }, { rootMargin: '480px 0px' });
    for (const codeEl of blocks) {
        const pre = codeEl.closest('pre');
        if (pre) _attachCopyButton(pre);
        if (
            codeEl.classList.contains('hl-processed') ||
            codeEl.querySelector('span[class]') ||
            (pre && pre.classList.contains('hl-processed'))
        ) {
            continue;
        }
        lazyCodeObserver.observe(codeEl);
    }
}

// Backward compatibility for classic-script consumers
window.highlightCode = highlightCode;
window.highlightAllPending = highlightAllPending;

// Run automatically. Module scripts are deferred, so the DOM is ready, but we
// also observe dynamically injected content (e.g. SPA-like navigation,
// editor preview, search results).
function init() {
    // Respect the global setting from config.json (window.SYNTAX_HIGHLIGHTING).
    // When disabled, we leave code blocks untouched.
    if (window.SYNTAX_HIGHLIGHTING === false) return;
    observePending(document);
    if ('MutationObserver' in window) {
        const observer = new MutationObserver((mutations) => {
            for (const mut of mutations) {
                mut.addedNodes.forEach(node => {
                    if (node.nodeType === Node.ELEMENT_NODE) {
                        observePending(node);
                    }
                });
            }
        });
        observer.observe(document.body, { childList: true, subtree: true });
    }
}

if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
} else {
    init();
}
