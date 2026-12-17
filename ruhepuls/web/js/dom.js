// Builds elements. Text always goes in as text, never as HTML: names of files, programs and
// devices come from outside.

const SVG = "http://www.w3.org/2000/svg";

/** h("p", {class: "x", onclick: f}, "text", child) */
export function h(tag, props = {}, ...children) {
  const element = document.createElement(tag);
  for (const [name, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (name.startsWith("on")) element.addEventListener(name.slice(2), value);
    else if (name === "class") element.className = value;
    else if (name === "css") Object.assign(element.style, value);
    else if (name in element && typeof value !== "string") element[name] = value;
    else element.setAttribute(name, value === true ? "" : value);
  }
  element.append(...content(children));
  return element;
}

const content = (children) =>
  children.flat(Infinity).filter((child) => child !== null && child !== undefined && child !== false && child !== "");

export function svg(tag, props = {}, ...children) {
  const element = document.createElementNS(SVG, tag);
  for (const [name, value] of Object.entries(props)) {
    if (value !== undefined && value !== null && value !== false) element.setAttribute(name, value);
  }
  element.append(...content(children));
  return element;
}

// Drawn on a grid of 24 x 24 with one stroke width
const ICONS = {
  pulse: "M2 13h4l2.5-7 4 13 3-9 1.5 3h5",
  chip: "M7 7h10v10H7z M10 3v4 M14 3v4 M10 17v4 M14 17v4 M3 10h4 M3 14h4 M17 10h4 M17 14h4",
  sliders: "M4 7h9 M17 7h3 M4 17h3 M11 17h9 M15 5v4 M9 15v4",
  screen: "M3 5h18v11H3z M9 20h6 M12 16v4",
  network: "M12 4v5 M12 9H5v5 M12 9h7v5 M3 14h4v5H3z M17 14h4v5h-4z M10 2h4v3h-4z M12 9v5 M10 14h4v5h-4z",
  gauge: "M4 18a9 9 0 1 1 16 0 M12 14l4-5 M12 14h.01",
  drive: "M4 14h16v6H4z M4 14l3-9h10l3 9 M16 17h.01",
  clock: "M12 7v5l3 2 M4 12a8 8 0 1 0 2.5-5.8 M4 4v4h4",
  cog: "M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z M12 3v3 M12 18v3 M3 12h3 M18 12h3 M5.6 5.6l2.1 2.1 M16.3 16.3l2.1 2.1 M5.6 18.4l2.1-2.1 M16.3 7.7l2.1-2.1",
  fold: "M15 6l-6 6 6 6",
  check: "M5 12.5l4.5 4.5L19 7.5",
  shield: "M12 3l7 3v5c0 5-3 8-7 10-4-2-7-5-7-10V6z M9 12l2.2 2.2L15.5 10",
  warn: "M12 4l9 16H3z M12 10v4 M12 17h.01",
  stop: "M8 3h8l5 5v8l-5 5H8l-5-5V8z M12 8v5 M12 16h.01",
  info: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z M12 11v5 M12 8h.01",
  help: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z M9.8 9.5a2.3 2.3 0 1 1 3.4 2c-.8.5-1.2 1-1.2 1.9 M12 16.5h.01",
  restart: "M19 5v5h-5 M19 10a7.5 7.5 0 1 0 1 4",
  key: "M15 4a5 5 0 1 0 0 10 5 5 0 0 0 0-10z M11.5 12.5L4 20 M7 17l2 2",
  eye: "M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z M12 9.5a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5z",
  out: "M14 4h6v6 M20 4l-9 9 M18 14v6H4V6h6",
  close: "M6 6l12 12 M18 6L6 18",
};

export function icon(name) {
  return svg("svg", { class: "icon", viewBox: "0 0 24 24", "aria-hidden": "true" }, svg("path", { d: ICONS[name] }));
}

/** Puts new children into an element and keeps the keyboard focus on the same control. */
export function fill(box, ...children) {
  const focused = box.contains(document.activeElement) ? document.activeElement.dataset.focus : "";
  box.replaceChildren(...content(children));
  if (focused) box.querySelector(`[data-focus="${CSS.escape(focused)}"]`)?.focus({ preventScroll: true });
}
