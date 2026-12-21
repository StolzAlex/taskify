// Staff ticket page. Data: PAGE_DATA (see the page_data block of ticket.html); the AI part only when
// PAGE_DATA.ai is set. attachTicketEdit comes from ticket-edit.js, the ai* helpers from ai.js.
// ── Mention blot (must be registered before any Quill instance is created) ─
// Stores the canonical username in data-mention so the backend can extract it
// regardless of what the user typed — handles names with spaces, dots, etc.
(function () {
  const Inline = Quill.import('blots/inline');
  class MentionBlot extends Inline {
    static create(value) {
      const node = super.create();
      node.setAttribute('data-mention', value);
      return node;
    }
    static formats(node) { return node.getAttribute('data-mention'); }
  }
  MentionBlot.blotName  = 'mention';
  MentionBlot.tagName   = 'span';
  MentionBlot.className = 'mention';
  Quill.register(MentionBlot);
})();

const TOOLBAR = [
  ['bold', 'italic', 'underline', 'strike'],
  [{ 'list': 'ordered' }, { 'list': 'bullet' }],
  ['link', 'blockquote', 'code-block'],
  ['clean']
];

// New-message editor
const quill = new Quill('#quill-editor', {
  theme: 'snow',
  placeholder: PAGE_DATA.placeholder,
  modules: { toolbar: TOOLBAR }
});

document.getElementById('msgForm').addEventListener('submit', function () {
  document.getElementById('msgBody').value = quill.root.innerHTML;
});

if (PAGE_DATA.ai) {
const AI = PAGE_DATA.ai, T = AI.texts;
aiReplyAssistant(quill, AI.urls.reply);

// Thread briefing
const summaryBtn   = document.getElementById('aiSummaryBtn');
const summaryAction = document.getElementById('aiSummaryAction');
// What the briefing may propose; each works like doing it by hand
const setStatus = status => {
  const select = document.querySelector('select[name="status"]');
  select.value = status;
  select.dispatchEvent(new Event('change', { bubbles: true }));
};
// AI.summaryActions holds the labels of the ones that make sense for this ticket's state
const summaryDo = {
  reply: step => {
    document.getElementById('aiHint').value = step;
    document.getElementById('replyCard').scrollIntoView({ behavior: 'smooth' });
    document.getElementById('aiReplyBtn').click();
  },
  in_progress: () => setStatus('in_progress'),
  resolve: () => setStatus('resolved'),
  close: () => setStatus('closed'),
  take: () => document.getElementById('takeForm').requestSubmit(),
};
let summaryStep = '', summaryCode = '';
summaryAction.addEventListener('click', () => summaryDo[summaryCode](summaryStep));

function aiBriefing(btn) {
  aiRun(btn, async signal => {
    const panel   = document.getElementById('aiSummaryPanel');
    const content = document.getElementById('aiSummaryContent');
    let text = '';
    panel.classList.remove('d-none');
    summaryAction.classList.add('d-none');
    content.innerHTML = '<span class="text-muted">' + esc(AI_TEXTS.thinking) + '</span>';
    // The action line is for this page, not for the reader
    const visible = () => text.replace(/\n[*_` ]*(A|AC|ACT|ACTI|ACTIO|ACTION\b[\s\S]*)$/, '').trim();
    await aiStream(AI.urls.summary, {},
      chunk => {
        text += chunk;
        content.innerHTML = esc(visible()).replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>').replace(/\n/g, '<br>');
      }, signal);
    summaryCode = ((text.match(/\bACTION\b[*_`: ]*([a-z_]+)/) || [])[1]) || '';
    if (!Object.hasOwn(AI.summaryActions, summaryCode)) return;
    summaryStep = visible().split('\n').pop().replace(/^\*\*[^*]+\*\*\s*/, '');
    summaryAction.textContent = AI.summaryActions[summaryCode];
    summaryAction.classList.remove('d-none');
  });
}
document.getElementById('aiSummaryClose').addEventListener('click', () => {
  aiRunning.forEach((controller, btn) => { if (btn === summaryBtn) controller.abort(); });
  document.getElementById('aiSummaryPanel').classList.add('d-none');
});
summaryBtn.addEventListener('click', () => aiBriefing(summaryBtn));

