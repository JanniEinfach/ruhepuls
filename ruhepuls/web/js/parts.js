// Building blocks shared by the pages.

import { fill, h, icon } from "./dom.js";
import { groupBusy, jobOf, send, stopJob } from "./net.js";
import { entry, t } from "./text.js";

const DOUBLE_CLICK = 600; // a second click only counts as an answer after this time
const ARMED = 8000;

// ------------------------------------------------------------------ small things

// `focus` names a control, so that the keyboard finds it again after a redraw (see fill in dom.js)
export const button = (label, onclick, { focus = label, class: look = "", ...props } = {}) =>
  h("button", { type: "button", ...props, class: `button ${look}`.trim(), onclick, "data-focus": focus }, label);

export const word = (label, onclick, { focus = label, ...props } = {}) =>
  h("button", { type: "button", ...props, class: "word", onclick, "data-focus": focus }, label);

export const badge = (label, look = "", symbol = "", title) =>
  h("span", { class: `badge ${look}`, title }, symbol && icon(symbol), label);

const RISKS = { safe: ["ok", "shield"], advanced: ["caution", "warn"], experimental: ["danger", "stop"] };
export const riskBadge = (risk) => badge(t(`risk.${risk}`), ...RISKS[risk], t(`risk.${risk}_text`));

export const message = (look, ...content) =>
  h("div", { class: `message ${look}` }, icon({ caution: "warn", danger: "stop", ok: "check" }[look] || "info"), h("div", {}, content));

export const emptyState = (text, action) => h("div", { class: "state" }, h("p", {}, text), action);

/** Opens an address or a Windows page through the program, outside of this window. */
export const openLink = (link) => word(link.replace(/^https?:\/\/(www\.)?/, ""), () => send("open", { link }), { title: link });

export function pageHead(title, intro, ...actions) {
  return h(
    "div",
    { class: "head" },
    h("div", { class: "head-text" }, h("h1", { tabindex: "-1" }, title), intro && h("p", {}, intro)),
    actions.length > 0 && h("div", { class: "buttons" }, actions),
  );
}

/** Tabs are links, so that back, reload and the keyboard simply work. */
export function tabs(page, open, list) {
  return h(
    "nav",
    { class: "tabs", "aria-label": t(`nav.${page}`) },
    list.map(([name, label, tally]) =>
      h(
        "a",
        { href: `#/${page}/${name}`, "aria-current": name === open ? "page" : undefined },
        label,
        tally > 0 && h("span", { class: "tally" }, String(tally)),
      ),
    ),
  );
}

export function section(title, note, ...content) {
  return h(
    "section",
    { class: "section" },
    h("div", { class: "section-head" }, h("h2", {}, title), note && (typeof note === "string" ? h("p", {}, note) : note)),
    content,
  );
}

export function facts(rows) {
  return h(
    "dl",
    { class: "facts" },
    rows.filter(Boolean).map(([name, value]) => [
      h("dt", {}, name),
      h("dd", {}, value === null || value === undefined || value === "" ? h("span", { class: "quiet" }, t("ui.unknown")) : value),
    ]),
  );
}

export function pick(label, value, options, onpick) {
  return h(
    "label",
    {},
    label,
    h(
      "select",
      { onchange: (event) => onpick(event.target.value), "data-focus": label },
      options.map(([key, text]) => h("option", { value: key, selected: key === value }, text)),
    ),
  );
}

// ------------------------------------------------------------------ progress

const percent = (part) => (part === null || part === undefined ? null : Math.round(part * 100));

export function progress(job, stoppable = true) {
  const known = percent(job.part);
  const note = entry(`notes.${job.note}`) || (/^\d+$/.test(job.note) ? t("storage.measuring", { folders: Number(job.note) }) : "");
  return h(
    "div",
    { class: "progress" },
    h(
      "div",
      { class: "progress-line" },
      h("span", {}, note || t("top.working"), known !== null && h("span", { class: "number quiet" }, ` ${known} %`)),
      stoppable && word(t("ui.stop"), () => stopJob(job)),
    ),
    h(
      "div",
      {
        class: `track ${known === null ? "open" : ""}`,
        role: "progressbar",
        "aria-label": note || t("top.working"),
        "aria-valuemin": "0",
        "aria-valuemax": "100",
        "aria-valuenow": known === null ? undefined : String(known),
      },
      h("i", { css: known === null ? {} : { transform: `scaleX(${job.part})` } }),
    ),
  );
}

/**
 * Shows `idle()` or, while a task of this kind is running, its progress. Redraws itself.
 * `group` disables the buttons inside while another task of the same group is at work.
 */
export function jobBox(kind, group, idle, stoppable = true) {
  const box = h("div", { class: "job-box" });
  let state = "";
  const draw = () => {
    if (state && !box.isConnected) {
      document.removeEventListener("jobs", draw);
      return;
    }
    const job = jobOf(kind);
    const next = job ? "running" : groupBusy(group) ? "blocked" : "idle";
    if (job) fill(box, progress(job, stoppable));
    else if (state !== next) {
      fill(box, idle());
      if (next === "blocked") for (const control of box.querySelectorAll("button")) control.disabled = true;
    }
    state = next;
  };
  draw();
  document.addEventListener("jobs", draw);
  return box;
}

// ------------------------------------------------------------------ deleting

/** A button that asks once before it acts, if there is a `question`. */
export function dangerButton({ label, question, run, look = "danger", busy = false }) {
  const control = button(busy ? t("storage.deleting") : label, () => undefined, { class: look, disabled: busy });
  let armedAt = 0;
  let timer = 0;
  const reset = () => {
    armedAt = 0;
    control.textContent = label;
    control.classList.remove("armed");
  };
  control.addEventListener("click", async () => {
    if (question && !armedAt) {
      armedAt = Date.now();
      control.textContent = question;
      control.classList.add("armed");
      timer = setTimeout(reset, ARMED);
      return;
    }
    if (question && Date.now() - armedAt < DOUBLE_CLICK) return;
    clearTimeout(timer);
    control.disabled = true;
    control.textContent = t("storage.deleting");
    if (!(await run())) {
      control.disabled = false;
      reset();
    }
  });
  return control;
}
