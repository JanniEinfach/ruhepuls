// The frame around the pages: navigation, messages, the bar at the bottom, the state of the program.

import { fill, h, icon } from "./dom.js";
import { ask, jobs } from "./net.js";
import { progress } from "./parts.js";
import { t } from "./text.js";

const byId = (id) => document.getElementById(id);
const PAGES = [
  ["overview", "pulse"],
  ["hardware", "chip"],
  ["optimize", "sliders"],
  ["graphics", "screen"],
  ["network", "network"],
  ["measure", "gauge"],
  ["storage", "drive"],
  ["history", "clock"],
  ["settings", "cog"],
];
const NARROW_BELOW = 1000;
const SAVED = "ruhepuls-menu";

export let status = null; // the last answer of /api/status
let toastTimer = 0;
let actions = {};

export async function refreshStatus() {
  status = await ask("status");
  drawFoot();
  return status;
}

// ------------------------------------------------------------------ navigation

/** Draws the navigation once. `act` holds what its buttons may do. */
export function drawSide(act) {
  actions = act;
  byId("skip").textContent = t("ui.skip");
  fill(
    byId("side"),
    h("a", { class: "brand", href: "#/overview", "aria-label": status.app.name }, icon("pulse"), h("span", { class: "label" }, status.app.name)),
    h(
      "nav",
      { class: "nav", id: "nav", "aria-label": status.app.name },
      PAGES.map(([name, symbol]) =>
        h("a", { href: `#/${name}`, title: t(`nav.${name}`), "data-page": name }, icon(symbol), h("span", { class: "label" }, t(`nav.${name}`))),
      ),
    ),
    h("div", { class: "side-foot", id: "side-foot" }),
    h("button", { type: "button", class: "fold", id: "fold", onclick: () => setNarrow(!isNarrow(), true) }),
  );
  setNarrow(wantsNarrow(), false);
  drawFoot();
}

export function markPage(name) {
  for (const link of byId("nav").children) {
    if (link.dataset.page === name) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
}

const isNarrow = () => document.body.classList.contains("narrow");

function wantsNarrow() {
  const saved = localStorage.getItem(SAVED);
  return innerWidth < NARROW_BELOW || saved === "closed";
}

function setNarrow(on, remember) {
  document.body.classList.toggle("narrow", on);
  if (remember) localStorage.setItem(SAVED, on ? "closed" : "open");
  const label = t(on ? "nav.expand" : "nav.collapse");
  fill(byId("fold"), icon("fold"), h("span", { class: "label" }, label));
  byId("fold").setAttribute("aria-expanded", String(!on));
  byId("fold").title = label;
}

let wide = innerWidth >= NARROW_BELOW;
addEventListener("resize", () => {
  if (wide === innerWidth >= NARROW_BELOW || !byId("fold")) return;
  wide = !wide;
  setNarrow(wantsNarrow(), false);
});

/** What the user should know on every page: work in progress, a missing restart, view only. */
function drawFoot() {
  const foot = byId("side-foot");
  if (!foot || !status) return;
  const note = (look, symbol, title, text, props) =>
    h(props.href ? "a" : "button", { class: `note ${look}`, title: text, type: props.href ? undefined : "button", ...props }, icon(symbol), h("span", { class: "label" }, title));
  fill(
    foot,
    jobs().map((job) => h("div", { class: "note active" }, icon("pulse"), h("div", { class: "label" }, progress(job, false)))),
    status.reboot > 0 && note("caution", "restart", t("top.reboot"), t("top.reboot_text", { count: status.reboot }), { href: "#/history" }),
    !status.consent.accepted && note("", "eye", t("top.readonly"), t("notice.missing"), { onclick: () => actions.openNotice() }),
    status.admin && h("div", { class: "note" }, icon("key"), h("span", { class: "label" }, t("top.admin"))),
  );
}
document.addEventListener("jobs", drawFoot);

// ------------------------------------------------------------------ messages

export function say(text, undo) {
  const toast = byId("toast");
  clearTimeout(toastTimer);
  const close = () => {
    toast.hidden = true;
  };
  const choice = (label, onclick) => h("button", { type: "button", class: "word", onclick }, label);
  fill(toast, h("span", {}, text), undo && choice(t("ui.undo"), undo), choice(t("ui.close"), close));
  toast.hidden = false;
  toastTimer = setTimeout(close, undo ? 15000 : 9000);
}

/** Runs an action and shows a refusal as a message. Returns whether it worked. */
export async function attempt(action) {
  try {
    await action();
    return true;
  } catch (error) {
    if (!error.code) console.error(error);
    if (error.code === "consent-missing" && actions.openNotice) actions.openNotice();
    else say(error.message);
    return false;
  }
}

/** The bar at the bottom: selection, holding area. No content hides it. */
export function drawBar(label, ...content) {
  const bar = byId("bar");
  bar.hidden = !label;
  if (label) bar.setAttribute("aria-label", label);
  fill(bar, label ? content : []);
}
