(function () {
  const savedTheme = localStorage.getItem("smarthire-theme") || "light";
  if (savedTheme === "dark") {
    document.documentElement.setAttribute("data-theme", "dark");
  }

  window.toggleTheme = function () {
    const current = document.documentElement.getAttribute("data-theme");
    const next = current === "dark" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);
    localStorage.setItem("smarthire-theme", next);

    const btn = document.getElementById("theme-toggle-btn");
    if (btn) {
      btn.textContent = next === "dark" ? "Light Mode" : "Dark Mode";
    }
  };

  document.addEventListener("DOMContentLoaded", function () {
    const btn = document.getElementById("theme-toggle-btn");
    if (btn) {
      const isDark = document.documentElement.getAttribute("data-theme") === "dark";
      btn.textContent = isDark ? "Light Mode" : "Dark Mode";
    }
  });
})();