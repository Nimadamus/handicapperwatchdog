(() => {
  const comparator = document.getElementById('community-compare');
  if (!comparator) return;
  const select = comparator.querySelector('select');
  const topics = comparator.querySelectorAll('.community-topic');
  function renderTopic() {
    topics.forEach((topic, index) => { topic.hidden = index !== select.selectedIndex; });
  }
  select.addEventListener('change', renderTopic);
  select.closest('label').hidden = false;
  renderTopic();
  // Deep links may target a citation or finding below the article heading.
  function navigate() {
    const target = document.getElementById(location.hash.slice(1));
    const community = target?.closest('#communities');
    const active = target?.closest('.community-review');
    const directory = document.getElementById('pick-services');
    directory.hidden = Boolean(community);
    document.getElementById('communities').hidden = !community;
    document.querySelectorAll('.community-review').forEach(article => {
      article.hidden = article !== active;
    });
    if (community) {
      const top = document.querySelector('.top');
      const offset = top ? top.offsetHeight + 16 : 16;
      window.scrollTo({top: target.getBoundingClientRect().top + window.scrollY - offset, behavior: 'instant'});
      target.tabIndex = -1;
      target.focus({preventScroll:true});
    } else if (target === directory || !location.hash) {
      window.scrollTo({top:0,behavior:'instant'});
    }
  }
  window.addEventListener('hashchange', navigate);
  navigate();
})();
