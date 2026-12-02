/* global django */
(function () {
  "use strict";

  function getConfig(select) {
    var id = select.getAttribute("data-order-unit-config");
    if (!id) return null;
    var el = document.getElementById(id);
    if (!el) return null;
    try {
      return JSON.parse(el.textContent);
    } catch (e) {
      return null;
    }
  }

  function fieldContainers(fieldName) {
    var boxes = Array.prototype.slice.call(
      document.querySelectorAll(".fieldBox.field-" + fieldName)
    );
    if (boxes.length) return boxes;
    var rows = Array.prototype.slice.call(
      document.querySelectorAll(".form-row.field-" + fieldName)
    );
    if (rows.length) return rows;
    return Array.prototype.slice.call(
      document.querySelectorAll(".field-" + fieldName)
    );
  }

  function setVisible(el, visible) {
    el.style.display = visible ? "" : "none";
    el.dataset.repanierOuVisible = visible ? "1" : "0";
  }

  function setLabel(fieldName, text) {
    if (!text) return;
    var boxes = document.querySelectorAll(".fieldBox.field-" + fieldName + " label");
    if (boxes.length) {
      boxes.forEach(function (label) { label.textContent = text; });
      return;
    }
    var rows = document.querySelectorAll(".form-row.field-" + fieldName + " label");
    if (rows.length) {
      rows.forEach(function (label) { label.textContent = text; });
    }
  }

  function updateRows(managedFields) {
    var rows = new Set();
    managedFields.forEach(function (name) {
      fieldContainers(name).forEach(function (el) {
        var row = el.classList.contains("form-row") ? el : el.closest(".form-row");
        if (row) rows.add(row);
      });
    });
    rows.forEach(function (row) {
      var managed = Array.prototype.slice.call(row.querySelectorAll("[data-repanier-ou-managed='1']"));
      if (!managed.length) return;
      var anyVisible = managed.some(function (el) { return el.dataset.repanierOuVisible !== "0"; });
      row.style.display = anyVisible ? "" : "none";
    });
  }

  function applyProfile(select) {
    var config = getConfig(select);
    if (!config) return;
    var value = select.value;
    var profile = config.profiles[value] || config.profiles["default"] || {};
    var show = new Set(profile.show || []);
    var hide = new Set(profile.hide || []);
    var managed = config.managed || [];

    managed.forEach(function (fieldName) {
      var visible = show.has(fieldName) ? true : hide.has(fieldName) ? false : true;
      fieldContainers(fieldName).forEach(function (el) {
        el.dataset.repanierOuManaged = "1";
        setVisible(el, visible);
        if (fieldName === "stock" && !visible) {
          el.querySelectorAll("input, textarea, select").forEach(function (input) {
            if (input.type === "checkbox" || input.type === "radio") return;
            input.value = "0";
          });
        }
      });
    });

    updateRows(managed);

    var qRules = (config.quantity_decimals || {})[value] || {};
    Object.keys(qRules).forEach(function (fieldName) {
      var decimals = qRules[fieldName];
      var step = decimals === 0 ? "1" : "0.001";
      fieldContainers(fieldName).forEach(function (el) {
        el.querySelectorAll("input[type='number']").forEach(function (input) {
          input.step = step;
          input.setAttribute("step", step);
          if (input.value !== "") {
            var n = Number(input.value);
            if (!isNaN(n)) {
              input.value = decimals === 0 ? String(Math.round(n)) : n.toFixed(decimals);
            }
          }
        });
      });
    });

    var labels = profile.labels || {};
    Object.keys(labels).forEach(function (fieldName) {
      setLabel(fieldName, labels[fieldName]);
    });

    var helpTexts = profile.help_texts || {};
    managed.forEach(function (fieldName) {
      var ht = helpTexts[fieldName];
      fieldContainers(fieldName).forEach(function (el) {
        var byId = document.getElementById("id_" + fieldName + "_helptext");
        var candidates = [];
        if (byId) candidates.push(byId);
        Array.prototype.slice.call(el.querySelectorAll(".help")).forEach(function (h) {
          if (candidates.indexOf(h) === -1) candidates.push(h);
        });
        if (el.classList.contains("fieldBox") && el.parentElement) {
          var wrapper = el.parentElement;
          var isSmallWrapper = !wrapper.classList.contains("form-row") && !wrapper.classList.contains("fieldset") && wrapper.tagName !== "FIELDSET";
          if (isSmallWrapper) {
            Array.prototype.slice.call(wrapper.children).forEach(function (child) {
              if (child.classList && child.classList.contains("help") && candidates.indexOf(child) === -1) {
                candidates.push(child);
              }
            });
          }
        }
        var help = null;
        for (var i = 0; i < candidates.length; i++) {
          if (candidates[i].dataset.repanierOuDynamic === "1" || candidates[i].id === "id_" + fieldName + "_helptext") {
            help = candidates[i];
            break;
          }
        }
        if (!help && candidates.length) help = candidates[0];
        for (var j = 0; j < candidates.length; j++) {
          if (candidates[j] !== help && candidates[j].textContent.trim() === (help ? help.textContent.trim() : "")) {
            candidates[j].remove();
          }
        }
        if (ht) {
          if (!help) {
            help = document.createElement("div");
            help.className = "help";
          }
          var target = el.classList.contains("fieldBox") ? el.parentElement : el;
          if (el.classList.contains("fieldBox")) target.insertBefore(help, el.nextSibling);
          else if (help.parentElement !== target) target.appendChild(help);
          help.dataset.repanierOuDynamic = "1";
          help.textContent = ht;
          help.style.removeProperty("flex-basis");
          help.style.removeProperty("width");
          help.style.removeProperty("clear");
          help.style.removeProperty("margin-top");
          help.style.display = el.dataset.repanierOuVisible === "0" ? "none" : "";
        } else if (help && help.dataset.repanierOuDynamic === "1") {
          help.textContent = "";
          help.style.display = "none";
        }
      });
    });
  }

  function init() {
    document.querySelectorAll("select[data-repanier-order-unit]").forEach(function (select) {
      applyProfile(select);
      select.addEventListener("change", function () { applyProfile(select); });
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
