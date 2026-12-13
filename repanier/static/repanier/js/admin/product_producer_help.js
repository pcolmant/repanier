(function () {
  "use strict";

  function parseMap(value) {
    if (!value) return {};
    try {
      return JSON.parse(value);
    } catch (e) {
      return {};
    }
  }

  function findHelp(fieldName) {
    var box = document.querySelector(".fieldBox.field-" + fieldName);
    var row = document.querySelector(".form-row.field-" + fieldName);
    var scope = box || row;
    if (!scope) return null;
    var byId = document.getElementById("id_" + fieldName + "_helptext");
    var candidates = [];
    if (byId) candidates.push(byId);
    Array.prototype.slice.call(scope.querySelectorAll(".help")).forEach(function (el) {
      if (candidates.indexOf(el) === -1) candidates.push(el);
    });
    if (box && box.parentElement) {
      var wrapper = box.parentElement;
      var isSmallWrapper = !wrapper.classList.contains("form-row") && !wrapper.classList.contains("fieldset") && wrapper.tagName !== "FIELDSET";
      if (isSmallWrapper) {
        Array.prototype.slice.call(wrapper.children).forEach(function (child) {
          if (child.classList && child.classList.contains("help") && candidates.indexOf(child) === -1) {
            candidates.push(child);
          }
        });
      }
    }
    var help = candidates.length ? candidates[0] : null;
    for (var i = 1; i < candidates.length; i++) {
      if (candidates[i].textContent.trim() === (help ? help.textContent.trim() : "")) {
        candidates[i].remove();
      }
    }
    if (!help) {
      help = document.createElement("div");
      help.className = "help";
    }
    var target = box ? box.parentElement : scope;
    if (box) {
      target.insertBefore(help, box.nextSibling);
    } else if (help.parentElement !== target) {
      target.appendChild(help);
    }
    help.style.removeProperty("display");
    help.style.removeProperty("flex-basis");
    help.style.removeProperty("width");
    help.style.removeProperty("clear");
    help.style.removeProperty("margin-top");
    return help;
  }

  function update() {
    var producer = document.getElementById("id_producer");
    if (!producer) return;
    var map = parseMap(producer.getAttribute("data-producer-price-wo-vat"));
    var woVat = map[String(producer.value)];
    if (woVat === undefined) return;
    var helpText = woVat
      ? producer.getAttribute("data-help-wo-vat")
      : producer.getAttribute("data-help-with-vat");
    var help = findHelp("producer_unit_price");
    if (help && helpText) help.textContent = helpText;
  }

  function updateVatVisibility() {
    var orderUnit = document.getElementById("id_order_unit");
    var vat = document.getElementById("id_vat_level");
    if (!orderUnit || !vat) return;
    var row = vat.closest(".form-row") || vat.closest(".field-vat_level") || vat.parentElement;
    var isDeposit = String(orderUnit.value) === "300";
    if (row) row.style.display = isDeposit ? "none" : "";
    if (isDeposit) {
      // VAT is not applicable on deposits; force "none" (VAT_100) when available.
      for (var i = 0; i < vat.options.length; i++) {
        if (String(vat.options[i].value) === "100") {
          vat.value = "100";
          break;
        }
      }
    }
  }

  function init() {
    var producer = document.getElementById("id_producer");
    if (producer) {
      update();
      producer.addEventListener("change", update);
    }
    var orderUnit = document.getElementById("id_order_unit");
    if (orderUnit) {
      updateVatVisibility();
      orderUnit.addEventListener("change", updateVatVisibility);
    } else {
      updateVatVisibility();
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
