// Pictures of real measurements. Nothing is drawn without data, and every picture has a text.

import { h, svg } from "./dom.js";
import { as, t } from "./text.js";

const WIDTH = 1000;
const HEIGHT = 150;
const FLOOR = 10; // µs: below that the test only measures itself
const ROOF = 5000;
const POINTS = 200; // more than that is only noise on the screen

/** The pulse has a logarithmic scale: 100 µs and 2 ms both have to be visible. */
const level = (us) => {
  const share = Math.log(Math.max(us, FLOOR) / FLOOR) / Math.log(ROOF / FLOOR);
  return HEIGHT - 8 - Math.min(1, share) * (HEIGHT - 20);
};

const GUIDES = [100, 1000];

/** The signature picture of the program: the longest interruption per moment. */
export function pulseLine(result, animate = false) {
  const curve = result?.curve || [];
  const baseline = level(FLOOR);
  if (!curve.length) return restingLine();
  const guides = GUIDES.map((us) => svg("line", { class: "guide", x1: 0, x2: WIDTH, y1: level(us), y2: level(us) }));
  const peaks = thinOut(curve, POINTS);
  const step = WIDTH / peaks.length;
  const path = peaks.map((us, index) => `L${((index + 0.5) * step).toFixed(1)} ${level(us).toFixed(1)}`).join("");
  const line = `M0 ${level(peaks[0]).toFixed(1)}${path}L${WIDTH} ${level(peaks.at(-1)).toFixed(1)}`;
  return h(
    "div",
    { class: "pulse-picture" },
    svg(
      "svg",
      { class: "pulse-svg", viewBox: `0 0 ${WIDTH} ${HEIGHT}`, preserveAspectRatio: "none", role: "img", "aria-label": pulseSummary(result) },
      svg("path", { class: "under", d: `${line}V${baseline}H0Z` }),
      guides,
      svg("path", { class: `trace ${animate ? "fresh" : ""}`, d: line, pathLength: "1" }),
    ),
    GUIDES.map((us) => h("span", { class: "guide-label number", css: { top: `${(level(us) / HEIGHT) * 100}%` } }, as("micro", us))),
  );
}

const groupSize = (curve, most) => Math.max(1, Math.ceil(curve.length / most));

/** How much time one point of the picture stands for, in milliseconds. */
export const pulseStep = (result) => result.bucket_ms * groupSize(result.curve, POINTS);

/** Fewer points without hiding anything: every point is the highest one of its group. */
export function thinOut(curve, most) {
  const size = groupSize(curve, most);
  return Array.from({ length: Math.ceil(curve.length / size) }, (_, index) => Math.max(...curve.slice(index * size, (index + 1) * size)));
}

/** No measurement yet: a dotted line instead of invented data. */
const restingLine = () =>
  h(
    "div",
    { class: "pulse-picture empty" },
    svg(
      "svg",
      { class: "pulse-svg", viewBox: `0 0 ${WIDTH} 20`, preserveAspectRatio: "none", role: "img", "aria-label": t("ui.not_measured") },
      svg("line", { class: "rest", x1: 0, x2: WIDTH, y1: 10, y2: 10 }),
    ),
  );

export const pulseSummary = (result) =>
  `${t("overview.longest")}: ${as("micro", result.longest_us)}. ${t("overview.lost")}: ${as("number", result.lost_percent)} %.`;

/** Every ping as one tick on a common scale in milliseconds. */
export function pingStrip(target, most) {
  const marks = target.samples
    .filter((sample) => sample !== null)
    .map((sample) => {
      const x = (Math.min(sample, most) / most) * WIDTH;
      return svg("line", { class: "tick", x1: x, x2: x, y1: 4, y2: 20 });
    });
  const middle = (Math.min(target.median_ms || 0, most) / most) * WIDTH;
  return svg(
    "svg",
    { class: "strip", viewBox: `0 0 ${WIDTH} 24`, preserveAspectRatio: "none", "aria-hidden": "true" },
    svg("line", { class: "guide", x1: 0, x2: WIDTH, y1: 12, y2: 12 }),
    marks,
    svg("line", { class: "median", x1: middle, x2: middle, y1: 0, y2: 24 }),
  );
}

/** Frame times: the lower and the calmer, the better. */
export function frameLine(result) {
  const most = Math.max(result.median_ms * 4, result.p99_ms * 1.2);
  const step = WIDTH / Math.max(1, result.curve.length - 1);
  const y = (value) => HEIGHT - 6 - (Math.min(value, most) / most) * (HEIGHT - 12);
  const path = result.curve.map((value, index) => `${index ? "L" : "M"}${(index * step).toFixed(1)} ${y(value).toFixed(1)}`).join("");
  return h(
    "div",
    { class: "pulse-picture" },
    svg(
      "svg",
      { class: "pulse-svg", viewBox: `0 0 ${WIDTH} ${HEIGHT}`, preserveAspectRatio: "none", role: "img", "aria-label": `${as("number", result.average_fps)} fps` },
      svg("line", { class: "guide", x1: 0, x2: WIDTH, y1: y(result.median_ms), y2: y(result.median_ms) }),
      svg("path", { class: "trace", d: path, pathLength: "1" }),
    ),
    h("span", { class: "guide-label number", css: { top: `${(y(result.median_ms) / HEIGHT) * 100}%` } }, `${as("number", result.median_ms)} ms`),
  );
}

/** A share as a bar, always next to the number. */
export const share = (part) =>
  h("span", { class: "share", "aria-hidden": "true" }, h("i", { css: { transform: `scaleX(${Math.max(0, Math.min(1, part))})` } }));
