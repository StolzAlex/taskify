// Contact and project administration. Data: PAGE_DATA.domainProjects (mail domain -> project for
// the suggestion) and PAGE_DATA.inviteQuestion. The edit buttons carry their values in data attributes.
const newSelect = document.querySelector('select[name="project_ids"]:not(#editProjectIds)');
suggestProject(newSelect?.form.querySelector('input[name="email"]'), newSelect, PAGE_DATA.domainProjects);

function toggleAll(cls, checked) {
  document.querySelectorAll('.' + cls).forEach(function(cb) { cb.checked = checked; });
  updateBulkBtn(cls, cls === 'chkContact' ? 'btnDeleteContacts' : 'btnDeleteEmployees');
}

function updateBulkBtn(cls, btnId) {
  var any = !!document.querySelector('.' + cls + ':checked');
  var btn = document.getElementById(btnId);
  if (btn) btn.disabled = !any;
  var invite = document.getElementById('btnInviteContacts');
  if (cls === 'chkContact' && invite) invite.disabled = !document.querySelector('.chkContact[data-uninvited]:checked');
  // Sync header checkbox
  var all  = document.querySelectorAll('.' + cls);
  var chkd = document.querySelectorAll('.' + cls + ':checked');
  var hdr  = document.getElementById(cls === 'chkContact' ? 'chkAllContacts' : 'chkAllEmployees');
  if (hdr) { hdr.checked = all.length && chkd.length === all.length; hdr.indeterminate = chkd.length && chkd.length < all.length; }
}

document.addEventListener('change', function (e) {
  if (e.target.id === 'chkAllContacts') toggleAll('chkContact', e.target.checked);
  else if (e.target.matches('.chkContact')) updateBulkBtn('chkContact', 'btnDeleteContacts');
});

document.getElementById('btnPickUninvited')?.addEventListener('click', function() {
  document.querySelectorAll('.chkContact').forEach(function(cb) { cb.checked = cb.hasAttribute('data-uninvited'); });
  updateBulkBtn('chkContact', 'btnDeleteContacts');
});

document.getElementById('inviteForm')?.addEventListener('submit', function(event) {
  var chosen = document.querySelectorAll('.chkContact[data-uninvited]:checked');
  var question = PAGE_DATA.inviteQuestion;
  if (!confirm(question + chosen.length)) { event.preventDefault(); return; }
  this.querySelectorAll('input[name=ids]').forEach(function(i) { i.remove(); });
  chosen.forEach(function(cb) {
    var input = document.createElement('input');
    input.type = 'hidden'; input.name = 'ids'; input.value = cb.value;
    this.appendChild(input);
  }, this);
});

document.querySelectorAll('.delete-contact-btn').forEach(function(btn) {
  btn.addEventListener('click', function() {
    document.getElementById('deleteContactForm').action = this.dataset.deleteUrl;
    document.getElementById('deleteContactName').textContent = this.dataset.name;
    document.getElementById('deleteContactFormTickets').checked = false;
  });
});

document.getElementById('bulkDeleteContactModal') && document.getElementById('bulkDeleteContactModal').addEventListener('show.bs.modal', function() {
  document.getElementById('bulkContactFormTickets').checked = false;
  var list   = document.getElementById('bulkContactList');
  var inputs = document.getElementById('bulkContactInputs');
  list.innerHTML = '';
  inputs.innerHTML = '';
  document.querySelectorAll('.chkContact:checked').forEach(function(cb) {
    var row  = cb.closest('tr');
    var name = row.cells[1].textContent.trim();
    var li   = document.createElement('li'); li.textContent = name; list.appendChild(li);
    var inp  = document.createElement('input');
    inp.type = 'hidden'; inp.name = 'ids'; inp.value = cb.value;
    inputs.appendChild(inp);
  });
});

document.querySelectorAll('.edit-contact-btn').forEach(function(btn) {
  btn.addEventListener('click', function() {
    var projectIds = JSON.parse(this.dataset.projectIds || '[]');
    var modalEl  = document.getElementById('editUserModal');
    document.getElementById('editUserForm').action = this.dataset.action;
    document.getElementById('resetPwForm').action = this.dataset.resetUrl;
    document.getElementById('editContactModalTitle').innerHTML =
      '<i class="bi bi-pencil me-1"></i>';
    document.getElementById('editContactModalTitle').append(this.dataset.name);
    document.getElementById('editName').value  = this.dataset.name;
    document.getElementById('editEmail').value = this.dataset.email;
    document.getElementById('editOtherEmails').value = this.dataset.otherEmails;
    var sel = document.getElementById('editProjectIds');
    if (sel) {
      for (var i = 0; i < sel.options.length; i++) {
        sel.options[i].selected = projectIds.includes(parseInt(sel.options[i].value));
      }
    }
    var modal = bootstrap.Modal.getInstance(modalEl) || new bootstrap.Modal(modalEl);
    modalEl.addEventListener('shown.bs.modal', function () {
      document.getElementById('editName').focus();
    }, { once: true });
    modal.show();
  });
});
