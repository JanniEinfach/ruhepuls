// Suggestions, leftovers of tweak tools, startup programs, devices, care and the knowledge cards.

import { h, icon } from "../dom.js";
import { ask, run, send } from "../net.js";
import { button, emptyState, jobBox, message, openLink, pageHead, pick, riskBadge, section, tabs, word } from "../parts.js";
import { chooseAll, keepSelection, openRows, settingRow, title } from "../settings-list.js";
import { attempt, status } from "../shell.js";
import { entry, t } from "../text.js";

const RISKS = ["safe", "advanced"];
const CARE = ["check", "repair", "cleanup"];
let filter = { risk: "", module: "" };
let careResult = {}; // what -> last answer

const PARTS = {
  suggestions: (row) => !row.module.startsWith("defaults-") && !["startup", "devices"].includes(row.module),
  leftovers: (row) => row.module.startsWith("defaults-"),
  startup: (row) => row.module === "startup",
  devices: (row) => row.module === "devices",
};

export const load = () => ask("settings");

export function draw(settings, { part, refresh }) {
  const open = part || "suggestions";
  const count = (name) => openRows(settings.filter(PARTS[name])).length;
  keepSelection(settings, refresh);
  return [
    pageHead(t("optimize.title"), ""),
    tabs("optimize", open, [
      ["suggestions", t("optimize.tab_suggestions"), count("suggestions")],
      ["leftovers", t("optimize.tab_leftovers"), count("leftovers")],
      ["startup", t("optimize.tab_startup"), 0],
      ["devices", t("optimize.tab_devices"), 0],
      ["care", t("optimize.tab_care"), 0],
      ["knowledge", t("optimize.tab_knowledge"), 0],
    ]),
    (VIEWS[open] || VIEWS.suggestions)(settings, refresh),
  ];
}

const VIEWS = {
  suggestions: (settings, refresh) =>
    settings.length ? suggestions(settings.filter(PARTS.suggestions), refresh) : emptyState(t("optimize.not_scanned"), scanLink()),
  leftovers: (settings, refresh) => grouped(settings.filter(PARTS.leftovers), t("optimize.leftovers_intro"), t("optimize.leftovers_none"), refresh),
  startup: (settings, refresh) => startup(settings.filter(PARTS.startup), refresh),
  devices: (settings, refresh) => list(settings.filter(PARTS.devices), t("optimize.devices_intro"), t("optimize.devices_none"), refresh),
  care,
  knowledge,
};

const scanLink = () => h("a", { class: "button main", href: "#/overview" }, t("overview.scan"));

// ------------------------------------------------------------------ lists

function suggestions(rows, refresh) {
  const open = openRows(rows);
  const done = rows.filter((row) => row.level === "ok");
  const other = rows.filter((row) => row.level === "unsupported");
  const modules = [...new Set(open.map((row) => row.module))];
  const shown = open
    .filter((row) => (!filter.risk || row.risk === filter.risk) && (!filter.module || row.module === filter.module))
    .sort((first, second) => (second.level === "recommended") - (first.level === "recommended"));
  const easy = open.filter((row) => row.level === "recommended" && row.risk === "safe");
  const choose = (change) => {
    filter = { ...filter, ...change };
    refresh();
  };
  return [
    h("p", { class: "lead" }, t("optimize.goal", { goal: t(`goal.${status.config.goal}`) }), " ", h("a", { href: "#/settings" }, t("optimize.goal_change"))),
    open.length > 0 &&
      h(
        "div",
        { class: "tools" },
        pick(t("optimize.filter_risk"), filter.risk, [["", t("ui.all")], ...RISKS.map((risk) => [risk, t(`risk.${risk}`)])], (risk) => choose({ risk })),
        pick(t("optimize.filter_module"), filter.module, [["", t("ui.all")], ...modules.map((name) => [name, t(`module.${name}`)])], (module) => choose({ module })),
        easy.length > 1 && word(t("optimize.select_safe"), () => chooseAll(easy, refresh)),
      ),
    shown.length ? h("ul", { class: "rows" }, shown.map((row) => settingRow(row, refresh))) : emptyState(t("optimize.nothing")),
    done.length + other.length > 0 &&
      h(
        "details",
        { class: "fold-away" },
        h("summary", {}, t("optimize.already", { count: done.length })),
        h("ul", { class: "rows" }, [...done, ...other].map(calmRow)),
      ),
  ];
}

