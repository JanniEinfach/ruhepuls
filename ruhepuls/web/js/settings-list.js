// Rows of the catalogue, used by several pages, with a common selection.

import { openReview } from "./dialogs.js";
import { h } from "./dom.js";
import { badge, button, openLink, riskBadge, word } from "./parts.js";
import { drawBar } from "./shell.js";
import { t } from "./text.js";

const chosen = new Map(); // id -> row
const unfolded = new Set(); // which details are open, so that a redraw does not close them

export const title = (row) => t(`settings.${row.text}.title`, row.facts);
export const openRows = (rows) => rows.filter((row) => row.level === "recommended" || row.level === "optional");

export function clearSelection(refresh) {
  chosen.clear();
  drawSelection(refresh);
  refresh();
}

/** Forgets selected rows that are no longer offered, and draws the bar. */
export function keepSelection(rows, refresh) {
  const offered = new Map(rows.map((row) => [row.id, row]));
  for (const id of chosen.keys()) {
    if (offered.has(id)) chosen.set(id, offered.get(id));
    else chosen.delete(id);
  }
  drawSelection(refresh);
}

export function chooseAll(rows, refresh) {
  for (const row of rows) chosen.set(row.id, row);
  drawSelection(refresh);
  refresh();
}

function drawSelection(refresh) {
  if (!chosen.size) return drawBar("");
  return drawBar(
    t("optimize.review"),
    h("strong", {}, t("optimize.selected", { count: chosen.size })),
    h(
      "div",
      { class: "buttons" },
      word(t("optimize.clear"), () => clearSelection(refresh)),
      button(t("optimize.review"), () => openReview([...chosen.values()], refresh), { class: "main" }),
    ),
  );
}

const isProgram = (row) => row.module === "startup";
const isLeftover = (row) => row.module.startsWith("defaults-");
const why = (row) => (row.reason ? t(`advice.${row.reason}`, row.reason_facts) : "");
const what = (row) => t(`settings.${row.text}.what`, row.facts);

export function settingRow(row, refresh) {
  const name = title(row);
  return h(
    "li",
    { class: "setting", "data-id": row.id },
    h("input", {
      type: "checkbox",
      checked: chosen.has(row.id),
      "aria-label": t("optimize.select", { name }),
      "data-focus": `choose ${row.id}`,
      onchange: (event) => {
        if (event.target.checked) chosen.set(row.id, row);
        else chosen.delete(row.id);
        drawSelection(refresh);
      },
    }),
    h(
      "div",
      { class: "setting-text" },
      h("h3", {}, name),
      isProgram(row) && h("p", { class: "place-text" }, row.facts.command),
      isLeftover(row) ? h("p", {}, what(row)) : why(row) && h("p", {}, why(row)),
      badges(row),
      !isProgram(row) && more(row),
    ),
    h("div", { class: "buttons" }, button(actionLabel(row), () => openReview([row], refresh), { focus: `review ${row.id}`, "aria-label": `${actionLabel(row)}: ${name}` })),
  );
}

function actionLabel(row) {
  if (row.text === "startup-off") return t("optimize.switch_off");
  if (row.text === "startup-on") return t("optimize.switch_on");
  return t("optimize.look");
}

function badges(row) {
  return h(
    "div",
    { class: "badges" },
    row.level === "recommended" && badge(t("level.recommended"), "accent", "check"),
    !isProgram(row) && riskBadge(row.risk),
    row.restart !== "none" && badge(t(`restart.${row.restart}`), "", "restart"),
    row.admin && badge(t("optimize.needs_admin"), "", "key"),
  );
}

function more(row) {
  const key = `settings.${row.text}`;
  return h(
    "details",
    {
      open: unfolded.has(row.id),
      ontoggle: (event) => (event.target.open ? unfolded.add(row.id) : unfolded.delete(row.id)),
    },
    h("summary", {}, t("ui.details")),
    h(
      "dl",
      { class: "setting-more" },
      isLeftover(row)
        ? h("div", {}, h("dt", {}, t("optimize.why")), h("dd", {}, why(row)))
        : h("div", {}, h("dt", {}, t("optimize.what")), h("dd", {}, what(row))),
      h("div", {}, h("dt", {}, t("optimize.trade")), h("dd", {}, t(`${key}.trade`, row.facts))),
      row.sources.length > 0 && h("div", {}, h("dt", {}, t("ui.sources")), h("dd", { class: "links" }, row.sources.map(openLink))),
    ),
  );
}
