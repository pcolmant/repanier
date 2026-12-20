/* Generic admin inline delete UX (core).
 * Applies to all Django admin inline formsets (tabular/stacked).
 * - Existing rows: replace visible DELETE checkbox with an accessible "x"
 *   button + Undo. The real checkbox stays in DOM for formset submission.
 * - Added rows: leave Django's own inline-deletelink behavior intact.
 * - No TOTAL_FORMS/INITIAL_FORMS changes. Fail-soft per row. */
(function () {
    'use strict';

    function txt(msg) {
        try {
            if (window.django && typeof window.django.gettext === 'function') return window.django.gettext(msg);
        } catch (e) {}
        return msg;
    }

    function qsa(root, sel) {
        return Array.prototype.slice.call(root.querySelectorAll(sel));
    }

    function dispatchChange(el) {
        try { el.dispatchEvent(new Event('change', { bubbles: true })); } catch (e) {}
    }

    function dispatchRowsChanged(group) {
        try {
            document.dispatchEvent(new CustomEvent('repanier:inline-rows-changed', { detail: { groupId: group && group.id } }));
            // Backward compat for waypoint sort listener.
            document.dispatchEvent(new CustomEvent('waypoint:rows-changed', { detail: { groupId: group && group.id } }));
        } catch (e) {}
    }

    function isEmptyTemplateRow(row) {
        return !row || row.classList.contains('empty-form') || !!row.closest('template') ||
            !!row.querySelector("input[name*='__prefix__']");
    }

    function getDeleteInput(row) {
        return row.querySelector("input[type='checkbox'][name$='-DELETE']");
    }

    function isExistingRow(row) {
        var del = getDeleteInput(row);
        if (!del) return false;
        var pk = row.querySelector("input[name$='-id']");
        return !!(pk && pk.value);
    }

    function rowContainer(row) {
        // tabular: tr; stacked: div.inline-related
        return row;
    }

    function makeUndoControl(row, group) {
        var existing = row.nextElementSibling;
        if (existing && existing.classList.contains('inline-undo-row')) return existing;

        if (row.tagName === 'TR') {
            var undoRow = document.createElement('tr');
            undoRow.className = 'inline-undo-row';
            var td = document.createElement('td');
            td.colSpan = row.children.length || 10;
            var msg = document.createElement('span');
            msg.className = 'inline-undo-message';
            msg.textContent = txt('This row will be removed when you save.');
            var btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'inline-undo-btn';
            btn.textContent = txt('Undo');
            btn.setAttribute('aria-label', txt('Undo row removal'));
            btn.title = txt('Undo row removal');
            btn.addEventListener('click', function (e) {
                e.preventDefault();
                unmarkDeleted(row, group);
            });
            td.appendChild(msg);
            td.appendChild(document.createTextNode(' '));
            td.appendChild(btn);
            undoRow.appendChild(td);
            row.parentNode.insertBefore(undoRow, row.nextSibling);
            return undoRow;
        }

        // Fallback (stacked/unknown): small inline banner before row.
        var banner = document.createElement('div');
        banner.className = 'inline-undo-row inline-undo-banner';
        var msg2 = document.createElement('span');
        msg2.className = 'inline-undo-message';
        msg2.textContent = txt('This row will be removed when you save.');
        var btn2 = document.createElement('button');
        btn2.type = 'button';
        btn2.className = 'inline-undo-btn';
        btn2.textContent = txt('Undo');
        btn2.setAttribute('aria-label', txt('Undo row removal'));
        btn2.title = txt('Undo row removal');
        btn2.addEventListener('click', function (e) {
            e.preventDefault();
            unmarkDeleted(row, group);
        });
        banner.appendChild(msg2);
        banner.appendChild(document.createTextNode(' '));
        banner.appendChild(btn2);
        row.parentNode.insertBefore(banner, row);
        return banner;
    }

    function markDeleted(row, group) {
        var del = getDeleteInput(row);
        if (!del) return;
        if (!del.checked) {
            del.checked = true;
            dispatchChange(del);
        }
        row.classList.add('inline-row-deleted');
        row.style.display = 'none';
        var undo = makeUndoControl(row, group);
        if (undo) undo.style.display = '';
        dispatchRowsChanged(group);
    }

    function unmarkDeleted(row, group) {
        var del = getDeleteInput(row);
        if (!del) return;
        if (del.checked) {
            del.checked = false;
            dispatchChange(del);
        }
        row.classList.remove('inline-row-deleted');
        row.style.display = '';
        // For TR, undo is next sibling; for stacked banner, undo is previous sibling.
        var next = row.nextElementSibling;
        if (next && next.classList.contains('inline-undo-row')) next.style.display = 'none';
        var prev = row.previousElementSibling;
        if (prev && prev.classList.contains('inline-undo-row')) prev.style.display = 'none';
        dispatchRowsChanged(group);
    }

    function decorateRow(row, group) {
        try {
            if (!row || isEmptyTemplateRow(row)) return;
            if (row.classList.contains('inline-undo-row')) return;
            var del = getDeleteInput(row);
            if (!del || !isExistingRow(row)) return;
            var cell = del.closest('td.delete') || del.parentElement;
            if (!cell || cell.dataset.inlineDeleteDecorated === '1') return;
            cell.dataset.inlineDeleteDecorated = '1';

            // Keep checkbox in DOM for Django formset POST, but hide visually.
            del.classList.add('inline-delete-checkbox');
            del.tabIndex = -1;
            del.setAttribute('aria-hidden', 'true');

            var btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'inline-delete-btn';
            btn.innerHTML = '&times;';
            btn.setAttribute('aria-label', txt('Remove this row'));
            btn.title = txt('Remove this row (can be undone before saving)');
            btn.addEventListener('click', function (e) {
                e.preventDefault();
                e.stopPropagation();
                markDeleted(row, group);
            });
            cell.appendChild(btn);

            if (del.checked) markDeleted(row, group);
        } catch (e) {
            // Fail-soft: leave native Django delete checkbox behavior.
        }
    }

    function getRows(group) {
        // tabular rows
        var rows = qsa(group, 'tbody tr.form-row');
        if (rows.length) return rows.filter(function (r) { return !isEmptyTemplateRow(r) && !r.classList.contains('inline-undo-row'); });
        // stacked rows
        rows = qsa(group, '.inline-related');
        return rows.filter(function (r) { return !isEmptyTemplateRow(r) && !r.classList.contains('empty-form') && !r.classList.contains('inline-undo-row'); });
    }

    function decorateGroup(group) {
        if (!group) return;
        getRows(group).forEach(function (row) { decorateRow(row, group); });
    }

    function decorateAll() {
        qsa(document, '.inline-group').forEach(decorateGroup);
    }

    function init() {
        decorateAll();
        document.addEventListener('formset:added', function (e) {
            try {
                var group = e.target && e.target.closest ? e.target.closest('.inline-group') : null;
                if (group) decorateGroup(group);
                else decorateAll();
            } catch (err) {}
        });
        if (window.django && window.django.jQuery) {
            window.django.jQuery(document).on('formset:added', function (_e, row) {
                try {
                    var group = row && row.closest ? row.closest('.inline-group')[0] || row.closest('.inline-group') : null;
                    if (group && group.nodeType) decorateGroup(group);
                    else decorateAll();
                } catch (err) { decorateAll(); }
            });
        }
    }

    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
    else init();
})();
