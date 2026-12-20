function parseMoneyText(value) {
    if (value === null || value === undefined) return null;
    var s = String(value).replace(/\u00a0/g, ' ').replace(/[^\d,.\- ]/g, '').trim();
    if (!s) return null;
    s = s.replace(/ /g, '');
    var lastComma = s.lastIndexOf(',');
    var lastDot = s.lastIndexOf('.');
    if (lastComma > -1 && lastDot > -1) {
        if (lastComma > lastDot) { s = s.replace(/\./g, '').replace(',', '.'); }
        else { s = s.replace(/,/g, ''); }
    } else if (lastComma > -1) {
        s = s.replace(/\./g, '').replace(',', '.');
    } else {
        s = s.replace(/,/g, '');
    }
    var n = parseFloat(s);
    return isFinite(n) ? n : null;
}
function formatMoney(n) {
    var fixed = (Math.round((n + Number.EPSILON) * 100) / 100).toFixed(2).replace('.', ',');
    return fixed + ' \u20ac';
}
function updateInvoiceTotals() {
    var rows = document.querySelectorAll('tr.caisse-producer');
    var calcTotal = 0;
    var claimTotal = 0;
    var hasCalc = false;
    var hasClaim = false;
    rows.forEach(function(row) {
        var cb = row.querySelector('.producer_invoiced_form');
        var included = cb ? cb.checked : true;
        var calcEl = row.querySelector('[id^="producer-calculated-"]');
        var calc = parseMoneyText(calcEl ? calcEl.textContent : null);
        var claimInput = row.querySelector('td.col-claimed input[type="text"], td.col-claimed input:not([type="hidden"])');
        var claim = parseMoneyText(claimInput ? claimInput.value : null);
        var diffCell = row.querySelector('.producer-diff');
        if (diffCell) {
            if (calc !== null && claim !== null) {
                var d = Math.round((claim - calc) * 100) / 100;
                if (d === 0) {
                    diffCell.textContent = '';
                    diffCell.style.color = '#666';
                    diffCell.title = '';
                } else if (d > 0) {
                    diffCell.textContent = '+' + formatMoney(d);
                    diffCell.style.color = '#b91c1c';
                    diffCell.title = diffCell.getAttribute('data-loss-label') || '';
                } else {
                    diffCell.textContent = formatMoney(d);
                    diffCell.style.color = '#1a7f37';
                    diffCell.title = diffCell.getAttribute('data-gain-label') || '';
                }
                row.dataset.hasDiff = (d === 0) ? '0' : '1';
            } else {
                diffCell.textContent = '';
                diffCell.title = '';
                row.dataset.hasDiff = '0';
            }
        }
        if (!included) return;
        if (calc !== null) { calcTotal += calc; hasCalc = true; }
        if (claim !== null) { claimTotal += claim; hasClaim = true; }
    });
    var calcOut = document.getElementById('caisse-total-calculated');
    if (calcOut && hasCalc) calcOut.textContent = formatMoney(calcTotal);
    var claimOut = document.getElementById('caisse-total-to-be-invoiced');
    if (claimOut && hasClaim) claimOut.textContent = formatMoney(claimTotal);
    var diffOut = document.getElementById('caisse-total-difference');
    if (diffOut && hasCalc && hasClaim) {
        var diff = Math.round((claimTotal - calcTotal) * 100) / 100;
        if (diff === 0) {
            diffOut.textContent = formatMoney(0);
            diffOut.style.color = '#666';
            diffOut.title = '';
        } else if (diff > 0) {
            diffOut.textContent = '+' + formatMoney(diff) + ' (' + (diffOut.getAttribute('data-loss-label') || '') + ')';
            diffOut.style.color = '#b91c1c';
            diffOut.title = diffOut.getAttribute('data-loss-label') || '';
        } else {
            diffOut.textContent = formatMoney(diff) + ' (' + (diffOut.getAttribute('data-gain-label') || '') + ')';
            diffOut.style.color = '#1a7f37';
            diffOut.title = diffOut.getAttribute('data-gain-label') || '';
        }
    }
}
function updateInvoiceSelectionCount() {
    var boxes = document.querySelectorAll('.producer_invoiced_form');
    var total = boxes.length;
    var checked = 0;
    boxes.forEach(function(cb) {
        if (cb.checked) checked++;
        var card = cb.closest('.caisse-producer');
        if (card) card.classList.toggle('not-invoiced', !cb.checked);
    });
    var text = checked + ' / ' + total;
    var targets = [document.getElementById('caisse-selected-count'), document.getElementById('caisse-selected-count-bar')];
    targets.forEach(function(el) {
        if (!el) return;
        var label = el.getAttribute('data-label') || '';
        el.textContent = (total > 0 && label) ? (label + ' : ' + text) : (total > 0 ? text : '');
    });
    updateInvoiceTotals();
}
function showInvoiceRecap(form) {
    if (!form.reportValidity()) { return false; }
    var c = document.getElementById('caisse-selected-count-bar');
    var t = document.getElementById('caisse-total-to-be-invoiced');
    var d = document.getElementById('caisse-total-difference');
    var tLabel = (t && t.closest('.caisse-metric') && t.closest('.caisse-metric').querySelector('.label')) ? t.closest('.caisse-metric').querySelector('.label').textContent.trim() : '';
    var dLabel = (d && d.closest('.caisse-metric') && d.closest('.caisse-metric').querySelector('.label')) ? d.closest('.caisse-metric').querySelector('.label').textContent.trim() : '';
    var lines = [];
    if (c && c.textContent.trim()) lines.push(c.textContent.trim());
    if (tLabel && t && t.textContent.trim()) lines.push(tLabel + ' : ' + t.textContent.trim());
    if (dLabel && d && d.textContent.trim() && d.textContent.trim() !== '—') lines.push(dLabel + ' : ' + d.textContent.trim());
    var box = document.getElementById('caisse-recap');
    var text = document.getElementById('caisse-recap-text');
    if (box && text) {
        text.textContent = lines.join('\n');
        box.style.display = '';
        document.getElementById('myDIV').style.display = 'none';
    }
    return false;
}
function setAdjustLoading(cellId, url) {
    var cell = document.getElementById(cellId);
    if (!cell) return;
    if (cell._adjustLoadTimer) { clearTimeout(cell._adjustLoadTimer); cell._adjustLoadTimer = null; }
    if (url) { cell._adjustLoadUrl = url; }
    cell.innerHTML = '<div class="caisse-detail-empty" data-adjust-loading="1"><i class="fa-solid fa-spinner fa-spin" style="margin-right:6px;"></i>' + ((window.repanierCaisseI18n && window.repanierCaisseI18n.loading) || 'Loading...') + '</div>';
    cell._adjustLoadTimer = setTimeout(function() {
        var c = document.getElementById(cellId);
        if (!c || !c.querySelector('[data-adjust-loading]')) return;
        var retryUrl = c._adjustLoadUrl || url || '';
        c.innerHTML = '<div class="caisse-detail-empty" style="color:#856404; background:#fff8e1;">'
            + '<div style="margin-bottom:8px;">' + ((window.repanierCaisseI18n && window.repanierCaisseI18n.loadingSlow) || 'Loading is taking longer than expected.') + '</div>'
            + '<button type="button" class="button" data-adjust-retry="1">' + ((window.repanierCaisseI18n && window.repanierCaisseI18n.retry) || 'Retry') + '</button>'
            + '<div style="margin-top:8px; font-size:12px;">' + ((window.repanierCaisseI18n && window.repanierCaisseI18n.reload) || 'If needed, reload the page (Ctrl+F5).') + '</div>'
            + '</div>';
        var btn = c.querySelector('[data-adjust-retry]');
        if (btn) btn.addEventListener('click', function() { if (retryUrl) { loadAdjustRow(cellId, retryUrl); } });
    }, 10000);
}
function clearAdjustLoading(cellId) {
    var cell = document.getElementById(cellId);
    if (cell && cell._adjustLoadTimer) { clearTimeout(cell._adjustLoadTimer); cell._adjustLoadTimer = null; }
}
function loadAdjustRow(cellId, url) {
    setAdjustLoading(cellId, url);
    htmx.ajax('GET', url, {target: '#' + cellId, swap: 'innerHTML'});
}
function toggleAdjustRow(rowId, cellId, url) {
    var row = document.getElementById(rowId);
    if (!row) return;
    var mainRowId = rowId.replace(/^adjust-offer-/, 'product-row-').replace(/^adjust-basket-/, 'basket-row-').replace(/^adjust-deposit-/, 'deposit-row-');
    var mainRow = document.getElementById(mainRowId);
    var isHidden = row.style.display === 'none' || getComputedStyle(row).display === 'none';
    document.querySelectorAll('tr.caisse-row-selected').forEach(function(r){ r.classList.remove('caisse-row-selected'); });
    if (isHidden) {
        document.querySelectorAll('tr[id^="adjust-offer-"], tr[id^="adjust-basket-"], tr[id^="adjust-deposit-"]').forEach(function(other) {
            if (other.id === rowId) return;
            other.style.display = 'none';
            var c = other.querySelector('td');
            if (c) { clearAdjustLoading(c.id); c.innerHTML = ''; }
        });
        row.style.display = 'table-row';
        if (mainRow) { mainRow.classList.add('caisse-row-selected'); }
        loadAdjustRow(cellId, url);
    } else {
        row.style.display = 'none';
        clearAdjustLoading(cellId);
        var cell = document.getElementById(cellId);
        if (cell) { cell.innerHTML = ''; }
    }
}
var currentProducerId = null;
function selectProducerRow(producerId) {
    var row = document.querySelector('tr.caisse-producer[data-producer-id="' + producerId + '"]');
    if (!row) return;
    document.querySelectorAll('tr.caisse-producer').forEach(function(el) {
        el.classList.toggle('selected', el.getAttribute('data-producer-id') === String(producerId));
    });
    currentProducerId = String(producerId);
    var name = row.getAttribute('data-producer-name') || '';
    var header = document.getElementById('caisse-detail-header');
    var nameEl = document.getElementById('caisse-detail-producer-name');
    var pBtn = document.getElementById('caisse-detail-products-btn');
    var dBtn = document.getElementById('caisse-detail-deposits-btn');
    if (nameEl) nameEl.textContent = name;
    if (pBtn) {
        var hasP = row.getAttribute('data-has-products') === '1';
        pBtn.style.display = hasP ? '' : 'none';
        pBtn.textContent = row.getAttribute('data-products-label') || '';
        pBtn.dataset.url = row.getAttribute('data-products-url') || '';
        pBtn.classList.toggle('default', hasP);
    }
    if (dBtn) {
        var hasD = row.getAttribute('data-has-deposits') === '1';
        dBtn.style.display = hasD ? '' : 'none';
        dBtn.textContent = row.getAttribute('data-deposits-label') || '';
        dBtn.dataset.url = row.getAttribute('data-deposits-url') || '';
        dBtn.classList.toggle('default', !hasP && hasD);
    }
    if (header) header.style.display = (name ? 'flex' : 'none');
    var defaultUrl = row.getAttribute('data-products-url') || row.getAttribute('data-deposits-url') || '';
    if (defaultUrl) {
        loadProducerDetailUrl(defaultUrl, pBtn && row.getAttribute('data-has-products') === '1' ? pBtn : dBtn);
    } else {
        var target = document.getElementById('closing-products-detail');
        [pBtn, dBtn].forEach(function(b){ if (b) b.classList.remove('default'); });
        if (target) target.innerHTML = '<div class="caisse-detail-empty">&mdash;</div>';
    }
}
function switchPermanence(selectEl) {
    var id = parseInt(selectEl.value, 10);
    if (!(id > 0)) return;
    var url = (selectEl.getAttribute('data-url-pattern') || '').replace('/0/invoice/', '/' + id + '/invoice/');
    if (!url) return;
    var loading = document.getElementById('caisse-permanence-loading');
    if (loading) {
        loading.style.display = 'block';
        loading.innerHTML = '<i class="fa-solid fa-spinner fa-spin" style="margin-right:6px;"></i>' + ((window.repanierCaisseI18n && window.repanierCaisseI18n.loading) || 'Loading...') + '';
    }
    selectEl.disabled = true;
    setTimeout(function() {
        if (loading) {
            loading.innerHTML = '<span style="color:#856404;">' + ((window.repanierCaisseI18n && window.repanierCaisseI18n.loadingSlow) || 'Loading is taking longer than expected.') + '</span> '
                + '<a href="' + url.replace(/"/g, '&quot;') + '">' + ((window.repanierCaisseI18n && window.repanierCaisseI18n.retry) || 'Retry') + '</a>'
                + '<span style="margin-left:8px; color:#856404;">' + ((window.repanierCaisseI18n && window.repanierCaisseI18n.reload) || 'If needed, reload the page (Ctrl+F5).') + '</span>';
        }
        selectEl.disabled = false;
    }, 10000);
    window.location.href = url;
}
function loadProducerDetail(kind) {
    var row = currentProducerId ? document.querySelector('tr.caisse-producer[data-producer-id="' + currentProducerId + '"]') : null;
    if (!row) return;
    var btn = kind === 'deposits' ? document.getElementById('caisse-detail-deposits-btn') : document.getElementById('caisse-detail-products-btn');
    var url = kind === 'deposits' ? row.getAttribute('data-deposits-url') : row.getAttribute('data-products-url');
    if (url) loadProducerDetailUrl(url, btn);
}
function setDetailLoading(url, activeBtnId) {
    var target = document.getElementById('closing-products-detail');
    if (!target) return;
    if (target._detailLoadTimer) { clearTimeout(target._detailLoadTimer); target._detailLoadTimer = null; }
    if (url) { target._detailLoadUrl = url; }
    if (activeBtnId) { target._detailActiveBtnId = activeBtnId; }
    target.innerHTML = '<div class="caisse-detail-empty" data-detail-loading="1"><i class="fa-solid fa-spinner fa-spin" style="margin-right:6px;"></i>' + ((window.repanierCaisseI18n && window.repanierCaisseI18n.loading) || 'Loading...') + '</div>';
    target._detailLoadTimer = setTimeout(function() {
        var t = document.getElementById('closing-products-detail');
        if (!t || !t.querySelector('[data-detail-loading]')) return;
        var retryUrl = t._detailLoadUrl || url || '';
        var retryBtnId = t._detailActiveBtnId || activeBtnId || '';
        t.innerHTML = '<div class="caisse-detail-empty" style="color:#856404; background:#fff8e1;">'
            + '<div style="margin-bottom:8px;">' + ((window.repanierCaisseI18n && window.repanierCaisseI18n.loadingSlow) || 'Loading is taking longer than expected.') + '</div>'
            + (retryUrl ? '<button type="button" class="button" data-detail-retry="1">' + ((window.repanierCaisseI18n && window.repanierCaisseI18n.retry) || 'Retry') + '</button>' : '')
            + '<div style="margin-top:8px; font-size:12px;">' + ((window.repanierCaisseI18n && window.repanierCaisseI18n.reload) || 'If needed, reload the page (Ctrl+F5).') + '</div>'
            + '</div>';
        var btn = t.querySelector('[data-detail-retry]');
        if (btn && retryUrl) btn.addEventListener('click', function() {
            var activeBtn = retryBtnId ? document.getElementById(retryBtnId) : null;
            loadProducerDetailUrl(retryUrl, activeBtn);
        });
    }, 10000);
}
function clearDetailLoading() {
    var target = document.getElementById('closing-products-detail');
    if (target && target._detailLoadTimer) { clearTimeout(target._detailLoadTimer); target._detailLoadTimer = null; }
}
function loadProducerDetailUrl(url, activeBtn) {
    var pBtn = document.getElementById('caisse-detail-products-btn');
    var dBtn = document.getElementById('caisse-detail-deposits-btn');
    [pBtn, dBtn].forEach(function(b){ if (b) b.classList.toggle('default', b === activeBtn); });
    var target = document.getElementById('closing-products-detail');
    if (!target || !url) return;
    setDetailLoading(url, activeBtn ? activeBtn.id : '');
    if (window.htmx) {
        htmx.ajax('GET', url, {target: target, swap: 'innerHTML'});
    } else {
        fetch(url, {headers: {'HX-Request': 'true'}})
            .then(function(r){ return r.text(); })
            .then(function(html){ clearDetailLoading(); target.innerHTML = html; })
            .catch(function() {
                clearDetailLoading();
                target.innerHTML = '<div class="caisse-detail-empty" style="color:#856404; background:#fff8e1;">'
                    + '<div style="margin-bottom:8px;">' + ((window.repanierCaisseI18n && window.repanierCaisseI18n.loadingFailed) || 'Loading failed.') + '</div>'
                    + '<button type="button" class="button" data-detail-retry="1">' + ((window.repanierCaisseI18n && window.repanierCaisseI18n.retry) || 'Retry') + '</button>'
                    + '<div style="margin-top:8px; font-size:12px;">' + ((window.repanierCaisseI18n && window.repanierCaisseI18n.reload) || 'If needed, reload the page (Ctrl+F5).') + '</div>'
                    + '</div>';
                var btn = target.querySelector('[data-detail-retry]');
                if (btn) btn.addEventListener('click', function() { loadProducerDetailUrl(url, activeBtn); });
            });
    }
}
document.body.addEventListener('htmx:configRequest', function(evt) {
    var token = document.querySelector('#repanier_confirm_action_form [name=csrfmiddlewaretoken]');
    if (token) { evt.detail.headers['X-CSRFToken'] = token.value; }
});
function isAdjustCellTarget(target) {
    return target && target.id && target.id.indexOf('adjust-') === 0 && target.id.indexOf('-cell-') !== -1;
}
document.body.addEventListener('htmx:beforeRequest', function(evt) {
    var t = evt.detail && evt.detail.target;
    if (isAdjustCellTarget(t)) {
        var path = evt.detail.pathInfo && (evt.detail.pathInfo.requestPath || evt.detail.pathInfo.path);
        if (path) { t._adjustLoadUrl = path; }
        if (!t.querySelector('[data-adjust-loading]')) {
            setAdjustLoading(t.id, t._adjustLoadUrl || '');
        }
        return;
    }
    if (t && t.id === 'closing-products-detail') {
        var dpath = evt.detail.pathInfo && (evt.detail.pathInfo.requestPath || evt.detail.pathInfo.path);
        if (dpath) { t._detailLoadUrl = dpath; }
    }
});
document.body.addEventListener('htmx:beforeSwap', function(evt) {
    var t = evt.detail && evt.detail.target;
    if (isAdjustCellTarget(t)) { clearAdjustLoading(t.id); }
    if (t && t.id === 'closing-products-detail') { clearDetailLoading(); }
});
function showAdjustLoadError(target) {
    if (!isAdjustCellTarget(target)) return;
    clearAdjustLoading(target.id);
    var retryUrl = target._adjustLoadUrl || '';
    target.innerHTML = '<div class="caisse-detail-empty" style="color:#856404; background:#fff8e1;">'
        + '<div style="margin-bottom:8px;">' + ((window.repanierCaisseI18n && window.repanierCaisseI18n.loadingFailed) || 'Loading failed.') + '</div>'
        + (retryUrl ? '<button type="button" class="button" data-adjust-retry="1">' + ((window.repanierCaisseI18n && window.repanierCaisseI18n.retry) || 'Retry') + '</button>' : '')
        + '<div style="margin-top:8px; font-size:12px;">' + ((window.repanierCaisseI18n && window.repanierCaisseI18n.reload) || 'If needed, reload the page (Ctrl+F5).') + '</div>'
        + '</div>';
    var btn = target.querySelector('[data-adjust-retry]');
    if (btn && retryUrl) btn.addEventListener('click', function() { loadAdjustRow(target.id, retryUrl); });
}
function showDetailLoadError(target) {
    if (!target || target.id !== 'closing-products-detail') return;
    clearDetailLoading();
    var retryUrl = target._detailLoadUrl || '';
    var retryBtnId = target._detailActiveBtnId || '';
    target.innerHTML = '<div class="caisse-detail-empty" style="color:#856404; background:#fff8e1;">'
        + '<div style="margin-bottom:8px;">' + ((window.repanierCaisseI18n && window.repanierCaisseI18n.loadingFailed) || 'Loading failed.') + '</div>'
        + (retryUrl ? '<button type="button" class="button" data-detail-retry="1">' + ((window.repanierCaisseI18n && window.repanierCaisseI18n.retry) || 'Retry') + '</button>' : '')
        + '<div style="margin-top:8px; font-size:12px;">' + ((window.repanierCaisseI18n && window.repanierCaisseI18n.reload) || 'If needed, reload the page (Ctrl+F5).') + '</div>'
        + '</div>';
    var btn = target.querySelector('[data-detail-retry]');
    if (btn && retryUrl) btn.addEventListener('click', function() {
        var activeBtn = retryBtnId ? document.getElementById(retryBtnId) : null;
        loadProducerDetailUrl(retryUrl, activeBtn);
    });
}
document.body.addEventListener('htmx:responseError', function(evt) {
    var t = evt.detail && evt.detail.target;
    showAdjustLoadError(t);
    showDetailLoadError(t);
});
document.body.addEventListener('htmx:sendError', function(evt) {
    var t = evt.detail && evt.detail.target;
    showAdjustLoadError(t);
    showDetailLoadError(t);
});
document.addEventListener('input', function(evt) {
    if (evt.target && evt.target.closest('.caisse-producer-table')) {
        updateInvoiceTotals();
    }
    if (evt.target && evt.target.closest('#closing-products-detail') && evt.target.matches('input[name^="qty_"], input[name^="price_"], input[name^="comment_"], input[name="offer_long_name"], input[name="offer_producer_unit_price"], input[name="offer_unit_deposit"]')) {
        var w = document.getElementById('caisse-adjust-preview-warning');
        if (w) w.style.display = 'block';
        var frame = evt.target.closest('form') && evt.target.closest('form').parentElement;
        if (frame && frame.style && frame.style.border) { frame.style.border = '2px solid #f0ad4e'; }
    }
});
document.body.addEventListener('unforeseenSaved', function(evt) {
    var pid = evt.detail && (evt.detail.producerId || evt.detail.value && evt.detail.value.producerId);
    if (!pid) return;
    if (currentProducerId && String(currentProducerId) === String(pid)) {
        var row = document.querySelector('tr.caisse-producer[data-producer-id="' + currentProducerId + '"]');
        var url = row ? row.getAttribute('data-products-url') : null;
        if (url) loadProducerDetailUrl(url, document.getElementById('caisse-detail-products-btn'));
    }
});
var pendingAdjustOfferId = null;
function openAdjustOffer(producerId, offerItemId) {
    pendingAdjustOfferId = String(offerItemId);
    selectProducerRow(String(producerId));
}
document.body.addEventListener('htmx:afterSwap', function(evt) {
    var target = evt.detail && evt.detail.target;
    if (!target) return;
    if (target.id === 'unforeseen-container') {
        var jq = (window.django && window.django.jQuery) || window.jQuery;
        if (jq) {
            jq(target).find('select.select2-hidden-accessible').each(function() {
                if (jq(this).data('select2')) { jq(this).select2('destroy'); }
            });
            jq(target).find('.select2-container').remove();
        }
        return;
    }
    if (target.id === 'zero-invoiced-block') {
        if (currentProducerId) selectProducerRow(currentProducerId);
        return;
    }
    if (!pendingAdjustOfferId) return;
    if (target.id !== 'closing-products-detail') return;
    var buttons = target.querySelectorAll('button[hx-get*="closing-adjust-offer/"]');
    for (var i = 0; i < buttons.length; i++) {
        var href = buttons[i].getAttribute('hx-get') || '';
        if (href.indexOf('/closing-adjust-offer/' + pendingAdjustOfferId + '/') !== -1 || href.endsWith('/' + pendingAdjustOfferId + '/')) {
            pendingAdjustOfferId = null;
            buttons[i].click();
            return;
        }
    }
    pendingAdjustOfferId = null;
});
function dedupeUnforeseenSelect2() {
    var container = document.getElementById('unforeseen-container');
    if (!container) return;
    var jq = (window.django && window.django.jQuery) || window.jQuery;
    if (!jq) return;
    jq(container).find('select[data-autocomplete-light-function]').each(function() {
        var $s = jq(this);
        var containers = $s.nextAll('.select2-container');
        if (containers.length > 1) { containers.slice(1).remove(); containers = $s.nextAll('.select2-container'); }
        if (containers.length === 1 && !$s.hasClass('select2-hidden-accessible')) {
            $s.addClass('select2-hidden-accessible');
        }
    });
}
document.body.addEventListener('htmx:afterSettle', function(evt) {
    var target = evt.detail && evt.detail.target;
    if (!target) return;
    if (target.id === 'unforeseen-container' || (target.querySelector && target.querySelector('#unforeseen-container'))) {
        setTimeout(dedupeUnforeseenSelect2, 0);
    }
});
window.addEventListener('pageshow', function() {
    var sel = document.getElementById('caisse-permanence-menu');
    var loading = document.getElementById('caisse-permanence-loading');
    if (sel) sel.disabled = false;
    if (loading) {
        loading.style.display = 'none';
        loading.innerHTML = '<i class="fa-solid fa-spinner fa-spin" style="margin-right:6px;"></i>' + ((window.repanierCaisseI18n && window.repanierCaisseI18n.loading) || 'Loading...') + '';
    }
});
document.addEventListener('DOMContentLoaded', function() {
    var initial = '{{ initial_producer_id|default:""|unlocalize }}';
    if (initial) { selectProducerRow(initial); }
    updateInvoiceSelectionCount();
});

