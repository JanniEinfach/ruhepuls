// Free space: what is on the drive, what can go, and what was deleted.

import { h } from "../dom.js";
import { openNotice } from "../dialogs.js";
import { ask, run, send } from "../net.js";
import { button, jobBox, pageHead, tabs } from "../parts.js";
import { attempt, drawBar, say, status } from "../shell.js";
import { ago, as, own, t } from "../text.js";
import { drawBoard, selectionBar, stashBar } from "../storage/board.js";
import { areaView, filesView, folderView, partsList } from "../storage/folders.js";
import { logView } from "../storage/log.js";
import { todoView } from "../storage/todo.js";
import { videosView } from "../storage/videos.js";

const TABS = ["clean", "videos", "folder", "files", "log"];
let chosen = new Map(); // path -> row, in the videos and the large files
let busy = new Set(); // what is being deleted right now
let videoChoice = { source: "", sort: "big" };
let fileFilter = { kind: "", days: "0", text: "", locked: "", drive: "" };

const LOAD = {
  clean: () => ask("storage/todo"),
  videos: () => ask("storage/videos"),
  folder: (path) => ask("storage/folder", path ? { path } : {}),
  area: (names) => ask("storage/area", { names }),
  files: () => ask("storage/files", fileFilter),
  log: () => ask("storage/log"),
};

export async function load(part, rest) {
  const open = LOAD[part] ? part : "clean";
  const state = await ask("storage");
  const content = await LOAD[open](rest);
  return { open, state, content };
}

export function draw({ open, state, content }, { refresh }) {
  if (!["videos", "files"].includes(open)) chosen = new Map();
  const act = actions(refresh, state);
  act.drawBars = () => bars(state, act);
  act.drawBars();
  return [
    pageHead(t("storage.title"), "", measureBox(state, refresh)),
    drawBoard(state),
    tabs("storage", open === "area" ? "folder" : open, TABS.map((name) => [name, t(`storage.tab_${name === "folder" ? "folders" : name}`)])),
    VIEWS[open](content, state, act),
  ];
}

const VIEWS = {
  clean: (content, _state, act) => todoView(content, act),
  videos: (content, _state, act) => videosView(content, videoChoice, act),
  folder: (content, state, act) => folderView(content, state, act),
  area: (content, _state, act) => areaView(content, act),
  files: (content, state, act) => filesView(content, state, fileFilter, act),
  log: (content, _state, act) => logView(content, act),
};

function measureBox(state, refresh) {
  const drives = state.drives;
  const system = drives.find((row) => row.system) || drives[0];
  const start = (drive) => () =>
    attempt(async () => {
      await run("drive", { drive });
      await refresh();
    });
  return h(
    "div",
    { class: "measure-box" },
    jobBox("drive", "drive", () =>
      h(
        "div",
        { class: "buttons" },
        h("span", { class: "quiet small" }, system.scanned ? t("storage.measured", { when: ago(system.scanned) }) : t("storage.unmeasured")),
        drives.map((row) => button(drives.length > 1 ? t("storage.measure_drive", { drive: row.drive.slice(0, 2) }) : t("storage.measure"), start(row.drive), { focus: `measure ${row.drive}` })),
      ),
    ),
  );
}

function bars(state, act) {
  if (chosen.size) drawBar(t("storage.delete_chosen"), selectionBar(chosen, act));
  else if (state.stash.size > 0) drawBar(t("storage.stash_chip"), stashBar(state.stash, act));
  else drawBar("");
}

// ------------------------------------------------------------------ actions

function actions(refresh, state) {
  const mayChange = () => {
    if (status.consent.accepted) return true;
    openNotice(refresh);
    return false;
  };

  /** Deletes something and remembers meanwhile that it is being worked on. */
  const remove = async (mark, body, name) => {
    if (!mayChange()) return false;
    return attempt(async () => {
      busy = new Set([...busy, mark]);
      let result;
      try {
        result = await send("storage/delete", body);
      } finally {
        busy = new Set([...busy].filter((other) => other !== mark));
      }
      await refresh();
      report(result, name);
    });
  };

  const bringBack = (entries) =>
    attempt(async () => {
      for (const entry of entries) await send("storage/restore", { id: entry.id });
      await refresh();
      say(t("storage.restored"));
    });

  const report = (result, name) => {
    const size = result.done.reduce((sum, entry) => sum + entry.size, 0);
    const stashed = result.done.filter((entry) => entry.state === "stashed");
    const first = result.failed[0];
    const rest = first ? ` ${t("storage.some_failed", { count: result.failed.length, reason: `${first.title ? `${first.title}. ` : ""}${first.message || t(first.code, first.facts)}` })}` : "";
    say(t(stashed.length ? "storage.stashed" : "storage.gone", { name, size }) + rest, stashed.length ? () => bringBack(stashed) : undefined);
  };

  return {
    isBusy: (mark) => busy.has(mark),
    open: (path, play = false) => attempt(() => send("open", { path, play })),
    openPage: (page) => attempt(() => send("open", { page })),
    removeItem: (row) => remove(row.id, { id: row.id }, own(row.title)),
    removePath: (row) => remove(row.path, { paths: [row.path] }, row.name),
    bringBack,

    /** Works off all recommendations one after the other. What does not work is named at the end. */
    removeAll: async (rows) => {
      if (!mayChange()) return false;
      return attempt(async () => {
        busy = new Set(rows.map((row) => row.id));
        const result = { done: [], failed: [] };
        try {
          for (const row of rows) {
            try {
              result.done.push(...(await send("storage/delete", { id: row.id })).done);
            } catch (error) {
              result.failed.push({ title: own(row.title), message: error.message });
            }
          }
        } finally {
          busy = new Set();
        }
        await refresh();
        report(result, t("storage.all_chosen"));
      });
    },

    keep: (rows, on) =>
      attempt(async () => {
        for (const row of rows) await send("storage/keep", { id: row.id, on });
        await refresh();
      }),

    uninstallSteam: (id) =>
      attempt(async () => {
        await send("open", { steam: id });
        say(t("storage.steam_asks"));
      }),

    isChosen: (path) => chosen.has(path),
    select(row, on) {
      const others = [...chosen].filter(([path]) => path !== row.path);
      chosen = new Map(on ? [...others, [row.path, row]] : others);
      this.drawBars();
    },
    clearSelection: () => {
      chosen = new Map();
      refresh();
    },
    removeSelection: async () => {
      if (!mayChange()) return false;
      return attempt(async () => {
        const result = await send("storage/delete", { paths: [...chosen.keys()] });
        chosen = new Map();
        await refresh();
        report(result, t("storage.selection"));
      });
    },
    emptyStash: () =>
      attempt(async () => {
        const { freed } = await send("storage/empty");
        await refresh();
        say(t("storage.emptied", { size: freed }));
      }),

    chooseVideos: (choice) => {
      videoChoice = choice;
      refresh();
    },
    filterFiles: (filter) => {
      fileFilter = filter;
      refresh();
    },
    loadParts: (entry, box) =>
      attempt(async () => {
        if (box.dataset.full) return;
        box.dataset.full = "1";
        box.append(partsList(await ask("storage/parts", { id: entry.id })));
      }),
    total: () => as("size", state.deleted),
  };
}
