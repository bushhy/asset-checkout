(() => {
  "use strict";

  const form = document.querySelector("[data-appearance-form]");
  if (!form) return;

  const bindings = {
    color_theme: "colorTheme",
    content_width: "contentWidth",
    interface_density: "interfaceDensity",
  };

  function preview() {
    Object.entries(bindings).forEach(([fieldName, dataName]) => {
      document.documentElement.dataset[dataName] = form.elements[fieldName].value;
    });
  }

  form.addEventListener("change", preview);
})();
