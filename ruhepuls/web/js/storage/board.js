// The drive as a picture: one block per area, as wide as the area is big. And the bars below.

import { h } from "../dom.js";
import { dangerButton, word } from "../parts.js";
import { as, entry, t } from "../text.js";

const LEAST = 0.016; // narrower blocks are put together as "Rest"
const GB = 2 ** 30;

export function drawBoard(state) {
  const system = state.drives.find((row) => row.system) || state.drives[0];
  const numbers = h(
    "p",
    { class: "free" },
    h("strong", { class: "number" }, as("gb", system.free)),
    h("span", {}, t("storage.free_of", { total: system.total })),
  );
  if (!state.areas.length) return h("div", { class: "drive" }, numbers, h("p", { class: "quiet" }, t("storage.measure_first")));
  const blocks = h("div", { class: "blocks" }, areaBlocks(state, system));
  const watcher = new ResizeObserver(() => (blocks.isConnected ? fitLabels(blocks) : watcher.disconnect()));
  requestAnimationFrame(() => watcher.observe(blocks));
  return h("div", { class: "drive" }, numbers, blocks);
}

function areaBlocks(state, system) {
  const least = system.total * LEAST;
  const shown = state.areas.filter((area) => area.size >= least);
  const small = state.areas.filter((area) => area.size < least && area.size > 0);
  const blocks = shown.map((area) => block(t(`storage.area.${area.area}`), area.size, entry(`storage.area_hint.${area.area}`), `#/storage/area=${area.area}`));
  if (small.length) {
    const sum = small.reduce((bytes, area) => bytes + area.size, 0);
    const names = small.map((area) => `${t(`storage.area.${area.area}`)} ${as("size", area.size)}`).join(", ");
    blocks.push(block(t("storage.rest"), sum, names, `#/storage/area=${small.map((area) => area.area).join(",")}`));
  }
  if (state.stash.size > 0) blocks.push(block(t("storage.stash_chip"), state.stash.size, t("storage.stash_note"), "#/storage/log", "stash"));
  blocks.push(h("div", { class: "block empty", css: { flexGrow: String(system.free / GB) } }, h("span", { class: "block-text" }, t("storage.free"))));
  return blocks;
}

const block = (name, bytes, hint, href, look = "") =>
  h(
    "a",
    { class: `block ${look}`, href, title: `${name}, ${as("size", bytes)}: ${hint}`, css: { flexGrow: String(bytes / GB) } },
    h("span", { class: "block-text" }, h("span", {}, name), h("span", { class: "block-size number" }, as("size", bytes))),
  );

/** Labels across, upright or not at all, depending on what fits onto the block. */
function fitLabels(box) {
  for (const part of box.children) {
    part.classList.remove("upright", "thin", "tiny");
    const width = part.clientWidth;
    const widest = Math.max(...[part.firstElementChild, ...part.firstElementChild.children].map((child) => child.scrollWidth));
    if (width >= widest + 4) continue;
    part.classList.add("upright");
    if (width < 42) part.classList.add("thin");
    if (width < 20 || part.firstElementChild.offsetHeight > part.clientHeight) part.classList.add("tiny");
  }
}

// ------------------------------------------------------------------ bars

export const stashBar = (stash, act) => [
  h("p", {}, h("strong", {}, t("storage.stash", { size: stash.size })), " ", t("storage.stash_note")),
  h(
    "div",
    { class: "buttons" },
    h("a", { class: "word", href: "#/storage/log" }, t("storage.stash_view")),
    dangerButton({ label: t("storage.stash_empty"), question: t("storage.stash_really"), run: act.emptyStash }),
  ),
];

export function selectionBar(chosen, act) {
  const rows = [...chosen.values()];
  const size = rows.reduce((sum, row) => sum + row.size, 0);
  return [
    h("strong", {}, t("storage.chosen", { count: rows.length, size })),
    h(
      "div",
      { class: "buttons" },
      word(t("storage.unchoose"), act.clearSelection),
      dangerButton({ label: t("storage.delete_chosen"), question: rows.some((row) => row.careful) ? t("storage.careful_chosen") : "", run: act.removeSelection }),
    ),
  ];
}
