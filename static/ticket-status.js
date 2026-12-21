// Status page of a ticket. Data: PAGE_DATA.placeholder, draftKey, and ai (address of the
// writing assistant, or null). attachTicketEdit comes from ticket-edit.js.
attachTicketEdit([['bold', 'italic', 'underline'], [{ 'list': 'ordered' }, { 'list': 'bullet' }],
                  ['link', 'blockquote', 'code-block'], ['clean']]);
// Quill only exists on open/in-progress tickets
var replyQuill = null;
if (document.getElementById('quill-reply')) {
  replyQuill = new Quill('#quill-reply', {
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

  document.getElementById('replyForm').addEventListener('submit', function (e) {
    if (replyQuill.getText().trim().length === 0) {
      e.preventDefault();
      replyQuill.root.classList.add('is-invalid');
      return;
    }
    document.getElementById('replyBody').value = replyQuill.root.innerHTML;
  });

  replyQuill.on('text-change', function () {
    replyQuill.root.classList.remove('is-invalid');
  });

  if (PAGE_DATA.ai) aiReplyAssistant(replyQuill, PAGE_DATA.ai);

  Drafts.attach({
    key: PAGE_DATA.draftKey, quill: replyQuill,
    form: document.getElementById('replyForm'),
    notice: document.getElementById('draftNotice'), discard: document.getElementById('draftDiscard')
  });
}

// Star rating widget
(function () {
  var stars = document.querySelectorAll('.star-btn');
  var ratingInput = document.getElementById('csatRating');
  var submitBtn = document.getElementById('csatSubmit');
  if (!stars.length) return;

  function highlight(upTo, permanent) {
    stars.forEach(function (s, i) {
      s.querySelector('i').className = i <= upTo
        ? 'bi bi-star-fill fs-2 text-warning'
        : 'bi bi-star fs-2 text-warning';
    });
  }

  var selected = -1;
  stars.forEach(function (star, idx) {
    star.addEventListener('mouseenter', function () { highlight(idx); });
    star.addEventListener('click', function () {
      selected = idx;
      ratingInput.value = idx + 1;
      highlight(idx);
      submitBtn.disabled = false;
    });
  });
  document.getElementById('starWidget').addEventListener('mouseleave', function () {
    highlight(selected);
  });
})();
