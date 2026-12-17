// Network cards, the way to the router and to the internet, and the delay on a full line.

import { pingStrip } from "../charts.js";
import { h } from "../dom.js";
import { ask, run, send } from "../net.js";
import { badge, button, facts, jobBox, message, pageHead, section, word } from "../parts.js";
import { keepSelection, openRows, settingRow } from "../settings-list.js";
import { attempt } from "../shell.js";
import { ago, as, t } from "../text.js";

const MODULES = ["network", "defaults-network"];
const SLOW_ROUTER_MS = 5;
const SHAKY_MS = 3;
const FULL_LINE_MS = 30;
let host = "";

export async function load() {
  const [machine, settings, tests, loads] = await Promise.all([
    ask("profile"),
    ask("settings"),
    ask("measurements", { kind: "network" }),
    ask("measurements", { kind: "load" }),
  ]);
  return { machine, settings, test: tests[0] || null, load: loads[0] || null };
}

export function draw(data, { refresh }) {
  const rows = openRows(data.settings).filter((row) => MODULES.includes(row.module));
  keepSelection(data.settings, refresh);
  return [
    pageHead(t("network.title"), t("network.intro")),
    quietLine(data.test, refresh),
    fullLine(data.load, refresh),
    cards(data.machine),
    rows.length > 0 && section(t("network.settings"), null, h("ul", { class: "rows" }, rows.map((row) => settingRow(row, refresh)))),
  ];
}

// ------------------------------------------------------------------ the line at rest

function quietLine(entry, refresh) {
  const start = () =>
    attempt(async () => {
      await run("measure", { what: "network", host });
      await refresh();
    });
  return section(
    t("network.test"),
    entry && t("measure.last", { when: ago(entry.at) }),
    entry && results(entry.result),
    h(
      "div",
      { class: "tools test-tools" },
      h(
        "label",
        {},
        t("network.host"),
        h("input", { type: "text", value: host, placeholder: t("network.host_hint"), spellcheck: "false", "data-focus": "host", oninput: (event) => (host = event.target.value.trim()) }),
      ),
      jobBox("measure-network", "measure", () => button(t(entry ? "measure.again" : "measure.start"), start, { class: "main" })),
    ),
    h("p", { class: "quiet small" }, t("network.test_note")),
  );
}

function results(result) {
  const most = scale(result.targets);
  return [
    h("ul", { class: "pings" }, result.targets.map((target) => pingRow(target, most))),
    h("p", { class: "axis number quiet small", "aria-hidden": "true" }, h("span", {}, "0 ms"), h("span", {}, `${as("number", most)} ms`)),
    h("ul", { class: "verdicts" }, verdicts(result).map((name) => h("li", {}, t(`network.${name}`, { vpn: result.vpn })))),
  ];
}

/** A common scale for all rows, rounded to a readable number. */
function scale(targets) {
  const highest = Math.max(1, ...targets.map((target) => target.p95_ms || 0)) * 1.25;
  return [2, 5, 10, 20, 50, 100, 150, 200, 300, 500, 1000].find((step) => step >= highest) || Math.ceil(highest / 1000) * 1000;
}

function pingRow(target, most) {
  const name = t(`network.${target.kind}`, { address: target.address });
  const ms = (value) => (value === null ? t("ui.unknown") : `${as("number", value)} ms`);
  return h(
    "li",
    {},
    h("strong", {}, name),
    target.median_ms === null
      ? h("p", { class: "quiet" }, t("network.silent"))
      : [
          pingStrip(target, most),
          h(
            "p",
            { class: "ping-numbers" },
            h("span", {}, t("network.median"), " ", h("b", { class: "number" }, ms(target.median_ms))),
            h("span", {}, t("network.jitter"), " ", h("b", { class: "number" }, ms(target.jitter_ms))),
            h("span", {}, t("network.longest"), " ", h("b", { class: "number" }, ms(target.longest_ms))),
            h("span", { class: target.loss_percent > 0 ? "caution-text" : "" }, t("network.loss"), " ", h("b", { class: "number" }, `${as("number", target.loss_percent)} %`)),
          ),
        ],
  );
}

/** What the numbers mean. Which part of the way is slow, and who can do something about it? */
function verdicts(result) {
  const router = result.targets.find((target) => target.kind === "router");
  const away = result.targets.filter((target) => target.kind !== "router" && target.median_ms !== null);
  const answered = router && router.median_ms !== null;
  const slow = answered && (router.median_ms > SLOW_ROUTER_MS || router.jitter_ms > SHAKY_MS);
  return [
    !answered && "verdict_router_none",
    answered && (slow ? "verdict_router_slow" : "verdict_router_good"),
    away.some((target) => target.loss_percent > 2) && "verdict_loss",
    result.vpn && "verdict_vpn",
    !slow && away.length > 0 && "verdict_internet",
  ].filter(Boolean);
}

// ------------------------------------------------------------------ the full line

function fullLine(entry, refresh) {
  const start = () =>
    attempt(async () => {
      await run("measure", { what: "load" });
      await refresh();
    });
  return section(
    t("network.load"),
    entry && t("measure.last", { when: ago(entry.at) }),
    entry && loadResult(entry.result),
    h("p", { class: "lead" }, t("network.load_note")),
    jobBox("measure-load", "measure", () => button(t("network.load_start"), start)),
  );
}

function loadResult(result) {
  const calm = result.calm.median_ms;
  if (calm === null || (result.extra_down_ms === null && result.extra_up_ms === null)) return message("caution", h("p", {}, t("network.load_failed")));
  const part = (name, side, extra) => [
    t(`network.${name}`),
    h("span", {}, h("b", { class: "number" }, `${as("number", side.median_ms)} ms`), extra !== undefined && h("span", { class: "quiet" }, ` (${t("network.extra", { ms: extra })}, ${t("network.mbit", { mbit: side.mbit })})`)),
  ];
  const worst = Math.max(result.extra_down_ms || 0, result.extra_up_ms || 0);
  return [
    facts([part("calm", result.calm), part("download", result.download, result.extra_down_ms), part("upload", result.upload, result.extra_up_ms)]),
    h("p", { class: "lead after" }, t(worst > FULL_LINE_MS ? "network.verdict_load_bad" : "network.verdict_load_good")),
  ];
}

// ------------------------------------------------------------------ cards

function cards(machine) {
  const list = machine?.adapters || [];
  if (!list.length) return null;
  return section(
    t("network.cards"),
    null,
    h(
      "ul",
      { class: "rows" },
      list.map((card) =>
        h(
          "li",
          { class: "card-line" },
          h("div", {}, h("strong", {}, card.name), h("p", { class: "quiet" }, card.model)),
          h("p", { class: "quiet small" }, `${t("network.driver")} ${card.driver || ""}`, card.driver_date && `, ${as("day", card.driver_date)}`),
          card.up ? badge(as("bits", card.bps), "ok", "check") : badge(t("network.disconnected")),
        ),
      ),
    ),
    list.some((card) => card.kind === "wifi") && h("p", { class: "quiet small" }, t("network.location"), " ", word(t("ui.open"), () => attempt(() => send("open", { page: "location" })))),
  );
}
