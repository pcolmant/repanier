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
})();
