// Talks to the program and follows long tasks.

import { t } from "./text.js";

const key = document.querySelector('meta[name="key"]').content;
const POLL = 350;

/** A refusal. `code` is a key of the text catalogue, the message is already readable. */
export class Refusal extends Error {
  constructor(code, facts = {}) {
    super(t(code.includes(".") ? code : `errors.${code}`, facts));
    this.code = code;
    this.facts = facts;
  }
}

async function reach(url, options) {
  let answer;
  try {
    answer = await fetch(url, options);
  } catch {
    throw Object.assign(new Error(t("ui.offline")), { code: "offline" });
  }
  const data = await answer.json().catch(() => ({}));
  if (!answer.ok) throw new Refusal(data.code || "unexpected", data.facts);
  return data;
}

export const ask = (name, query = {}) =>
  reach(`/api/${name}?${new URLSearchParams(query)}`, { headers: { "X-Key": key } });

export const send = (name, body = {}) =>
  reach(`/api/${name}`, {
    method: "POST",
    headers: { "X-Key": key, "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });

export const pictureUrl = (path) => `/api/storage/picture?${new URLSearchParams({ path, key })}`;

// ------------------------------------------------------------------ long tasks

const running = new Map(); // kind -> {id, kind, group, part, note, started}
const tell = () => document.dispatchEvent(new CustomEvent("jobs"));

export const jobs = () => [...running.values()];
export const jobOf = (kind) => running.get(kind);
export const groupBusy = (group) => jobs().some((job) => job.group === group);
export const stopJob = (job) => send("stop", { id: job.id });

const pause = (time) => new Promise((done) => setTimeout(done, time));

/** Starts a task and waits for its end. Returns null if it was stopped. */
export async function run(kind, body = {}) {
  return follow(await send("start", { ...body, kind }));
}

/** Follows a task until it ends, also one that was started before the page was loaded. */
export async function follow(job) {
  running.set(job.kind, job);
  tell();
  try {
    while (true) {
      await pause(POLL);
      const now = await ask("job", { id: job.id });
      if (now.state === "running") {
        running.set(job.kind, now);
        tell();
        continue;
      }
      if (now.state === "failed") throw new Refusal(now.error.code, now.error.facts);
      return now.state === "stopped" ? null : now.result;
    }
  } finally {
    running.delete(job.kind);
    tell();
  }
}
