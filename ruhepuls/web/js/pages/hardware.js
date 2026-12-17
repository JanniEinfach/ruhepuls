// Everything the program has read about this PC, with its source where it matters.

import { h } from "../dom.js";
import { ask, run } from "../net.js";
import { button, emptyState, facts, jobBox, pageHead, section, word } from "../parts.js";
import { attempt, say } from "../shell.js";
import { as, t } from "../text.js";

const VBS_RUNNING = 2;
const MEMORY_INTEGRITY = 2;

export const load = () => ask("profile");

export function draw(machine, { refresh }) {
  const scan = jobBox(
    "scan",
    "scan",
    () =>
      button(t(machine ? "overview.scan_again" : "overview.scan"), () =>
        attempt(async () => {
          await run("scan");
          await refresh();
        }),
      ),
    false,
  );
  if (!machine) return [pageHead(t("hardware.title"), ""), emptyState(t("overview.never"), scan)];
  return [
    pageHead(t("hardware.title"), t("hardware.intro"), word(t("hardware.export"), copyReport), scan),
    h(
      "div",
      { class: "sheet" },
      processor(machine),
      graphics(machine),
      memory(machine),
      mainboard(machine),
      windows(machine),
      protection(machine),
      screens(machine),
      drives(machine),
      cards(machine),
      others(machine),
    ),
    missing(machine.errors),
  ];
}

const copyReport = () =>
  attempt(async () => {
    await navigator.clipboard.writeText(JSON.stringify(await ask("export"), null, 2));
    say(t("hardware.export_done"));
  });

const yesNo = (value) => (value === null || value === undefined ? null : t(value ? "ui.on" : "ui.off"));
const block = (title, rows) => section(title, null, facts(rows));

function processor({ cpu }) {
  if (!cpu) return block(t("hardware.processor"), [[t("hardware.board_model"), null]]);
  const cores = cpu.hybrid
    ? t("hardware.cores_hybrid", { fast: cpu.performance_cores, small: cpu.efficiency_cores, threads: cpu.threads })
    : t("hardware.cores_value", { cores: cpu.cores, threads: cpu.threads });
  return block(t("hardware.processor"), [
    [t("hardware.board_model"), cpu.name],
    [t("hardware.cores"), cores],
    [t("hardware.cache"), cpu.l3_kb && `${as("number", cpu.l3_kb / 1024)} MB`],
    [t("hardware.microcode"), cpu.microcode && `0x${cpu.microcode.toString(16).toUpperCase()}`],
  ]);
}

function graphics({ gpus }) {
  const rows = gpus.flatMap((gpu) => {
    const reading = gpu.reading || {};
    return [
      [t("hardware.board_model"), `${gpu.name} (${t(`hardware.${gpu.kind}`)})`],
      gpu.memory && [t("hardware.memory_graphics"), as("size", gpu.memory)],
      [t("hardware.driver"), gpu.driver_date ? `${gpu.driver_shown}, ${as("day", gpu.driver_date)}` : gpu.driver_shown],
      gpu.kind === "discrete" && [t("hardware.rebar"), yesNo(gpu.rebar)],
      gpu.scheduling && [t("hardware.scheduling"), yesNo(gpu.scheduling.enabled)],
      reading["pcie.link.width.current"] && [
        t("hardware.lanes"),
        t("hardware.lanes_value", { lanes: reading["pcie.link.width.current"], most: reading["pcie.link.width.max"] }),
      ],
      reading["temperature.gpu"] && [t("hardware.temperature"), `${reading["temperature.gpu"]} °C`],
    ];
  });
  return block(t("hardware.graphics"), rows.length ? rows : [[t("hardware.board_model"), null]]);
}

