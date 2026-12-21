// Runs in <head>, before the page is drawn, so that a dark theme does not flash up light first.
document.documentElement.setAttribute('data-bs-theme', localStorage.getItem('theme') || 'light');
