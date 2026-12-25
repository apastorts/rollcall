// Runs before the page draws, so a saved theme never flashes.
try {
  const saved = localStorage.getItem("rollcall-theme");
  if (saved) document.documentElement.dataset.theme = saved;
} catch (e) { /* storage is off: follow the system */ }
