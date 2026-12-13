(() => {
  const root = document.querySelector('.sb-matrix');
  if (!root) return;
  const form = root.querySelector('form');
  const boxes = [...form.querySelectorAll('input')];
  const select = form.querySelector('select');
  const sections = [...root.querySelectorAll('[data-topic]')];
  function render() {
    const count = boxes.filter(box => box.checked).length;
    boxes.forEach(box => { box.disabled = count === 1 && box.checked; });
    root.querySelectorAll('[data-book]').forEach(cell => {
      cell.hidden = !boxes[Number(cell.dataset.book)].checked;
    });
    sections.forEach(section => {
      section.hidden = select.value !== '' && section.dataset.topic !== select.value;
    });
    root.style.setProperty('--columns', Math.min(count, count === 4 ? 2 : 3));
    form.querySelector('output').textContent = count === 1
      ? 'Choose another book to compare'
      : count + ' books · ' + (select.value ? '1 topic' : sections.length + ' topics');
  }
  form.addEventListener('change', render);
  form.addEventListener('reset', () => requestAnimationFrame(render));
  form.addEventListener('submit', event => event.preventDefault());
  form.hidden = false;
  render();
})();
