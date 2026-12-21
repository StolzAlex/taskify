// Password forms of /setup and /setup-password/<token>: strength while typing,
// and where there is a confirmation field, that both entries match.
// Texts: PAGE_DATA.mismatch (common.js reads #pageData).
(function () {
  var form     = document.querySelector('form');
  var input    = document.getElementById('password');
  var confirm  = document.getElementById('confirm');
  var err      = document.getElementById('pwError');
  var confErr  = document.getElementById('confirmError');
  attachPasswordValidation(form, input, err, true);
  if (!confirm) return;

  // Real-time confirm match feedback
  function checkConfirm() {
    if (!confirm.value) {
      confirm.classList.remove('is-invalid', 'is-valid');
      confErr.textContent = '';
      return true;
    }
    if (confirm.value !== input.value) {
      confirm.classList.add('is-invalid');
      confirm.classList.remove('is-valid');
      confErr.textContent = PAGE_DATA.mismatch;
      return false;
    }
    confirm.classList.remove('is-invalid');
    confirm.classList.add('is-valid');
    confErr.textContent = '';
    return true;
  }
  confirm.addEventListener('input', checkConfirm);
  input.addEventListener('input', function () { if (confirm.value) checkConfirm(); });

  // Block submit if passwords don't match
  form.addEventListener('submit', function (e) {
    if (!checkConfirm()) e.preventDefault();
  });
})();
