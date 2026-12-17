// Content of a folder or of an area, and the large files.

import { share } from "../charts.js";
import { h } from "../dom.js";
import { button, dangerButton, emptyState, pick, word } from "../parts.js";
import { as, own, t } from "../text.js";

const KINDS = ["videos", "archives", "programs", "ai", "music"];
const AGES = ["0", "90", "180", "365"];
const link = (path) => `#/storage/folder=${encodeURIComponent(path)}`;

export function folderView(folder, state, act) {
  const largest = Math.max(1, ...folder.rows.map((row) => row.size));
  return [
    h(
      "div",
      { class: "place" },
      h("ol", { class: "crumbs" }, crumbs(folder.path)),
      state.drives.length > 1 && h("p", { class: "quiet small" }, state.drives.map((row) => [h("a", { href: link(row.drive) }, row.drive), " "])),
      h("p", { class: "quiet" }, folder.measured ? t("storage.files_in", { size: folder.size, count: folder.files }) : t("storage.unmeasured")),
      folder.hint && h("p", {}, own(folder.hint)),
    ),
    folder.rows.length ? h("ul", { class: "files" }, folder.rows.map((row) => placeRow(row, largest, act))) : emptyState(t("storage.empty")),
    folder.hidden > 0 && h("p", { class: "quiet after" }, t("storage.more_rows", { count: folder.hidden })),
  ];
}

export function areaView(area, act) {
  const largest = Math.max(1, ...area.rows.map((row) => row.size));
  const names = area.areas.map((name) => t(`storage.area.${name}`)).join(", ");
  return [
    h(
      "div",
      { class: "place" },
      h("h2", {}, `${names}: ${as("size", area.size)}`),
      h("p", { class: "quiet" }, area.areas.map((name) => t(`storage.area_hint.${name}`)).join(" ")),
    ),
    h("ul", { class: "files" }, area.rows.map((row) => placeRow(row, largest, act))),
    area.small > 0 && h("p", { class: "quiet after" }, t("storage.small_parts", { size: area.small })),
    area.areas.includes("windows") && area.invisible > 0 && h("p", { class: "quiet after" }, t("storage.invisible", { size: area.invisible })),
  ];
}

function crumbs(path) {
  const parts = path.split("\\").filter(Boolean);
  return parts.map((part, index) => {
    const full = index ? parts.slice(0, index + 1).join("\\") : `${part}\\`;
    const last = index === parts.length - 1;
    return h("li", {}, last ? h("span", { "aria-current": "page" }, part) : h("a", { href: link(full) }, part));
  });
}

const reason = (row) => (row.reason ? t(`guard.${row.reason}`, { program: "" }) : "");

function placeRow(row, largest, act) {
  const note = own(row.hint) || (row.careful ? reason(row) : "");
  return h(
    "li",
    { "data-path": row.path },
    h("div", { class: "file-name" }, row.folder ? h("a", { href: link(row.path) }, row.name) : h("span", {}, row.name), row.place && h("small", {}, row.place), note && h("small", {}, note), share(row.size / largest)),
    h("p", { class: "number" }, as("size", row.size)),
    h("p", { class: "quiet small", title: t("storage.changed") }, row.changed > 0 ? as("day", row.changed) : ""),
    h(
      "div",
      { class: "buttons file-act" },
      word(t("ui.show"), () => act.open(row.path), { focus: `show ${row.path}`, "aria-label": `${t("storage.explorer")}: ${row.name}` }),
      row.steam && button(t("storage.in_steam"), () => act.uninstallSteam(row.steam), { focus: `steam ${row.path}` }),
      !row.steam && row.allowed && dangerButton({ label: t("storage.delete"), question: row.careful ? t("storage.anyway") : "", busy: act.isBusy(row.path), run: () => act.removePath(row) }),
      !row.allowed && !row.steam && h("span", { class: "quiet small" }, reason(row)),
    ),
  );
}

// ------------------------------------------------------------------ large files

export function filesView(files, state, filter, act) {
  const change = (part) => act.filterFiles({ ...filter, ...part });
  return [
    h(
      "div",
      { class: "tools" },
      state.drives.length > 1 && pick(t("storage.drive"), filter.drive || state.drives.find((row) => row.system)?.drive, state.drives.map((row) => [row.drive, row.drive]), (drive) => change({ drive })),
      pick(t("storage.kind"), filter.kind, [["", t("ui.all")], ...KINDS.map((kind) => [kind, t(`storage.kind_${kind}`)])], (kind) => change({ kind })),
      pick(t("storage.age"), filter.days, AGES.map((days) => [days, t(`storage.age_${days}`)]), (days) => change({ days })),
      h("label", {}, t("storage.search"), h("input", { type: "search", value: filter.text, placeholder: t("storage.search_hint"), "data-focus": "search", onchange: (event) => change({ text: event.target.value }) })),
      h("label", {}, h("input", { type: "checkbox", checked: filter.locked === "1", "data-focus": "locked", onchange: (event) => change({ locked: event.target.checked ? "1" : "" }) }), t("storage.locked")),
    ),
    files.rows.length
      ? [h("p", { class: "quiet" }, t("storage.files_count", { count: files.count, size: files.size })), h("ul", { class: "files ticked" }, files.rows.map((row) => fileRow(row, act)))]
      : emptyState(t("storage.files_none")),
    files.count > files.rows.length && h("p", { class: "quiet after" }, t("storage.files_more", { count: files.rows.length })),
  ];
}

function fileRow(row, act) {
  const line = h("li", { "data-path": row.path, class: act.isChosen(row.path) ? "chosen" : "" });
  const note = own(row.hint) || (row.careful || !row.allowed ? reason(row) : "");
  line.append(
    h("input", {
      type: "checkbox",
      disabled: !row.allowed,
      checked: act.isChosen(row.path),
      "aria-label": t("optimize.select", { name: row.name }),
      onchange: (event) => {
        act.select(row, event.target.checked);
        line.classList.toggle("chosen", event.target.checked);
      },
    }),
    h("div", { class: "file-name" }, h("span", {}, row.name), h("small", {}, row.path.slice(0, -row.name.length - 1)), note && h("small", {}, note)),
    h("p", { class: "number" }, as("size", row.size)),
    h("p", { class: "quiet small", title: t("storage.changed") }, as("day", row.changed)),
    h("div", { class: "buttons file-act" }, word(t("ui.show"), () => act.open(row.path), { "aria-label": `${t("storage.explorer")}: ${row.name}` })),
  );
  return line;
}

export const partsList = (parts) => h("ul", { class: "paths" }, parts.map((part) => h("li", {}, `${as("size", part.size)}  ${part.path}`)));