/** Settings that are already fine, or that this PC does not offer. Nothing to click. */
const calmRow = (row) =>
  h(
    "li",
    { class: `finding ${row.level === "ok" ? "good" : "unknown"}` },
    icon(row.level === "ok" ? "check" : "help"),
    h("div", {}, h("h3", {}, title(row)), h("p", {}, t(`settings.${row.text}.what`, row.facts), " ", row.reason !== "already" && t(`advice.${row.reason}`, row.reason_facts))),
  );

function grouped(rows, intro, none, refresh) {
  if (!rows.length) return emptyState(none);
  const modules = [...new Set(rows.map((row) => row.module))];
  return [
    h("p", { class: "lead" }, intro),
    modules.map((module) => section(t(`module.${module}`), null, h("ul", { class: "rows" }, rows.filter((row) => row.module === module).map((row) => settingRow(row, refresh))))),
  ];
}

function list(rows, intro, none, refresh) {
  if (!rows.length) return emptyState(none);
  return [h("p", { class: "lead" }, intro), h("ul", { class: "rows" }, rows.map((row) => settingRow(row, refresh)))];
}

function startup(rows, refresh) {
  if (!rows.length) return emptyState(t("optimize.startup_none"));
  const on = rows.filter((row) => row.text === "startup-off");
  const off = rows.filter((row) => row.text === "startup-on");
  const part = (name, some) => some.length > 0 && section(t(name, { count: some.length }), null, h("ul", { class: "rows" }, some.map((row) => settingRow(row, refresh))));
  return [h("p", { class: "lead" }, t("optimize.startup_intro")), part("optimize.startup_on", on), part("optimize.startup_off", off)];
}

// ------------------------------------------------------------------ care

function care(_settings, refresh) {
  return [
    h("p", { class: "lead" }, t("care.intro")),
    h("ul", { class: "rows" }, CARE.map((what) => careRow(what, refresh))),
    h("p", { class: "lead" }, t("care.updates"), " ", word(t("care.open_updates"), () => attempt(() => send("open", { page: "updates" })))),
    h("p", { class: "lead" }, t("care.storage"), " ", word(t("care.open_storage"), () => attempt(() => send("open", { page: "storage" })))),
  ];
}

function careRow(what, refresh) {
  const result = careResult[what];
  const start = () =>
    attempt(async () => {
      const answer = await run("maintain", { what });
      if (answer) careResult = { ...careResult, [what]: answer };
      await refresh();
    });
  return h(
    "li",
    { class: "setting plain" },
    h(
      "div",
      { class: "setting-text" },
      h("h3", {}, t(`care.${what}`)),
      h("p", {}, t(`care.${what}_text`)),
      result && message(["clean", "repaired"].includes(result.verdict) ? "ok" : "caution", h("p", {}, t(`care.${result.verdict}`)), output(result.lines)),
    ),
    jobBox("maintain", "change", () => button(t("care.start"), start, { focus: `care ${what}`, "aria-label": `${t("care.start")}: ${t(`care.${what}`)}` })),
  );
}

const output = (lines) =>
  lines.length > 0 && h("details", {}, h("summary", { class: "small" }, t("care.output")), h("pre", { class: "output" }, lines.join("\n")));

// ------------------------------------------------------------------ knowledge

function knowledge() {
  return [
    h("p", { class: "lead" }, t("knowledge.intro")),
    h("ul", { class: "rows" }, entry("knowledge.cards").map(card)),
  ];
}

function chevron() {
  const mark = icon("fold");
  mark.classList.add("chevron");
  return mark;
}

function card(text) {
  const part = (name, value) => value && h("div", {}, h("dt", {}, t(`knowledge.${name}`)), h("dd", {}, value));
  return h(
    "li",
    { class: "card-row" },
    h(
      "details",
      {},
      h("summary", {}, chevron(), h("h3", {}, text.title), riskBadge(text.risk)),
      h(
        "dl",
        { class: "setting-more" },
        part("claim", text.claim),
        part("truth", text.truth),
        part("instead", text.instead),
        h("div", {}, h("dt", {}, t("ui.sources")), h("dd", { class: "links" }, text.links.map(openLink))),
      ),
    ),
  );
}
