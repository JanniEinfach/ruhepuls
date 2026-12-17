// The text catalogue. ruhepuls/texts/__init__.py has the same formatter for the command line.
// {name} puts a value in as it is, {name:kind} brings it into the notation of the language.

const GB = 2 ** 30;
const MB = 2 ** 20;
const PLACE = /\{(\w+)(?::(\w+))?\}/g;

let catalogue = {};
let formats = {};
export let language = "en";

export async function load(wanted) {
  const answer = await fetch(`/texts/${wanted}.json`);
  catalogue = await answer.json();
  language = wanted;
  document.documentElement.lang = wanted;
  const tag = wanted === "de" ? "de-DE" : "en-GB";
  const plain = [0, 1, 2].map(
    (places) => new Intl.NumberFormat(tag, { minimumFractionDigits: places, maximumFractionDigits: places }),
  );
  const day = new Intl.DateTimeFormat(tag, { day: "2-digit", month: wanted === "de" ? "2-digit" : "short", year: "numeric" });
  const clock = new Intl.DateTimeFormat(tag, { hour: "2-digit", minute: "2-digit" });
  const free = (value) => {
    const size = Math.abs(value);
    return plain[size >= 100 || Number.isInteger(value) ? 0 : size >= 1 ? 1 : 2].format(value);
  };
  formats = {
    number: free,
    count: (value) => plain[0].format(value),
    gb: (value) => plain[0].format(value / GB),
    size: (value) => sizeParts(value).join(" "),
    micro: (value) => (value >= 1000 ? `${free(value / 1000)} ms` : `${free(value)} µs`),
    bits: (value) => (value >= 1e9 ? `${free(value / 1e9)} Gbit/s` : `${free(value / 1e6)} Mbit/s`),
    day: (value) => day.format(moment(value)),
    clock: (value) => clock.format(moment(value)),
    tenth: (value) => plain[1].format(value),
    percent: (value) => (value > 0 && value < 0.01 ? `<${free(0.01)} %` : `${free(value)} %`),
  };
}

/** Seconds since 1970 or an ISO text. */
const moment = (value) => new Date(typeof value === "number" ? value * 1000 : value);

/** Formats a single value: as("size", 1234567). Missing values are named as such. */
export const as = (kind, value) =>
  value === null || value === undefined ? t("ui.unknown") : formats[kind](value);

export function sizeParts(bytes) {
  if (bytes >= 1000 * GB) return [formats.count(bytes / GB), "GB"];
  if (bytes >= GB) return [formats.tenth(bytes / GB), "GB"];
  if (bytes >= MB) return [formats.count(bytes / MB), "MB"];
  return [bytes > 0 ? "<1" : "0", "MB"];
}

/** The raw entry of the catalogue, also lists. */
export const entry = (key) => key.split(".").reduce((node, part) => node?.[part], catalogue);

/** A finished sentence. An unknown key comes back as it is, so that gaps are visible. */
export function t(key, facts = {}) {
  const text = (facts.count === 1 && entry(`${key}_one`)) || entry(key);
  if (typeof text !== "string") return key;
  return text.replace(PLACE, (_, name, kind) => {
    const value = facts[name];
    if (value === null || value === undefined) return entry("ui.unknown");
    return kind ? formats[kind](value) : String(value);
  });
}

/** Texts that come with the data in both languages. */
export const own = (text) => (text && typeof text === "object" ? text[language] || text.en : text) || "";

export function ago(seconds) {
  const minutes = Math.round(Date.now() / 60000 - seconds / 60);
  if (minutes < 2) return t("ui.just_now");
  if (minutes < 60) return t("ui.minutes_ago", { count: minutes });
  const hours = Math.round(minutes / 60);
  if (hours < 24) return t("ui.hours_ago", { count: hours });
  return t("ui.on_day", { at: seconds });
}

export function duration(seconds) {
  const total = Math.round(seconds);
  const pad = (number) => String(number).padStart(2, "0");
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  return hours ? `${hours}:${pad(minutes)}:${pad(total % 60)}` : `${minutes}:${pad(total % 60)}`;
}
