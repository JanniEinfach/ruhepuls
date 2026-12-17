// The list of things that can go, with what happens then.

import { h } from "../dom.js";
import { button, dangerButton, section, word } from "../parts.js";
import { as, own, sizeParts, t } from "../text.js";

const total = (rows) => rows.reduce((sum, row) => sum + (row.size || 0), 0);

export function todoView(list, act) {
  const rows = list.rows.filter((row) => !row.hidden);
  const hidden = list.rows.filter((row) => row.hidden);
  const pick = (verdict) => rows.filter((row) => row.verdict === verdict);
  const [safe, open, stays] = ["free", "ask", "keep"].map(pick);
  const recommended = open.filter((row) => row.recommended);
  const items = (some) => h("ul", { class: "rows" }, some.map((row) => todoRow(row, act)));
  return [
    h("p", { class: "lead" }, t("storage.rules")),
    recommended.length > 1 &&
      h(
        "div",
        { class: "all-in-one" },
        h("p", {}, t("storage.recommended", { size: total(recommended), count: recommended.length })),
        dangerButton({ label: t("storage.all_recommended"), busy: recommended.some((row) => act.isBusy(row.id)), run: () => act.removeAll(recommended) }),
      ),
    safe.some((row) => row.size) && section(t("storage.can_go"), t("storage.can_go_note"), items(safe)),
    open.some((row) => row.size) && section(t("storage.you_decide"), t("storage.together", { size: total(open) }), items(open)),
    list.counting && h("p", { class: "quiet small" }, t("storage.counting")),
    stays.length > 0 && h("details", { class: "fold-away" }, h("summary", {}, `${t("storage.stays")}: ${as("size", total(stays))}`), items(stays)),
    hidden.length > 0 && h("p", { class: "quiet after" }, t("storage.hidden", { count: hidden.length }), " ", word(t("storage.unhide"), () => act.keep(hidden, false))),
  ];
}

function todoRow(row, act) {
  if (!row.size) return null;
  const [number, unit] = sizeParts(row.size);
  return h(
    "li",
    { class: "item", "data-id": row.id },
    h("p", { class: "item-size number" }, number, " ", h("small", {}, unit)),
    h("div", { class: "setting-text" }, h("h3", {}, own(row.title)), row.kind === "steam" ? steamText(row) : itemText(row), row.recommended && h("p", { class: "advice" }, t("storage.would")), places(row)),
    h(
      "div",
      { class: "item-act" },
      mainButton(row, act),
      row.paths.length > 0 &&
        h("div", { class: "buttons" }, word(t("storage.explorer"), () => act.open(row.paths[0]), { focus: `show ${row.id}` }), row.verdict === "ask" && word(t("storage.keep"), () => act.keep([row], true), { focus: `keep ${row.id}` })),
    ),
  );
}

const steamText = (row) => h("p", {}, t(row.played ? "storage.played" : "storage.never_played", { at: row.played }), " ", t("storage.library"));

const itemText = (row) => [
  h("p", {}, own(row.what)),
  row.after && h("p", {}, own(row.after)),
  row.advice && h("p", { class: "advice" }, own(row.advice)),
  row.command && h("code", { class: "command" }, row.command),
];

const places = (row) =>
  row.paths.length > 0 &&
  h("details", {}, h("summary", {}, t("storage.where", { count: row.paths.length })), h("ul", { class: "paths" }, row.paths.map((path) => h("li", {}, path))));

function mainButton(row, act) {
  if (row.verdict === "keep") return null;
  if (row.kind === "gallery") return h("a", { class: "button", href: "#/storage/videos" }, t("storage.gallery"));
  if (row.kind === "steam") return button(t("storage.in_steam"), () => act.uninstallSteam(row.id), { focus: `delete ${row.id}` });
  if (row.action === "windows-apps") return button(t("storage.open_apps"), () => act.openPage("apps"), { focus: `delete ${row.id}` });
  if (row.kind === "info") return null;
  const common = { busy: act.isBusy(row.id), run: () => act.removeItem(row) };
  if (row.kind === "trash") return dangerButton({ label: t("storage.empty_bin"), question: t("storage.really_empty"), ...common });
  const firm = row.final && row.verdict === "ask";
  return dangerButton({ label: t(firm ? "storage.delete_final" : "storage.delete"), question: firm ? t("storage.really") : "", ...common });
}
