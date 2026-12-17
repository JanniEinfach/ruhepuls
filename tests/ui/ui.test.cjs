// The window in a real browser (Microsoft Edge), with an invented PC from tests/demo.py.
//
//   cd tests/ui && npm install && npm test

const assert = require("node:assert/strict");
const { spawn } = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");
const { after, before, beforeEach, describe, it } = require("node:test");
const { chromium } = require("playwright-core");

const ROOT = path.resolve(__dirname, "..", "..");
const PYTHON = process.env.PYTHON || "python";
const PAGES = [
  "overview",
  "hardware",
  "optimize/suggestions",
  "optimize/leftovers",
  "optimize/startup",
  "optimize/devices",
  "optimize/care",
  "optimize/knowledge",
  "graphics",
  "network",
  "measure/pulse",
  "measure/trace",
  "measure/frames",
  "measure/boot",
  "measure/compare",
  "storage/clean",
  "storage/folder",
  "storage/files",
  "storage/videos",
  "storage/log",
  "history",
  "settings",
];
const MACHINES = ["amd_gamer", "intel_hybrid", "two_die_x3d", "office_laptop", "virtual_machine", "nothing"];

let browser;
before(async () => {
  browser = await chromium.launch({ channel: "msedge" });
});
after(() => browser?.close());

/** Starts the demo and returns its address, its data folder and a way to end it. */
function demo(machine = "amd_gamer") {
  const child = spawn(PYTHON, ["-X", "utf8", path.join(ROOT, "tests", "demo.py"), "--machine", machine], { cwd: ROOT });
  return new Promise((ready, failed) => {
    let errors = "";
    child.stderr.on("data", (text) => (errors += text));
    child.on("exit", () => failed(new Error(errors)));
    child.stdout.once("data", (line) => {
      const [address, ...folder] = line.toString().trim().split(" ");
      child.removeAllListeners("exit");
      ready({ address, folder: folder.join(" "), stop: () => child.kill() });
    });
  });
}

/** A fresh window. Everything the browser complains about ends up in `problems`. */
async function open(address, options = {}) {
  const context = await browser.newContext({ viewport: { width: 1320, height: 880 }, locale: "en-GB", ...options });
  const page = await context.newPage();
  page.problems = [];
  page.on("console", (entry) => entry.type() === "error" && page.problems.push(entry.text()));
  page.on("pageerror", (error) => page.problems.push(error.message));
  await page.goto(address);
  await page.waitForSelector("#content h1");
  return page;
}

const dialog = (page) => page.locator("dialog[open]");
const button = (scope, name) => scope.getByRole("button", { name });

async function accept(page) {
  await button(dialog(page), /I have read and understand the risks/).click();
  await dialog(page).waitFor({ state: "detached" });
}

async function go(page, place) {
  await page.evaluate((hash) => (location.hash = hash), `#/${place}`);
  await page.waitForFunction(() => document.querySelector("#content h1"));
  await page.waitForTimeout(150);
}

describe("safety notice", () => {
  let place;
  beforeEach(async (context) => {
    place = await demo();
    context.after?.(() => place.stop());
  });

  it("comes first and cannot be waved through", async () => {
    const page = await open(place.address);
    assert.equal(await dialog(page).count(), 1);
    assert.match(await dialog(page).innerText(), /at your own risk/);
    assert.match(await dialog(page).innerText(), /restore point is not a backup/i);
    assert.equal(await dialog(page).locator("input").count(), 0, "nothing is ticked in advance");
    await page.keyboard.press("Escape");
    assert.equal(await dialog(page).count(), 1);
    place.stop();
  });

  it("allows looking around without accepting, but no change", async () => {
    const page = await open(place.address);
    await button(dialog(page), "Only look and measure").click();
    assert.match(await page.locator("#side-foot").innerText(), /View only/);
    await go(page, "optimize/suggestions");
    await page.locator('[data-id="pointer-precision"] .button').click();
    assert.match(await dialog(page).innerText(), /Before you change anything/);
    assert.deepEqual(page.problems, []);
    place.stop();
  });

  it("remembers the answer together with version and time", async () => {
    const page = await open(place.address);
    await accept(page);
    await page.reload();
    await page.waitForSelector("#content h1");
    assert.equal(await dialog(page).count(), 0);
    const file = path.join(place.folder, "consent.json");
    const saved = JSON.parse(fs.readFileSync(file, "utf8"));
    assert.ok(saved.version === 1 && saved.at > 1.7e9);

    fs.writeFileSync(file, JSON.stringify({ ...saved, version: 0 })); // an older text was accepted
    await page.reload();
    await dialog(page).waitFor();
    place.stop();
  });

  it("can be read again and withdrawn in the settings", async () => {
    const page = await open(place.address);
    await accept(page);
    await go(page, "settings");
    await button(page.locator("main"), "Read the notice").click();
    assert.match(await dialog(page).innerText(), /Confirmed on/);
    await button(dialog(page), "Close").click();
    await button(page.locator("main"), "Withdraw confirmation").click();
    await page.waitForFunction(() => /View only/.test(document.querySelector("#side-foot").innerText));
    place.stop();
  });
});

