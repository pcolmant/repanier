(function () {
  function getCookie(name) {
    var value = '; ' + document.cookie;
    var parts = value.split('; ' + name + '=');
    if (parts.length === 2) return parts.pop().split(';').shift();
    return '';
  }

  function wrapText(textarea, before, after, placeholder) {
    var start = textarea.selectionStart || 0;
    var end = textarea.selectionEnd || 0;
    var val = textarea.value || '';
    var selected = val.slice(start, end) || placeholder || '';
    var next = val.slice(0, start) + before + selected + after + val.slice(end);
    textarea.value = next;
    var pos = start + before.length + selected.length;
    textarea.focus();
    textarea.setSelectionRange(pos, pos);
  }

  function insertAtCursor(textarea, text) {
    var start = textarea.selectionStart || 0;
    var end = textarea.selectionEnd || 0;
    var val = textarea.value || '';
    textarea.value = val.slice(0, start) + text + val.slice(end);
    var pos = start + text.length;
    textarea.focus();
    textarea.setSelectionRange(pos, pos);
  }

  function normalizeMarkdownSource(text) {
    if (!text) return '';
    var s = String(text).replace(/\r\n?/g, '\n');
    s = s.replace(/^\s{0,3}#{1,6}\s+/gm, '');
    return s;
  }

  function htmlToSimpleMarkdown(text) {
    if (!text) return '';
    var s = String(text).replace(/\r\n?/g, '\n');
    s = s.replace(/href\s*=\s*(["'])\s*mailto:([^"'?]+)\?[^"']*\1/gi, 'href=$1mailto:$2$1');
    s = s.replace(/<br\s*\/?>/gi, '\n');
    s = s.replace(/<\/p\s*>/gi, '\n\n');
    s = s.replace(/<p\b[^>]*>/gi, '');
    s = s.replace(/<strong\b[^>]*>(.*?)<\/strong>/gis, '**$1**');
    s = s.replace(/<b\b[^>]*>(.*?)<\/b>/gis, '**$1**');
    s = s.replace(/<em\b[^>]*>(.*?)<\/em>/gis, '*$1*');
    s = s.replace(/<i\b[^>]*>(.*?)<\/i>/gis, '*$1*');
    s = s.replace(/<a\b[^>]*href\s*=\s*(["'])(.*?)\1[^>]*>(.*?)<\/a>/gis, function(_, q, href, label) {
      href = (href || '').trim();
      var txt = (label || '').replace(/<[^>]+>/g, '').trim() || href;
      if (/^mailto:/i.test(href)) href = 'mailto:' + href.slice(7).split('?')[0];
      return '[' + txt + '](' + href + ')';
    });
    s = s.replace(/<li\b[^>]*>/gi, '- ');
    s = s.replace(/<\/li\s*>/gi, '\n');
    s = s.replace(/<\/?(ul|ol)\b[^>]*>/gi, '\n');
    s = s.replace(/<[^>]+>/g, '');
    s = s.replace(/&nbsp;/g, ' ').replace(/&amp;/g, '&').replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&#39;/g, "'");
    s = s.replace(/[ \t]+\n/g, '\n');
    s = s.replace(/\n{3,}/g, '\n\n');
    s = normalizeMarkdownSource(s);
    return s.trim() + (s.trim() ? '\n' : '');
  }

  function checkTemplateIssues(text, allowedVars, requiredVars) {
    var issues = [];
    // Required tags missing from the template are reported separately: they
    // are re-inserted automatically at send time anyway.
    var requiredMissing = [];
    var src = text || '';
    var missing = [];
    (requiredVars || []).forEach(function (v) {
      var re = new RegExp('\\{\\{\\s*' + v + '\\s*\\}\\}');
      if (!re.test(src)) missing.push('{{ ' + v + ' }}');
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
    while ((m = tagRe.exec(text || '')) !== null) {
      var tag = m[1];
      if (tag.indexOf('if') === 0) ifs++;
      else if (tag === 'else') { if (ifs === 0) issues.push('`{% else %}` sans `{% if %}`.'); }
      else if (tag === 'endif') {
        ifs--;
        if (ifs < 0) { issues.push('`{% endif %}` en trop.'); ifs = 0; }
      }
    }
    if (ifs > 0) issues.push(ifs + ' `{% if %}` sans `{% endif %}`.');
    var unknown = [];
    var varRe = /\{\{\s*([a-zA-Z0-9_]+)\s*\}\}/g;
    while ((m = varRe.exec(src)) !== null) {
      if (allowedVars.indexOf(m[1]) === -1 && unknown.indexOf(m[1]) === -1) unknown.push(m[1]);
    }
    if (unknown.length) issues.push('Variable(s) inconnue(s): ' + unknown.join(', '));
    return { issues: issues, requiredMissing: requiredMissing };
  }

  function enhance(textarea) {
    if (textarea.dataset.emailtplReady === '1') return;
    textarea.dataset.emailtplReady = '1';

    var vars = [];
    try { vars = JSON.parse(textarea.getAttribute('data-variables') || '[]'); } catch (e) { vars = []; }
    var requiredVars = [];
    try { requiredVars = JSON.parse(textarea.getAttribute('data-required-variables') || '[]'); } catch (e) { requiredVars = []; }
    var previewUrl = textarea.getAttribute('data-preview-url') || '';
    var fieldName = textarea.getAttribute('data-field-name') || '';

    var wrap = document.createElement('div');
    wrap.className = 'repanier-emailtpl-wrap';
    var toolbar = document.createElement('div');
    toolbar.className = 'repanier-emailtpl-toolbar';

    function btn(label, title, onClick, cls) {
      var b = document.createElement('button');
      b.type = 'button';
      b.className = 'repanier-emailtpl-btn' + (cls ? ' ' + cls : '');
      b.textContent = label;
      b.title = title || label;
      b.addEventListener('click', function (e) { e.preventDefault(); onClick(); });
      return b;
    }

    var gFmt = document.createElement('div'); gFmt.className = 'group';
    gFmt.appendChild(btn('B', 'Gras (Ctrl+B)', function () { wrapText(textarea, '**', '**', 'texte'); }, 'strong'));
    gFmt.appendChild(btn('I', 'Italique (Ctrl+I)', function () { wrapText(textarea, '*', '*', 'texte'); }, 'em'));
    gFmt.appendChild(btn('• Liste', 'Liste', function () { insertAtCursor(textarea, (textarea.value && !textarea.value.endsWith('\n') ? '\n' : '') + '- '); }));
    gFmt.appendChild(btn('Lien', 'Lien (Ctrl+K)', function () {
      var url = window.prompt('URL du lien (https://...)', 'https://');
      if (!url) return;
      var label = window.prompt('Texte du lien', 'lien') || 'lien';
      insertAtCursor(textarea, '[' + label + '](' + url + ')');
    }));
    gFmt.appendChild(btn('mailto:', 'Lien e-mail', function () {
      var email = window.prompt('Adresse e-mail', '');
      if (!email) return;
      email = email.trim();
      insertAtCursor(textarea, '[' + email + '](mailto:' + email + ')');
    }));
    gFmt.appendChild(btn('tel:', 'Lien téléphone', function () {
      var tel = window.prompt('Numéro de téléphone', '+32');
      if (!tel) return;
      var clean = tel.replace(/[^0-9+]/g, '');
      insertAtCursor(textarea, '[' + tel.trim() + '](tel:' + clean + ')');
    }));
    gFmt.appendChild(btn('---', 'Ligne horizontale', function () { insertAtCursor(textarea, (textarea.value && !textarea.value.endsWith('\n') ? '\n\n' : '') + '---\n\n'); }));

    var emojiSel = document.createElement('select');
    emojiSel.className = 'repanier-emailtpl-select';
    var emoji0 = document.createElement('option');
    emoji0.value = ''; emoji0.textContent = 'Emoji…';
    emojiSel.appendChild(emoji0);
    ['🙂','😀','😊','🙏','👍','👋','✅','❗','📦','🧺','🥕','🍞','📅','💶','📧','☎️','❤️'].forEach(function (em) {
      var o = document.createElement('option'); o.value = em; o.textContent = em; emojiSel.appendChild(o);
    });
    emojiSel.addEventListener('change', function () {
      if (!emojiSel.value) return;
      insertAtCursor(textarea, emojiSel.value);
      emojiSel.value = '';
    });
    gFmt.appendChild(emojiSel);
    toolbar.appendChild(gFmt);

    var gVar = document.createElement('div'); gVar.className = 'group';
    var sel = document.createElement('select');
    sel.className = 'repanier-emailtpl-select';
    var opt0 = document.createElement('option');
    opt0.value = ''; opt0.textContent = 'Insérer une variable…';
    sel.appendChild(opt0);
    vars.forEach(function (v) {
      var o = document.createElement('option'); o.value = v; o.textContent = '{{ ' + v + ' }}'; sel.appendChild(o);
    });
    sel.addEventListener('change', function () {
      if (!sel.value) return;
      insertAtCursor(textarea, '{{ ' + sel.value + ' }}');
      sel.value = '';
    });
    gVar.appendChild(sel);
    toolbar.appendChild(gVar);

    var gIf = document.createElement('div'); gIf.className = 'group';
    gIf.appendChild(btn('if / else', 'Insérer un bloc conditionnel', function () {
      var varName = vars.indexOf('order_empty') >= 0 ? 'order_empty' : (vars[0] || 'condition');
      var snippet = "{% if " + varName + " %}\n...\n{% else %}\n...\n{% endif %}\n";
      insertAtCursor(textarea, snippet);
    }, 'accent'));
    toolbar.appendChild(gIf);

    var status = document.createElement('span');
    status.className = 'repanier-emailtpl-status';

    var modeSel = document.createElement('select');
    modeSel.className = 'repanier-emailtpl-select';
    [['sample','Aperçu: exemple'],['latest','Aperçu: réel (dernier)']].forEach(function (it) {
      var o = document.createElement('option'); o.value = it[0]; o.textContent = it[1]; modeSel.appendChild(o);
    });

    async function refreshPreview() {
      wrap.classList.add('preview-open');
      status.textContent = 'Chargement…';
      status.className = 'repanier-emailtpl-status';
      preview.innerHTML = '';
      try {
        var body = new URLSearchParams();
        body.set('body', textarea.value || '');
        body.set('context_mode', modeSel.value || 'sample');
        body.set('field', fieldName);
        var resp = await fetch(previewUrl, {
          method: 'POST',
          headers: {
            'X-CSRFToken': getCookie('csrftoken'),
            'Content-Type': 'application/x-www-form-urlencoded;charset=UTF-8'
          },
          body: body.toString()
        });
        var data = await resp.json();
        if (!resp.ok || !data.ok) {
          preview.innerHTML = '<div class="error">' + (data && data.error ? data.error : 'Erreur de rendu') + '</div>';
          status.textContent = 'Erreur de rendu';
          status.className = 'repanier-emailtpl-status error';
          return;
        }
        preview.innerHTML = data.html || '';
        // Deprecated aliases are canonicalized server-side: reflect the
        // canonical template back into the textarea (and it is persisted
        // in the configuration when the form is saved).
        if (data.canonical_body && data.canonical_body !== (textarea.value || '')) {
          textarea.value = data.canonical_body;
        }
        var serverWarnings = (data.warnings || []).map(function (w) { return w.message; });
        var result = serverWarnings.length ? null : checkTemplateIssues(textarea.value || '', vars, requiredVars);
        var issues = serverWarnings.length ? serverWarnings : result.issues;
        renderHelpWarn(result ? result.requiredMissing : []);
        if (issues.length) {
          status.textContent = issues[0];
          status.title = issues.join('\n');
          status.className = 'repanier-emailtpl-status warn';
        } else {
          status.textContent = (modeSel.value === 'latest' ? 'Aperçu réel OK' : 'Aperçu OK');
          status.title = '';
          status.className = 'repanier-emailtpl-status ok';
        }
      } catch (e) {
        preview.innerHTML = '<div class="error">' + String(e && e.message || e) + '</div>';
        status.textContent = 'Erreur';
        status.className = 'repanier-emailtpl-status error';
      }
    }

    toolbar.appendChild(modeSel);
    toolbar.appendChild(btn('Aperçu', 'Rafraîchir l’aperçu', function () { refreshPreview(); }, 'primary'));
    toolbar.appendChild(status);

    var help = document.createElement('div');
    help.className = 'repanier-emailtpl-help';
    var helpWarn = document.createElement('span');
    helpWarn.className = 'repanier-emailtpl-help-warn';
    var helpBaseText = vars.length ? ('Variables disponibles : ' + vars.map(function(v){return '{{ ' + v + ' }}';}).join(', ')) : 'Aucune variable dynamique pour ce champ.';
    help.appendChild(helpWarn);
    help.appendChild(document.createTextNode(helpBaseText));
    function renderHelpWarn(requiredMissing) {
      helpWarn.textContent = (requiredMissing && requiredMissing.length ? requiredMissing.join(' ') + ' - ' : '');
    }

    var body = document.createElement('div');
    body.className = 'repanier-emailtpl-body';
    var preview = document.createElement('div');
    preview.className = 'repanier-emailtpl-preview';

    textarea.parentNode.insertBefore(wrap, textarea);
    wrap.appendChild(toolbar);
    wrap.appendChild(help);
    body.appendChild(textarea);
    body.appendChild(preview);
    wrap.appendChild(body);

    var initial = textarea.value || '';
    if (/<\s*(br|p|div|strong|em|a|ul|ol|li|b|i)\b/i.test(initial)) {
      textarea.value = htmlToSimpleMarkdown(initial);
    } else {
      var normalized = normalizeMarkdownSource(initial);
      if (normalized !== initial) textarea.value = normalized;
    }

    refreshPreview();

    textarea.addEventListener('keydown', function (e) {
      if ((e.ctrlKey || e.metaKey) && !e.shiftKey) {
        var k = (e.key || '').toLowerCase();
        if (k === 'b') { e.preventDefault(); wrapText(textarea, '**', '**', 'texte'); return; }
        if (k === 'i') { e.preventDefault(); wrapText(textarea, '*', '*', 'texte'); return; }
        if (k === 'k') {
          e.preventDefault();
          var url = window.prompt('URL du lien (https://...)', 'https://');
          if (!url) return;
          var label = window.prompt('Texte du lien', 'lien') || 'lien';
          insertAtCursor(textarea, '[' + label + '](' + url + ')');
          return;
        }
      }
      if (e.key !== 'Enter') return;
      var start = textarea.selectionStart || 0;
      var val = textarea.value || '';
      var lineStart = val.lastIndexOf('\n', start - 1) + 1;
      var currentLine = val.slice(lineStart, start);
      var m = currentLine.match(/^(\s*-\s+)/);
      if (!m) return;
      if (currentLine.trim() === '-') {
        e.preventDefault();
        var before = val.slice(0, lineStart);
        var after = val.slice(start);
        textarea.value = before.replace(/\s*$/, '') + '\n' + after;
        var pos = (before.replace(/\s*$/, '') + '\n').length;
        textarea.setSelectionRange(pos, pos);
        return;
      }
      e.preventDefault();
      var insert = '\n' + m[1];
      textarea.value = val.slice(0, start) + insert + val.slice(start);
      var pos2 = start + insert.length;
      textarea.setSelectionRange(pos2, pos2);
    });

    textarea.addEventListener('input', function () {
      var result = checkTemplateIssues(textarea.value || '', vars, requiredVars);
      renderHelpWarn(result.requiredMissing);
      var issues = result.issues;
      if (issues.length) { status.textContent = issues[0]; status.className = 'repanier-emailtpl-status warn'; }
      else if (status.className.indexOf('warn') >= 0) { status.textContent = ''; status.className = 'repanier-emailtpl-status'; }
    });
  }

  function init() {
    document.querySelectorAll('textarea.repanier-email-tpl').forEach(enhance);
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
