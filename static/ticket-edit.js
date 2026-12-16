// The pencil in a ticket header swaps the description for the form of _ticket_edit.html
function attachTicketEdit(toolbar) {
  const form = document.getElementById('ticketEditForm');
  if (!form) return;
  let editor = null, changed = false;
  const show = editing => {
    form.classList.toggle('d-none', !editing);
    document.getElementById('ticketBody').classList.toggle('d-none', editing);
  };
  document.getElementById('ticketEditBtn').addEventListener('click', () => {
    show(true);
    if (editor) return;
    editor = new Quill('#ticketEditQuill', { theme: 'snow', modules: { toolbar } });
    editor.root.innerHTML = document.getElementById('ticketEditSource').innerHTML;
    editor.update('silent');
    editor.on('text-change', (delta, old, source) => { if (source !== 'silent') changed = true; });
  });
  document.getElementById('ticketEditCancel').addEventListener('click', () => show(false));
  form.addEventListener('submit', () => {
    document.getElementById('ticketEditBody').value = changed ? editor.root.innerHTML : '';
  });
}
