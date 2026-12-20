/* 화면 글자를 한국어와 영어로 바꾼다.
   화면은 한국어로 그리고, 영어를 고르면 화면에 그려진 글자(글자 마디, title, placeholder)를 이 사전으로 바꾼다.
   에이전트가 쓴 글, 사람이 쓴 글, 파일 내용(.md, pre, textarea, [data-notr])은 바꾸지 않는다. */
(function () {
  const KEY = window.I18N_KEY || "saia-lang";
  let lang;
  try { lang = localStorage.getItem(KEY); } catch (e) { lang = null; }
  if (lang !== "ko" && lang !== "en") lang = (navigator.language || "").toLowerCase().startsWith("ko") ? "ko" : "en";
  let audit = false;
  try { audit = localStorage.getItem(KEY + "-audit") === "1"; } catch (e) { /* 없음 */ }
  const HANGUL = /[가-힣]/;
  const SKIP = "script, style, .md, pre, code, textarea, .think .body, .plan, [data-notr], [contenteditable]";
  const miss = new Set();
  const app = () => window.APPNAME || "SAIA";
  const labels = () => window.I18N_LABELS || {};   // 설정에서 정한 과제 표시 이름(한국어 → 영어)

  const E = window.I18N_EN || {};
  const RX = (window.I18N_RX || []).map(([r, out]) => [new RegExp("^" + r + "$", "s"), out]);

  function word(k) {   // 낱말 하나(라벨, 상태 이름 등)를 바꾼다. 모르면 그대로 둔다.
    if (!k || !HANGUL.test(k)) return k;
    const L = labels();
    if (L[k]) return L[k];
    const t = lookup(k);
    return t == null ? k : t;
  }

  function lookup(k) {
    const name = app();
    const key = name ? k.split(name).join("{APP}") : k;
    let out = E[key];
    if (out == null) {
      for (const [r, rep] of RX) {
        const m = key.match(r);
        if (!m) continue;
        out = typeof rep === "function" ? rep(m, word) : rep.replace(/\$(\d)/g, (_, i) => m[+i] ?? "");
        if (out != null) break;   // 함수가 null을 주면 다음 규칙을 본다
      }
    }
    if (out == null) return null;
    if (window.I18N_POST) out = window.I18N_POST(out);
    return name ? out.split("{APP}").join(name) : out;
  }

  function tr(s) {
    if (s == null || !HANGUL.test(s)) return s;
    const lead = s.match(/^\s*/)[0], tail = s.match(/\s*$/)[0], k = s.trim();
    const L = labels();
    let out = L[k] != null ? L[k] : lookup(k);
    if (out == null) {
      if (!miss.has(k)) {
        miss.add(k);
        if (audit) {   // 시험에서 빠진 번역을 모은다(새로 고쳐도 남게 저장)
          try {
            const all = new Set(JSON.parse(localStorage.getItem(KEY + "-miss") || "[]"));
            all.add(k);
            localStorage.setItem(KEY + "-miss", JSON.stringify([...all]));
          } catch (e) { /* 없음 */ }
        }
      }
      return s;
    }
    return lead + out + tail;
  }

  function skipped(el) {
    return el && el.closest && el.closest(SKIP);
  }

  function doText(n) {
    if (!HANGUL.test(n.nodeValue) || skipped(n.parentElement)) return;
    const v = tr(n.nodeValue);
    if (!audit && v !== n.nodeValue) n.nodeValue = v;
  }

  const ATTRS = ["title", "placeholder", "aria-label"];
  function doAttrs(el) {   // 입력 칸 자체의 안내 글(placeholder, title)은 바꾸고, 그 안의 글은 두지 않는다
    if (el.tagName === "TEXTAREA" ? skipped(el.parentElement) : skipped(el)) return;
    for (const a of ATTRS) {
      const v = el.getAttribute(a);
      if (v && HANGUL.test(v)) {
        const t = tr(v);
        if (!audit && t !== v) el.setAttribute(a, t);
      }
    }
  }

  function walk(root) {
    if (root.nodeType === 3) return doText(root);
    if (root.nodeType !== 1 || skipped(root)) return;
    doAttrs(root);
    const w = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT, {
      acceptNode: n => {
        if (n.nodeType !== 1 || !n.matches(SKIP)) return NodeFilter.FILTER_ACCEPT;
        if (n.tagName === "TEXTAREA") doAttrs(n);   // 입력 칸 안의 글은 두되, 칸의 안내 글(placeholder)은 바꾼다
        return NodeFilter.FILTER_REJECT;
      },
    });
    let n;
    while ((n = w.nextNode())) n.nodeType === 3 ? doText(n) : doAttrs(n);
  }

  const active = () => lang === "en" || audit;
  const mo = new MutationObserver(muts => {
    if (!active()) return;
    for (const m of muts) {
      if (m.type === "childList") m.addedNodes.forEach(walk);
      else if (m.type === "characterData") doText(m.target);
      else if (m.type === "attributes") doAttrs(m.target);
    }
  });

  function start() {
    document.documentElement.lang = lang;
    if (active()) walk(document.body);
    mo.observe(document.body, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ATTRS });
  }

  window.I18N = {
    get lang() { return lang; },
    t: s => (lang === "en" ? tr(s) : s),   // confirm 같은 대화상자 글에 쓴다
    set(v) {
      try { localStorage.setItem(KEY, v); } catch (e) { /* 없음 */ }
      try { if (window.I18N_KEEP) window.I18N_KEEP(); } catch (e) { /* 없음 */ }   // 새로 고친 뒤 보던 화면으로 돌아오게 남긴다
      location.reload();
    },
    missing: () => [...miss].sort(),
    start,
  };
})();