describe("changes", () => {
  let place;
  let page;
  beforeEach(async () => {
    place = await demo();
    page = await open(place.address);
    await accept(page);
  });

  it("are shown exactly, applied, listed and taken back", async () => {
    await go(page, "optimize/suggestions");
    await page.locator('[data-id="pointer-precision"] .button').click();
    const text = await dialog(page).innerText();
    for (const part of ["This change will be made", "The catch", "6 / 10 / 1", "0 / 0 / 0", "takes effect at once"]) assert.ok(text.includes(part), part);
    await button(dialog(page), "Change now").click();
    await page.waitForFunction(() => /Change applied/.test(document.querySelector("dialog[open]")?.innerText || ""));
    await button(dialog(page), "Close").click();
    await go(page, "history");
    const row = page.locator(".change");
    assert.match(await row.innerText(), /applied/);
    await button(row, /Undo/).click();
    await page.waitForFunction(() => /undone/.test(document.querySelector(".change").innerText));
    assert.match(await page.locator("#toast").innerText(), /old value is restored/);
    assert.deepEqual(page.problems, []);
    place.stop();
  });

  it("with a risk need an answer of their own", async () => {
    await go(page, "optimize/suggestions");
    await page.locator('[data-id="pointer-precision"] input').check();
    await page.locator('[data-id="usb-suspend"] input').check();
    await button(page.locator("#bar"), "Review changes").click();
    const now = button(dialog(page), "Change now");
    assert.ok(await now.isDisabled());
    const agree = dialog(page).getByRole("checkbox", { name: /still want to change/ });
    assert.equal(await agree.count(), 1);
    assert.equal(await agree.isChecked(), false);
    await agree.check();
    assert.ok(await now.isEnabled());
    await agree.uncheck();
    assert.ok(await now.isDisabled());
    await page.keyboard.press("Escape");
    await go(page, "history");
    assert.match(await page.locator("main").innerText(), /Nothing has been changed/);
    place.stop();
  });

  it("with administrator rights offer a restore point and say when a restart is due", async () => {
    await go(page, "optimize/leftovers");
    await page.locator('[data-id="default-cpu-mitigations"] .button').click();
    assert.match(await dialog(page).innerText(), /administrator rights for “Python”/);
    assert.match(await dialog(page).innerText(), /restore point/i);
    const wish = dialog(page).getByRole("checkbox", { name: /restore point/i });
    if (await wish.isEnabled()) await wish.check();
    await button(dialog(page), "Change now").click();
    await page.waitForFunction(() => /Change applied/.test(document.querySelector("dialog[open]")?.innerText || ""));
    await button(dialog(page), "Close").click();
    await page.waitForFunction(() => /Restart needed/.test(document.querySelector("#side-foot").innerText));
    await go(page, "history");
    assert.match(await page.locator(".change").innerText(), /waiting for a restart/);
    place.stop();
  });

  it("of the refresh rate go back without an answer", async () => {
    await go(page, "optimize/suggestions");
    await page.locator('[data-id^="refresh-rate"] .button').click();
    await button(dialog(page), "Change now").click();
    await dialog(page).getByText("Is the picture all right?").waitFor();
    await button(dialog(page), "Go back").click();
    await dialog(page).getByText("Is the picture all right?").waitFor({ state: "detached" });
    await button(dialog(page), "Close").click();
    await go(page, "history");
    assert.match(await page.locator(".change").innerText(), /undone/);
    place.stop();
  });
});

