(function () {
  'use strict';

  function activate(container) {
    if (!container || container.dataset.embedLoaded === '1') return;
    var url = container.getAttribute('data-embed-url');
    if (!url) return;
    var title = container.getAttribute('data-embed-title') || 'Vidéo';
    var sep = url.indexOf('?') === -1 ? '?' : '&';
    var src = url + sep + 'autoplay=1';

    var iframe = document.createElement('iframe');
    iframe.src = src;
    iframe.title = title;
    iframe.loading = 'lazy';
    iframe.setAttribute('allow', 'accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share');
    iframe.setAttribute('referrerpolicy', 'strict-origin-when-cross-origin');
    iframe.setAttribute('allowfullscreen', '');
    iframe.style.width = '100%';
    iframe.style.height = '100%';
    iframe.style.border = '0';

    container.innerHTML = '';
    container.appendChild(iframe);
    container.dataset.embedLoaded = '1';
  }

  document.addEventListener('click', function (e) {
    var btn = e.target.closest('.repanier-video__btn');
    if (!btn) return;
    var container = btn.closest('.repanier-video[data-embed-url]');
    if (!container) return;
    e.preventDefault();
    activate(container);
  });
})();
