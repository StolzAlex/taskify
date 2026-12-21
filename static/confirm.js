// Styled dialog instead of the browser's: resolves true only on "Confirm".
// May only be called once Bootstrap has been loaded.
// A form with data-offer-mail also asks whether the submitter is to get a mail;
// "1" ticks the box beforehand.
function askConfirm(message, form) {
  const el = document.getElementById('listConfirm');
  const modal = bootstrap.Modal.getOrCreateInstance(el);
  return new Promise(resolve => {
    let answer = false;
    const ok = document.getElementById('listConfirmOk');
    document.getElementById('listConfirmText').textContent = message;
    const offer = !!form && 'offerMail' in form.dataset;
    const box = document.getElementById('listConfirmMailBox');
    box.checked = offer && form.dataset.offerMail === '1';
    document.getElementById('listConfirmMail').classList.toggle('d-none', !offer);
    const onOk = () => { answer = true; modal.hide(); };
    ok.addEventListener('click', onOk);
    el.addEventListener('hidden.bs.modal', () => {
      ok.removeEventListener('click', onOk);
      if (answer && offer) {
        form.append(Object.assign(document.createElement('input'),
                                  { type: 'hidden', name: 'notify_submitter', value: box.checked ? '1' : '0' }));
      }
      resolve(answer);
    }, { once: true });
    modal.show();
  });
}