// Repository suggestion for a new GitHub issue: preselects, never creates
const repoBtn = document.getElementById('aiRepoBtn');
if (repoBtn) repoBtn.addEventListener('click', () => aiRun(repoBtn, async signal => {
  const note   = document.getElementById('aiRepoReason');
  const select = document.getElementById('ghRepoSelect');
  note.classList.add('d-none');
  const resp = await fetch(AI.urls.repo, { method: 'POST', signal });
  const data = await resp.json().catch(() => ({ error: resp.statusText }));
  if (!resp.ok || data.error) throw new Error(data.error || resp.statusText);
  if (data.repo) {
    // the list may still be loading
    if (![...select.options].some(o => o.value === data.repo)) select.add(new Option(data.name, data.repo));
    select.value = data.repo;
    aiMarkFilled(select);
    note.textContent = T.suggestion + ': ' + data.name + (data.reason ? ' – ' + data.reason : '');
  } else {
    note.textContent = T.noRepo;
  }
  note.classList.remove('d-none');
}));

// Project suggestion: preselects, applying stays a deliberate step
const projectBtn = document.getElementById('aiProjectBtn');
if (projectBtn) projectBtn.addEventListener('click', () => aiRun(projectBtn, async signal => {
  const resp = await fetch(AI.urls.project, { method: 'POST', signal });
  const data = await resp.json().catch(() => ({ error: resp.statusText }));
  if (!resp.ok || data.error) throw new Error(data.error || resp.statusText);
  const note = document.getElementById('aiProjectNote');
  if (data.project_id) {
    const select = document.getElementById('projectSelect');
    select.value = data.project_id;
    aiMarkFilled(select);
    note.textContent = T.suggestion + ': ' + data.name;
    const apply = document.createElement('button');
    apply.type = 'button';
    apply.className = 'btn btn-primary btn-sm w-100 mt-1';
    apply.textContent = T.apply;
    apply.addEventListener('click', () => select.dispatchEvent(new Event('change')));
    note.append(apply);
  } else {
    note.textContent = T.noProject;
  }
  note.classList.remove('d-none');
}));

// Existing issue or PR for this ticket; otherwise a place for a new one
const matchBtn = document.getElementById('aiGhBtn');
if (matchBtn) matchBtn.addEventListener('click', () => aiRun(matchBtn, async signal => {
  const box = document.getElementById('aiGhResult');
  box.replaceChildren();
  const resp = await fetch(AI.urls.github, { method: 'POST', signal });
  const data = await resp.json().catch(() => ({ error: resp.statusText }));
  if (!resp.ok || data.error) throw new Error(data.error || resp.statusText);
  const el = (tag, cls, text) => {
    const node = document.createElement(tag);
    node.className = cls;
    if (text) node.textContent = text;   // GitHub and AI text is never treated as markup
    return node;
  };
  const action = (label, run) => {
    const b = el('button', 'btn btn-outline-primary btn-sm mt-1', label);
    b.type = 'button';
    b.addEventListener('click', run);
    return b;
  };
  data.items.forEach(item => {
    const entry = el('div', 'ai-result mb-2');
    const link = el('a', 'fw-semibold d-block text-break', item.title);
    link.href = item.url; link.target = '_blank'; link.rel = 'noopener';
    entry.append(link, el('div', 'text-muted',
      (item.is_pr ? 'PR' : 'Issue') + ' · ' + item.repo + '#' + item.number + ' · ' + item.state));
    if (item.reason) entry.append(el('div', '', item.reason));
    entry.append(action(T.link, () => ghSelect(item.url, item.title)));
    box.append(entry);
  });
  if (data.items.length) return;
  const entry = el('div', 'ai-result');
  entry.append(el('div', '', T.noMatch));
  box.append(entry);
  const proposal = data.new_issue;
  const form = document.getElementById('ghCreateForm');
  if (!proposal) return;
  entry.append(el('div', 'fw-semibold mt-2', T.openNew + ' ' + proposal.name));
  if (proposal.reason) entry.append(el('div', '', proposal.reason));
  if (form) {
    const select = document.getElementById('ghRepoSelect');
    const choose = () => {
      if (![...select.options].some(o => o.value === proposal.repo)) select.add(new Option(proposal.name, proposal.repo));
      select.value = proposal.repo;
    };
    choose();
    entry.append(action(T.createIssue, () => {
      if (!confirm(T.createConfirm + '\n' + proposal.repo)) return;
      choose();
      form.requestSubmit();
    }));
  }
}));

