(function () {
  const COLORS = [
    ["#1ABC9C", "#2ECC71", "#3498DB", "#9B59B6", "#4E5F70", "#F1C40F"],
    ["#16A085", "#27AE60", "#2980B9", "#8E44AD", "#2C3E50", "#F39C12"],
    ["#E67E22", "#E74C3C", "#ECF0F1", "#95A5A6", "#DDDDDD", null],
    ["#D35400", "#C0392B", "#BDC3C7", "#7F8C8D", "#999999", "#000000"],
  ];
  const EMOJIS = ["🙂","😀","😊","🙏","👍","👋","✅","❗","📦","🧺","🥕","🍞","📅","💶","📧","☎️","❤️","⭐","🌿","⚠️"];

  function execCmd(name, value) {
    try { return document.execCommand(name, false, value || null); } catch (e) { return false; }
  }

  function btn(label, title, onClick, cls) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "repanier-html-btn" + (cls ? " " + cls : "");
    b.textContent = label;
    b.title = title || label;
    b.addEventListener("mousedown", function (e) { e.preventDefault(); }); // keep selection
    b.addEventListener("click", function (e) { e.preventDefault(); onClick(); });
    return b;
  }

  function saveSelection() {
    const sel = window.getSelection();
    if (sel && sel.rangeCount > 0) return sel.getRangeAt(0).cloneRange();
    return null;
  }
  function restoreSelection(range) {
    if (!range) return;
    const sel = window.getSelection();
    sel.removeAllRanges();
    sel.addRange(range);
  }
  function selectedText() {
    const sel = window.getSelection();
    return sel ? sel.toString() : "";
  }
  function escapeHtml(s) {
    return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  function checkTemplateIssues(text, allowedVars, requiredVars) {
    var issues = [];
    // Required tags missing from the template are reported separately: they
    // belong to the help/error line, not to the status next to the preview
    // button (they are re-inserted automatically at send time anyway).
    var requiredMissing = [];
    var src = text || "";
    var missing = [];
    (requiredVars || []).forEach(function (v) {
      var re = new RegExp("\\{\\{\\s*" + v + "\\s*\\}\\}");
      if (!re.test(src)) missing.push("{{ " + v + " }}");
    });
    if (missing.length) {
      var plural = missing.length > 1;
      requiredMissing.push(
        (plural ? "Variables requises manquantes : " : "Variable requise manquante : ")
        + missing.join(", ")
        + (plural ? " (elles seront ajoutées automatiquement à l'envoi)." : " (elle sera ajoutée automatiquement à l'envoi).")
      );
    }
    var ifs = 0;
    var tagRe = /\{%\s*(if\b[^%]*|else|endif)\s*%\}/g;
    var m;
    while ((m = tagRe.exec(src)) !== null) {
      var tag = m[1];
      if (tag.indexOf('if') === 0) ifs++;
      else if (tag === 'else') { if (ifs === 0) issues.push('{% else %} sans {% if %}.'); }
      else if (tag === 'endif') {
        ifs--;
        if (ifs < 0) { issues.push('{% endif %} en trop.'); ifs = 0; }
      }
    }
    if (ifs > 0) issues.push(ifs + ' {% if %} sans {% endif %}.');

    var unknown = [];
    function pushUnknown(name) {
      var n = String(name || '').trim();
      if (!n) n = '{{...}}';
      if (unknown.indexOf(n) === -1) unknown.push(n);
    }
    function isAllowedName(name) {
      return allowedVars.indexOf(name) !== -1;
    }

    // Validate every well-formed {{ ... }} block.
    var varRe = /\{\{([\s\S]*?)\}\}/g;
    while ((m = varRe.exec(src)) !== null) {
      var inner = (m[1] || '').trim();
      // Accept only a simple variable name (as inserted by the widget).
      if (!/^[a-zA-Z0-9_]+$/.test(inner) || !isAllowedName(inner)) {
        pushUnknown(inner || m[0]);
      }
    }

    // Validate identifiers used in {% if ... %} conditions.
    var djangoKw = {not:1, and:1, or:1, True:1, False:1, None:1, in:1, is:1, as:1, by:1, with:1};
    var ifRe = /\{%\s*if\b([^%]*?)%\}/g;
    while ((m = ifRe.exec(src)) !== null) {
      var expr = m[1] || '';
      var idRe = /\b([a-zA-Z_][a-zA-Z0-9_]*)\b/g;
      var im;
      while ((im = idRe.exec(expr)) !== null) {
        var name = im[1];
        if (djangoKw[name]) continue;
        if (!isAllowedName(name)) pushUnknown(name);
      }
    }

    // Malformed tokens: missing closing brace(s) like {{ name } or {{ name
    var badCloseRe = /\{\{\s*([a-zA-Z0-9_]+)\s*\}(?!\})/g;
    while ((m = badCloseRe.exec(src)) !== null) {
      pushUnknown(m[1]);
    }
    var badNoCloseRe = /\{\{\s*([a-zA-Z0-9_]+)\s*(?![a-zA-Z0-9_\s]*\}\})/g;
    while ((m = badNoCloseRe.exec(src)) !== null) {
      // avoid flagging valid starts already handled
      var rest = src.slice(m.index);
      if (/^\{\{[\s\S]*?\}\}/.test(rest)) continue;
      pushUnknown(m[1]);
    }

    if (unknown.length) {
      var shown = unknown.slice(0, 2);
      var msg = 'Variable(s) inconnue(s) : ' + shown.join(', ');
      if (unknown.length > 2) msg += ', ...';
      issues.push(msg);
    }
    return { issues: issues, requiredMissing: requiredMissing };
  }

  function sanitizePastedHtml(html) {
    const doc = new DOMParser().parseFromString("<div>" + (html || "") + "</div>", "text/html");
    const allowed = new Set(["P","BR","STRONG","B","EM","I","U","S","SPAN","UL","OL","LI","A","DIV","HR","H3","H4","BLOCKQUOTE"]);
    const walker = document.createTreeWalker(doc.body, NodeFilter.SHOW_ELEMENT);
    const toRemove = [];
    while (walker.nextNode()) {
      const el = walker.currentNode;
      if (!allowed.has(el.tagName)) {
        if (el.tagName === "SCRIPT" || el.tagName === "STYLE") { toRemove.push(el); continue; }
        if (el.tagName === "FONT") {
          const span = doc.createElement("span");
          const color = el.getAttribute("color");
          if (color) span.style.color = color;
          span.innerHTML = el.innerHTML;
          el.replaceWith(span);
          continue;
        }
        const parent = el.parentNode;
        while (el.firstChild) parent.insertBefore(el.firstChild, el);
        toRemove.push(el);
        continue;
      }
      [...el.attributes].forEach(attr => {
        const n = attr.name.toLowerCase();
        const v = attr.value;
        if (n === "style") {
          const m = v.match(/color\s*:\s*(#[0-9a-fA-F]{3,6}|rgb\([^)]+\))/i);
          if (m) el.setAttribute("style", "color:" + m[1]);
          else el.removeAttribute("style");
          return;
        }
        if (n === "href") {
          if (/^\s*(javascript|data):/i.test(v)) el.removeAttribute("href");
          return;
        }
        if (n === "target" || n === "rel") return;
        el.removeAttribute(n);
      });
      if (el.tagName === "B") { const s = doc.createElement("strong"); s.innerHTML = el.innerHTML; el.replaceWith(s); }
      else if (el.tagName === "I") { const s = doc.createElement("em"); s.innerHTML = el.innerHTML; el.replaceWith(s); }
      else if (el.tagName === "DIV") { const p = doc.createElement("p"); p.innerHTML = el.innerHTML; el.replaceWith(p); }
    }
    toRemove.forEach(n => n.remove());
    return doc.body.innerHTML;
  }

  function ensureSelectionInEditor(editor) {
    editor.focus();
    const sel = window.getSelection();
    if (sel && sel.rangeCount > 0) {
      const r = sel.getRangeAt(0);
      if (editor.contains(r.commonAncestorContainer)) return;
    }
    // place caret at end
    const range = document.createRange();
    range.selectNodeContents(editor);
    range.collapse(false);
    sel.removeAllRanges();
    sel.addRange(range);
  }

  function moveCaretAfterLink(editor) {
    const sel = window.getSelection();
    if (!sel || !sel.rangeCount) return;
    let node = sel.anchorNode;
    if (node && node.nodeType === Node.TEXT_NODE) node = node.parentNode;
    let link = node && node.closest ? node.closest('a') : null;
    if (!link || !editor.contains(link)) {
      // fallback: find last link
      const links = editor.querySelectorAll('a');
      link = links[links.length - 1] || null;
    }
    if (!link) return;
    // ensure a space/text node after link so user can continue typing outside
    let next = link.nextSibling;
    if (!next || next.nodeType !== Node.TEXT_NODE) {
      next = document.createTextNode('\u00A0');
      link.parentNode.insertBefore(next, link.nextSibling);
    } else if (next.nodeValue.length === 0) {
      next.nodeValue = '\u00A0';
    }
    const range = document.createRange();
    range.setStart(next, 1);
    range.collapse(true);
    sel.removeAllRanges();
    sel.addRange(range);
  }

  function insertList(editor, ordered) {
    ensureSelectionInEditor(editor);
    const ok = execCmd(ordered ? "insertOrderedList" : "insertUnorderedList");
    if (ok) return;
    // fallback: wrap current line/selection
    const sel = window.getSelection();
    const text = (sel && sel.toString()) || "";
    const tag = ordered ? "ol" : "ul";
    const html = "<" + tag + "><li>" + (escapeHtml(text) || "&nbsp;") + "</li></" + tag + ">";
    execCmd("insertHTML", html);
  }

  function enhance(textarea) {
    if (textarea.dataset.simpleHtmlReady === "1") return;
    textarea.dataset.simpleHtmlReady = "1";

    let vars = [];
    try { vars = JSON.parse(textarea.getAttribute("data-variables") || "[]"); } catch (e) { vars = []; }
    let requiredVars = [];
    try { requiredVars = JSON.parse(textarea.getAttribute("data-required-variables") || "[]"); } catch (e) { requiredVars = []; }
    const previewUrl = textarea.getAttribute("data-preview-url") || "";
    const fieldName = textarea.getAttribute("data-field-name") || "";

    const wrap = document.createElement("div");
    wrap.className = "repanier-html-wrap";
    const toolbar = document.createElement("div");
    toolbar.className = "repanier-html-toolbar";

    const editor = document.createElement("div");
    editor.className = "repanier-html-editor";
    editor.contentEditable = "true";
    editor.innerHTML = textarea.value || "";

    const source = document.createElement("textarea");
    source.className = "repanier-html-source";
    source.value = textarea.value || "";
    source.style.display = "none";

    function syncToTextarea() {
      const html = sourceMode ? source.value : editor.innerHTML;
      textarea.value = html;
    }
    function setModeSource(on) {
      sourceMode = on;
      if (on) {
        source.value = editor.innerHTML;
        editor.style.display = "none";
        source.style.display = "block";
        sourceBtn.classList.add("active");
      } else {
        editor.innerHTML = sanitizePastedHtml(source.value);
        source.style.display = "none";
        editor.style.display = "block";
        sourceBtn.classList.remove("active");
      }
      syncToTextarea();
    }

    let sourceMode = false;

    const gFmt = document.createElement("div"); gFmt.className = "group";
    const fmtSel = document.createElement("select"); fmtSel.className = "repanier-html-select";
    [["P","Normal"],["H3","Titre"],["H4","Sous-titre"],["BLOCKQUOTE","Citation"]].forEach(([v,l]) => { const o=document.createElement("option"); o.value=v; o.textContent=l; fmtSel.appendChild(o); });
    fmtSel.addEventListener("change", () => {
      if (sourceMode) { fmtSel.value="P"; return; }
      ensureSelectionInEditor(editor);
      const v = fmtSel.value;
      execCmd("formatBlock", v);
      // fallback for browsers expecting <tag>
      execCmd("formatBlock", "<" + v.toLowerCase() + ">");
      syncToTextarea();
    });
    gFmt.appendChild(fmtSel);
    gFmt.appendChild(btn("B", "Gras", () => { if(sourceMode) return; ensureSelectionInEditor(editor); execCmd("bold"); syncToTextarea(); }, "strong"));
    gFmt.appendChild(btn("I", "Italique", () => { if(sourceMode) return; ensureSelectionInEditor(editor); execCmd("italic"); syncToTextarea(); }, "em"));
    gFmt.appendChild(btn("U", "Souligné", () => { if(sourceMode) return; ensureSelectionInEditor(editor); execCmd("underline"); syncToTextarea(); }));
    gFmt.appendChild(btn("• Liste", "Liste à puces", () => { if(sourceMode) return; insertList(editor, false); syncToTextarea(); }));
    gFmt.appendChild(btn("1. Liste", "Liste numérotée", () => { if(sourceMode) return; insertList(editor, true); syncToTextarea(); }));
    gFmt.appendChild(btn("Tx", "Supprimer le formatage", () => {
      if (sourceMode) {
        const start = source.selectionStart || 0;
        const end = source.selectionEnd || 0;
        if (start === end) return;
        const selected = source.value.slice(start, end);
        const tmp = document.createElement("div");
        tmp.innerHTML = selected;
        const plain = (tmp.innerText || tmp.textContent || "").replace(/\r\n?/g, "\n");
        source.value = source.value.slice(0, start) + plain + source.value.slice(end);
        source.focus();
        source.setSelectionRange(start, start + plain.length);
        syncToTextarea();
        return;
      }
      ensureSelectionInEditor(editor);
      const sel = window.getSelection();
      if (!sel || !sel.rangeCount) return;
      const range = sel.getRangeAt(0);
      if (range.collapsed) return;
      const text = sel.toString().replace(/\r\n?/g, "\n");
      const html = text.split(/\n/).map(escapeHtml).join("<br>");
      execCmd("insertHTML", html);
      syncToTextarea();
    }));

    const colorWrap = document.createElement("div"); colorWrap.className = "repanier-html-colorwrap";
    const colorBtn = btn("A", "Couleur du texte", () => {
      palette.style.display = palette.style.display === "block" ? "none" : "block";
    }, "color-btn");
    colorWrap.appendChild(colorBtn);
    const palette = document.createElement("div"); palette.className = "repanier-html-palette"; palette.style.display = "none";
    COLORS.forEach((row, ri) => {
      const rowEl = document.createElement("div"); rowEl.className = "repanier-html-palrow";
      row.forEach((c) => {
        const cell = document.createElement("button");
        cell.type = "button";
        cell.className = "repanier-html-swatch";
        if (!c) { cell.classList.add("empty"); cell.disabled = true; }
        else {
          cell.style.background = c;
          cell.title = c;
          if (["#ECF0F1","#DDDDDD","#BDC3C7"].includes(c.toUpperCase())) cell.classList.add("light");
          cell.addEventListener("mousedown", ev => ev.preventDefault());
          cell.addEventListener("click", ev => {
            ev.preventDefault();
            if (sourceMode) return;
            ensureSelectionInEditor(editor);
            execCmd("foreColor", c);
            palette.style.display = "none";
            syncToTextarea();
          });
        }
        rowEl.appendChild(cell);
      });
      palette.appendChild(rowEl);
    });
    colorWrap.appendChild(palette);
    gFmt.appendChild(colorWrap);
    toolbar.appendChild(gFmt);

    const gLink = document.createElement("div"); gLink.className = "group";
    gLink.appendChild(btn("Lien", "Insérer un lien", () => {
      if (sourceMode) return;
      const range = saveSelection();
      const text = selectedText();
      const url = window.prompt("URL du lien (https://...)", "https://");
      if (!url) return;
      ensureSelectionInEditor(editor);
      restoreSelection(range);
      const label = text || url;
      execCmd("insertHTML", '<a href="' + escapeHtml(url) + '">' + escapeHtml(label) + '</a>');
      moveCaretAfterLink(editor);
      syncToTextarea();
    }));
    gLink.appendChild(btn("mailto:", "Lien e-mail", () => {
      if (sourceMode) return;
      const range = saveSelection();
      const text = selectedText();
      const email = window.prompt("Adresse e-mail", "");
      if (!email) return;
      ensureSelectionInEditor(editor);
      restoreSelection(range);
      const label = text || email.trim();
      execCmd("insertHTML", '<a href="mailto:' + escapeHtml(email.trim()) + '">' + escapeHtml(label) + '</a>');
      moveCaretAfterLink(editor);
      syncToTextarea();
    }));
    gLink.appendChild(btn("tel:", "Lien téléphone", () => {
      if (sourceMode) return;
      const range = saveSelection();
      const text = selectedText();
      const tel = window.prompt("Numéro de téléphone", "+32");
      if (!tel) return;
      const clean = tel.replace(/[^0-9+]/g, "");
      ensureSelectionInEditor(editor);
      restoreSelection(range);
      const label = text || tel.trim();
      execCmd("insertHTML", '<a href="tel:' + escapeHtml(clean) + '">' + escapeHtml(label) + '</a>');
      moveCaretAfterLink(editor);
      syncToTextarea();
    }));
    gLink.appendChild(btn("Adresse", "Lien carte (OpenStreetMap)", () => {
      if (sourceMode) return;
      const range = saveSelection();
      const text = selectedText();
      const address = window.prompt("Adresse (rue, numéro, code postal, ville)", "");
      if (!address) return;
      ensureSelectionInEditor(editor);
      restoreSelection(range);
      const label = text || address.trim();
      const url = "https://www.openstreetmap.org/search?query=" + encodeURIComponent(address.trim());
      execCmd("insertHTML", '<a href="' + escapeHtml(url) + '">' + escapeHtml(label) + '</a>');
      moveCaretAfterLink(editor);
      syncToTextarea();
    }));
    gLink.appendChild(btn("—", "Ligne horizontale", () => { if(sourceMode) return; ensureSelectionInEditor(editor); execCmd("insertHorizontalRule"); syncToTextarea(); }));
    toolbar.appendChild(gLink);

    const gEmoji = document.createElement("div"); gEmoji.className = "group";
    const emojiSel = document.createElement("select"); emojiSel.className = "repanier-html-select";
    const e0 = document.createElement("option"); e0.value=""; e0.textContent="Emoji…"; emojiSel.appendChild(e0);
    EMOJIS.forEach(em => { const o=document.createElement("option"); o.value=em; o.textContent=em; emojiSel.appendChild(o); });
    emojiSel.addEventListener("change", () => {
      if (!emojiSel.value || sourceMode) { emojiSel.value=""; return; }
      ensureSelectionInEditor(editor); execCmd("insertText", emojiSel.value); emojiSel.value=""; syncToTextarea();
    });
    gEmoji.appendChild(emojiSel);
    toolbar.appendChild(gEmoji);

    if (vars.length) {
      const gVar = document.createElement("div"); gVar.className = "group";
      const sel = document.createElement("select"); sel.className = "repanier-html-select";
      const opt0 = document.createElement("option"); opt0.value=""; opt0.textContent="Insérer une variable…"; sel.appendChild(opt0);
      vars.forEach(v => { const o=document.createElement("option"); o.value=v; o.textContent="{{ " + v + " }}"; sel.appendChild(o); });
      sel.addEventListener("change", () => {
        if (!sel.value) return;
        if (!sourceMode) { ensureSelectionInEditor(editor); execCmd("insertText", "{{ " + sel.value + " }}"); }
        else { const p = source.selectionStart||0; source.value = source.value.slice(0,p) + "{{ " + sel.value + " }}" + source.value.slice(source.selectionEnd||p); }
        sel.value=""; syncToTextarea();
      });
      gVar.appendChild(sel);
      toolbar.appendChild(gVar);

      const gIf = document.createElement("div"); gIf.className = "group";
      gIf.appendChild(btn("if / else", "Insérer un bloc conditionnel", () => {
        const varName = vars.indexOf("order_empty") >= 0 ? "order_empty" : (vars[0] || "condition");
        const snippet = "{% if " + varName + " %}\n...\n{% else %}\n...\n{% endif %}\n";
        if (!sourceMode) { ensureSelectionInEditor(editor); execCmd("insertText", snippet); }
        else { const p = source.selectionStart||0; source.value = source.value.slice(0,p) + snippet + source.value.slice(source.selectionEnd||p); }
        syncToTextarea();
      }, "active"));
      toolbar.appendChild(gIf);
    }

    const gMode = document.createElement("div"); gMode.className = "group mode-group";
    let previewBtn = null;
    let previewPane = null;
    let previewWrap = null;
    let modeSel = null;
    let statusEl = null;
    async function refreshPreview() {
      if (!previewUrl || !previewPane) return;
      previewWrap.classList.add("preview-open");
      statusEl.textContent = "Chargement…";
      try {
        const body = new URLSearchParams();
        body.set("body", textarea.value || "");
        body.set("context_mode", (modeSel && modeSel.value) || "sample");
        body.set("field", fieldName);
        const resp = await fetch(previewUrl, { method:"POST", headers: {"X-CSRFToken": (document.cookie.match(/(?:^|; )csrftoken=([^;]+)/)||[])[1] || "", "Content-Type":"application/x-www-form-urlencoded;charset=UTF-8"}, body: body.toString() });
        const data = await resp.json();
        if (!resp.ok || !data.ok) { previewPane.innerHTML = '<div class="error">' + escapeHtml(data && data.error || "Erreur de rendu") + '</div>'; statusEl.textContent = "Erreur"; return; }
        previewPane.innerHTML = data.html || "";
        // Deprecated aliases are canonicalized server-side: reflect the
        // canonical template back into the editor, the source view and the
        // underlying textarea.
        if (data.canonical_body && data.canonical_body !== (textarea.value || "")) {
          textarea.value = data.canonical_body;
          source.value = data.canonical_body;
          editor.innerHTML = data.canonical_body;
        }
        const serverWarnings = (data.warnings || []).map(w => w.message);
        let helpIssues = serverWarnings, helpWarn = [], statusIssues = serverWarnings;
        if (!serverWarnings.length) {
          const res = checkTemplateIssues(textarea.value || "", vars, requiredVars);
          helpIssues = res.issues;
          helpWarn = res.requiredMissing;
          statusIssues = res.issues;
        }
        renderHelp(helpIssues, helpWarn);
        if (statusEl) {
          if (statusIssues.length) {
            statusEl.textContent = statusIssues[0];
            statusEl.title = statusIssues.join("\n");
            statusEl.className = "repanier-html-status warn";
          } else {
            statusEl.textContent = (modeSel && modeSel.value === "latest") ? "Aperçu réel OK" : "Aperçu OK";
            statusEl.title = "";
            statusEl.className = "repanier-html-status";
          }
        }
      } catch (e) {
        previewPane.innerHTML = '<div class="error">' + escapeHtml(String(e && e.message || e)) + '</div>';
        statusEl.textContent = "Erreur";
      }
    }
    if (previewUrl) {
      modeSel = document.createElement("select"); modeSel.className = "repanier-html-select";
      [["sample","Aperçu: exemple"],["latest","Aperçu: réel (dernier)"]].forEach(([v,l]) => { const o=document.createElement("option"); o.value=v; o.textContent=l; modeSel.appendChild(o); });
      gMode.appendChild(modeSel);
      previewBtn = btn("Aperçu", "Rafraîchir l’aperçu", () => refreshPreview(), "primary");
      gMode.appendChild(previewBtn);
      statusEl = document.createElement("span"); statusEl.className = "repanier-html-status"; gMode.appendChild(statusEl);
    }
    const sourceBtn = btn("Source HTML", "Afficher/masquer le HTML", () => setModeSource(!sourceMode));
    gMode.appendChild(sourceBtn);
    toolbar.appendChild(gMode);

    const help = document.createElement("div");
    help.className = "repanier-html-help";
    const helpBase = vars.length
      ? ("Variables disponibles : " + vars.map(v => "{{ " + v + " }}").join(", "))
      : "Éditeur HTML simple (sans variables). Les icônes Unicode sont acceptées (coller ou choisir).";
    function renderHelp(issues, requiredMissing) {
      help.innerHTML = "";
      const all = (issues || []).concat(requiredMissing || []);
      if (issues && issues.length) {
        const err = document.createElement("span");
        err.className = "repanier-html-help-error";
        err.textContent = issues.join(" ") + " ";
        err.title = issues.join(" ");
        help.appendChild(err);
      }
      if (requiredMissing && requiredMissing.length) {
        // not blocking: shown in brown, not red
        const warn = document.createElement("span");
        warn.className = "repanier-html-help-warn";
        warn.textContent = requiredMissing.join(" ") + " ";
        warn.title = requiredMissing.join(" ");
        help.appendChild(warn);
      }
      const base = document.createElement("span");
      base.textContent = (all.length ? " - " : "") + helpBase;
      help.appendChild(base);
    }
    renderHelp([]);

    function updateIssues() {
      if (!vars.length) return;
      const res = checkTemplateIssues(textarea.value || "", vars, requiredVars);
      renderHelp(res.issues, res.requiredMissing);
    }
    editor.addEventListener("input", function(){ syncToTextarea(); updateIssues(); });
    editor.addEventListener("blur", function(){ syncToTextarea(); updateIssues(); });
    source.addEventListener("input", function(){ syncToTextarea(); updateIssues(); });
    editor.addEventListener("keydown", function (e) {
      if ((e.ctrlKey || e.metaKey) && !e.shiftKey) {
        const k = (e.key || "").toLowerCase();
        if (k === "b") { e.preventDefault(); execCmd("bold"); syncToTextarea(); }
        if (k === "i") { e.preventDefault(); execCmd("italic"); syncToTextarea(); }
      }
    });
    editor.addEventListener("paste", function (e) {
      const html = e.clipboardData && e.clipboardData.getData("text/html");
      if (!html) return;
      e.preventDefault();
      ensureSelectionInEditor(editor);
      execCmd("insertHTML", sanitizePastedHtml(html));
      syncToTextarea();
    });

    document.addEventListener("click", function (e) {
      if (!colorWrap.contains(e.target)) palette.style.display = "none";
    });

    const form = textarea.closest("form");
    if (form) form.addEventListener("submit", function () {
      if (sourceMode) editor.innerHTML = sanitizePastedHtml(source.value);
      syncToTextarea();
    });

    textarea.style.display = "none";
    textarea.parentNode.insertBefore(wrap, textarea);
    wrap.appendChild(toolbar);
    wrap.appendChild(help);

    if (previewUrl) {
      previewWrap = document.createElement("div");
      previewWrap.className = "repanier-html-preview-wrap preview-open";
      const editCol = document.createElement("div"); editCol.className = "repanier-html-editcol";
      editCol.appendChild(editor); editCol.appendChild(source);
      previewPane = document.createElement("div"); previewPane.className = "repanier-html-preview";
      previewWrap.appendChild(editCol);
      previewWrap.appendChild(previewPane);
      wrap.appendChild(previewWrap);
      wrap.appendChild(textarea);
      refreshPreview();
    } else {
      wrap.appendChild(editor);
      wrap.appendChild(source);
      wrap.appendChild(textarea);
    }
  }

  function init() {
    document.querySelectorAll('textarea.repanier-simple-html, textarea[data-simple-html="1"]').forEach(enhance);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
