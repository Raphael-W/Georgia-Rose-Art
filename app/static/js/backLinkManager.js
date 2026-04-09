document.addEventListener('DOMContentLoaded', () => {
  document.querySelectorAll(".backLink").forEach(link => {
    link.addEventListener('click', (e) => {
      if ((document.referrer === link.href) && link.classList.contains('backLink')) {
        e.preventDefault();
        history.back();
      }
    });
  });
});