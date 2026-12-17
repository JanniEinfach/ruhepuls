// Start, routes and the beat that keeps the window up to date.

import { openNotice } from "./dialogs.js";
import { fill, h } from "./dom.js";
import { follow } from "./net.js";
import { button, emptyState, pageHead } from "./parts.js";
import { attempt, drawBar, drawSide, markPage, refreshStatus, status } from "./shell.js";
import { load, t } from "./text.js";

import * as graphics from "./pages/graphics.js";
import * as hardware from "./pages/hardware.js";
import * as history from "./pages/history.js";
import * as measure from "./pages/measure.js";
import * as network from "./pages/network.js";
import * as optimize from "./pages/optimize.js";
import * as overview from "./pages/overview.js";
import * as settings from "./pages/settings.js";
import * as storage from "./pages/storage.js";

// Every page has load(part, rest) for its data and draw(data, context) for its content.
const PAGES = { overview, hardware, optimize, graphics, network, measure, storage, history, settings };
const BEAT = 5000;
const main = document.getElementById("content");

let visit = 0; // counts page changes, so that late answers do not overwrite anything
let drawn = "";

/** "#/storage/folder=C:\Users" -> ["storage", "folder", "C:\Users"] */
function route() {
  const [, name = "", ...more] = location.hash.split("/");
  const [part, ...rest] = more.join("/").split("=");
  return [PAGES[name] ? name : "overview", decodeURIComponent(part || ""), decodeURIComponent(rest.join("="))];
}

/** Loads and draws the open page. Without new data it stays as it is, unless forced. */
async function show(force = false) {
  const [name, part, rest] = route();
  const mine = ++visit;
  const page = PAGES[name];
  try {
    const data = await page.load(part, rest);
    const print = `${name}/${part}=${rest}${JSON.stringify(data)}`;
    if (mine !== visit || (print === drawn && !force)) return;
    drawn = print;
    fill(main, page.draw(data, { part, rest, refresh }));
  } catch (error) {
    if (mine !== visit) return;
    if (!error.code) console.error(error);
    drawn = "";
    const message = error.message || t("errors.unexpected");
    fill(main, pageHead(t(`nav.${name}`)), emptyState(message, button(t("ui.refresh"), () => show(true))));
  }
}

/** After a change: state, page and bar are brought up to date. */
async function refresh() {
  await refreshStatus();
  await show(true);
}

async function enter() {
  const [name] = route();
  markPage(name);
  drawBar("");
  drawn = "";
  fill(main, h("p", { class: "state" }, t("ui.loading")));
  scrollTo(0, 0);
  await show(true);
  document.title = `${t(`nav.${name}`)} – ${status.app.name}`;
  main.querySelector("h1")?.focus({ preventScroll: true });
}

async function beat() {
  if (document.hidden) {
    // A minimised window only says that it is still there, otherwise the program would end
    await fetch("/ping").catch(() => undefined);
  } else if (!document.querySelector("dialog[open]")) {
    const before = JSON.stringify([status.reboot, status.scanned, status.consent]);
    const worked = await refreshStatus().then(
      () => true,
      () => false,
    );
    if (worked && before !== JSON.stringify([status.reboot, status.scanned, status.consent])) await show();
  }
  setTimeout(beat, BEAT);
}

async function start() {
  await load(navigator.language.startsWith("de") ? "de" : "en");
  await refreshStatus();
  if (status.config.language !== document.documentElement.lang) await load(status.config.language);
  drawSide({ openNotice: () => openNotice(refresh) });
  addEventListener("hashchange", enter);
  addEventListener("ruhepuls-language", async () => {
    await load(status.config.language);
    drawSide({ openNotice: () => openNotice(refresh) });
    await enter();
  });
  await enter();
  for (const job of status.jobs) attempt(() => follow(job).then(refresh));
  if (!status.consent.accepted && !sessionStorage.getItem("ruhepuls-looked")) openNotice(refresh);
  setTimeout(beat, BEAT);
}

start().catch((error) => {
  console.error(error);
  fill(main, emptyState(error.message, button(t("ui.refresh"), () => location.reload())));
});