// Internal title suggestion
const titleBtn = document.getElementById('aiTitleBtn');
if (titleBtn) titleBtn.addEventListener('click', () => aiRun(titleBtn, async signal => {
  const inp = document.getElementById('internalTitleInput');
  document.getElementById('aiTitleNote').classList.add('d-none');
  let text = '';
  await aiStream(AI.urls.title,
    {},
    chunk => { text += chunk; inp.value = text.replace(/^["'\s]+|["'\s]+$/g, '').slice(0, 200); }, signal);
  if (text) {
    aiMarkFilled(inp);
    document.getElementById('aiTitleNote').classList.remove('d-none');
    titleChanged();
    inp.focus();
  }
  inp.focus(); inp.select();
}));
}

// Internal note or mail to the contact: the form says which before it is sent
(function () {
  const form    = document.getElementById('msgForm');
  const visible = document.getElementById('contact_visible');
  const submit  = document.getElementById('msgSubmit');
  const label   = document.getElementById('msgSubmitLabel');
  function sync() {
    label.textContent = visible.checked ? label.dataset.labelPublic : label.dataset.labelInternal;
    document.getElementById('replyCard').classList.toggle('reply-internal', !visible.checked);
  }
  visible.addEventListener('change', sync);
  sync();
  // Ctrl/⌘+Enter sends; caught before the editor turns it into a line break
  form.addEventListener('keydown', e => {
    if (e.key !== 'Enter' || !(e.ctrlKey || e.metaKey) || submit.disabled) return;
    e.preventDefault(); e.stopPropagation();
    form.requestSubmit(submit);
  }, true);
  // No second mail from a double click
  form.addEventListener('submit', () => setTimeout(() => { submit.disabled = true; }));
  window.addEventListener('pageshow', () => { submit.disabled = false; });

  document.getElementById('replyJump').addEventListener('click', () => {
    document.getElementById('replyCard').scrollIntoView({ behavior: 'smooth', block: 'start' });
    quill.focus({ preventScroll: true });
  });

  const copy = document.getElementById('copyLinkBtn');
  // The clipboard is only available over HTTPS or on localhost
  if (!navigator.clipboard) copy.classList.replace('d-block', 'd-none');
  else copy.addEventListener('click', async () => {
    await navigator.clipboard.writeText(copy.dataset.url);
    const text = copy.querySelector('span');
    const before = text.textContent;
    if (before === copy.dataset.done) return;
    text.textContent = copy.dataset.done;
    setTimeout(() => { text.textContent = before; }, 2000);
  });
})();

// Per-message inline edit editors
attachTicketEdit(TOOLBAR);

const editQuills = {};

// the pencil and "Cancel" of a message
document.addEventListener('click', e => {
  const start = e.target.closest('[data-edit-start]');
  if (start) startEdit(start.dataset.editStart);
  const cancel = e.target.closest('[data-edit-cancel]');
  if (cancel) cancelEdit(cancel.dataset.editCancel);
});

function startEdit(msgId) {
  const bodyEl   = document.getElementById('msgBody-'    + msgId);
  const panelEl  = document.getElementById('editPanel-'  + msgId);
  const btnEl    = document.getElementById('editBtn-'    + msgId);

  bodyEl.classList.add('d-none');
  panelEl.classList.remove('d-none');
  btnEl.classList.add('d-none');

  if (!editQuills[msgId]) {
    const q = new Quill('#editQuill-' + msgId, {
      theme: 'snow',
      modules: { toolbar: TOOLBAR }
    });
    q.root.innerHTML = document.getElementById('msgSource-' + msgId).innerHTML;
    editQuills[msgId] = q;
    attachMentionAutocomplete(q, document.getElementById('editQuill-' + msgId));

    document.getElementById('editForm-' + msgId).addEventListener('submit', function () {
      document.getElementById('editBodyInput-' + msgId).value = editQuills[msgId].root.innerHTML;
    });
  }
}

function cancelEdit(msgId) {
  document.getElementById('msgBody-'   + msgId).classList.remove('d-none');
  document.getElementById('editPanel-' + msgId).classList.add('d-none');
  document.getElementById('editBtn-'   + msgId).classList.remove('d-none');
}

// ── @mention autocomplete ────────────────────────────────────────────────
const mentionDropdown = document.getElementById('mention-dropdown');
// Prevent dropdown clicks from stealing focus from whichever editor is active
mentionDropdown.addEventListener('mousedown', function (e) { e.preventDefault(); });

// Attach mention autocomplete to any Quill instance.
// editorEl — the container div (used for dropdown positioning).
function attachMentionAutocomplete(quillInst, editorEl) {
  let timer;
  let mStart = -1;   // Quill char index of the triggering '@'
  let mEnd   = -1;   // delta-computed cursor index (avoids getSelection() timing issues)

  function hide() {
    mentionDropdown.style.display = 'none';
    mentionDropdown.innerHTML = '';
    mStart = -1;
    mEnd   = -1;
  }

  function insert(username) {
    // Prefer delta-cached cursor; fall back to getSelection() for click-driven inserts
    const cursorIdx = mEnd !== -1 ? mEnd : (quillInst.getSelection(true) || {}).index;
    if (cursorIdx == null || mStart === -1) { hide(); return; }
    const fragLen    = cursorIdx - mStart;
    const afterIndex = mStart + 1 + username.length;
    quillInst.deleteText(mStart, fragLen);
    quillInst.insertText(mStart, '@' + username, { mention: username });
    quillInst.insertText(afterIndex, ' ');
    quillInst.formatText(afterIndex, 1, { mention: false });
    quillInst.setSelection(afterIndex + 1);
    mStart = -1;
    hide();
  }

  async function doFetch(q) {
    try {
      const r    = await fetch('/employees/for-mention?q=' + encodeURIComponent(q));
      const data = await r.json();
      const emps = data.employees ?? [];
      if (!emps.length) { hide(); return; }
      const rect = editorEl.getBoundingClientRect();
      mentionDropdown.style.top  = (rect.bottom + 4) + 'px';
      mentionDropdown.style.left = rect.left          + 'px';
      mentionDropdown.innerHTML  = emps.map(function (e) {
        return '<button type="button" class="dropdown-item py-1 px-3 small">@' + esc(e.username) + '</button>';
      }).join('');
      mentionDropdown.querySelectorAll('button').forEach(function (btn, i) {
        btn.addEventListener('click', function () { insert(emps[i].username); });
      });
      mentionDropdown.style.display = 'block';
    } catch { hide(); }
  }

  // Compute exact post-change cursor from delta ops (avoids getSelection() timing skew
  // in Quill 2 where text-change fires via MutationObserver before selectionchange).
  function cursorFromDelta(delta) {
    let idx = 0;
    (delta.ops || []).forEach(function (op) {
      if (op.retain !== undefined)           idx += op.retain;
      else if (typeof op.insert === 'string') idx += op.insert.length;
      else if (op.insert !== undefined)       idx += 1; // embed
      // op.delete: no movement
    });
    return idx;
  }

  // State-based: once '@' is typed, spaces do NOT close the dropdown
  quillInst.on('text-change', function (delta, _old, source) {
    if (source !== 'user') return;
    const cursorIndex = cursorFromDelta(delta);
    if (mStart !== -1) {
      if (cursorIndex <= mStart || quillInst.getText(mStart, 1) !== '@') { hide(); return; }
      mEnd = cursorIndex;
      const fragment = quillInst.getText(mStart + 1, cursorIndex - mStart - 1);
      clearTimeout(timer);
      timer = setTimeout(function () { doFetch(fragment); }, 200);
      return;
    }
    if (cursorIndex >= 1 && quillInst.getText(cursorIndex - 1, 1) === '@') {
      const before = cursorIndex >= 2 ? quillInst.getText(cursorIndex - 2, 1) : ' ';
      if (/[\s\u00a0]/.test(before) || cursorIndex === 1) {
        mStart = cursorIndex - 1;
        mEnd   = cursorIndex;
        doFetch('');
      }
    }
  });

  quillInst.on('selection-change', function (range) {
    if (range && mStart !== -1 && range.index <= mStart) hide();
  });

  quillInst.root.addEventListener('blur', hide);
  quillInst.root.addEventListener('keydown', function (e) {
    if (e.key === 'Escape' && mentionDropdown.style.display !== 'none') {
      e.preventDefault(); hide();
    }
  });
}

attachMentionAutocomplete(quill, document.getElementById('quill-editor'));

// The visibility box is part of the draft: an internal note must never come back as a reply
Drafts.attach({
  key: PAGE_DATA.draftKey, quill: quill, fields: ['is_contact_visible'],
  form: document.getElementById('msgForm'),
  notice: document.getElementById('draftNotice'), discard: document.getElementById('draftDiscard')
});

// ── GitHub search picker ──────────────────────────────────────────────────
const ghSearch   = document.getElementById('ghSearch');
const ghDropdown = document.getElementById('ghDropdown');
const ghUrl      = document.getElementById('ghUrl');
const ghForm     = document.getElementById('ghForm');
let ghTimer;

function esc(s) {
  return String(s)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;')
    .replace(/>/g, '&gt;').replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

const ghTitle = document.getElementById('ghTitle');

function ghClear() {
  ghUrl.value = '';
  ghTitle.value = '';
  ghForm.submit();
}

function ghSelect(url, title) {
  ghUrl.value = url;
  ghTitle.value = title || '';
  ghForm.submit();
}

function ghShowMsg(msg, cls) {
  ghDropdown.innerHTML =
    `<div class="dropdown-item text-${cls} py-2 small">${esc(msg)}</div>`;
  ghDropdown.style.display = 'block';
}

async function ghDoSearch(q) {
  ghShowMsg(PAGE_DATA.githubTexts.searching, 'muted');
  try {
    const r = await fetch(
      `/tickets/${PAGE_DATA.ticketId}/github_search?q=${encodeURIComponent(q)}`
    );
    const data = await r.json();
    if (data.error) { ghShowMsg(data.error, 'danger'); return; }
    const items = data.items ?? data;
    if (!items.length) { ghShowMsg(PAGE_DATA.githubTexts.noResults, 'muted'); return; }

    ghDropdown.innerHTML = items.map(item => {
      const typeLabel = item.is_pr ? 'PR' : 'Issue';
      const typeCls   = item.is_pr ? 'primary' : 'warning text-dark';
      const stateCls  = item.state === 'open' ? 'success' : 'secondary';
      const title     = esc(item.title.length > 72
                          ? item.title.slice(0, 72) + '\u2026' : item.title);
      return `<button type="button" class="dropdown-item py-2 border-bottom"
                      data-url="${esc(item.url)}" data-title="${esc(item.title)}">
        <div class="d-flex align-items-center gap-1 mb-1">
          <span class="badge bg-${typeCls}">${typeLabel}</span>
          <span class="badge bg-${stateCls}">${esc(item.state)}</span>
          <span class="text-muted small">${esc(item.repo)}#${item.number}</span>
        </div>
        <div class="small">${title}</div>
      </button>`;
    }).join('');
    ghDropdown.style.display = 'block';
  } catch {
    ghShowMsg(PAGE_DATA.githubTexts.failed, 'danger');
  }
}

// a result in the list was chosen
ghDropdown.addEventListener('click', e => {
  const item = e.target.closest('[data-url]');
  if (item) ghSelect(item.dataset.url, item.dataset.title);
});
document.getElementById('ghClearBtn')?.addEventListener('click', ghClear);

ghSearch?.addEventListener('input', function () {
  clearTimeout(ghTimer);
  const q = this.value.trim();
  if (q.length < 2) { ghDropdown.style.display = 'none'; return; }
  ghTimer = setTimeout(() => ghDoSearch(q), 350);
});

// ── GitHub repo loader ───────────────────────────────────────────────────
const ghRepoSelect = document.getElementById('ghRepoSelect');
if (ghRepoSelect) {
  (async function () {
    try {
      const r = await fetch(`/tickets/${PAGE_DATA.ticketId}/github_repos`);
      const data = await r.json();
      if (data.error) {
        ghRepoSelect.innerHTML = `<option value="">${esc(data.error)}</option>`;
        return;
      }
      const chosen = ghRepoSelect.value;
      setTimeout(() => { if (chosen) ghRepoSelect.value = chosen; });
      ghRepoSelect.innerHTML =
        `<option value="">— ${esc(PAGE_DATA.githubTexts.selectRepo)} —</option>` +
        data.repos.map(r => `<option value="${esc(r.full_name)}">${esc(r.name)}</option>`).join('');
    } catch {
      ghRepoSelect.innerHTML = `<option value="">${esc(PAGE_DATA.githubTexts.failed)}</option>`;
    }
  })();
}

document.addEventListener('click', function (e) {
  if (ghSearch && !ghSearch.contains(e.target) && !ghDropdown.contains(e.target)) {
    ghDropdown.style.display = 'none';
  }
});

// "+n more" beside the project names shows the rest
document.getElementById('grpToggle')?.addEventListener('click', function () {
document.getElementById('grpExtra').classList.toggle('d-none');
this.classList.add('d-none');
});

// Add-watcher select: route contact options to contact_id hidden field
(function() {
var sel = document.getElementById('addWatcherSelect');
var custInput = document.getElementById('addWatcherContactId');
if (!sel) return;
sel.addEventListener('change', function() {
  var opt = sel.options[sel.selectedIndex];
  var custId = opt.dataset.contactId || '';
  if (custId) {
    custInput.value = custId;
    opt.value = '';          // clear employee_id so server sees only contact_id
  } else {
    custInput.value = '';
  }
  if (custId || sel.value) sel.form.submit();
});
})();

// Choosing in these drop-downs is the action; changes with consequences are confirmed first
// Saving the internal title is only offered once it differs from the stored one
const titleInput = document.getElementById('internalTitleInput');
function titleChanged() {
const same = titleInput.value.trim() === titleInput.defaultValue.trim();
document.getElementById('titleSave').classList.toggle('d-none', same);
}
titleInput.addEventListener('input', titleChanged);
titleInput.addEventListener('keydown', e => {
if (e.key === 'Enter' && titleInput.value.trim() === titleInput.defaultValue.trim()) e.preventDefault();
if (e.key !== 'Escape') return;
titleInput.value = titleInput.defaultValue;
titleInput.classList.remove('ai-filled');
document.getElementById('aiTitleNote')?.classList.add('d-none');
titleChanged();
});
titleChanged();

document.querySelectorAll('form[data-auto]').forEach(form => {
const select = form.querySelector('select');
select.addEventListener('change', async () => {
  const option = select.options[select.selectedIndex];
  let message = form.dataset.confirm;
  if (!select.value && form.dataset.confirmEmpty) message = form.dataset.confirmEmpty;
  if (message && !await askConfirm(message.replace('__NAME__', () => option.text.trim()), form)) {
    select.value = [...select.options].find(o => o.defaultSelected)?.value ?? select.options[0].value;
    select.classList.remove('ai-filled');
    return;
  }
  form.submit();
});
});

