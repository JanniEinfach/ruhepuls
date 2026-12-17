// What was changed, with the way back, and the restore points of Windows.

import { confirmDialog, openNotice, values } from "../dialogs.js";
import { h } from "../dom.js";
import { ask, run, send } from "../net.js";
import { badge, button, jobBox, message, pageHead, riskBadge, section, word } from "../parts.js";
import { title } from "../settings-list.js";
import { attempt, refreshStatus, say, status } from "../shell.js";
import { ago, as, t } from "../text.js";

const LOOKS = { applied: ["ok", "check"], failed: ["danger", "stop"], undone: ["", "restart"] };

export async function load() {
  const [changes, restore] = await Promise.all([ask("changes"), ask("restore")]);
  return { changes, restore };
}

export function draw({ changes, restore }, { refresh }) {
  return [
    pageHead(t("history.title"), ""),
    section(
      t("history.changes"),
      null,
      changes.length ? h("ol", { class: "timeline" }, changes.map((change) => changeRow(change, refresh))) : h("p", { class: "lead" }, t("history.none")),
    ),
    restorePoints(restore, refresh),
    section(t("history.deletions"), null, h("p", { class: "lead" }, t("history.deletions_text"), " ", h("a", { href: "#/storage/log" }, t("history.to_deletions")))),
  ];
}

// ------------------------------------------------------------------ changes

function changeRow(change, refresh) {
  const point = change.restore_point;
  return h(
    "li",
    { class: "change", "data-id": String(change.id) },
    h("p", { class: "change-when number" }, as("clock", change.at), h("span", { class: "quiet small" }, as("day", change.at))),
    h(
      "div",
      {},
      h("h3", {}, title({ text: change.text, facts: change.facts })),
      h(
        "div",
        { class: "badges" },
        badge(t(`history.${change.status}`), ...LOOKS[change.status]),
        change.waiting && badge(t("history.pending"), "caution", "restart"),
        riskBadge(change.risk),
        badge(point ? t("history.point", { number: point.number }) : t("history.no_point")),
      ),
      change.error && message("danger", h("p", {}, change.error)),
      h("details", {}, h("summary", { class: "small quiet" }, t("optimize.changes")), values(change.steps)),
    ),
    change.status === "applied" &&
      jobBox("undo", "change", () => button(t("history.undo"), () => undo(change, refresh), { focus: `undo ${change.id}`, "aria-label": `${t("history.undo")}: ${title({ text: change.text, facts: change.facts })}` }), false),
  );
}

async function undo(change, refresh, force = false) {
  let conflict = null;
  await attempt(async () => {
    try {
      await run("undo", { id: change.id, force });
    } catch (error) {
      if (error.code !== "undo-conflict") throw error;
      conflict = error.facts.place;
      return;
    }
    say(t("history.undone_message"));
    await refresh();
  });
  if (!conflict) return;
  const go = await confirmDialog(t("history.conflict"), t("history.conflict_text", { place: conflict }), t("history.force"));
  if (go) await undo(change, refresh, true);
}

// ------------------------------------------------------------------ restore points

function restorePoints(restore, refresh) {
  const ready = restore.enabled && !restore.blocked && restore.services_ready;
  const act = (what, done) => () =>
    attempt(async () => {
      if (what !== "list" && !status.consent.accepted) {
        openNotice(refresh);
        return;
      }
      await run("restore", { what });
      if (what === "create") await run("restore", { what: "list" });
      if (done) say(t(done));
      await refreshStatus();
      await refresh();
    });
  const reason = restore.blocked ? "history.blocked" : !restore.services_ready ? "history.services_off" : "overview.restore_off";
  return section(
    t("history.restore"),
    null,
    h("p", { class: "lead" }, t("history.restore_text")),
    !ready && message("caution", h("p", {}, t(reason)), !restore.blocked && restore.services_ready && h("p", { class: "quiet small" }, t("history.enable_note"))),
    h(
      "div",
      { class: "buttons after" },
      jobBox(
        "restore",
        "change",
        () =>
          h(
            "div",
            { class: "buttons" },
            ready && button(t("history.create"), act("create", "history.created")),
            !ready && !restore.blocked && restore.services_ready && button(t("history.enable"), act("enable", "history.enabled")),
            button(t("history.list"), act("list")),
          ),
        false,
      ),
      word(t("history.open"), () => attempt(() => send("open", { page: "restore" }))),
    ),
    restore.points && pointList(restore),
  );
}

function pointList({ points, seen }) {
  if (!points.length) return h("p", { class: "lead after" }, t("history.list_none"));
  return [
    h("ul", { class: "rows after" }, [...points].reverse().map((point) => h("li", { class: "past" }, h("span", {}, `${as("day", point.at)}, ${as("clock", point.at)}`), h("span", {}, point.label), h("span", { class: "quiet small number" }, String(point.number))))),
    h("p", { class: "quiet small" }, t("history.seen", { when: ago(seen) })),
  ];
}
