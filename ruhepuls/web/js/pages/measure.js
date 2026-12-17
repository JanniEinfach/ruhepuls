// Measurements: pulse, driver trace, frame rate, start-up time, and the comparison of both sides.

import { frameLine, pulseLine, share } from "../charts.js";
import { h } from "../dom.js";
import { ask, run, send } from "../net.js";
import { badge, button, emptyState, facts, jobBox, message, pageHead, section, tabs, word } from "../parts.js";
import { attempt } from "../shell.js";
import { ago, as, t } from "../text.js";
import { figure } from "./overview.js";

const KINDS = { pulse: "pulse", trace: "trace", frames: "frames", boot: "boot" };
const COMPARABLE = ["pulse", "network", "frames"];
const LONG_MS = 1000; // µs
const FELT_MS = 2000; // µs
const LONG_CALL_US = 500;
const GPU_BOUND = 0.95;

let picked = { kind: "pulse", before: new Set(), after: new Set() };
let comparison = null;
let game = "";
let seconds = "60";

export async function load(part) {
  const open = KINDS[part] || (part === "compare" ? "compare" : "pulse");
  if (open === "compare") return { open, rows: await ask("measurements", { kind: picked.kind }) };
  const [rows, frames, programs] = await Promise.all([
    ask("measurements", { kind: open }),
    open === "frames" ? ask("frames") : null,
    open === "frames" ? send("programs") : null,
  ]);
  return { open, rows, frames, programs };
}

export function draw(data, { refresh }) {
  return [
    pageHead(t("measure.title"), t("measure.intro")),
    tabs("measure", data.open, [
      ["pulse", t("measure.pulse")],
      ["trace", t("measure.trace")],
      ["frames", t("measure.frames")],
      ["boot", t("measure.boot")],
      ["compare", t("measure.compare_tab")],
    ]),
    VIEWS[data.open](data, refresh),
  ];
}

const measure = (what, options, refresh) => () =>
  attempt(async () => {
    await run("measure", { what, ...options() });
    await refresh();
  });

const startBox = (what, again, refresh, options = () => ({})) =>
  jobBox(`measure-${what}`, "measure", () =>
    button(t(what === "boot" ? "measure.boot_read" : again ? "measure.again" : "measure.start"), measure(what, options, refresh), { class: "main" }),
  );

function earlier(rows, summary, refresh) {
  if (rows.length < 2) return null;
  const forget = (row) =>
    attempt(async () => {
      await send("forget-measurement", { id: row.id });
      await refresh();
    });
  return h(
    "details",
    { class: "fold-away" },
    h("summary", {}, `${t("measure.history")} (${rows.length})`),
    h(
      "ul",
      { class: "rows" },
      rows.map((row) =>
        h("li", { class: "past" }, h("span", {}, `${as("day", row.at)}, ${as("clock", row.at)}`), h("span", { class: "number" }, summary(row.result)), word(t("measure.delete"), () => forget(row), { focus: `forget ${row.id}` })),
      ),
    ),
  );
}

// ------------------------------------------------------------------ pulse

function pulse({ rows }, refresh) {
  const latest = rows[0];
  const result = latest?.result;
  return [
    h("p", { class: "lead" }, t("measure.pulse_text")),
    latest && [
      h(
        "section",
        { class: "pulse" },
        h(
          "div",
          { class: "pulse-head" },
          figure(t("overview.longest"), as("micro", result.longest_us)),
          figure(t("overview.lost"), `${as("number", result.lost_percent)} %`),
          h("p", { class: "quiet small" }, t("measure.last", { when: ago(latest.at) })),
        ),
        pulseLine(result),
      ),
      h("p", { class: "lead after" }, t(result.longest_us >= FELT_MS ? "measure.pulse_bad" : result.longest_us >= LONG_MS ? "measure.pulse_mid" : "measure.pulse_good")),
    ],
    startBox("pulse", latest, refresh),
    latest && section(t("measure.pulse_levels"), t("measure.pulse_core", { core: result.core }), facts(result.levels.map((level) => [t("measure.pulse_level", { us: level.us }), h("span", { class: "number" }, as("number", level.per_minute))]))),
    earlier(rows, (old) => `${as("micro", old.longest_us)}, ${as("number", old.lost_percent)} %`, refresh),
  ];
}

// ------------------------------------------------------------------ driver trace

function trace({ rows }, refresh) {
  const latest = rows[0];
  return [
    h("p", { class: "lead" }, t("measure.trace_text")),
    startBox("trace", latest, refresh),
    h("p", { class: "quiet small after" }, t("measure.admin")),
    latest && traceResult(latest),
    earlier(rows, (old) => old.drivers[0] && `${old.drivers[0].file} ${as("number", old.drivers[0].percent_of_core)} %`, refresh),
  ];
}