describe("keyboard", () => {
  it("reaches everything, shows where it is and never gets lost", async () => {
    const place = await demo();
    const page = await open(place.address);
    await accept(page);
    await page.reload();
    await page.waitForSelector("#content h1");
    await page.evaluate(() => {
      document.body.tabIndex = -1; // start at the very top, like after opening the window
      document.body.focus();
      document.body.removeAttribute("tabindex");
    });
    await page.keyboard.press("Tab");
    assert.equal(await page.evaluate(() => document.activeElement.id), "skip");
    const seen = [];
    for (let step = 0; step < 12; step += 1) {
      await page.keyboard.press("Tab");
      seen.push(
        await page.evaluate(() => {
          const spot = document.activeElement;
          return { name: spot.innerText || spot.ariaLabel, outline: getComputedStyle(spot).outlineStyle, page: spot.dataset.page };
        }),
      );
    }
    assert.ok(seen.every((spot) => spot.outline !== "none"), JSON.stringify(seen));
    assert.equal(seen.filter((spot) => spot.page).length, 9);

    await page.locator('[data-page="optimize"]').focus();
    await page.keyboard.press("Enter");
    await page.waitForFunction(() => /Optimize/.test(document.querySelector("h1")?.innerText));
    assert.equal(await page.evaluate(() => document.activeElement.tagName), "H1", "the new page is announced");

    const opener = page.locator('[data-id="pointer-precision"] .button');
    await opener.focus();
    await page.keyboard.press("Enter");
    await dialog(page).waitFor();
    for (let step = 0; step < 8; step += 1) {
      await page.keyboard.press("Tab");
      const inside = await page.evaluate(() => document.activeElement === document.body || Boolean(document.activeElement.closest("dialog")));
      assert.ok(inside, "the focus stays in the dialog");
    }
    await page.keyboard.press("Escape");
    assert.equal(await dialog(page).count(), 0);
    assert.deepEqual(page.problems, []);
    place.stop();
  });
});

describe("every page", () => {
  for (const machine of MACHINES) {
    it(`works on: ${machine}`, async () => {
      const place = await demo(machine);
      for (const [width, locale] of [
        [1320, "en-GB"],
        [820, "de-DE"],
        [500, "de-DE"],
      ]) {
        const page = await open(place.address, { viewport: { width, height: 800 }, locale });
        if (await dialog(page).count()) await dialog(page).getByRole("button").first().click();
        await page.evaluate(
          async ([language]) => {
            const key = document.querySelector('meta[name="key"]').content;
            await fetch("/api/config", { method: "POST", headers: { "X-Key": key, "Content-Type": "application/json" }, body: JSON.stringify({ language }) });
          },
          [locale.slice(0, 2)],
        );
        await page.reload();
        await page.waitForSelector("#content h1");
        for (const name of PAGES) {
          await go(page, name);
          await page.waitForFunction(() => !/^(Loading|Wird geladen) …$/.test(document.querySelector("#content").innerText.trim()), null, { timeout: 30000 });
          const found = await page.evaluate(() => ({
            overflow: document.documentElement.scrollWidth - innerWidth,
            gaps: document.querySelector("main").innerText.match(/\b(nav|notice|ui|top|overview|hardware|goal|risk|level|restart|module|optimize|review|settings|advice|health|graphics|network|measure|care|storage|guard|history|prefs|knowledge|errors|helper|frames)\.[a-z_-]+/g),
            broken: /undefined|NaN|\[object/.test(document.querySelector("main").innerText),
          }));
          const spot = `${machine}, ${name}, ${width} px`;
          assert.ok(found.overflow <= 0, `${spot}: ${found.overflow} px too wide`);
          assert.equal(found.gaps, null, `${spot}: missing texts`);
          assert.equal(found.broken, false, `${spot}: broken value`);
        }
        assert.deepEqual(page.problems, [], `${machine} at ${width} px`);
        await page.context().close();
      }
      place.stop();
    });
  }
});

describe("conditions", () => {
  it("respects the wish for little motion", async () => {
    const place = await demo();
    const page = await open(place.address, { reducedMotion: "reduce" });
    const time = await page.evaluate(() => getComputedStyle(document.querySelector("dialog")).animationDuration);
    assert.ok(Number.parseFloat(time) <= 0.001, time);
    place.stop();
  });

  it("says so when the program has ended", async () => {
    const place = await demo();
    const page = await open(place.address);
    await accept(page);
    place.stop();
    await page.waitForTimeout(500);
    await page.evaluate(() => (location.hash = "#/hardware"));
    await page.getByText("The program no longer answers").waitFor();
  });
});
