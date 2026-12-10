// Paragraphs are shown without a gap (as typed). Pasted ones from web pages or
// documents had one from their layout, so it is kept as an empty line.
(function () {
  const Clipboard = Quill.import('modules/clipboard');
  const filled = p => p && p.tagName === 'P' && p.textContent.trim() !== '';

  Quill.register('modules/clipboard', class extends Clipboard {
    onPaste(range, { text, html }) {
      if (html) {
        const doc = new DOMParser().parseFromString(html, 'text/html');
        let changed = false;
        doc.querySelectorAll('p').forEach(p => {
          // Not for Word and Outlook: they bring their empty lines along. Not for
          // bare paragraphs: that is what the editor itself puts on the clipboard.
          if (/\bMso/.test(p.className) || !p.hasAttribute('style')) return;
          if (!filled(p) || !filled(p.nextElementSibling)) return;
          const gap = doc.createElement('p');
          gap.append(doc.createElement('br'));
          p.after(gap);
          changed = true;
        });
        if (changed) html = doc.body.innerHTML;
      }
      super.onPaste(range, { text, html });
    }
  }, true);
})();
