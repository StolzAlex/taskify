// MantisBT import: preview, selection, sync run and log. Addresses come from PAGE_DATA.urls (see the
// page_data block of admin/mantis_sync.html). The page is German only, as before.
(function () {

var PAGE_SIZE = 500;

// ── Lookup maps ─────────────────────────────────────────────────────────────
var ACCESS_LABELS = {
  10: { label: 'Betrachter',      cls: 'secondary' },
  25: { label: 'Melder',          cls: 'secondary' },
  40: { label: 'Aktualisierer',   cls: 'info'      },
  55: { label: 'Entwickler',      cls: 'primary'   },
  70: { label: 'Projektleiter',   cls: 'warning'   },
};
var ROLE_MAP = {
  10: { label: 'Kunde',       cls: 'secondary', icon: 'bi-person'       },
  25: { label: 'Kunde',       cls: 'secondary', icon: 'bi-person'       },
  40: { label: 'Kunde',       cls: 'secondary', icon: 'bi-person'       },
  55: { label: 'Mitarbeiter', cls: 'info',      icon: 'bi-person-badge' },
  70: { label: 'Manager',     cls: 'warning',   icon: 'bi-person-gear'  },
};
var BUG_STATUS = {
  10: { label: 'Offen',          cls: 'secondary' },
  20: { label: 'Offen',          cls: 'secondary' },
  30: { label: 'Offen',          cls: 'secondary' },
  40: { label: 'Offen',          cls: 'secondary' },
  50: { label: 'In Bearbeitung', cls: 'primary'   },
  80: { label: 'Gelöst',         cls: 'success'   },
  90: { label: 'Geschlossen',    cls: 'dark'      },
};

// ── State ────────────────────────────────────────────────────────────────────
var _allData   = { projects: [], users: [], bugs: [] };
var _curPage   = { projects: 1,  users: 1,  bugs: 1  };
var _filter    = { projects: '', users: '', bugs: ''  };
var _checked   = { projects: new Set(), users: new Set(), bugs: new Set() };
var _projectMap = {};

var TAB_CFG = {
  projects: { bodyId: 'bodyProjects', paginationId: 'paginationProjects', colCount: 3, selId: 'selProjects' },
  users:    { bodyId: 'bodyUsers',    paginationId: 'paginationUsers',    colCount: 7, selId: 'selUsers'    },
  bugs:     { bodyId: 'bodyTickets',  paginationId: 'paginationBugs',     colCount: 7, selId: 'selTickets'  },
};

// ── Helpers ──────────────────────────────────────────────────────────────────
function esc(str) {
  return String(str || '')
    .replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}
function badge(cls, label) {
  return '<span class="badge bg-' + cls + '">' + esc(label) + '</span>';
}

// ── Data helpers ─────────────────────────────────────────────────────────────
function getFiltered(tab) {
  var term    = _filter[tab].toLowerCase();
  var newOnly = document.getElementById('chkNewOnly').checked;
  return _allData[tab].filter(function (item) {
    if (newOnly && item.exists_in_taskify) return false;
    if (!term) return true;
    return JSON.stringify(item).toLowerCase().includes(term);
  });
}

function getPage(tab) {
  var data       = getFiltered(tab);
  var totalPages = Math.max(1, Math.ceil(data.length / PAGE_SIZE));
  var page       = Math.max(1, Math.min(_curPage[tab], totalPages));
  _curPage[tab]  = page;
  return { data: data, page: page, totalPages: totalPages,
           pageData: data.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE) };
}

// ── Render ───────────────────────────────────────────────────────────────────
function renderTab(tab) {
  var cfg   = TAB_CFG[tab];
  var state = getPage(tab);
  var html  = '';
  state.pageData.forEach(function (item) { html += rowHtml(tab, item); });
  document.getElementById(cfg.bodyId).innerHTML =
    html || '<tr><td colspan="' + cfg.colCount + '" class="text-center text-muted py-3">Keine Einträge.</td></tr>';
  renderPagination(tab, state.page, state.totalPages, state.data.length);
  updateCounters();
}

function rowHtml(tab, item) {
  var id      = item.id;
  var chk     = _checked[tab].has(id) ? ' checked' : '';
  var cb      = '<input class="form-check-input" type="checkbox" data-check="' + tab + '" data-id="' + id + '"' + chk + '>';
  if (tab === 'projects') {
    var existsBadge = (item.existing ? ' <span class="badge bg-secondary ms-1">Bereits vorhanden</span>' : '') +
      (item.disabled ? ' <span class="badge bg-light text-dark border ms-1">In MantisBT deaktiviert</span>' : '');
    return '<tr><td>' + cb + '</td>' +
      '<td class="fw-semibold">' + esc(item.name) + existsBadge + '</td>' +
      '<td class="text-muted small">' + id + '</td></tr>';
  }
  if (tab === 'users') {
    var acc  = ACCESS_LABELS[item.access_level] || { label: 'Level ' + item.access_level, cls: 'secondary' };
    var role = ROLE_MAP[item.access_level]       || { label: 'Kunde', cls: 'secondary', icon: 'bi-person' };
    var projBadges = (item.project_ids || []).map(function (pid) {
      return badge('light text-dark border', _projectMap[pid] || 'Projekt ' + pid);
    }).join(' ');
    var existsBadge = item.exists_in_taskify ? ' <span class="badge bg-secondary ms-1">Bereits importiert</span>' : '';
    return '<tr><td>' + cb + '</td>' +
      '<td><span class="fw-semibold">' + esc(item.username) + '</span>' +
      (item.realname ? '<br><span class="text-muted small">' + esc(item.realname) + '</span>' : '') +
      existsBadge + '</td>' +
      '<td class="small">' + esc(item.email) + '</td>' +
      '<td>' + badge(acc.cls, acc.label) + '</td>' +
      '<td><span class="badge bg-' + role.cls + '"><i class="bi ' + role.icon + ' me-1"></i>' + esc(role.label) + '</span></td>' +
      '<td class="small">' + (projBadges || '<span class="text-muted">–</span>') + '</td>' +
      '<td class="small text-nowrap">' + (item.last_login ? esc(item.last_login) : '<span class="text-muted">nie</span>') +
      (item.enabled ? '' : ' ' + badge('secondary', 'Gesperrt')) + '</td></tr>';
  }
  // bugs
  var st = BUG_STATUS[item.status] || { label: 'Status ' + item.status, cls: 'secondary' };
  var reporter = item.reporter_username
    ? esc(item.reporter_username) + (item.reporter_email ? '<br><span class="text-muted">' + esc(item.reporter_email) + '</span>' : '')
    : esc(item.reporter_email || '–');
  var handler = item.handler_username
    ? '<span class="fw-semibold">' + esc(item.handler_realname || item.handler_username) + '</span>' +
      '<br><span class="text-muted">' + esc(item.handler_username) + '</span>'
    : '<span class="text-muted">–</span>';
  var existsBadge = item.exists_in_taskify ? ' <span class="badge bg-secondary ms-1">Bereits importiert</span>' : '';
  return '<tr><td>' + cb + '</td>' +
    '<td class="text-muted small">#' + id + '</td>' +
    '<td>' + esc(item.summary) + existsBadge + '</td>' +
    '<td class="small text-nowrap">' + esc(item.project_name) + '</td>' +
    '<td>' + badge(st.cls, st.label) + '</td>' +
    '<td class="small">' + reporter + '</td>' +
    '<td class="small">' + handler + '</td></tr>';
}

function renderPagination(tab, page, totalPages, total) {
  var el = document.getElementById(TAB_CFG[tab].paginationId);
  if (!el || totalPages <= 1) { if (el) el.innerHTML = ''; return; }
  var start = (page - 1) * PAGE_SIZE + 1;
  var end   = Math.min(page * PAGE_SIZE, total);
  var html  = '<nav class="d-flex align-items-center gap-2 mt-2 flex-wrap">' +
    '<ul class="pagination pagination-sm mb-0">' +
    '<li class="page-item' + (page === 1 ? ' disabled' : '') + '">' +
    '<button class="page-link" data-tab="' + tab + '" data-page="' + (page - 1) + '">‹</button></li>';
  for (var i = 1; i <= totalPages; i++) {
    var show = (i === 1 || i === totalPages || Math.abs(i - page) <= 2);
    var ellipsisBefore = (i === 2 && page > 4);
    var ellipsisAfter  = (i === totalPages - 1 && page < totalPages - 3);
    if (ellipsisBefore || ellipsisAfter) {
      html += '<li class="page-item disabled"><span class="page-link">…</span></li>';
    } else if (show) {
      html += '<li class="page-item' + (i === page ? ' active' : '') + '">' +
        '<button class="page-link" data-tab="' + tab + '" data-page="' + i + '">' + i + '</button></li>';
    }
  }
  html += '<li class="page-item' + (page === totalPages ? ' disabled' : '') + '">' +
    '<button class="page-link" data-tab="' + tab + '" data-page="' + (page + 1) + '">›</button></li>' +
    '</ul>' +
    '<span class="text-muted small">' + start + '–' + end + ' von ' + total + '</span>' +
    '</nav>';
  el.innerHTML = html;
}

window.goPage = function (tab, page) { _curPage[tab] = page; renderTab(tab); };

// ── Selection ────────────────────────────────────────────────────────────────
window.onCheck = function (cb, tab, id) {
  if (cb.checked) _checked[tab].add(id); else _checked[tab].delete(id);
  updateCounters();
};

window.selectPage = function (tab, checked) {
  getPage(tab).pageData.forEach(function (item) {
    // "Alle" leaves blocked accounts out; they can still be ticked one by one
    if (checked && item.enabled === false) return;
    if (checked) _checked[tab].add(item.id); else _checked[tab].delete(item.id);
  });
  renderTab(tab);
};

// ── Filter ───────────────────────────────────────────────────────────────────
window.filterTab = function (tab, q) {
  _filter[tab]   = q;
  _curPage[tab]  = 1;
  renderTab(tab);
};

// ── Counters ─────────────────────────────────────────────────────────────────
function updateCounters() {
  var pc = _checked.projects.size;
  var uc = _checked.users.size;
  var bc = _checked.bugs.size;
  document.getElementById('selProjects').textContent = pc + ' ausgewählt';
  document.getElementById('selUsers').textContent    = uc + ' ausgewählt';
  document.getElementById('selTickets').textContent  = bc + ' ausgewählt';
  var total = pc + uc + bc;
  document.getElementById('syncNote').textContent = total > 0
    ? total + ' Einträge zur Synchronisation ausgewählt'
    : 'Keine Einträge ausgewählt';
  updateSyncButton();
}

function updateSyncButton() {
  var isDry = document.getElementById('chkDryRun').checked;
  var btn   = document.getElementById('btnSync');
  if (isDry) {
    btn.className = 'btn btn-outline-primary btn-sm minw-140';
    btn.innerHTML = '<i class="bi bi-search me-1"></i>Testlauf starten';
  } else {
    btn.className = 'btn btn-success btn-sm minw-140';
    btn.innerHTML = '<i class="bi bi-cloud-upload me-1"></i>Sync starten';
  }
}
document.getElementById('chkDryRun').addEventListener('change', updateSyncButton);

// ── "Nur neue" ───────────────────────────────────────────────────────────────
function applyNewOnly() {
  // Remove existing items from checked sets when filter is on
  if (document.getElementById('chkNewOnly').checked) {
    ['projects', 'users', 'bugs'].forEach(function (tab) {
      _allData[tab].forEach(function (item) {
        if (item.exists_in_taskify) _checked[tab].delete(item.id);
      });
    });
  }
  ['projects', 'users', 'bugs'].forEach(function (tab) { _curPage[tab] = 1; renderTab(tab); });
}
document.getElementById('chkNewOnly').addEventListener('change', applyNewOnly);

// ── Log accordion chevron ─────────────────────────────────────────────────────
document.addEventListener('DOMContentLoaded', function () {
  var logEl = document.getElementById('logCollapse');
  logEl.addEventListener('hide.bs.collapse', function () {
    document.getElementById('logChevron').className = 'bi bi-chevron-down small text-muted';
  });
  logEl.addEventListener('show.bs.collapse', function () {
    document.getElementById('logChevron').className = 'bi bi-chevron-up small text-muted';
  });
});

// Initialise sync button label on page load
updateSyncButton();

// ── Load preview ─────────────────────────────────────────────────────────────
document.getElementById('btnPreview').addEventListener('click', function () {
  var form = document.getElementById('connForm');
  if (!form.checkValidity()) { form.reportValidity(); return; }
  var btn     = document.getElementById('btnPreview');
  var btnText = document.getElementById('previewBtnText');
  var btnIcon = document.getElementById('previewBtnIcon');
  var errEl   = document.getElementById('connError');
  btn.disabled = true;
  btnIcon.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span>';
  btnText.textContent = 'Lade…';
  errEl.classList.add('d-none');
  fetch(PAGE_DATA.urls.preview, { method: 'POST', body: new FormData(form) })
    .then(function (r) { return r.json(); })
    .then(function (data) {
      btn.disabled = false;
      btnIcon.innerHTML = '<i class="bi bi-search me-1"></i>';
      btnText.textContent = 'Vorschau laden';
      if (data.error) { errEl.textContent = data.error; errEl.classList.remove('d-none'); return; }
      loadPreview(data);
    })
    .catch(function (e) {
      btn.disabled = false;
      btnIcon.innerHTML = '<i class="bi bi-search me-1"></i>';
      btnText.textContent = 'Vorschau laden';
      errEl.textContent = 'Netzwerkfehler: ' + e.message;
      errEl.classList.remove('d-none');
    });
});

function loadPreview(data) {
  _allData.projects = data.projects || [];
  _allData.users    = data.users    || [];
  _allData.bugs     = data.bugs     || [];

  // Normalize: projects use 'existing', align to exists_in_taskify
  _allData.projects.forEach(function (p) { p.exists_in_taskify = !!p.existing; });

  // Build project lookup
  _projectMap = {};
  _allData.projects.forEach(function (p) { _projectMap[p.id] = p.name; });

  // Start with nothing selected
  _checked = { projects: new Set(), users: new Set(), bugs: new Set() };

  // Summary badges
  document.getElementById('previewSummary').textContent =
    _allData.projects.length + ' Projekte · ' + _allData.users.length + ' Nutzer · ' + _allData.bugs.length + ' Tickets';
  document.getElementById('badge-projects').textContent = _allData.projects.length;
  document.getElementById('badge-users').textContent    = _allData.users.length;
  document.getElementById('badge-tickets').textContent  = _allData.bugs.length;

  // Reset pages and render
  _curPage = { projects: 1, users: 1, bugs: 1 };
  _filter  = { projects: '', users: '', bugs: '' };
  ['projects', 'users', 'bugs'].forEach(renderTab);

  document.getElementById('previewCol').classList.remove('d-none');
  document.getElementById('btnSync').disabled = false;
  updateSyncButton();
}

// ── Select all remaining (unimported) bugs across all pages ──────────────────
window.selectAllRemaining = function () {
  _allData.bugs.forEach(function (b) {
    if (!b.exists_in_taskify) _checked.bugs.add(b.id);
  });
  renderTab('bugs');
};

// ── Update preview after sync ─────────────────────────────────────────────────
function markSyncedAsImported() {
  ['projects', 'users', 'bugs'].forEach(function (tab) {
    _allData[tab].forEach(function (item) {
      if (_checked[tab].has(item.id)) {
        item.exists_in_taskify = true;
        item.existing = true;  // for projects
      }
    });
    _checked[tab].clear();
    _curPage[tab] = 1;
    renderTab(tab);
  });
}

// ── Submit & poll ─────────────────────────────────────────────────────────────
var _pollTimer = null;
var _logShown  = 0;

window.submitSync = function () {
  var conn = document.getElementById('connForm');
  var fd   = new FormData();
  fd.append('host',        conn.elements['host'].value);
  fd.append('port',        conn.elements['port'].value);
  fd.append('dbname',      conn.elements['dbname'].value);
  fd.append('user',        conn.elements['user'].value);
  fd.append('password',    conn.elements['password'].value);
  fd.append('prefix',      conn.elements['prefix'].value);
  fd.append('upload_path', conn.elements['upload_path'].value);
  fd.append('dry_run',     document.getElementById('chkDryRun').checked ? '1' : '0');
  fd.append('send_invites', document.getElementById('chkSendInvites').checked ? '1' : '0');

  [
    { set: _checked.projects, field: 'project_ids' },
    { set: _checked.users,    field: 'user_ids'    },
    { set: _checked.bugs,     field: 'bug_ids'     },
  ].forEach(function (mapping) {
    mapping.set.forEach(function (id) { fd.append(mapping.field, id); });
  });

  // Disable button, reset progress panel
  var btn = document.getElementById('btnSync');
  btn.disabled = true;
  _logShown = 0;
  document.getElementById('logBody').innerHTML   = '';
  document.getElementById('statsPanel').classList.add('d-none');
  document.getElementById('progressBarWrap').classList.add('d-none');
  document.getElementById('progressStatus').textContent    = 'Läuft…';
  document.getElementById('progressStatus').className      = 'badge bg-secondary';
  document.getElementById('progressPanel').classList.remove('d-none');

  fetch(PAGE_DATA.urls.execute, { method: 'POST', body: fd })
    .then(function (r) { return r.json(); })
    .then(function (data) {
      if (data.error) {
        appendLog({ level: 'error', msg: data.error, time: '' });
        setProgressDone('error');
        return;
      }
      startPolling(data.task_id);
    })
    .catch(function (e) {
      appendLog({ level: 'error', msg: 'Netzwerkfehler: ' + e.message, time: '' });
      setProgressDone('error');
    });
};

function startPolling(taskId) {
  _pollTimer = setInterval(function () {
    fetch(PAGE_DATA.urls.taskStatus.replace('TASK_ID', taskId))
      .then(function (r) { return r.json(); })
      .then(function (data) {
        // Append new log lines
        var newLines = data.log.slice(_logShown);
        newLines.forEach(function (entry) { appendLog(entry); });
        _logShown = data.log.length;

        // Update progress bar
        if (data.total_bugs > 0) {
          var pct = Math.round(data.bugs_done / data.total_bugs * 100);
          var bar = document.getElementById('progressBar');
          document.getElementById('progressBarWrap').classList.remove('d-none');
          bar.style.width = pct + '%';
          bar.textContent = data.bugs_done + ' / ' + data.total_bugs;
        }

        if (data.status === 'done' || data.status === 'error') {
          clearInterval(_pollTimer);
          setProgressDone(data.status, data.dry_run);
          renderStats(data.stats, data.dry_run);
          if (data.status === 'done' && !data.dry_run) {
            markSyncedAsImported();
          }
          document.getElementById('btnSync').disabled = false;
          updateSyncButton();
          setTimeout(function () {
            var el = document.getElementById('logCollapse');
            if (el.classList.contains('show')) {
              bootstrap.Collapse.getOrCreateInstance(el).hide();
            }
          }, 3000);
        }
      })
      .catch(function () { /* ignore transient network errors */ });
  }, 1500);
}

function appendLog(entry) {
  var cls = entry.level === 'error'   ? 'text-danger'
           : entry.level === 'warning' ? 'text-warning'
           : 'text-muted';
  var tr = document.createElement('tr');
  tr.innerHTML = '<td class="text-muted ps-3 log-time">' + entry.time + '</td>' +
                 '<td class="' + cls + ' pe-3">' + entry.msg.replace(/</g,'&lt;') + '</td>';
  var tbody = document.getElementById('logBody');
  tbody.appendChild(tr);
  var wrap = document.getElementById('logWrap');
  wrap.scrollTop = wrap.scrollHeight;
}

function setProgressDone(status, dryRun) {
  var badge = document.getElementById('progressStatus');
  if (status === 'error') {
    badge.textContent = 'Fehler'; badge.className = 'badge bg-danger';
  } else if (dryRun) {
    badge.textContent = 'Testlauf abgeschlossen'; badge.className = 'badge bg-info';
  } else {
    badge.textContent = 'Fertig'; badge.className = 'badge bg-success';
  }
  var bar = document.getElementById('progressBar');
  bar.classList.remove('progress-bar-animated', 'progress-bar-striped');
  if (status === 'error') bar.classList.add('bg-danger');
}

function renderStats(stats, dryRun) {
  var rows = [
    ['Projekte erstellt',           stats.projects],
    ['Kunden importiert',           stats.contacts],
    ['Kunden übersprungen',         stats.contacts_skipped],
    ['Mitarbeiter importiert',      stats.employees],
    ['Mitarbeiter übersprungen',    stats.employees_skipped],
    ['Tickets importiert',          stats.tickets],
    ['Tickets übersprungen',        stats.tickets_skipped],
    ['Notizen importiert',          stats.notes],
    ['Anhänge importiert',          stats.attachments],
    ['Anhänge nicht gefunden',      stats.attachments_skipped],
    ['Tickets mit Fehler',          stats.tickets_failed || 0],
    ['Historieneinträge',           stats.history],
    ['Beobachter importiert',       stats.watches],
  ].filter(function (r) { return r[1] > 0; });

  if (!rows.length) return;
  var html = '<thead class="table-light"><tr><th>Ergebnis</th><th class="text-end">Anzahl</th></tr></thead><tbody>';
  rows.forEach(function (r) {
    html += '<tr><td>' + r[0] + '</td><td class="text-end fw-semibold">' + r[1] + '</td></tr>';
  });
  if (dryRun) {
    html += '<tr><td colspan="2" class="text-info fst-italic">Testlauf – keine Änderungen gespeichert</td></tr>';
  }
  html += '</tbody>';
  document.getElementById('statsTable').innerHTML = html;
  document.getElementById('statsPanel').classList.remove('d-none');
}

// ── Buttons and fields that used to carry inline handlers ───────────────────
document.addEventListener('change', function (e) {
  var cb = e.target.closest('[data-check]');
  if (cb) window.onCheck(cb, cb.dataset.check, Number(cb.dataset.id));
});
document.addEventListener('click', function (e) {
  var page = e.target.closest('[data-tab][data-page]');
  if (page) { window.goPage(page.dataset.tab, Number(page.dataset.page)); return; }
  var pick = e.target.closest('[data-select-page]');
  if (pick) { var p = pick.dataset.selectPage.split(':'); window.selectPage(p[0], p[1] === 'true'); }
});
document.addEventListener('input', function (e) {
  var f = e.target.closest('[data-filter-tab]');
  if (f) window.filterTab(f.dataset.filterTab, f.value);
});
document.getElementById('btnSync').addEventListener('click', function () { window.submitSync(); });
document.getElementById('btnSelectRemaining').addEventListener('click', function () { window.selectAllRemaining(); });

})();

// Revert button: disable if nothing checked
window.updateRevertBtn = function () {
  var anyChecked = ['chkRevTickets', 'chkRevContacts', 'chkRevEmployees'].some(function (id) {
    var el = document.getElementById(id);
    return el && el.checked;
  });
  var btn = document.getElementById('btnRevert');
  if (btn) btn.disabled = !anyChecked;
};

['chkRevTickets', 'chkRevContacts', 'chkRevEmployees'].forEach(function (id) {
  var el = document.getElementById(id);
  if (el) el.addEventListener('change', window.updateRevertBtn);
});
document.getElementById('btnRevertConfirm')?.addEventListener('click', function () {
  document.getElementById('revertForm').submit();
});
