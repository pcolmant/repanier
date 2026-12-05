(function () {
  "use strict";

  var STATUS_CUSTOMER_PAYMENT = "450";
  var STATUS_CUSTOMER_REFUND = "455";
  var STATUS_PRODUCER_WAIVER = "460";
  var STATUS_GROUP_EXPENSE = "480";
  var STATUS_GROUP_INCOME = "485";
  var STATUS_PRODUCER_PAYMENT = "465";

  function byId(id) {
    return document.getElementById(id);
  }

  function formRow(fieldId) {
    var ids = [fieldId];
    if (fieldId === "id_bank_amount_in") ids.push("id_get_bank_amount_in");
    if (fieldId === "id_bank_amount_out") ids.push("id_get_bank_amount_out");
    if (fieldId === "id_get_bank_amount_in") ids.push("id_bank_amount_in");
    if (fieldId === "id_get_bank_amount_out") ids.push("id_bank_amount_out");
    for (var i = 0; i < ids.length; i++) {
      var id = ids[i];
      var el = byId(id);
      if (el) {
        return el.closest(".form-row") || el.closest(".fieldBox") || el.closest("div");
      }
      var fieldName = id.replace(/^id_/, "");
      var row =
        document.querySelector(".form-row.field-" + fieldName) ||
        document.querySelector(".field-" + fieldName) ||
        document.querySelector("[class*='field-" + fieldName + "']");
      if (row) return row;
    }
    return null;
  }

  function setRowVisible(fieldId, visible) {
    var row = formRow(fieldId);
    if (!row) return;
    row.style.display = visible ? "" : "none";
  }

  function clearAmount(fieldId) {
    var el = byId(fieldId);
    if (!el) return;
    if (el.value !== "" && el.value !== "0" && el.value !== "0.00" && el.value !== "0,00") {
      el.value = "0";
    }
  }

  function clearFieldValue(fieldId) {
    var el = byId(fieldId);
    if (!el) return;
    var tag = (el.tagName || "").toLowerCase();
    if (tag === "select") {
      if (el.value === "") return;
      el.value = "";
      if (window.django && window.django.jQuery) {
        window.django.jQuery(el).val(null).trigger("change");
      } else if (window.jQuery) {
        window.jQuery(el).val(null).trigger("change");
      } else {
        el.dispatchEvent(new Event("change", { bubbles: true }));
      }
      return;
    }
    if (el.type === "checkbox" || el.type === "radio") {
      el.checked = false;
      return;
    }
    if (el.value !== "") {
      el.value = "";
    }
  }

  function fieldsetFor(fieldId) {
    var row = formRow(fieldId);
    if (!row) return null;
    return row.closest("fieldset") || row.closest(".module");
  }

  function setFieldsetVisible(fieldId, visible) {
    var fs = fieldsetFor(fieldId);
    if (!fs) return;
    fs.style.display = visible ? "" : "none";
  }

  function readonlyText(fieldId) {
    var row = formRow(fieldId);
    if (!row) return null;
    var ro = row.querySelector(".readonly");
    return ro ? ro.textContent.trim() : null;
  }

  function isReadonlyRow(fieldId) {
    var el = byId(fieldId);
    if (el) return !!(el.readOnly || el.disabled);
    return !!readonlyText(fieldId);
  }

  function isZeroMoneyText(text) {
    if (text === null || text === undefined) return true;
    var digits = String(text).replace(/[^0-9]/g, "");
    if (digits === "") return true;
    return /^0+$/.test(digits);
  }

  function isEmptyReadonlyValue(fieldId) {
    var el = byId(fieldId);
    if (el) {
      if (el.type === "checkbox" || el.type === "radio") return !el.checked;
      var v = (el.value || "").trim();
      return v === "" || v === "-" || isZeroMoneyText(v);
    }
    var text = readonlyText(fieldId);
    if (text === null) return false;
    if (text === "" || text === "-") return true;
    return isZeroMoneyText(text);
  }

  function isBlankReadonlyValue(fieldId) {
    var el = byId(fieldId);
    if (el) {
      if (el.type === "checkbox" || el.type === "radio") return !el.checked;
      var v = (el.value || "").trim();
      return v === "" || v === "-";
    }
    var text = readonlyText(fieldId);
    return text === null || text === "" || text === "-";
  }

  function readReason() {
    var reasonEl = byId("id_business_reason");
    if (reasonEl) return reasonEl.value || "";
    var statusEl = byId("id_operation_status");
    if (statusEl) return statusEl.value || "";
    var dataEl = document.querySelector("[data-business-reason]");
    if (dataEl) return dataEl.getAttribute("data-business-reason") || "";
    var row = formRow("id_business_reason");
    if (row) {
      var ro = row.querySelector(".readonly");
      if (ro) {
        var code = ro.getAttribute("data-business-reason");
        if (code) return code;
      }
    }
    return "";
  }

  function update() {
    var confirmEl = byId("id_confirm_unusual_direction");
    var reason = readReason();
    var hasReason = !!reason;
    setFieldsetVisible("id_producer", hasReason);
    setFieldsetVisible("id_bank_amount_in", hasReason);

    var isCustomerStatus =
      reason === STATUS_CUSTOMER_PAYMENT || reason === STATUS_CUSTOMER_REFUND;
    var isGroupExpense = reason === STATUS_GROUP_EXPENSE;
    var isGroupIncome = reason === STATUS_GROUP_INCOME;
    var isProducerStatus =
      reason === STATUS_PRODUCER_WAIVER ||
      reason === STATUS_PRODUCER_PAYMENT;
    var mayNeedConfirm =
      reason === STATUS_PRODUCER_WAIVER || reason === STATUS_PRODUCER_PAYMENT;
    if (!mayNeedConfirm && confirmEl) {
      confirmEl.checked = false;
    }
    var confirmUnusual = !!(confirmEl && confirmEl.checked);

    setRowVisible("id_customer", !hasReason || isCustomerStatus);
    setRowVisible("id_producer", !hasReason || isProducerStatus);
    setRowVisible("id_confirm_unusual_direction", mayNeedConfirm);

    if (isGroupExpense || isGroupIncome) {
      // Group income/expense are booked on the group account server-side:
      // hide the member/producer pickers to avoid picking another counterparty.
      setRowVisible("id_customer", false);
      setRowVisible("id_producer", false);
    }
    if (hasReason && !isCustomerStatus) clearFieldValue("id_customer");
    if (hasReason && !isProducerStatus) clearFieldValue("id_producer");

    var showIn = true;
    var showOut = true;
    if (reason === STATUS_CUSTOMER_PAYMENT || reason === STATUS_GROUP_INCOME) {
      showIn = true;
      showOut = false;
    } else if (reason === STATUS_CUSTOMER_REFUND || reason === STATUS_GROUP_EXPENSE) {
      showIn = false;
      showOut = true;
    } else if (reason === STATUS_PRODUCER_WAIVER || reason === STATUS_PRODUCER_PAYMENT) {
      if (confirmUnusual) {
        showIn = true;
        showOut = false;
      } else {
        showIn = false;
        showOut = true;
      }
    }

    setRowVisible("id_bank_amount_in", showIn);
    setRowVisible("id_bank_amount_out", showOut);
    if (!showIn) clearAmount("id_bank_amount_in");
    if (!showOut) clearAmount("id_bank_amount_out");

    var readonlyForm = isReadonlyRow("id_bank_amount_in") || isReadonlyRow("id_bank_amount_out");
    if (readonlyForm) {
      if (isBlankReadonlyValue("id_producer")) setRowVisible("id_producer", false);
      if (isBlankReadonlyValue("id_customer")) setRowVisible("id_customer", false);
      if (isEmptyReadonlyValue("id_bank_amount_in")) setRowVisible("id_bank_amount_in", false);
      if (isEmptyReadonlyValue("id_bank_amount_out")) setRowVisible("id_bank_amount_out", false);
      var confirmEl2 = byId("id_confirm_unusual_direction");
      var confirmOn = !!(confirmEl2 && confirmEl2.checked);
      if (!confirmOn) {
        setRowVisible("id_confirm_unusual_direction", false);
      }
    }
  }

  function recentMovementsUrl() {
    var path = window.location.pathname;
    return path.replace(/(add\/|[^\/]+\/change\/)$/, "recent-movements/");
  }

  function ensureRecentMovementsContainer() {
    var container = byId("bankaccount-recent-movements");
    if (container) return container;
    var anchor = fieldsetFor("id_customer") || fieldsetFor("id_producer");
    if (!anchor) return null;
    container = document.createElement("div");
    container.id = "bankaccount-recent-movements";
    container.className = "form-row";
    container.style.display = "none";
    anchor.parentNode.insertBefore(container, anchor.nextSibling);
    return container;
  }

  function escapeHtml(text) {
    return String(text || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function renderRecentMovements(movements, labels) {
    var container = ensureRecentMovementsContainer();
    if (!container) return;
    if (!movements || !movements.length) {
      container.style.display = "none";
      container.innerHTML = "";
      return;
    }
    labels = labels || {};
    var title = labels.title || "Last 5 bank movements";
    var hDate = labels.date || "Date";
    var hJustification = labels.justification || "Justification";
    var hIn = labels.amount_in || "Cash in";
    var hOut = labels.amount_out || "Cash out";
    var hComment = labels.comment || "Comment";
    var rows = movements.map(function (m) {
      return "<tr>"
        + "<td>" + escapeHtml(m.date) + "</td>"
        + "<td>" + escapeHtml(m.justification) + "</td>"
        + "<td style=\"text-align:right\">" + escapeHtml(m.amount_in) + "</td>"
        + "<td style=\"text-align:right\">" + escapeHtml(m.amount_out) + "</td>"
        + "<td>" + escapeHtml(m.comment) + "</td>"
        + "</tr>";
    }).join("");
    container.innerHTML =
      "<div style=\"padding:8px 10px\">"
      + "<strong>" + escapeHtml(title) + "</strong>"
      + "<table class=\"table\" style=\"margin-top:6px;width:100%;max-width:900px\">"
      + "<thead><tr>"
      + "<th>" + escapeHtml(hDate) + "</th>"
      + "<th>" + escapeHtml(hJustification) + "</th>"
      + "<th style=\"text-align:right\">" + escapeHtml(hIn) + "</th>"
      + "<th style=\"text-align:right\">" + escapeHtml(hOut) + "</th>"
      + "<th>" + escapeHtml(hComment) + "</th>"
      + "</tr></thead><tbody>" + rows + "</tbody></table></div>";
    container.style.display = "";
  }

  var recentMovementsToken = 0;
  function refreshRecentMovements() {
    var customerEl = byId("id_customer");
    var producerEl = byId("id_producer");
    var customerId = customerEl ? customerEl.value : "";
    var producerId = producerEl ? producerEl.value : "";
    var token = ++recentMovementsToken;
    if (!customerId && !producerId) {
      renderRecentMovements([]);
      return;
    }
    var params = customerId ? "customer=" + encodeURIComponent(customerId) : "producer=" + encodeURIComponent(producerId);
    fetch(recentMovementsUrl() + "?" + params, { credentials: "same-origin" })
      .then(function (r) { return r.ok ? r.json() : { movements: [] }; })
      .then(function (data) {
        if (token !== recentMovementsToken) return;
        renderRecentMovements((data && data.movements) || [], data && data.labels);
      })
      .catch(function () {
        if (token !== recentMovementsToken) return;
        renderRecentMovements([], null);
      });
  }

  function init() {
    if (!document.body.classList.contains("change-form")) return;
    var reasonEl = byId("id_business_reason");
    var statusEl = byId("id_operation_status");
    var confirmEl = byId("id_confirm_unusual_direction");
    var customerEl = byId("id_customer");
    var producerEl = byId("id_producer");
    if (reasonEl) reasonEl.addEventListener("change", update);
    if (statusEl) statusEl.addEventListener("change", update);
    if (confirmEl) confirmEl.addEventListener("change", update);
    function onCounterpartyChange() { update(); refreshRecentMovements(); }
    if (customerEl) {
      customerEl.addEventListener("change", onCounterpartyChange);
      if (window.django && window.django.jQuery) {
        window.django.jQuery(customerEl).on("select2:select select2:clear", onCounterpartyChange);
      }
    }
    if (producerEl) {
      producerEl.addEventListener("change", onCounterpartyChange);
      if (window.django && window.django.jQuery) {
        window.django.jQuery(producerEl).on("select2:select select2:clear", onCounterpartyChange);
      }
    }
    if (!reasonEl && !statusEl && !readReason() && !formRow("id_bank_amount_in")) return;
    update();
    refreshRecentMovements();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();