(() => {
  "use strict";

  const form = document.querySelector("[data-appearance-form]");
  if (!form) return;

  const root = document.documentElement;
  const customColors = form.querySelector("[data-custom-colors]");
  const bindings = {
    color_theme: "colorTheme",
    content_width: "contentWidth",
    interface_density: "interfaceDensity",
    corner_style: "cornerStyle",
    type_scale: "typeScale",
    surface_style: "surfaceStyle",
    kiosk_layout: "kioskLayout",
  };
  const customProperties = [
    "--primary",
    "--primary-hover",
    "--focus",
    "--site-link",
    "--accent",
    "--header",
    "--header-border",
    "--header-hover",
    "--kiosk-focus",
  ];

  function shade(color, factor) {
    const channels = color
      .slice(1)
      .match(/.{2}/g)
      .map((value) => Math.max(0, Math.min(Math.round(parseInt(value, 16) * factor), 255)));
    return `#${channels.map((value) => value.toString(16).padStart(2, "0")).join("")}`;
  }

  function updateColorOutput(fieldName) {
    const output = form.querySelector(`[data-color-output="${fieldName}"]`);
    if (output) output.value = form.elements[fieldName].value;
  }

  function preview() {
    Object.entries(bindings).forEach(([fieldName, dataName]) => {
      root.dataset[dataName] = form.elements[fieldName].value;
    });

    const isCustom = form.elements.color_theme.value === "custom";
    customColors.hidden = !isCustom;
    customProperties.forEach((property) => root.style.removeProperty(property));

    ["primary_color", "accent_color", "header_color"].forEach(updateColorOutput);
    if (!isCustom) return;

    const primary = form.elements.primary_color.value;
    const accent = form.elements.accent_color.value;
    const header = form.elements.header_color.value;
    const values = {
      "--primary": primary,
      "--primary-hover": shade(primary, 0.78),
      "--focus": primary,
      "--site-link": primary,
      "--accent": accent,
      "--header": header,
      "--header-border": shade(header, 1.55),
      "--header-hover": shade(header, 1.35),
      "--kiosk-focus": primary,
    };
    Object.entries(values).forEach(([property, value]) => {
      root.style.setProperty(property, value);
    });
  }

  form.addEventListener("input", preview);
  form.addEventListener("change", preview);
})();