function traceResult({ result, at }) {
  const drivers = result.drivers.slice(0, 12);
  const most = Math.max(0.001, ...drivers.map((row) => row.percent_of_core || 0));
  const loud = result.drivers.filter((row) => row.p99_us > LONG_CALL_US || row.longest_us > FELT_MS)[0];
  return section(
    t("measure.trace_driver"),
    t("measure.last", { when: ago(at) }),
    message(loud ? "caution" : "ok", h("p", {}, loud ? t("measure.trace_bad", { file: loud.file, us: loud.longest_us, about: loud.about || "" }) : t("measure.trace_good"))),
    h(
      "div",
      { class: "scroll", tabindex: "0", role: "region", "aria-label": t("measure.trace") },
      h(
        "table",
        { class: "table" },
        h("thead", {}, h("tr", {}, ["trace_driver", "trace_share", "trace_longest", "trace_over", "trace_count"].map((name) => h("th", { scope: "col" }, t(`measure.${name}`))))),
        h(
          "tbody",
          {},
          drivers.map((row) =>
            h(
              "tr",
              {},
              h("td", {}, h("strong", {}, row.file), h("span", { class: "quiet small" }, [row.about, row.maker].filter(Boolean).join(", "))),
              h("td", { class: "number" }, share((row.percent_of_core || 0) / most), as("percent", row.percent_of_core)),
              h("td", { class: "number" }, as("micro", row.longest_us)),
              h("td", { class: "number" }, as("count", row.over_100us)),
              h("td", { class: "number" }, as("count", row.dpcs + row.interrupts)),
            ),
          ),
        ),
      ),
    ),
    h("p", { class: "lead after small" }, t("measure.trace_note")),
  );
}

// ------------------------------------------------------------------ frame rate

function frames({ rows, frames: tool, programs }, refresh) {
  const latest = rows[0];
  if (!programs.includes(game)) game = programs.includes(tool.last) ? tool.last : "";
  return [
    h("p", { class: "lead" }, t("measure.frames_text")),
    latest && frameResult(latest),
    tool.ready ? recorder(latest, programs, refresh) : fetcher(tool, refresh),
    h("div", { class: "tools after" }, importer(refresh)),
    earlier(rows, (old) => `${old.program || ""} ${t("measure.frames_fps", { value: old.average_fps })}, ${t("measure.frames_low")} ${as("number", old.low_fps)}`, refresh),
  ];
}

const fetcher = (tool, refresh) => [
  jobBox(
    "frames-tool",
    "online",
    () =>
      button(t("measure.frames_get", { version: tool.version }), () =>
        attempt(async () => {
          await run("frames-tool");
          await refresh();
        }),
      ),
    false,
  ),
  h("p", { class: "quiet small after" }, t("measure.frames_get_note")),
];

function recorder(latest, programs, refresh) {
  const control = (label, value, options, onpick) =>
    h("label", {}, label, h("select", { onchange: (event) => onpick(event.target.value), "data-focus": label }, options.map(([key, text]) => h("option", { value: key, selected: key === value }, text))));
  return [
    h(
      "div",
      { class: "tools" },
      control(t("measure.frames_program"), game, [["", t("measure.frames_choose")], ...programs.map((name) => [name, name])], (name) => (game = name)),
      control(t("measure.frames_seconds"), seconds, ["30", "60", "120"].map((value) => [value, `${value} s`]), (value) => (seconds = value)),
      startBox("frames", latest, refresh, () => ({ process: game, seconds })),
      word(t("measure.frames_reload"), refresh),
    ),
    h("p", { class: "quiet small" }, t("measure.admin")),
  ];
}

function importer(refresh) {
  const field = h("input", {
    type: "file",
    accept: ".csv",
    class: "out-of-sight",
    tabindex: "-1",
    "aria-hidden": "true",
    onchange: () =>
      attempt(async () => {
        const file = field.files[0];
        if (!file) return;
        await run("measure", { what: "frames", csv: await file.text(), label: file.name });
        await refresh();
      }),
  });
  return [word(t("measure.frames_import"), () => field.click()), field];
}

function frameResult({ result, at }) {
  const bound = result.gpu_busy_ms ? result.gpu_busy_ms / result.median_ms >= GPU_BOUND : null;
  return section(
    result.program || t("measure.frames"),
    t("measure.last", { when: ago(at) }),
    h(
      "div",
      { class: "pulse" },
      h(
        "div",
        { class: "pulse-head" },
        figure(t("measure.frames_average"), t("measure.frames_fps", { value: result.average_fps })),
        figure(t("measure.frames_low"), t("measure.frames_fps", { value: result.low_fps })),
        figure(t("measure.frames_hitches"), as("count", result.hitches)),
        result.click_ms && figure(t("measure.frames_click"), `${as("number", result.click_ms)} ms`),
      ),
      frameLine(result),
    ),
    h("p", { class: "quiet small after" }, `${t("measure.frames_low")}: ${t("measure.frames_low_text")}. ${t("measure.frames_hitches")}: ${t("measure.frames_hitches_text")}.`),
    bound !== null && h("p", { class: "lead after" }, t(bound ? "measure.frames_limit_gpu" : "measure.frames_limit_cpu")),
  );
}

// ------------------------------------------------------------------ start-up time

