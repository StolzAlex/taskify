// Keeps what someone is writing in localStorage until the server has accepted it.
// A draft survives a lost connection, an error page, an expired login or a reload.
(function () {
  var MAX_AGE = 7 * 24 * 3600 * 1000;

  // Storage may be unavailable (private mode, blocked, full); writing must go on regardless
  function remove(key) { try { localStorage.removeItem(key); } catch (e) {} }
  function write(key, draft) {
    try { localStorage.setItem(key, JSON.stringify(draft)); return true; } catch (e) { return false; }
  }
  function read(key) {
    try {
      var draft = JSON.parse(localStorage.getItem(key));
      if (draft && Date.now() - draft.saved < MAX_AGE) return draft;
    } catch (e) {}
    remove(key);
    return null;
  }

  // Remove expired drafts of all forms
  try {
    Object.keys(localStorage).forEach(function (k) { if (k.indexOf('draft:') === 0) read(k); });
  } catch (e) {}

  window.Drafts = {
    remove: remove,

    // options: key, form, quill, fields (names of further inputs), notice, discard
    attach: function (o) {
      var fields = (o.fields || [])
        .map(function (name) { return o.form.elements[name]; })
        .filter(function (el) { return el && !el.readOnly; });
      function get(el) { return el.type === 'checkbox' ? el.checked : el.value; }
      function set(el, value) {
        if (el.type === 'checkbox') el.checked = value; else el.value = value;
        el.dispatchEvent(new Event('change', { bubbles: true }));
      }
      var initial = { body: o.quill.getContents(), values: fields.map(get) };
      var restoring = false;

      function isEmpty() {
        var hasImage = o.quill.getContents().ops.some(function (op) { return typeof op.insert === 'object'; });
        var typed = fields.some(function (el) { return el.type === 'text' && el.value.trim(); });
        return !o.quill.getText().trim() && !hasImage && !typed;
      }

      function save() {
        if (restoring) return;
        if (isEmpty()) { remove(o.key); return; }
        var draft = { saved: Date.now(), body: o.quill.getContents(), fields: {} };
        fields.forEach(function (el) { draft.fields[el.name] = get(el); });
        if (write(o.key, draft)) return;
        // Too large, usually because of pasted images: keep at least the text
        draft.body = { ops: draft.body.ops.filter(function (op) { return typeof op.insert === 'string'; }) };
        write(o.key, draft);
      }

      var draft = read(o.key);
      if (draft) {
        restoring = true;
        o.quill.setContents(draft.body);
        fields.forEach(function (el) { if (el.name in draft.fields) set(el, draft.fields[el.name]); });
        restoring = false;
        o.notice.classList.remove('d-none');
      }

      o.quill.on('text-change', save);
      o.form.addEventListener('input', save);
      o.form.addEventListener('change', save);
      o.form.addEventListener('submit', save);
      o.discard.addEventListener('click', function () {
        restoring = true;
        o.quill.setContents(initial.body);
        fields.forEach(function (el, i) { set(el, initial.values[i]); });
        restoring = false;
        remove(o.key);
        o.notice.classList.add('d-none');
      });
    }
  };
})();
