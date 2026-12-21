/* Rotate the chevron when the collapse opens/closes */
document.querySelectorAll('[data-bs-toggle="collapse"]').forEach(btn => {
  const target = document.querySelector(btn.dataset.bsTarget);
  if (!target) return;
  target.addEventListener('show.bs.collapse',  () => btn.querySelector('i').classList.replace('bi-chevron-down', 'bi-chevron-up'));
  target.addEventListener('hide.bs.collapse',  () => btn.querySelector('i').classList.replace('bi-chevron-up',   'bi-chevron-down'));
});
