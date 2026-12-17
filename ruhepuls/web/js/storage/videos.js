// All videos with a preview, so that nobody has to open them one by one.

import { h } from "../dom.js";
import { pictureUrl } from "../net.js";
import { emptyState, pick } from "../parts.js";
import { as, duration, t } from "../text.js";

const SORTS = {
  big: (first, second) => second.size - first.size,
  old: (first, second) => first.changed - second.changed,
  new: (first, second) => second.changed - first.changed,
};

export function videosView(videos, choice, act) {
  if (!videos.length) return emptyState(t("storage.videos_none"));
  const sources = [...new Set(videos.map((video) => video.source))];
  const shown = videos.filter((video) => !choice.source || video.source === choice.source).sort(SORTS[choice.sort]);
  const size = shown.reduce((sum, video) => sum + video.size, 0);
  return [
    h(
      "div",
      { class: "tools" },
      h("strong", { class: "count-line" }, t("storage.videos_count", { count: shown.length, size })),
      sources.length > 1 && pick(t("storage.source"), choice.source, [["", t("ui.all")], ...sources.map((source) => [source, source])], (source) => act.chooseVideos({ ...choice, source })),
      pick(t("storage.sort"), choice.sort, Object.keys(SORTS).map((sort) => [sort, t(`storage.sort_${sort}`)]), (sort) => act.chooseVideos({ ...choice, sort })),
    ),
    h("p", { class: "lead" }, t("storage.videos_note")),
    h("ul", { class: "gallery" }, shown.map((video) => videoCard(video, act))),
  ];
}

function videoCard(video, act) {
  const card = h("li", { class: act.isChosen(video.path) ? "video chosen" : "video", "data-path": video.path });
  const image = h("img", {
    src: pictureUrl(video.path),
    alt: "",
    loading: "lazy",
    decoding: "async",
    onerror: () => image.replaceWith(h("span", { class: "no-preview" }, t("storage.no_preview"))),
  });
  card.append(
    h("input", {
      type: "checkbox",
      checked: act.isChosen(video.path),
      "aria-label": t("optimize.select", { name: video.name }),
      onchange: (event) => {
        act.select(video, event.target.checked);
        card.classList.toggle("chosen", event.target.checked);
      },
    }),
    h(
      "button",
      { type: "button", class: "video-picture", "aria-label": `${t("storage.play")}: ${video.name}`, onclick: () => act.open(video.path, true) },
      image,
      video.seconds && h("span", { class: "length number" }, duration(video.seconds)),
    ),
    h("p", { class: "video-text" }, h("span", {}, `${as("day", video.changed)}, ${as("clock", video.changed)}`), h("strong", { class: "number" }, as("size", video.size))),
    h("p", { class: "quiet small video-name", title: video.name }, video.group || video.name),
  );
  return card;
}
