// Reservation countdown of the unconfirmed basket.
//
// The server owns the rule: the countdown is armed once, by the first
// purchase of the basket, and no modification ever pushes it — the
// member owns a single window (one hour, extendable once). This
// countdown is only its mirror: it displays the time left, shows the
// no-way-back notice once within the last ten minutes when the
// extension has already been used, and asks the server once for
// the refreshed confirmation box when it reaches zero (the server
// then reverts the expired delta).
(function () {
    "use strict";

    // The popup is shown once per deadline, not once per box render or
    // per page navigation: every cart change re-injects the box (a
    // fresh DOM) and switching between the order and basket screens
    // reloads the page, so the flag lives outside the DOM, in the
    // session storage. A new deadline (the one-shot extension) earns
    // the final no-way-back notice.
    var POPUP_STORAGE_KEY = "repanier_reservation_popup_shown_for";
    var popupShownForDeadline = null;

    function wasPopupShown(deadline) {
        if (popupShownForDeadline === deadline) {
            return true;
        }
        try {
            return window.sessionStorage.getItem(POPUP_STORAGE_KEY) === String(deadline);
        } catch (e) {
            return false;
        }
    }

    function markPopupShown(deadline) {
        popupShownForDeadline = deadline;
        try {
            window.sessionStorage.setItem(POPUP_STORAGE_KEY, String(deadline));
        } catch (e) {
            // Private mode or blocked storage: the in-memory flag
            // still avoids the spam within one page.
        }
    }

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

    function fetchFragments(url, reloadIfStale) {
        if (!url || !window.fetch) {
            return;
        }
        // Both reservation endpoints mutate state (expire / extend):
        // POST with the CSRF token AND the parameters (pe, ba) in the
        // body - the view reads request.POST, a bare POST would carry
        // nothing (audit point 2).
        var u = new URL(url, window.location.origin);
        var body = u.searchParams.toString();
        u.search = "";
        window.fetch(u.toString(), {
            method: "POST",
            credentials: "same-origin",
            headers: {
                "X-CSRFToken": window.repanierCsrfToken(),
                "Content-Type": "application/x-www-form-urlencoded"
            },
            body: body
        })
            .then(function (response) {
                if (!response.ok) throw new Error("reservation call " + response.status);
                return response.json();
            })
            .then(function (data) {
                applyFragments(data);
                // The expiry reverted quantities: the product list of
                // the screen still displays them. A full reload shows
                // the truth at once (the filters live in the URL).
                if (reloadIfStale && data.products_stale) {
                    window.location.reload();
                }
            })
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
        // One single popup on the whole journey: the no-way-back
        // notice, once the one-shot extension has been used. It also
        // carries the way out: confirm the basket now. On the basket
        // screen the confirm button is triggered directly; from the
        // order screen the popup leads to the confirmation step.
        var timer = el.closest("[data-reservation-popup-title]") || el.parentElement;
        var wrapper = document.createElement("div");
        var text = timer.getAttribute("data-reservation-final-text") || "";
        var title = timer.getAttribute("data-reservation-popup-title") || "";
        var confirmLabel = timer.getAttribute("data-reservation-confirm-label") || "";
        var floorText = timer.getAttribute("data-reservation-floor-text") || "";
        if (floorText) {
            text += "</p><p>" + floorText;
        }
        wrapper.innerHTML =
            '<div class="modal fade" tabindex="-1" aria-hidden="true">' +
            '<div class="modal-dialog modal-dialog-centered"><div class="modal-content">' +
            '<div class="modal-header"><h5 class="modal-title">' + title + "</h5>" +
            '<button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Close"></button></div>' +
            '<div class="modal-body"><p>' + text + "</p></div>" +
            '<div class="modal-footer">' +
            '<button type="button" class="btn btn-success" data-popup-confirm>' +
            confirmLabel + "</button>" +
            '<button type="button" class="btn btn-secondary" data-bs-dismiss="modal">' +
            (timer.getAttribute("data-reservation-ok-label") || "OK") + "</button>" +
            "</div>" +
            "</div></div></div>";
        var modalEl = wrapper.firstElementChild;
        document.body.appendChild(modalEl);
        var modal = window.bootstrap.Modal.getOrCreateInstance(modalEl);
        modalEl.addEventListener("hidden.bs.modal", function () {
            modalEl.remove();
        });
        modalEl.querySelector("[data-popup-confirm]").addEventListener("click", function () {
            modal.hide();
            var confirmButton = document.getElementById("btn_confirm_order");
            if (confirmButton && !confirmButton.classList.contains("disabled")) {
                confirmButton.click();
            } else {
                window.location.assign(timer.getAttribute("data-reservation-confirm-url") || "#top");
            }
        });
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
                fetchFragments(el.getAttribute("data-reservation-url"), true);
            } else {
                el.textContent = format(remaining);
                // Ten minutes left: switch the alert and the navbar
                // dot to the danger colour, reveal the one-shot
                // extension button and, only when the extension was
                // already used, show the no-way-back notice once.
                if (remaining < 600000) {
                    el.classList.add("text-danger");
                    var alert = el.closest(".reservation-alert");
                    if (alert) {
                        alert.classList.remove("alert-warning");
                        alert.classList.add("alert-danger");
                    }
                    setReservationDotDanger(true);
                    revealExtendButton(el);
                    // The single popup of the journey: the no-way-back
                    // notice, only when the one-shot extension has
                    // already been used. Before that, the extend
                    // button revealed in the box carries the offer.
                    var reservationHost =
                        el.closest("[data-reservation-popup-title]") || el.parentElement;
                    if (
                        reservationHost.getAttribute("data-reservation-extended") === "1" &&
                        !wasPopupShown(deadline)
                    ) {
                        markPopupShown(deadline);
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
