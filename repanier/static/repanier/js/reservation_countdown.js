// Reservation countdown of the unconfirmed basket.
//
// The server owns the rule: the countdown is armed once, by the first
// purchase of the basket, and no modification ever pushes it — the
// member owns a single window (one hour, extendable once). This
// countdown is only its mirror: it displays the time left, shows the
// extend popup within the last ten minutes (the no-way-back notice
// when the extension was already used), and asks the server once for
// the refreshed confirmation box when it reaches zero (the server
// then reverts the expired delta).
(function () {
    "use strict";

    function pad(value) {
        return (value < 10 ? "0" : "") + value;
    }

    function format(remainingMs) {
        var totalSeconds = Math.max(0, Math.floor(remainingMs / 1000));
        var days = Math.floor(totalSeconds / 86400);
        var hours = Math.floor((totalSeconds % 86400) / 3600);
        var minutes = Math.floor((totalSeconds % 3600) / 60);
        var seconds = totalSeconds % 60;
        if (days > 0) {
            return days + " d " + pad(hours) + ":" + pad(minutes);
        }
        if (hours > 0) {
            return hours + ":" + pad(minutes) + ":" + pad(seconds);
        }
        return pad(minutes) + ":" + pad(seconds);
    }

    function applyFragments(fragments) {
        Object.keys(fragments).forEach(function (selector) {
            document.querySelectorAll(selector).forEach(function (target) {
                target.innerHTML = fragments[selector];
            });
        });
    }

    function fetchFragments(url) {
        if (!url || !window.fetch) {
            return;
        }
        window.fetch(url, { credentials: "same-origin" })
            .then(function (response) {
                if (!response.ok) throw new Error("reservation call " + response.status);
                return response.json();
            })
            .then(applyFragments)
            .catch(function () {
                // The countdown stays at zero; the server applies the
                // same rule on the next page load anyway.
            });
    }

    function revealExtendButton(el) {
        var button = el.parentElement.querySelector("[data-extend-reservation]");
        if (button) {
            button.classList.remove("d-none");
        }
    }

    // The navbar dot mirrors the countdown alert: warning orange while
    // more than ten minutes remain, danger red within the last ten
    // minutes. A refresh of the fragments (extension accepted, basket
    // confirmed or cancelled) re-renders the dot server-side.
    function setReservationDotDanger(danger) {
        document.querySelectorAll(".basket-status-dot.basket-status-pending").forEach(function (dot) {
            dot.classList.toggle("basket-status-danger", danger);
        });
    }

    function showReservationPopup(el) {
        var timer = el.closest("[data-reservation-popup-title]") || el.parentElement;
        var extended = timer.getAttribute("data-reservation-extended") === "1";
        var title = timer.getAttribute("data-reservation-popup-title") || "";
        var text = timer.getAttribute(
            extended ? "data-reservation-final-text" : "data-reservation-extend-text"
        ) || "";
        var wrapper = document.createElement("div");
        var footer = extended
            ? '<button type="button" class="btn btn-secondary" data-bs-dismiss="modal">' +
              (timer.getAttribute("data-reservation-ok-label") || "OK") + "</button>"
            : '<button type="button" class="btn btn-warning" data-popup-extend>' +
              (timer.getAttribute("data-reservation-extend-label") || "") + "</button>" +
              '<button type="button" class="btn btn-secondary" data-bs-dismiss="modal">' +
              (timer.getAttribute("data-reservation-later-label") || "") + "</button>";
        wrapper.innerHTML =
            '<div class="modal fade" tabindex="-1" aria-hidden="true">' +
            '<div class="modal-dialog modal-dialog-centered"><div class="modal-content">' +
            '<div class="modal-header"><h5 class="modal-title">' + title + "</h5>" +
            '<button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Close"></button></div>' +
            '<div class="modal-body"><p>' + text + "</p></div>" +
            '<div class="modal-footer">' + footer + "</div>" +
            "</div></div></div>";
        var modalEl = wrapper.firstElementChild;
        document.body.appendChild(modalEl);
        var modal = window.bootstrap.Modal.getOrCreateInstance(modalEl);
        modalEl.addEventListener("hidden.bs.modal", function () {
            modalEl.remove();
        });
        var extendButton = modalEl.querySelector("[data-popup-extend]");
        if (extendButton) {
            var extendTarget = timer.querySelector("[data-extend-reservation]");
            extendButton.addEventListener("click", function () {
                modal.hide();
                if (extendTarget) {
                    fetchFragments(extendTarget.getAttribute("data-extend-reservation"));
                }
            });
        }
        modal.show();
    }

    function startCountdown(el) {
        if (el.dataset.countdownRunning) {
            return;
        }
        var deadline = Date.parse(el.getAttribute("data-reservation-deadline"));
        if (isNaN(deadline)) {
            return;
        }
        el.dataset.countdownRunning = "1";
        var timer = window.setInterval(function () {
            if (!el.isConnected) {
                window.clearInterval(timer);
                return;
            }
            var remaining = deadline - Date.now();
            if (remaining <= 0) {
                el.textContent = "00:00:00";
                el.classList.add("text-danger");
                setReservationDotDanger(true);
                window.clearInterval(timer);
                fetchFragments(el.getAttribute("data-reservation-url"));
            } else {
                el.textContent = format(remaining);
                // Ten minutes left: switch the alert and the navbar
                // dot to the danger colour, reveal the one-shot
                // extension button and show the popup once (extend
                // proposal, or the no-way-back notice when the
                // extension was already used).
                if (remaining < 600000) {
                    el.classList.add("text-danger");
                    var alert = el.closest(".reservation-alert");
                    if (alert) {
                        alert.classList.remove("alert-warning");
                        alert.classList.add("alert-danger");
                    }
                    setReservationDotDanger(true);
                    revealExtendButton(el);
                    if (!el.dataset.popupShown) {
                        el.dataset.popupShown = "1";
                        showReservationPopup(el);
                    }
                } else {
                    setReservationDotDanger(false);
                }
            }
        }, 1000);
    }

    function initCountdowns(root) {
        var scoped = root || document;
        if (scoped.matches && scoped.matches("[data-reservation-deadline]")) {
            startCountdown(scoped);
        }
        scoped.querySelectorAll("[data-reservation-deadline]").forEach(startCountdown);
    }

    document.addEventListener("click", function (event) {
        var button = event.target.closest("[data-extend-reservation]");
        if (!button) {
            return;
        }
        button.classList.add("d-none");
        fetchFragments(button.getAttribute("data-extend-reservation"));
    });

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", function () {
            initCountdowns(document);
        });
    } else {
        initCountdowns(document);
    }
    // The confirmation box carrying the countdown is injected by plain
    // innerHTML through the AJAX paths (order init, an order change, a
    // delivery or pickup selection, the reservation status/extend
    // answers): none of them fires an HTMX swap. Watch the DOM and arm
    // the countdowns of whatever subtree arrives (the callback no-ops
    // on subtrees without a deadline).
    new MutationObserver(function (mutations) {
        mutations.forEach(function (mutation) {
            mutation.addedNodes.forEach(function (node) {
                if (node.nodeType === 1) {
                    initCountdowns(node);
                }
            });
        });
    }).observe(document.body, { childList: true, subtree: true });
})();
