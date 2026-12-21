// Employee administration: bulk selection, the bulk delete list and the edit dialog.
// The edit buttons carry their values in data attributes (see admin/employees.html).
function toggleAll(cls, checked) {
  document.querySelectorAll('.' + cls).forEach(function(cb) { cb.checked = checked; });
  updateBulkBtn(cls, cls === 'chkEmployee' ? 'btnDeleteEmployees' : 'btnDeleteContacts');
}

function updateBulkBtn(cls, btnId) {
  var any = !!document.querySelector('.' + cls + ':checked');
  var btn = document.getElementById(btnId);
  if (btn) btn.disabled = !any;
  var all  = document.querySelectorAll('.' + cls);
  var chkd = document.querySelectorAll('.' + cls + ':checked');
  var hdr  = document.getElementById(cls === 'chkEmployee' ? 'chkAllEmployees' : 'chkAllContacts');
  if (hdr) { hdr.checked = all.length && chkd.length === all.length; hdr.indeterminate = chkd.length && chkd.length < all.length; }
}

document.addEventListener('change', function (e) {
  if (e.target.id === 'chkAllEmployees') toggleAll('chkEmployee', e.target.checked);
  else if (e.target.matches('.chkEmployee')) updateBulkBtn('chkEmployee', 'btnDeleteEmployees');
});

document.getElementById('bulkDeleteEmployeeModal').addEventListener('show.bs.modal', function() {
  var list   = document.getElementById('bulkEmployeeList');
  var inputs = document.getElementById('bulkEmployeeInputs');
  list.innerHTML = '';
  inputs.innerHTML = '';
  document.querySelectorAll('.chkEmployee:checked').forEach(function(cb) {
    var row  = cb.closest('tr');
    var name = row.querySelector('.emp-name').textContent.trim();
    var li   = document.createElement('li'); li.textContent = name; list.appendChild(li);
    var inp  = document.createElement('input');
    inp.type = 'hidden'; inp.name = 'ids'; inp.value = cb.value;
    inputs.appendChild(inp);
  });
});

function openEditUser(action, resetAction, username, email, isAdmin, isManager, isSelf, projectIds) {
  document.querySelectorAll('#editProjects option').forEach(function (o) {
    o.selected = projectIds.indexOf(Number(o.value)) !== -1;
  });
  var modalEl = document.getElementById('editUserModal');
  document.getElementById('editUserForm').action = action;
  document.getElementById('resetPwForm').action = resetAction;
  document.getElementById('editUserModalTitle').innerHTML =
    '<i class="bi bi-pencil me-1"></i>';
  document.getElementById('editUserModalTitle').append(username);
  document.getElementById('editUsername').value = username;
  document.getElementById('editEmail').value = email;
  var roleSection = document.getElementById('editRoleSection');
  if (roleSection) {
    roleSection.style.display = isSelf ? 'none' : '';
    document.getElementById('editIsAdmin').checked   = isAdmin;
    document.getElementById('editIsManager').checked = isManager;
  }
  var modal = bootstrap.Modal.getInstance(modalEl) || new bootstrap.Modal(modalEl);
  modalEl.addEventListener('shown.bs.modal', function () {
    document.getElementById('editUsername').focus();
  }, { once: true });
  modal.show();
}

document.querySelectorAll('.edit-employee-btn').forEach(function (btn) {
  btn.addEventListener('click', function () {
    var d = this.dataset;
    openEditUser(d.action, d.resetUrl, d.username, d.email, d.admin === 'true', d.manager === 'true',
                 d.self === 'true', JSON.parse(d.projectIds || '[]'));
  });
});
