try {
  var t = localStorage.getItem("openrag.theme");
  if (t === "light" || t === "dark") document.documentElement.dataset.theme = t;
} catch { /* storage blocked: follow the system */ }
