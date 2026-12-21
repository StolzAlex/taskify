// New ticket form. Data: PAGE_DATA.placeholder, draftKey, domainProjects, and ai
// ({description, subject} addresses, or null where the AI is not available).
const quill = new Quill('#quill-editor', {
  theme: 'snow',
  placeholder: PAGE_DATA.placeholder,
  modules: {
    toolbar: [
      ['bold', 'italic', 'underline'],
      [{ 'list': 'ordered' }, { 'list': 'bullet' }],
      ['link', 'blockquote', 'code-block'],
      ['clean']
    ]
  }
});

if (PAGE_DATA.ai) {
  const subject = document.getElementById('subject');
  aiReplyAssistant(quill, PAGE_DATA.ai.description, () => ({ subject: subject.value.trim() }));
  const subjectBtn = document.getElementById('aiSubjectBtn');
  subjectBtn.addEventListener('click', () => aiRun(subjectBtn, async signal => {
    let text = '';
    await aiStream(PAGE_DATA.ai.subject, { description: quill.getText().trim() },
      chunk => { text += chunk; subject.value = text.replace(/^["'\s]+|["'\s]+$/g, '').slice(0, 200); }, signal);
    if (text) {
      // saves the draft; marked afterwards, as input removes the mark
      subject.dispatchEvent(new Event('input', { bubbles: true }));
      aiMarkFilled(subject);
    }
  }));
}

document.getElementById('submitForm').addEventListener('submit', function (e) {
  const body = quill.root.innerHTML;
  if (quill.getText().trim().length === 0) {
    e.preventDefault();
    quill.root.classList.add('is-invalid');
    return;
  }
  document.getElementById('body').value = body;
});

quill.on('text-change', function () {
  quill.root.classList.remove('is-invalid');
});

Drafts.attach({
  key: PAGE_DATA.draftKey, quill: quill, fields: ['email', 'on_behalf', 'subject', 'project_id', 'assignee_id'],
  form: document.getElementById('submitForm'),
  notice: document.getElementById('draftNotice'), discard: document.getElementById('draftDiscard')
});

// Staff writing for somebody: offer the mail, preselect their only project
const forWhom = document.getElementById('on_behalf');
if (forWhom) {
  const internal = document.getElementById('internal');
  const update = function () {
    const address = forWhom.value.trim().toLowerCase();
    document.getElementById('notifyBox').classList.toggle('d-none', !address || internal.checked);
  };
  forWhom.addEventListener('input', update);
  internal.addEventListener('change', update);

  // Watchers: picked from the menu, removed by a click on their name
  const pick = document.getElementById('watcherPick');
  const chips = document.getElementById('watcherChips');
  const option = value => pick.querySelector('option[value="' + value + '"]');
  const remove = chip => { option(chip.dataset.value).disabled = false; chip.remove(); };
  pick.addEventListener('change', () => {
    const chosen = option(pick.value);
    if (!pick.value) return;
    const chip = document.createElement('button');
    chip.type = 'button';
    chip.className = 'btn btn-outline-secondary btn-sm';
    chip.dataset.value = pick.value;
    const input = Object.assign(document.createElement('input'), { type: 'hidden', name: 'watchers', value: pick.value });
    chip.append(chosen.textContent + ' ', Object.assign(document.createElement('i'), { className: 'bi bi-x-lg ms-1' }), input);
    chips.append(chip);
    chosen.disabled = true;
    pick.value = '';
  });
  chips.addEventListener('click', e => { const chip = e.target.closest('[data-value]'); if (chip) remove(chip); });
  // Contacts never see an internal ticket
  const noContacts = () => {
    document.getElementById('watcherContacts').disabled = internal.checked;
    if (internal.checked) chips.querySelectorAll('[data-value^="c:"]').forEach(remove);
  };
  internal.addEventListener('change', noContacts);
  noContacts();
  update();
  suggestProject(forWhom, document.getElementById('project_id'), PAGE_DATA.domainProjects,
    address => Array.from(document.querySelectorAll('#contactList option'))
      .find(o => o.value.toLowerCase() === address)?.dataset.project);
}
