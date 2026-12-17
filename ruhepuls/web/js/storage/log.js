// Every deletion, and the way back for what is still in the holding area.

import { h } from "../dom.js";
import { button, emptyState, section } from "../parts.js";
import { as, t } from "../text.js";

export function logView(entries, act) {
  if (!entries.length) return emptyState(t("storage.log_none"));
  const gone = entries.filter((entry) => entry.state === "deleted").reduce((sum, entry) => sum + entry.size, 0);
  return section(t("storage.log_title", { size: gone }), t("storage.log_note"), h("ul", { class: "files" }, entries.map((entry) => logRow(entry, act))));
}

function logRow(entry, act) {
  const places = entry.path.split(" · ");
  return h(
    "li",
    { "data-id": String(entry.id) },
    h(
      "div",
      { class: "file-name" },
      h("span", {}, entry.title),
      h("small", {}, t(`storage.state_${entry.state}`), entry.left_over > 0 && `. ${t("storage.left", { count: entry.left_over })}`),
      h(
        "details",
        { ontoggle: (event) => entry.parts > 0 && event.target.open && act.loadParts(entry, event.target) },
        h("summary", {}, entry.parts > 0 ? t("storage.parts", { count: entry.parts }) : t("storage.what_was")),
        entry.reason && h("p", { class: "quiet" }, entry.reason),
        h("ul", { class: "paths" }, places.map((place) => h("li", {}, place))),
      ),
    ),
    h("p", { class: "number" }, as("size", entry.size)),
    h("p", { class: "quiet small" }, `${as("day", entry.at)}, ${as("clock", entry.at)}`),
    h(
      "div",
      { class: "buttons file-act" },
      entry.state === "stashed" && button(t("storage.bring_back"), () => act.bringBack([entry]), { focus: `back ${entry.id}`, "aria-label": `${t("storage.bring_back")}: ${entry.title}` }),
    ),
  );
}
