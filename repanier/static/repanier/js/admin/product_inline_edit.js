(function () {
  function getCookie(name) {
    var cookieValue = null;
    if (document.cookie && document.cookie !== '') {
      var cookies = document.cookie.split(';');
      for (var i = 0; i < cookies.length; i++) {
        var cookie = cookies[i].trim();
        if (cookie.substring(0, name.length + 1) === (name + '=')) {
          cookieValue = decodeURIComponent(cookie.substring(name.length + 1));
          break;
        }
      }
    }
    return cookieValue;
  }

  document.addEventListener('htmx:configRequest', function (evt) {
    var token = getCookie('csrftoken');
    if (!token) {
      var input = document.querySelector('[name=csrfmiddlewaretoken]');
      if (input) token = input.value;
    }
    if (token) {
      evt.detail.headers['X-CSRFToken'] = token;
    }
  });

  document.addEventListener('htmx:afterSwap', function (evt) {
    var target = evt.detail && evt.detail.target;
    if (!target) return;
    var markers = target.querySelectorAll('.repanier-inline-saved[data-saved]');
    markers.forEach(function (el) {
      setTimeout(function () {
        el.style.transition = 'opacity 0.4s ease';
        el.style.opacity = '0';
        setTimeout(function () {
          el.textContent = '\u00A0';
          el.style.transition = '';
          el.style.opacity = '1';
          el.removeAttribute('data-saved');
        }, 450);
      }, 1200);
    });
  });

  function clearSavedMarker(input) {
    var container = input.closest('span[id^="product-price-"], span[id^="product-stock-"]');
    if (!container) return;
    var marker = container.querySelector('.repanier-inline-saved[data-saved], .repanier-inline-saved');
    if (marker && marker.textContent.trim() !== '') {
      marker.textContent = '\u00A0';
      marker.style.transition = '';
      marker.style.opacity = '1';
      marker.removeAttribute('data-saved');
    }
  }

  document.addEventListener('focusin', function (evt) {
    var input = evt.target;
    if (input && input.matches && input.matches('input[name="value"][hx-post]')) {
      clearSavedMarker(input);
    }
  });
})();