function boot({ rows }, refresh) {
  const latest = rows[0];
  const starts = latest?.result.starts || [];
  const span = (ms) => `${as("number", Math.round(ms / 100) / 10)} s`;
  return [
    h("p", { class: "lead" }, t("measure.boot_text")),
    startBox("boot", latest, refresh),
    h("p", { class: "quiet small after" }, t("measure.admin")),
    latest && !starts.length && emptyState(t("measure.boot_none")),
    starts.length > 0 &&
      h(
        "table",
        { class: "table after" },
        h("thead", {}, h("tr", {}, h("th", { scope: "col" }, t("measure.boot_day")), h("th", { scope: "col" }, t("measure.boot_main")), h("th", { scope: "col" }, t("measure.boot_total")))),
        h("tbody", {}, starts.map((start) => h("tr", {}, h("td", {}, `${as("day", start.at)}, ${as("clock", start.at)}`), h("td", { class: "number" }, span(start.main_ms)), h("td", { class: "number" }, span(start.total_ms))))),
      ),
  ];
}

// ------------------------------------------------------------------ comparison

const READINGS = {
  pulse: (result) => `${as("micro", result.longest_us)}, ${as("number", result.lost_percent)} %`,
  network: (result) => {
    const away = result.targets.find((target) => target.kind === "internet");
    return `${as("number", away?.median_ms)} ms`;
  },
  frames: (result) => `${result.program || ""} ${t("measure.frames_fps", { value: result.average_fps })}`,
};

function compare({ rows }, refresh) {
  const choose = (kind) => {
    picked = { kind, before: new Set(), after: new Set() };
    comparison = null;
    refresh();
  };
  const start = () =>
    attempt(async () => {
      comparison = await send("compare", { before: [...picked.before], after: [...picked.after] });
      await refresh();
    });
  return [
    h("p", { class: "lead" }, t("measure.compare_text")),
    h(
      "div",
      { class: "tools" },
      h("label", {}, t("measure.compare_what"), h("select", { onchange: (event) => choose(event.target.value), "data-focus": "kind" }, COMPARABLE.map((kind) => h("option", { value: kind, selected: kind === picked.kind }, t(kind === "network" ? "nav.network" : `measure.${kind}`))))),
    ),
    rows.length ? compareTable(rows) : emptyState(t("ui.not_measured")),
    rows.length > 0 && button(t("measure.compare_start"), start, { class: "main" }),
    rows.length > 0 && h("p", { class: "quiet small after" }, t("measure.compare_hint")),
    comparison?.kind === picked.kind && compareResult(comparison),
  ];
}

function compareTable(rows) {
  const box = (row, side, other) =>
    h("input", {
      type: "checkbox",
      checked: picked[side].has(row.id),
      "data-side": side,
      "data-row": String(row.id),
      "aria-label": `${t(`measure.compare_${side}`)}: ${as("day", row.at)}, ${as("clock", row.at)}`,
      onchange: (event) => {
        if (!event.target.checked) return picked[side].delete(row.id);
        picked[side].add(row.id);
        picked[other].delete(row.id);
        const twin = event.target.closest("tr").querySelector(`[data-side="${other}"]`);
        twin.checked = false;
        return undefined;
      },
    });
  return h(
    "div",
    { class: "scroll" },
    h(
      "table",
      { class: "table compare" },
      h("thead", {}, h("tr", {}, ["compare_before", "compare_after", "compare_run", "compare_value"].map((name) => h("th", { scope: "col" }, t(`measure.${name}`))))),
      h(
        "tbody",
        {},
        rows.map((row) =>
          h(
            "tr",
            {},
            h("td", {}, box(row, "before", "after")),
            h("td", {}, box(row, "after", "before")),
            h("td", {}, `${as("day", row.at)}, ${as("clock", row.at)}`, h("span", { class: "quiet small" }, [row.label, row.context.plan].filter(Boolean).join(", "))),
            h("td", { class: "number" }, READINGS[picked.kind](row.result)),
          ),
        ),
      ),
    ),
  );
}

const LOOKS = { better: ["ok", "check"], worse: ["danger", "warn"], same: ["", "info"], "too-few": ["", "help"] };

function compareResult(result) {
  return section(
    t("measure.compare_result"),
    null,
    !result.same_conditions && message("caution", h("p", {}, t("measure.conditions"))),
    h(
      "ul",
      { class: "rows" },
      result.rows.map((row) =>
        h(
          "li",
          { class: "verdict-row" },
          h("div", {}, h("strong", {}, t(`measure.name.${row.name}`)), h("p", { class: "quiet" }, t(`measure.${row.verdict}`))),
          h("p", { class: "number" }, `${as("number", row.before)} → ${as("number", row.after)}`, row.noise !== null && h("span", { class: "quiet small" }, ` ${t("measure.noise", { noise: row.noise })}`)),
          badge(row.percent === null ? "0 %" : `${row.percent > 0 ? "+" : ""}${as("number", row.percent)} %`, ...LOOKS[row.verdict]),
        ),
      ),
    ),
  );
}

const VIEWS = { pulse, trace, frames, boot, compare };
