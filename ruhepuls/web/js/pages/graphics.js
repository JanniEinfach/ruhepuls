// The graphics driver, the displays, and what is worth setting in the maker's own program.

import { h } from "../dom.js";
import { ask, run, send } from "../net.js";
import { button, emptyState, jobBox, message, pageHead, section, word } from "../parts.js";
import { keepSelection, openRows, settingRow } from "../settings-list.js";
import { attempt, status } from "../shell.js";
import { ago, as, entry, t } from "../text.js";

const MODULES = ["gaming", "display", "gpu", "defaults-graphics"];
const VENDORS = { nvidia: "NVIDIA", amd: "AMD", intel: "Intel" };

export async function load() {
  const [machine, driver, settings] = await Promise.all([ask("profile"), ask("driver"), ask("settings")]);
  return { machine, driver, settings };
}

export function draw({ machine, driver, settings }, { refresh }) {
  const head = pageHead(t("graphics.title"), "");
  if (!machine?.gpu) return [head, emptyState(t("optimize.not_scanned"), h("a", { class: "button main", href: "#/overview" }, t("overview.scan")))];
  const gpu = machine.gpu;
  const rows = openRows(settings).filter((row) => MODULES.includes(row.module));
  keepSelection(settings, refresh);
  return [
    head,
    section(t("graphics.driver"), gpu.name, driverState(gpu, driver.check, refresh)),
    rows.length > 0 && section(t("graphics.settings"), null, h("ul", { class: "rows" }, rows.map((row) => settingRow(row, refresh)))),
    driver.caps.length > 0 && frameCap(driver.caps),
    VENDORS[gpu.vendor] && guide(gpu.vendor),
    machine.hybrid_graphics && section(t("hardware.graphics"), null, h("p", { class: "lead" }, t("graphics.hybrid")), button(t("graphics.hybrid_open"), () => attempt(() => send("open", { page: "graphics" })))),
    install(gpu.vendor),
  ];
}

// ------------------------------------------------------------------ driver

function driverState(gpu, check, refresh) {
  const search = jobBox(
    "driver",
    "online",
    () =>
      button(t(check ? "ui.refresh" : "graphics.check"), () =>
        attempt(async () => {
          await run("driver");
          await refresh();
        }),
      ),
    false,
  );
  return [
    h("p", { class: "driver-now" }, t("graphics.installed", { version: gpu.driver_shown, date: gpu.driver_date })),
    check && verdict(check),
    check?.state === "newer" && offers(check),
    h(
      "div",
      { class: "buttons driver-tools" },
      gpu.vendor === "nvidia" && search,
      check?.page && check.state !== "newer" && button(t("graphics.page"), () => attempt(() => send("open", { link: check.page }))),
      gpu.vendor !== "nvidia" && !check && search,
      check && h("span", { class: "quiet small" }, t("graphics.checked", { when: ago(check.at) })),
    ),
    !check && gpu.vendor === "nvidia" && h("p", { class: "quiet small" }, t("graphics.check_note")),
  ];
}

function verdict(check) {
  if (check.state === "current") return message("ok", h("p", {}, t("graphics.current")));
  if (check.state === "newer") return message("", h("p", {}, h("strong", {}, t("graphics.newer", check.game))), h("p", { class: "quiet" }, t("graphics.running_fine")));
  if (check.state === "manual") return message("", h("p", {}, t("graphics.manual", { vendor: VENDORS[check.vendor] || "" })));
  return message("caution", h("p", {}, t("graphics.unknown")));
}

function offers(check) {
  const gaming = ["competitive", "visuals"].includes(status.config.goal);
  return [
    h(
      "ul",
      { class: "offers" },
      ["game", "studio"].map(
        (branch) =>
          check[branch] &&
          h(
            "li",
            {},
            h("strong", {}, t(`graphics.${branch}`)),
            h("span", { class: "number" }, check[branch].version),
            h("span", { class: "quiet" }, [check[branch].date && as("day", check[branch].date), check[branch].size].filter(Boolean).join(", ")),
            button(t("graphics.page"), () => attempt(() => send("open", { link: check[branch].page })), { focus: `driver ${branch}`, "aria-label": `${t("graphics.page")}: ${t(`graphics.${branch}`)}` }),
          ),
      ),
    ),
    h("p", { class: "quiet" }, t(gaming ? "graphics.branch_competitive" : "graphics.branch_other")),
  ];
}

// ------------------------------------------------------------------ guides

/** Only displays fast enough for a variable refresh rate, or else the first one. */
function frameCap(caps) {
  const fast = caps.filter((cap) => cap.hz >= 100);
  return section(
    t("graphics.cap"),
    null,
    h("p", { class: "lead" }, t("graphics.cap_text")),
    h("ul", { class: "caps" }, (fast.length ? fast : caps.slice(0, 1)).map((cap) => h("li", {}, h("strong", { class: "number" }, String(cap.cap)), h("span", {}, t("graphics.cap_row", cap))))),
    h("p", { class: "quiet" }, t("graphics.cap_note")),
  );
}

const pairs = (list) => h("dl", { class: "guide" }, list.map(([name, text]) => h("div", {}, h("dt", {}, name), h("dd", {}, text))));

const guide = (vendor) => section(t("graphics.guide"), VENDORS[vendor], pairs(entry(`graphics.guide_${vendor}`)), h("p", { class: "quiet small" }, t("graphics.guide_note")));

const install = (vendor) =>
  h(
    "section",
    { class: "section" },
    h("details", { class: "fold-away" }, h("summary", {}, t("graphics.install_title")), h("ol", { class: "steps" }, entry("graphics.install_steps").map((step) => h("li", {}, step)))),
    vendor === "nvidia" &&
      h("details", { class: "fold-away" }, h("summary", {}, t("graphics.parts_title")), h("p", { class: "lead" }, t("graphics.parts_intro")), pairs(entry("graphics.parts"))),
    h("p", {}, word(t("graphics.screens_open"), () => attempt(() => send("open", { page: "display" })))),
  );
