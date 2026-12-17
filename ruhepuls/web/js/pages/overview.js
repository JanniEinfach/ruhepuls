// Is the PC healthy? What is inside? What is worth doing? When was it checked?

import { pulseLine, pulseStep, pulseSummary } from "../charts.js";
import { h, icon } from "../dom.js";
import { ask, run } from "../net.js";
import { badge, button, facts, jobBox, pageHead, riskBadge, section } from "../parts.js";
import { openRows, title } from "../settings-list.js";
import { attempt, status } from "../shell.js";
import { ago, as, t } from "../text.js";

const MOST = 4;
const SYMBOLS = { good: "check", attention: "warn", problem: "stop", unknown: "help" };
const PLACES = { storage: "#/storage", hardware: "#/hardware", graphics: "#/graphics", optimize: "#/optimize", network: "#/network", care: "#/optimize/care" };

let shownPulse = 0; // the line only draws itself in once per measurement

export async function load() {
  const [machine, health, settings, pulses, changes, restore] = await Promise.all([
    ask("profile"),
    ask("health"),
    ask("settings"),
    ask("measurements", { kind: "pulse" }),
    ask("changes"),
    ask("restore"),
  ]);
  return { machine, health, settings, pulse: pulses[0] || null, changes: changes.slice(0, 3), restore };
}

export function draw(data, { refresh }) {
  return [
    pageHead(verdict(data.health), subline(data.health), scanBox(refresh)),
    pulsePanel(data.pulse, refresh),
    data.machine
      ? h(
          "div",
          { class: "overview" },
          h("div", {}, suggestions(data.settings), findings(data.health)),
          h("aside", {}, system(data.machine), activity(data.changes), restoreState(data.restore)),
        )
      : h("p", { class: "lead" }, t("overview.first")),
  ];
}

// ------------------------------------------------------------------ verdict

const amount = (health, state) => health.filter((row) => row.state === state).length;

function verdict(health) {
  if (!health.length) return t("overview.never");
  const problems = amount(health, "problem");
  if (problems) return t("overview.problems", { count: problems });
  const attentions = amount(health, "attention");
  return attentions ? t("overview.attentions", { count: attentions }) : t("overview.calm");
}

function subline(health) {
  if (!status.scanned) return "";
  const calm = health.every((row) => row.state === "good" || row.state === "unknown");
  return `${calm ? `${t("overview.calm_text")} ` : ""}${t("overview.scanned", { when: ago(status.scanned) })}`;
}

const scanBox = (refresh) =>
  jobBox(
    "scan",
    "scan",
    () =>
      button(
        t(status.scanned ? "overview.scan_again" : "overview.scan"),
        () =>
          attempt(async () => {
            await run("scan");
            await refresh();
          }),
        { class: "main" },
      ),
    false,
  );

// ------------------------------------------------------------------ pulse

function pulsePanel(entry, refresh) {
  const result = entry?.result;
  const fresh = Boolean(entry) && entry.id !== shownPulse;
  shownPulse = entry?.id || 0;
  return h(
    "section",
    { class: "pulse", "aria-label": t("overview.pulse") },
    h(
      "div",
      { class: "pulse-head" },
      h("h2", {}, t("overview.pulse")),
      result
        ? [
            figure(t("overview.longest"), as("micro", result.longest_us)),
            figure(t("overview.lost"), `${as("number", result.lost_percent)} %`),
            h("p", { class: "quiet small" }, t("overview.measured", { when: ago(entry.at) })),
          ]
        : h("p", { class: "quiet" }, t("overview.pulse_none")),
    ),
    pulseLine(result, fresh),
    h(
      "div",
      { class: "pulse-foot" },
      result && h("p", { class: "quiet small" }, t("overview.pulse_caption", { ms: pulseStep(result), core: result.core })),
      result && h("span", { class: "out-of-sight" }, pulseSummary(result)),
      jobBox("measure-pulse", "measure", () =>
        button(t(result ? "overview.pulse_again" : "overview.pulse_start"), () =>
          attempt(async () => {
            await run("measure", { what: "pulse" });
            await refresh();
          }),
        ),
      ),
    ),
  );
}

