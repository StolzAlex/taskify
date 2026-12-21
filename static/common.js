// Shared by every page. A classic script, loaded where the inline scripts of the pages
// used to run: the functions below are global because pages call them directly.
//
// Data from the server comes in JSON blocks, never as script text:
//   #baseData  every page: password messages, drafts the server has accepted
//   #pageData  optional, set by a page with {% block page_data %}
function readJson(id) {
  var el = document.getElementById(id);
  return el ? JSON.parse(el.textContent) : {};
}
var BASE_DATA = readJson('baseData');
var PAGE_DATA = readJson('pageData');

// Shared password strength checker — used by any form with a password field.
// Returns a translated error string, or null if the password is acceptable.
var PW_MSGS = BASE_DATA.passwordMessages;
function checkPasswordStrength(pw) {
  if (pw.length < 12)           return PW_MSGS.length;
  if (!/[A-Z]/.test(pw))        return PW_MSGS.upper;
  if (!/[a-z]/.test(pw))        return PW_MSGS.lower;
  if (!/\d/.test(pw))           return PW_MSGS.digit;
  if (!/[^A-Za-z0-9]/.test(pw)) return PW_MSGS.special;
  return null;
}
// Attach password validation to a form.
// input: the <input type="password"> element
// errorEl: a <div class="invalid-feedback"> element to show the message in
// required: if false, skip validation when field is empty (edit forms)
function attachPasswordValidation(form, input, errorEl, required) {
  form.addEventListener('submit', function (e) {
    var pw = input.value;
    if (!pw && !required) return;   // optional field left blank → keep current
    var err = checkPasswordStrength(pw);
    if (err) {
      e.preventDefault();
      input.classList.add('is-invalid');
      errorEl.textContent = err;
      input.focus();
    }
  });
  input.addEventListener('input', function () {
    var pw = input.value;
    if (!pw) {
      input.classList.remove('is-invalid', 'is-valid');
      errorEl.textContent = '';
      return;
    }
    var err = checkPasswordStrength(pw);
    if (err) {
      input.classList.add('is-invalid');
      input.classList.remove('is-valid');
      errorEl.textContent = err;
    } else {
      input.classList.remove('is-invalid');
      input.classList.add('is-valid');
      errorEl.textContent = '';
    }
  });
}

// Dark mode switch
(function () {
  const html = document.getElementById('htmlRoot');
  const icon = document.getElementById('themeIcon');
  function syncIcon() {
    const dark = html.getAttribute('data-bs-theme') === 'dark';
    icon.className = dark ? 'bi bi-sun' : 'bi bi-moon';
  }
  syncIcon();
  document.getElementById('themeToggle').addEventListener('click', function () {
    const next = html.getAttribute('data-bs-theme') === 'dark' ? 'light' : 'dark';
    html.setAttribute('data-bs-theme', next);
    localStorage.setItem('theme', next);
    syncIcon();
  });
})();

// Bootstrap tooltip initialisation (picked up by every page)
function initTooltips(root) {
  (root || document).querySelectorAll('[data-bs-toggle="tooltip"]').forEach(function (el) {
    new bootstrap.Tooltip(el);
  });
}
document.addEventListener('DOMContentLoaded', function () { initTooltips(); });

// Images in a thread are scaled down; show them large above the page, the next click closes
(function () {
  var viewer = document.getElementById('imageViewer');
  if (!viewer) return;
  var large = viewer.querySelector('img');
  document.addEventListener('click', function (e) {
    var img = e.target.closest('.ticket-body img, .message-body img');
    if (!img || img.closest('a')) return;
    large.src = img.src;
    large.alt = img.alt;
    bootstrap.Modal.getOrCreateInstance(viewer).show();
  });
  viewer.addEventListener('click', function () {
    bootstrap.Modal.getOrCreateInstance(viewer).hide();
  });
})();

// Drafts the server has accepted are no longer needed
BASE_DATA.draftsAccepted.forEach(Drafts.remove);

// A drop-down or box with data-autosubmit sends its form as soon as it changes.
// data-autosubmit="remember" first sets the form field of that name to 1.
document.addEventListener('change', function (e) {
  var el = e.target.closest('[data-autosubmit]');
  if (!el || !el.form) return;
  var flag = el.getAttribute('data-autosubmit');
  if (flag) el.form.elements[flag].value = '1';
  el.form.submit();
});

// The cross beside a search box: empty the search, show the list again
document.addEventListener('click', function (e) {
  var button = e.target.closest('[data-clear-search]');
  if (!button) return;
  document.querySelector('[name=q]').value = '';
  button.closest('form').submit();
});

// A checkbox or button with data-confirm-click asks first; "OK" sends its form, otherwise nothing changes
document.addEventListener('click', function (e) {
  var el = e.target.closest('[data-confirm-click]');
  if (!el) return;
  if (confirm(el.getAttribute('data-confirm-click'))) el.form.submit();
  else e.preventDefault();
});

// A form with data-confirm-submit asks first and is only sent on "OK"
document.addEventListener('submit', function (e) {
  var form = e.target.closest('form[data-confirm-submit]');
  if (form && !confirm(form.getAttribute('data-confirm-submit'))) e.preventDefault();
});
