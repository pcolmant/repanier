// Reservation countdown of the unconfirmed basket.
//
// The server owns the rule: the unconfirmed delta (above the confirmed
// floor) stops reserving stock one hour after the last modification.
// This countdown is only its mirror: it displays the time left,
// reveals the one-shot "extend by one hour" button within the last ten
// minutes, and asks the server once for the refreshed confirmation box
// when it reaches zero (the server then reverts the expired delta).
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
                window.clearInterval(timer);
                fetchFragments(el.getAttribute("data-reservation-url"));
            } else {
                el.textContent = format(remaining);
                // Ten minutes left: switch to the danger colour and
                // reveal the one-shot extension button.
                if (remaining < 600000) {
                    el.classList.add("text-danger");
                    revealExtendButton(el);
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
