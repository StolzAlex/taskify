// Staff dashboard. Texts and addresses come from PAGE_DATA (see the page_data block of dashboard.html).

// the whole entry for one which is cut off
document.querySelectorAll('.dash-feed .feed-text').forEach(e => { e.title = e.dataset.title || e.textContent.replace(/\s+/g, ' ').trim(); });

// "Find overdue tickets" (only where the AI is available)
if (PAGE_DATA.overdue) (() => {
  const T = PAGE_DATA.overdue.texts;
  const button = document.getElementById('aiOverdueBtn');
  const panel = document.getElementById('aiOverduePanel');
  const content = document.getElementById('aiOverdueContent');
  const scope = document.getElementById('aiOverdueScope');
  let controller = null;
  // Ticket texts and AI answers only ever go in as text
  const el = (tag, className, text) => {
    const node = document.createElement(tag);
    node.className = className;
    if (text) node.textContent = text;
    return node;
  };
  function show(data) {
    content.replaceChildren(...data.tickets.map(t => {
      // One line per ticket; the details are in the tooltip
      const entry = el('div', 'ai-result d-flex align-items-baseline gap-2 mb-1');
      const link = el('a', 'fw-semibold text-truncate flex-shrink-0', '#' + t.id + ' ' + t.title);
      link.style.maxWidth = '45%';
      link.href = t.url;
      link.title = t.title + ' · ' + (t.assignee || T.unassigned);
      const waiting = t.waiting !== null;
      const days = el('span', 'badge flex-shrink-0 ' + (waiting ? 'text-bg-warning' : 'text-bg-secondary'),
                      (waiting ? t.waiting : t.idle) + ' ' + T.days);
      days.title = (waiting ? T.waitingTitle : T.idleTitle)
        + ' ' + (waiting ? t.waiting : t.idle);
      const reason = el('span', 'text-truncate', t.reason);
      reason.title = t.reason;
      entry.append(link, days, reason);
      return entry;
    }));
    if (!data.tickets.length) content.append(el('p', 'mb-2', T.none));
    scope.textContent = T.checked + ' ' + data.checked
      + (data.candidates > data.checked ? ' / ' + data.candidates + ' (' + T.onlyLongest + ')' : '');
  }
  button.addEventListener('click', async () => {
    if (controller) { controller.abort(); return; }
    const original = button.innerHTML;
    controller = new AbortController();
    button.innerHTML = '<span class="spinner-border spinner-border-sm" aria-hidden="true"></span><span>' + T.thinking + '</span><span class="ai-tag"><i class="bi bi-stop-fill"></i> ' + T.stop + '</span>';
    panel.classList.remove('d-none');
    content.replaceChildren();
    scope.textContent = '';
    try {
      const response = await fetch(PAGE_DATA.overdue.url, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, signal: controller.signal,
        body: JSON.stringify({ view: PAGE_DATA.overdue.view, project: PAGE_DATA.overdue.project }),
      });
      const data = await response.json().catch(() => ({ error: response.statusText }));
      if (!response.ok || data.error) throw new Error(data.error || response.statusText);
      show(data);
    } catch (e) {
      if (e.name === 'AbortError') panel.classList.add('d-none');
      else content.replaceChildren(el('div', 'alert alert-danger small py-2', T.error + ': ' + e.message));
    } finally { controller = null; button.innerHTML = original; }
  });
  document.getElementById('aiOverdueClose').addEventListener('click', () => {
    if (controller) controller.abort();
    panel.classList.add('d-none');
  });
})();

// base.html loads Bootstrap after the page content, so wait until it is there
document.addEventListener('DOMContentLoaded', () => {
  // "/" jumps to the search, unless something is being typed
  document.addEventListener('keydown', e => {
    if (e.key !== '/' || e.ctrlKey || e.metaKey || e.altKey
        || e.target.closest('input, textarea, select, [contenteditable="true"], .modal')) return;
    e.preventDefault();
    document.getElementById('ticketSearch').select();
  });
  // The chosen project stays in sight after the page has loaded again
  const chosen = document.querySelector('.dash-projects > .project-list .active');
  const showChosen = () => {
    if (!chosen) return;
    const list = chosen.parentElement;
    const item = chosen.getBoundingClientRect(), box = list.getBoundingClientRect();
    list.scrollTop  += item.top - box.top - (box.height - item.height) / 2;
    list.scrollLeft += item.left - box.left - (box.width - item.width) / 2;
  };
  showChosen();
  document.getElementById('projectMenu')?.addEventListener('change', e => { location.href = e.target.value; });
  const projectSearch = document.getElementById('projectSearch');
  if (projectSearch) {
    const quiet = document.querySelector('.project-quiet');
    // the first entry, "All Projects", is always there
    const entries = Array.from(document.querySelectorAll('.dash-projects .project-list a')).slice(1);
    let wasOpen = null;
    const matching = () => {
      const wanted = projectSearch.value.trim().toLocaleLowerCase();
      let found = [];
      entries.forEach(a => {
        const hit = a.firstElementChild.textContent.toLocaleLowerCase().includes(wanted);
        a.classList.toggle('d-none', !hit);
        if (hit) found.push(a);
      });
      document.getElementById('projectSearchNone').classList.toggle('d-none', found.length > 0);
      if (quiet) {                              // search them too, then as before
        if (wanted) { wasOpen ??= quiet.open; quiet.open = true; }
        else if (wasOpen !== null) { quiet.open = wasOpen; wasOpen = null; }
      }
      if (!wanted) showChosen();
      return wanted ? found : [];
    };
    projectSearch.addEventListener('input', matching);
    projectSearch.addEventListener('keydown', e => {
      if (e.key === 'Enter') matching()[0]?.click();
    });
  }
  // On narrow screens the heatmap starts at the newest weeks
  const heatmap = document.querySelector('.heatmap-wrapper');
  if (heatmap) heatmap.scrollLeft = heatmap.scrollWidth;

  // Changing the status from the list sends e-mails, so ask first
  document.querySelectorAll('.status-change').forEach(form => {
    // fixed positioning keeps the menu from being clipped by the scrolling table
    new bootstrap.Dropdown(form.querySelector('.status-toggle'), { popperConfig: { strategy: 'fixed' } });
    form.querySelectorAll('[data-status]').forEach(item => item.addEventListener('click', async () => {
      if (!await askConfirm(form.dataset.confirm.replace('__STATUS__', item.textContent.trim()), form)) return;
      form.elements.status.value = item.dataset.status;
      form.submit();
    }));
  });

  // Same for the assignee: ask before anything is changed
  document.querySelectorAll('.assign-change').forEach(form => {
    new bootstrap.Dropdown(form.querySelector('.assign-toggle'), { popperConfig: { strategy: 'fixed' } });
    form.querySelectorAll('.dropdown-item').forEach(item => item.addEventListener('click', async () => {
      let msg;
      if (item.dataset.take) { msg = form.dataset.confirmTake; form.action = form.dataset.takeUrl; }
      else if (item.dataset.employee === '') msg = form.dataset.confirmRemove;
      else msg = form.dataset.confirmAssign.replace('__NAME__', item.textContent.trim());
      if (!await askConfirm(msg)) return;
      form.elements.employee_id.value = item.dataset.employee || '';
      form.submit();
    }));
  });
});