function memory({ ram }) {
  if (!ram) return block(t("hardware.memory"), [[t("hardware.size"), null]]);
  const speed = ram.rated && ram.rated !== ram.running ? "hardware.speed_rated" : "hardware.speed_value";
  const source = ram.rated_source === "part" && speed.endsWith("rated") ? ` (${t("hardware.source_part")})` : "";
  const guess = ram.channels && ram.channels_source === "estimated" ? ` (${t("hardware.source_estimated")})` : "";
  return block(t("hardware.memory"), [
    [t("hardware.size"), as("size", ram.bytes)],
    [t("hardware.type"), ram.type],
    [t("hardware.speed"), ram.running && t(speed, ram) + source],
    [t("hardware.channels"), ram.channels && `${ram.channels}${guess}`],
    ram.slots > 0 && [t("hardware.modules"), t("hardware.modules_value", { count: ram.modules.length, slots: ram.slots })],
  ]);
}

function mainboard({ board, bios, form, virtual: guest }) {
  return block(t("hardware.board"), [
    [t("hardware.board_model"), board && `${board.maker} ${board.model}`],
    [t("hardware.bios"), bios && [bios.version, bios.date && as("day", bios.date)].filter(Boolean).join(", ")],
    [t("hardware.form"), t(guest ? "hardware.vm" : `hardware.form_${form}`)],
  ]);
}

function windows({ os }) {
  return block(t("hardware.windows"), [
    [t("hardware.version"), os && `${os.caption?.replace("Microsoft ", "")} ${os.release || ""} (${os.build}.${os.ubr})`],
    [t("hardware.support"), os?.support_end && as("day", os.support_end)],
    [t("hardware.uptime"), os?.uptime_days !== null && t("hardware.uptime_value", { days: os?.uptime_days })],
    [t("hardware.installed"), os?.installed && as("day", os.installed)],
  ]);
}

function protection({ security, cpu }) {
  const active = (security?.antivirus || []).filter((entry) => entry.active).map((entry) => entry.name);
  const boot = security?.secure_boot;
  return block(t("hardware.security"), [
    [t("hardware.antivirus"), security && (active.join(", ") || t("ui.off"))],
    [t("hardware.secure_boot"), boot === null || boot === undefined ? null : yesNo(boot === 1)],
    [t("hardware.vbs"), security && yesNo(security.vbs === VBS_RUNNING)],
    [t("hardware.memory_integrity"), security && yesNo([security.running].flat().includes(MEMORY_INTEGRITY))],
    [t("hardware.virtualization"), yesNo(cpu?.virtualization || security?.vbs === VBS_RUNNING)],
  ]);
}

const screens = ({ screens: list }) =>
  block(
    t("hardware.screens"),
    list.map((screen) => [
      screen.name,
      [t("hardware.screen_value", screen), screen.max_hz - screen.hz > 1 && t("hardware.screen_max", { max: screen.max_hz })].filter(Boolean).join(", "),
    ]),
  );

const drives = ({ disks, volumes }) =>
  block(t("hardware.disks"), [
    ...(disks || []).map((disk) => [
      disk.name,
      [`${disk.media !== "Unspecified" ? disk.media : ""} ${disk.bus}`.trim(), as("size", disk.bytes), t(`hardware.health_${disk.health || "Unknown"}`)].join(", "),
    ]),
    ...(volumes || []).map((volume) => [`${volume.letter}: ${volume.label || ""}`.trim(), `${as("size", volume.free)} ${t("storage.free")} / ${as("size", volume.bytes)}`]),
    !disks && !volumes && [t("hardware.size"), null],
  ]);

const cards = ({ adapters, uplink }) =>
  block(t("hardware.network"), [
    ...(adapters || []).map((card) => [card.name, `${card.model}, ${card.up ? as("bits", card.bps) : t("network.disconnected")}`]),
    uplink?.virtual && [uplink.name, uplink.model],
    !adapters && [t("hardware.board_model"), null],
  ]);

const others = ({ audio, power }) =>
  block(t("hardware.power"), [
    [t("hardware.plan"), power?.plan_name],
    [t("hardware.audio"), audio && [...new Set(audio.map((device) => device.name))].join(", ")],
  ]);

function missing(errors) {
  const names = Object.entries(errors);
  return (
    names.length > 0 &&
    h("details", { class: "fold-away" }, h("summary", {}, `${t("hardware.errors")} (${names.length})`), facts(names))
  );
}
