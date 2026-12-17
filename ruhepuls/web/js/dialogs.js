// The safety notice and the review before every change.

import { fill, h, icon } from "./dom.js";
import { jobOf, run, send } from "./net.js";
import { badge, button, message, progress, riskBadge } from "./parts.js";
import { attempt, refreshStatus, say, status } from "./shell.js";
import { entry, t } from "./text.js";

/** A modal window. `build(close)` returns head, body and foot. Escape closes it unless `firm`. */
function open(build, { firm = false, onclose } = {}) {
  const dialog = h("dialog", { "aria-labelledby": "dialog-title" });
  const close = () => dialog.close();
  dialog.addEventListener("cancel", (event) => firm && event.preventDefault());
  dialog.addEventListener("close", () => {
    dialog.remove();
    onclose?.();
  });
  fill(dialog, build(close, dialog));
  document.body.append(dialog);
  dialog.showModal();
  return dialog;
}

const head = (title, text) =>
  h("div", { class: "dialog-head" }, h("h2", { id: "dialog-title", tabindex: "-1" }, title), text && h("p", {}, text));

// ------------------------------------------------------------------ notice

/** Shown on the first start and whenever its text changes in a meaningful way. */
export function openNotice(after = () => undefined) {
  if (document.querySelector("dialog[open]")) return;
  const { accepted, version, at } = status.consent;
  const answer = async (close) => {
    const done = await attempt(() => send("consent", { version, language: document.documentElement.lang }));
    if (!done) return;
    close();
    await after();
  };
  const look = (close) => {
    sessionStorage.setItem("ruhepuls-looked", "1");
    close();
  };
  open(
    (close) => [
      head(t("notice.title"), t("notice.intro")),
      h(
        "div",
        { class: "dialog-body" },
        h("ul", { class: "notice-list" }, entry("notice.points").map((point) => h("li", {}, icon("warn"), h("p", {}, point)))),
        h("p", { class: "notice-duty" }, t("notice.responsibility")),
      ),
      h(
        "div",
        { class: "dialog-foot wide" },
        h("p", { class: "small" }, accepted ? t("notice.accepted", { at, version }) : t("notice.readonly_note")),
        accepted
          ? button(t("ui.close"), close)
          : [button(t("notice.readonly"), () => look(close)), button(t("notice.accept"), () => answer(close), { class: "main" })],
      ),
    ],
    { firm: !accepted },
  );
}

// ------------------------------------------------------------------ review

/** Shows every single value before anything changes, then applies it and shows the result. */
export async function openReview(settings, after) {
  if (!status.consent.accepted) return openNotice(after);
  let plan;
  const read = await attempt(async () => {
    plan = await send("plan", { ids: settings.map((setting) => setting.id) });
  });
  if (!read) return undefined;
  if (!plan.items.length) return say(t("review.nothing"));
  const reasons = new Map(settings.map((setting) => [setting.id, setting]));
  return open((close, dialog) => reviewContent(plan, reasons, { close, dialog, after }));
}

function reviewContent(plan, reasons, act) {
  const accepted = new Set();
  const risky = plan.items.filter((item) => item.risk !== "safe");
  const canRestore = plan.restore && plan.restore.enabled && !plan.restore.blocked && plan.restore.services_ready;
  const wish = h("input", { type: "checkbox", checked: canRestore, disabled: !canRestore });
  const go = button(t("review.apply"), () => apply(plan, accepted, wish.checked, act), { class: "main", disabled: risky.length > 0 });
  const agree = (item, on) => {
    if (on) accepted.add(item.id);
    else accepted.delete(item.id);
    go.disabled = accepted.size < risky.length;
  };
  return [
    head(t("review.title", { count: plan.items.length }), t("review.intro")),
    h(
      "div",
      { class: "dialog-body" },
      plan.items.map((item) => reviewItem(item, reasons.get(item.id), agree)),
      h(
        "div",
        { class: "review-item" },
        h("p", {}, t("review.snapshot")),
        plan.restore &&
          h(
            "label",
            { class: "agree" },
            wish,
            h("span", {}, t("review.restore"), h("small", {}, t(canRestore ? "review.restore_note" : "review.restore_off"))),
          ),
      ),
    ),
    h(
      "div",
      { class: "dialog-foot" },
      h("p", { class: "small" }, plan.admin ? t("review.admin") : t("optimize.undo_how")),
      button(t("ui.cancel"), act.close),
      go,
    ),
  ];
}

function reviewItem(item, setting, agree) {
  const key = `settings.${item.text}`;
  return h(
    "section",
    { class: "review-item" },
    h(
      "div",
      { class: "review-title" },
      h("h3", {}, t(`${key}.title`, item.facts)),
      h("div", { class: "badges" }, riskBadge(item.risk), badge(t(`restart.${item.restart}`), "", item.restart === "none" ? "" : "restart")),
    ),
    setting?.reason && h("p", {}, t(`advice.${setting.reason}`, setting.reason_facts)),
    h("p", { class: "quiet" }, h("strong", {}, `${t("optimize.trade")}: `), t(`${key}.trade`, item.facts)),
    values(item.steps),
    item.risk !== "safe" &&
      h(
        "label",
        { class: "agree" },
        h("input", { type: "checkbox", onchange: (event) => agree(item, event.target.checked) }),
        h("span", {}, t("review.risky")),
      ),
  );
}