export const figure = (label, value) =>
  h("p", { class: "figure" }, h("strong", { class: "number" }, value), h("span", { class: "quiet small" }, label));

// ------------------------------------------------------------------ suggestions and findings

function suggestions(settings) {
  const wanted = settings.filter((row) => row.level === "recommended");
  const open = openRows(settings).filter((row) => !["startup", "devices"].includes(row.module));
  return section(
    t("overview.suggestions"),
    open.length > 0 && h("a", { href: "#/optimize", class: "small quiet" }, t("overview.suggestions_all")),
    wanted.length
      ? h("ul", { class: "rows" }, wanted.slice(0, MOST).map(suggestion))
      : h("p", { class: "lead" }, t("overview.suggestions_none")),
  );
}

const suggestion = (row) =>
  h(
    "li",
    {},
    h(
      "a",
      { class: "pointer", href: row.module.startsWith("defaults-") ? "#/optimize/leftovers" : "#/optimize/suggestions" },
      h("span", {}, h("strong", {}, title(row)), h("span", { class: "quiet" }, t(`advice.${row.reason}`, row.reason_facts))),
      riskBadge(row.risk),
    ),
  );

function findings(health) {
  const good = health.filter((row) => row.state === "good");
  const rest = health.filter((row) => row.state !== "good");
  return section(
    t("overview.checks"),
    null,
    rest.length > 0 && h("ul", { class: "rows" }, rest.map(finding)),
    good.length > 0 &&
      h("details", { class: "fold-away", open: rest.length === 0 }, h("summary", {}, t("overview.good_ones", { count: good.length })), h("ul", { class: "rows" }, good.map(finding))),
  );
}

export function finding(row) {
  const place = PLACES[row.page];
  return h(
    "li",
    { class: `finding ${row.state}` },
    icon(SYMBOLS[row.state]),
    h(
      "div",
      {},
      h("h3", {}, t(`health.${row.reason}.title`, row.facts), h("span", { class: "out-of-sight" }, ` (${t(`health.state.${row.state}`)})`)),
      h("p", {}, t(`health.${row.reason}.text`, row.facts)),
    ),
    place && row.state !== "good" && h("a", { class: "word", href: place }, t("overview.go")),
  );
}

// ------------------------------------------------------------------ right column

function system(machine) {
  const { cpu, gpu, ram, os, disks, form, virtual: guest } = machine;
  const drive = (disks || []).find((disk) => disk.system);
  return section(
    t("overview.system"),
    h("a", { href: "#/hardware", class: "small quiet" }, t("ui.details")),
    facts([
      [t("hardware.processor"), cpu?.name],
      [t("hardware.graphics"), gpu?.name],
      [t("hardware.memory"), ram && `${as("size", ram.bytes)}${ram.type ? ` ${ram.type}` : ""}`],
      [t("hardware.disks"), drive && `${drive.name}`],
      [t("hardware.windows"), os && `${os.win11 ? "Windows 11" : "Windows 10"} ${os.release || ""}`],
      [t("hardware.form"), t(guest ? "hardware.vm" : `hardware.form_${form}`)],
    ]),
  );
}

function activity(changes) {
  return section(
    t("overview.activity"),
    changes.length > 0 && h("a", { href: "#/history", class: "small quiet" }, t("overview.go")),
    changes.length
      ? h(
          "ul",
          { class: "brief" },
          changes.map((change) =>
            h(
              "li",
              {},
              h("span", {}, title({ text: change.text, facts: change.facts })),
              h("span", { class: "quiet small" }, `${t(`history.${change.status}`)}, ${ago(change.at)}`),
            ),
          ),
        )
      : h("p", { class: "quiet" }, t("overview.activity_none")),
  );
}

function restoreState(restore) {
  const ready = restore.enabled && !restore.blocked && restore.services_ready;
  return section(
    t("overview.restore"),
    null,
    h("p", {}, badge(t(ready ? "ui.on" : "ui.off"), ready ? "ok" : "caution", ready ? "check" : "warn"), " ", h("span", { class: "quiet" }, t(ready ? "overview.restore_on" : "overview.restore_off"))),
    !ready && h("a", { class: "word", href: "#/history" }, t("overview.go")),
  );
}
