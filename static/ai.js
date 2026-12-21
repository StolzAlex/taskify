// The AI buttons: requests with a stop button, streamed answers and the writing assistant
// of _ai_assistant.html. Classic script, loaded where a page offers AI; the pages call
// aiRun, aiStream, aiMarkFilled and aiReplyAssistant directly.
// Texts: PAGE_DATA.aiTexts (stop, thinking, error, close).
const AI_TEXTS = PAGE_DATA.aiTexts;
// Runs one AI request per button; a second click on the same button stops it.
// Errors appear below the button instead of in a dialog.
const aiRunning = new Map();
const aiErrors  = new Map();
async function aiRun(btn, task) {
  if (aiRunning.has(btn)) { aiRunning.get(btn).abort(); return; }
  const orig = btn.innerHTML;
  const controller = new AbortController();
  aiRunning.set(btn, controller);
  if (aiErrors.has(btn)) aiErrors.get(btn).remove();
  btn.classList.add('ai-busy');
  // Icon buttons beside a field have no room for words
  const iconOnly = !!btn.querySelector('.visually-hidden');
  btn.innerHTML = iconOnly
    ? '<span class="spinner-border spinner-border-sm" aria-hidden="true"></span> <i class="bi bi-stop-fill" aria-hidden="true"></i><span class="visually-hidden">' + AI_TEXTS.stop + '</span>'
    : '<span class="spinner-border spinner-border-sm" aria-hidden="true"></span><span>' + AI_TEXTS.thinking + '</span><span class="ai-tag"><i class="bi bi-stop-fill"></i> ' + AI_TEXTS.stop + '</span>';
  try { await task(controller.signal); }
  catch (e) { if (e.name !== 'AbortError') aiShowError(btn, e.message); }
  finally { aiRunning.delete(btn); btn.classList.remove('ai-busy'); btn.innerHTML = orig; }
}
function aiShowError(btn, message) {
  const box = document.createElement('div');
  box.className = 'alert alert-danger alert-dismissible small py-2 mt-2 mb-2 w-100';
  box.setAttribute('role', 'alert');
  box.textContent = AI_TEXTS.error + ': ' + message;
  const close = document.createElement('button');
  close.type = 'button';
  close.className = 'btn-close py-2';
  close.setAttribute('data-bs-dismiss', 'alert');
  close.setAttribute('aria-label', AI_TEXTS.close);
  box.append(close);
  // the briefing button sits in the blue header, where there is no room for a message
  if (btn.id === 'aiSummaryBtn') document.getElementById('aiSummaryContent').replaceChildren(box);
  else (btn.closest('.input-group')
        || (btn.parentElement.classList.contains('d-flex') ? btn.parentElement : btn)).after(box);
  aiErrors.set(btn, box);
}
// Marks a field the AI has filled in, until the user changes or saves it
function aiMarkFilled(field) {
  field.classList.add('ai-filled');
  ['input', 'change'].forEach(type => field.addEventListener(type,
    () => field.classList.remove('ai-filled'), { once: true }));
}
const aiHintOf = id => document.getElementById(id).value.trim();

async function aiStream(url, body, onChunk, signal) {
  const resp = await fetch(url, {
    method: 'POST',
    headers: body != null ? { 'Content-Type': 'application/json' } : {},
    body:    body != null ? JSON.stringify(body) : undefined,
    signal,
  });
  if (!resp.ok) { const t = await resp.text().catch(() => ''); throw new Error(t || resp.statusText); }
  const reader = resp.body.getReader();
  const decoder = new TextDecoder();
  let buf = '';
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });
    const parts = buf.split('\n\n');
    buf = parts.pop();
    for (const part of parts) {
      if (!part.startsWith('data: ')) continue;
      const payload = part.slice(6).trim();
      if (payload === '[DONE]') return;
      const data = JSON.parse(payload);
      if (data.error) throw new Error(data.error);
      if (data.chunk) onChunk(data.chunk);
    }
  }
}

// Reply: one button. An empty editor gets a new suggestion, text in it is reworked
function aiReplyAssistant(editor, url, extra) {
  const replyBtn = document.getElementById('aiReplyBtn');
  const undoBtn  = document.getElementById('aiUndoBtn');
  const replyNote = document.getElementById('aiReplyNote');
  let previousReply = null;
  const hasDraft = () => editor.getText().trim().length > 0;
  function syncReplyBtn() {
    if (aiRunning.has(replyBtn)) return;
    const revise = hasDraft();
    replyBtn.querySelector('.ai-reply-label').textContent = revise ? replyBtn.dataset.labelRevise : replyBtn.dataset.labelNew;
    replyBtn.title = revise ? replyBtn.dataset.titleRevise : replyBtn.dataset.titleNew;
  }
  editor.on('text-change', syncReplyBtn);
  syncReplyBtn();

  replyBtn.addEventListener('click', () => {
    const revise = hasDraft();
    aiRun(replyBtn, async signal => {
      const before = editor.getContents();
      const body = {
        tone: (document.querySelector('input[name="aiTone"]:checked') || {}).value || 'formal',
        instruction: aiHintOf('aiHint'),
      };
      if (revise) body.draft = editor.getText().trim();
      if (extra) Object.assign(body, extra());
      let text = '';
      let complete = false;
      editor.disable();
      try {
        // The editor keeps its text until the first piece of the answer arrives
        await aiStream(url, body,
          chunk => { text += chunk; editor.setContents([{ insert: text + '\n' }]); }, signal);
        complete = true;
      } finally {
        // Never leave half a rework behind in place of the original draft
        if (!complete && revise) editor.setContents(before);
        if (text && (complete || !revise)) {
          replyNote.classList.remove('d-none');
          undoBtn.classList.toggle('d-none', !revise);
          if (revise) previousReply = before;
        }
        editor.enable();
      }
      editor.setSelection(editor.getLength());
    }).then(syncReplyBtn);
  });
  undoBtn.addEventListener('click', () => {
    editor.setContents(previousReply);
    replyNote.classList.add('d-none');
  });
  editor.on('text-change', () => { if (!hasDraft()) replyNote.classList.add('d-none'); });
}