export function values(steps) {
  return h(
    "table",
    { class: "values" },
    h("thead", {}, h("tr", {}, h("th", { scope: "col" }, t("optimize.changes")), h("th", { scope: "col" }, t("optimize.now")), h("th", { scope: "col" }, t("optimize.after")))),
    h("tbody", {}, steps.map((step) => h("tr", {}, h("td", {}, step.label), h("td", {}, step.before), h("td", { class: "new" }, step.after)))),
  );
}

// ------------------------------------------------------------------ applying

async function apply(plan, accepted, restorePoint, act) {
  const box = h("div", { class: "dialog-body" });
  const draw = () => {
    const job = jobOf("apply");
    if (job) fill(box, progress(job, false));
  };
  fill(act.dialog, head(t("review.applying")), box);
  document.addEventListener("jobs", draw);
  const hold = (event) => event.preventDefault(); // do not close while something is changing
  act.dialog.addEventListener("cancel", hold);
  try {
    const outcome = await run("apply", {
      ids: plan.items.map((item) => item.id),
      fingerprint: plan.fingerprint,
      accepted: [...accepted],
      restore_point: restorePoint,
    });
    fill(act.dialog, resultContent(outcome, act));
  } catch (error) {
    fill(act.dialog, failure(error, act));
  } finally {
    document.removeEventListener("jobs", draw);
    act.dialog.removeEventListener("cancel", hold);
    await refreshStatus().catch(() => undefined);
    act.after();
  }
}

const failure = (error, act) => [
  head(t("review.failed")),
  h("div", { class: "dialog-body" }, message("danger", error.message)),
  h("div", { class: "dialog-foot" }, button(t("ui.close"), act.close, { class: "main" })),
];

function resultContent(outcome, act) {
  const good = outcome.results.filter((result) => result.status === "applied");
  const bad = outcome.results.filter((result) => result.status !== "applied");
  const title = bad.length ? (good.length ? t("review.partly", { good: good.length, bad: bad.length }) : t("review.failed")) : t("review.done", { count: good.length });
  return [
    head(title),
    h(
      "div",
      { class: "dialog-body" },
      outcome.trial && trialQuestion(outcome.trial, act),
      h("ul", { class: "rows" }, outcome.results.map(resultRow)),
      good.length > 0 && h("p", { class: "lead small" }, t("optimize.undo_how"), " ", t("review.then_measure")),
    ),
    h(
      "div",
      { class: "dialog-foot" },
      good.length > 0 && h("a", { class: "button", href: "#/measure", onclick: act.close }, t("review.to_measure")),
      button(t("ui.close"), act.close, { class: "main" }),
    ),
  ];
}

function resultRow(result) {
  const fine = result.status === "applied";
  return h(
    "li",
    { class: `finding ${fine ? "good" : "problem"}` },
    icon(fine ? "check" : "stop"),
    h("div", {}, h("h3", {}, t(`settings.${result.text}.title`, result.facts)), h("p", {}, fine ? t(`restart.${result.restart}`) : result.error)),
    badge(t(`history.${fine ? "applied" : "failed"}`), fine ? "ok" : "danger"),
  );
}

/** A new refresh rate only stays if somebody can see the picture and says so. */
function trialQuestion(trial, act) {
  const until = Date.now() + trial.seconds * 1000;
  const text = h("p", { class: "quiet" });
  const box = message("caution", h("strong", {}, t("review.keep_screen")), text);
  const end = async (name) => {
    clearInterval(timer);
    await attempt(() => send(name));
    box.remove();
    act.after();
  };
  const tick = () => {
    const left = Math.max(0, Math.ceil((until - Date.now()) / 1000));
    text.textContent = t("review.keep_screen_text", { seconds: left });
    if (left > 0) return;
    clearInterval(timer);
    box.remove();
    setTimeout(act.after, 1500);
  };
  const timer = setInterval(tick, 250);
  tick();
  box.lastElementChild.append(
    h("div", { class: "buttons" }, button(t("review.keep"), () => end("keep-trial"), { class: "main" }), button(t("review.revert"), () => end("end-trial"))),
  );
  return box;
}

// ------------------------------------------------------------------ simple question

/** Asks a question with one way forward. Returns true or false. */
export function confirmDialog(title, text, yes) {
  return new Promise((answer) => {
    let given = false;
    open(
      (close) => [
        head(title, text),
        h(
          "div",
          { class: "dialog-foot" },
          button(t("ui.cancel"), close),
          button(
            yes,
            () => {
              given = true;
              close();
            },
            { class: "main" },
          ),
        ),
      ],
      { onclose: () => answer(given) },
    );
  });
}
