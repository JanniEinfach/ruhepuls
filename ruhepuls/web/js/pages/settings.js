// Language, goal, excluded folders, the safety notice and what the program is.

import { openNotice } from "../dialogs.js";
import { h } from "../dom.js";
import { send } from "../net.js";
import { button, pageHead, section, word } from "../parts.js";
import { attempt, refreshStatus, say, status } from "../shell.js";
import { t } from "../text.js";

const GOALS = ["competitive", "visuals", "everyday", "quiet"];
const LANGUAGES = [
  ["de", "Deutsch"],
  ["en", "English"],
];

export const load = async () => ({ config: status.config, consent: status.consent, app: status.app });

export function draw({ config, consent, app }, { refresh }) {
  const save = (change, quiet = false) =>
    attempt(async () => {
      await send("config", change);
      await refreshStatus();
      if (change.language) dispatchEvent(new CustomEvent("ruhepuls-language"));
      else await refresh();
      if (!quiet) say(t("prefs.saved"));
    });
  return [pageHead(t("prefs.title"), ""), goal(config, save), language(config, save), excluded(config, save), legal(consent, refresh), about(app)];
}

const choice = (name, value, checked, onpick, title, text) =>
  h(
    "label",
    { class: "choice" },
    h("input", { type: "radio", name, value, checked, "data-focus": `${name} ${value}`, onchange: () => onpick(value) }),
    h("span", {}, h("strong", {}, title), text && h("span", { class: "quiet" }, text)),
  );

const goal = (config, save) =>
  h(
    "section",
    { class: "section" },
    h(
      "fieldset",
      {},
      h("legend", {}, h("h2", {}, t("goal.title"))),
      h("p", { class: "lead" }, t("goal.note")),
      h("div", { class: "choices" }, GOALS.map((name) => choice("goal", name, config.goal === name, (value) => save({ goal: value }), t(`goal.${name}`), t(`goal.${name}_text`)))),
    ),
  );

const language = (config, save) =>
  h(
    "section",
    { class: "section" },
    h(
      "fieldset",
      {},
      h("legend", {}, h("h2", {}, t("prefs.language"))),
      h("div", { class: "choices" }, LANGUAGES.map(([code, name]) => choice("language", code, config.language === code, (value) => save({ language: value }), name))),
    ),
  );

function excluded(config, save) {
  const field = h("input", { type: "text", placeholder: t("prefs.excluded_hint"), "aria-label": t("prefs.excluded_add"), spellcheck: "false" });
  const add = () => field.value.trim() && save({ excluded: [...config.excluded, field.value.trim().replaceAll("/", "\\")] });
  field.addEventListener("keydown", (event) => event.key === "Enter" && add());
  return section(
    t("prefs.excluded"),
    null,
    h("p", { class: "lead" }, t("prefs.excluded_text")),
    config.excluded.length > 0 &&
      h(
        "ul",
        { class: "rows" },
        config.excluded.map((path) =>
          h("li", { class: "past" }, h("span", {}, path), word(t("prefs.remove"), () => save({ excluded: config.excluded.filter((other) => other !== path) }), { focus: `remove ${path}`, "aria-label": `${t("prefs.remove")}: ${path}` })),
        ),
      ),
    h("div", { class: "tools after" }, field, button(t("prefs.excluded_add"), add)),
  );
}

const legal = (consent, refresh) =>
  section(
    t("prefs.legal"),
    null,
    h("p", { class: "lead" }, consent.accepted ? t("notice.accepted", consent) : t("notice.missing")),
    h(
      "div",
      { class: "buttons" },
      button(t("notice.open"), () => openNotice(refresh)),
      consent.accepted &&
        word(t("notice.withdraw"), () =>
          attempt(async () => {
            await send("withdraw");
            await refresh();
          }),
        ),
    ),
  );

const about = (app) =>
  section(
    t("prefs.about"),
    null,
    h("p", { class: "lead" }, t("prefs.about_text", app)),
    h("p", { class: "lead" }, t("prefs.online")),
    h(
      "div",
      { class: "buttons" },
      button(t("prefs.folder"), () => attempt(() => send("open", { page: "data" }))),
      button(t("prefs.page"), () => attempt(() => send("open", { link: app.page }))),
    ),
  );
