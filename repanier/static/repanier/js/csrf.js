/* Shared CSRF helper: reads the csrftoken cookie set by Django.
 * Load before any script that POSTs to a Repanier ajax endpoint. */
window.repanierCsrfToken = function () {
    var match = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/);
    return match ? decodeURIComponent(match[1]) : "";
};
