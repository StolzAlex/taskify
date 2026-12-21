// "Use default" buttons of the AI instructions: put the default text into the field.
// Text: PAGE_DATA.replace (common.js reads #pageData).
document.querySelectorAll('.use-default').forEach(button => button.addEventListener('click', () => {
  const field = document.getElementById(button.dataset.field);
  if (field.value.trim() && !confirm(PAGE_DATA.replace)) return;
  field.value = document.getElementById('default-' + button.dataset.field).textContent;
  field.focus();
}));
