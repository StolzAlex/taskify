// Staff dashboard. Texts and addresses come from PAGE_DATA (see the page_data block of dashboard.html).

// the whole entry for one which is cut off
function initFeedTitles() {
  document.querySelectorAll('.dash-feed .feed-text').forEach(e => { e.title = e.dataset.title || e.textContent.replace(/\s+/g, ' ').trim(); });
}
initFeedTitles();

// Live check: ask from time to time whether the list is out of date and, if so, replace the list,
// the figures, the project list and the activity feed by those of a fresh page. Nothing is replaced
// while somebody is working in the page (a menu or dialog is open, something is being typed): the
// bar offers a reload instead and the next check tries again.
if (PAGE_DATA.live) (() => {
  const L = PAGE_DATA.live, T = L.texts;
  const status = document.getElementById('liveStatus');
  const text = document.getElementById('liveText');
  const icon = document.getElementById('liveIcon');
  const track = document.getElementById('liveTrack');
  const fill = document.getElementById('liveFill');
  const bar = document.getElementById('liveBar');
  let stamp = L.stamp, checkedAt = Date.now(), failed = false, working = false;
  const ago = () => {
    const s = Math.max(0, Math.round((Date.now() - checkedAt) / 1000));
    return s < 60 ? s + ' ' + T.seconds : Math.floor(s / 60) + ' ' + T.minutes;
  };
  const show = () => {
    status.classList.remove('d-none');
    // A bar that fills up until the next check; the words only say what is wrong, the exact age is its tooltip
    const note = document.hidden ? T.paused : failed ? T.offline : '';
    text.textContent = note;
    track.classList.toggle('d-none', !!note);
    status.title = note ? '' : T.updated.replace('__TIME__', ago());
    fill.style.width = Math.min(100, (Date.now() - checkedAt) / (L.interval * 10)) + '%';
  };
  const offer = () => {                       // fall back to the manual way
    document.getElementById('liveBarText').textContent = T.changes;
    const refresh = document.getElementById('liveRefresh');
    refresh.textContent = T.refresh;
    refresh.onclick = () => location.reload();
    bar.classList.remove('d-none');
  };
  // Is somebody in the middle of something?
  const busy = () => !!document.querySelector('.modal.show, .dropdown-menu.show')
    || !!document.activeElement?.closest('input, select, textarea, [contenteditable="true"]');
  const fetchJson = async (url, options) => {
    const response = await fetch(url, { cache: 'no-store', ...options });
    // a redirect means the session is over: the answer would be the login page
    if (!response.ok || response.redirected) throw new Error(response.statusText);
    return response;
  };
  // Put the new parts in place. False: something is different that only a reload can handle.
  function replaceParts(doc) {
    const names = ['stats', 'projects', 'tickets', 'feed'];
    const find = (root, name) => root.querySelector('[data-live-region="' + name + '"]');
    if (names.some(n => !find(document, n) !== !find(doc, n))) return false;
    for (const name of names) {
      const old = find(document, name), fresh = find(doc, name);
      if (!old) continue;
      if (name === 'projects') {
        if (document.getElementById('projectSearch')?.value) continue;   // being searched in: leave as is
        const lists = old.querySelectorAll('.project-list');
        const scroll = Array.from(lists, l => [l.scrollTop, l.scrollLeft]);
        const quiet = old.querySelector('.project-quiet');
        const wasOpen = quiet?.open;
        old.replaceWith(fresh);
        fresh.querySelectorAll('.project-list').forEach((l, i) => { if (scroll[i]) [l.scrollTop, l.scrollLeft] = scroll[i]; });
        const now = fresh.querySelector('.project-quiet');
        if (now && wasOpen !== undefined) now.open = wasOpen;
        initProjects();
      } else {
        old.replaceWith(fresh);
      }
    }
    document.querySelectorAll('body > .tooltip').forEach(e => e.remove());   // one that was showing
    initFeedTitles();
    initRowMenus(document);
    initTooltips(document);
    return true;
  }
  async function check() {
    if (document.hidden || working) return;
    working = true;
    icon.classList.add('live-spin');
    try {
      const answer = await (await fetchJson(L.url + '?view=' + encodeURIComponent(L.view),
                                            { headers: { Accept: 'application/json' } })).json();
      failed = false; checkedAt = Date.now();
      if (answer.stamp !== stamp) {
        if (busy()) { offer(); return; }
        const page = await fetchJson(location.href, { headers: { Accept: 'text/html', 'X-Live-Update': '1' } });
        const doc = new DOMParser().parseFromString(await page.text(), 'text/html');
        const fresh = JSON.parse(doc.getElementById('pageData').textContent).live;
        if (!fresh || !replaceParts(doc)) { offer(); return; }
        stamp = fresh.stamp;               // what is shown now, whatever happened since
        bar.classList.add('d-none');
      }
    } catch (e) { failed = true; }
    finally { working = false; icon.classList.remove('live-spin'); show(); }
  }
  document.addEventListener('visibilitychange', () => { show(); if (!document.hidden) check(); });
  setInterval(check, L.interval * 1000);
  setInterval(show, 1000);
  show();
})();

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

// The project list: the chosen entry in sight, the menu on narrow screens, the search (>= 10 projects)
function initProjects() {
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
}

// The status and assignee menus of the rows: ask before anything is changed
function initRowMenus(root) {
  // Changing the status from the list sends e-mails, so ask first
  root.querySelectorAll('.status-change').forEach(form => {
    // fixed positioning keeps the menu from being clipped by the scrolling table
    new bootstrap.Dropdown(form.querySelector('.status-toggle'), { popperConfig: { strategy: 'fixed' } });
    form.querySelectorAll('[data-status]').forEach(item => item.addEventListener('click', async () => {
      if (!await askConfirm(form.dataset.confirm.replace('__STATUS__', item.textContent.trim()), form)) return;
      form.elements.status.value = item.dataset.status;
      form.submit();
    }));
  });

  // Same for the assignee: ask before anything is changed
  root.querySelectorAll('.assign-change').forEach(form => {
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
}

// base.html loads Bootstrap after the page content, so wait until it is there
document.addEventListener('DOMContentLoaded', () => {
  // "/" jumps to the search, unless something is being typed
  document.addEventListener('keydown', e => {
    if (e.key !== '/' || e.ctrlKey || e.metaKey || e.altKey
        || e.target.closest('input, textarea, select, [contenteditable="true"], .modal')) return;
    e.preventDefault();
    document.getElementById('ticketSearch').select();
  });
  initProjects();
  // On narrow screens the heatmap starts at the newest weeks
  const heatmap = document.querySelector('.heatmap-wrapper');
  if (heatmap) heatmap.scrollLeft = heatmap.scrollWidth;

  initRowMenus(document);
});
