// Preselects the project which belongs to the domain of a typed address. It only
// suggests: an own choice is never changed.
function suggestProject(input, select, domains, known) {
  if (!input || !select) return;
  let suggested = false;
  const chosen = () => Array.from(select.options).filter(o => o.selected && o.value);
  select.addEventListener('change', () => { suggested = false; });
  input.addEventListener('input', () => {
    if (suggested) { chosen().forEach(o => { o.selected = false; }); if (!select.multiple) select.value = ''; }
    else if (chosen().length) return;
    const address = input.value.trim().toLowerCase();
    const id = (known && known(address)) || domains[address.split('@')[1]];
    const option = id && Array.from(select.options).find(o => o.value === String(id));
    if (option) option.selected = true;
    suggested = !!option;
  });
}
