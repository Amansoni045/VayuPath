import { test, expect } from "@playwright/test"

test.use({ channel: "chrome", launchOptions: { args: ["--enable-unsafe-swiftshader"] } })
test.setTimeout(100000)
const check = expect.configure({ timeout: 30000 })

const sites = process.env.PLANNER_URL ? { Preview: process.env.PLANNER_URL } : {
  Pages: "https://amansoni045.github.io/VayuPath/",
  Vercel: "https://vayupathncr.vercel.app/"
}

for (const [site, url] of Object.entries(sites)) {
  test(site + " live trip", async ({ page }) => {
    if (process.env.MOBILE === "yes") await page.setViewportSize({ width: 375, height: 812 })
    const button = name => page.getByRole("button", { name, exact: true })
    if (process.env.SIMULATE_OUTAGE === "yes" && site === "Pages") {
      await page.route("**/roads/drive.json", route => route.abort())
    }
    await page.goto(url, { waitUntil: "domcontentloaded" })
    await check(page.locator(".source")).toHaveText(/^(Live|Backup) ·/)
    await check(button("Compare routes")).toBeVisible()
    await page.locator("#trip-map").scrollIntoViewIfNeeded()
    await check(page.locator(".pin.start")).toBeVisible()
    await test.step("Search and confirm street", async () => {
      await button("From Connaught Place").click()
      await page.getByRole("searchbox").fill("Barakhamba")
      await button("Barakhamba Road").click()
      await button("Set start").click()
      await check(button("From Barakhamba Road")).toBeVisible()
      await check(button("To India Gate")).toBeVisible()
    })

    let walkingMinutes
    for (const mode of ["Walk", "Drive"]) {
      await test.step(mode + " departure and route", async () => {
        await button(mode).click()
        await check(button(mode)).toHaveAttribute("aria-pressed", "true")
        await check(page.locator(".duration")).toHaveText(/[1-9]\d* min.*km/)
        const wait = page.getByLabel("Can wait", { exact: true })
        const rows = page.locator(".times button")
        await wait.selectOption("30")
        await check(rows).toHaveCount(2)
        await wait.selectOption("120")
        await check(rows).toHaveCount(5)
        const values = await rows.evaluateAll(buttons => buttons.map(row => ({
          time: row.querySelector("span").textContent,
          selected: row.getAttribute("aria-pressed") === "true",
          pollution: Number(row.querySelector("b").textContent)
        })))
        const minimum = Math.min(...values.map(row => row.pollution))
        expect(Number.isFinite(minimum) && minimum >= 0).toBe(true)
        const best = values.find(row => row.selected)
        expect(best?.pollution).toBe(minimum)
        const title = page.locator(".result h2")
        await check(title).toHaveText(/\d+:\d\d [AP]M/)
        await check(title).toContainText(best.time)
        await rows.last().click()
        await check(rows.last()).toHaveAttribute("aria-pressed", "true")
        if (site === "Preview") await page.locator(".compareLink").click()
        else await button("Compare routes").click()
        if (site === "Preview") {
          await check(page.locator(".route").first()).toContainText("Average PM₂.₅")
          await check(page.locator(".routes")).toContainText("Exposure adds up")
          expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
        }
        const fastest = page.locator(".route").first()
        await check(fastest).toContainText(/Fastest\d+\.\d min/)
        await check(fastest).toContainText(/Exposure \d+ · Range \d+–\d+/)
        const minutes = parseFloat(await fastest.locator(".row b").last().innerText())
        expect(minutes).toBeGreaterThan(0)
        if (mode === "Walk") walkingMinutes = minutes
        else expect(minutes).toBeLessThan(walkingMinutes)
        console.log(site, mode, await fastest.innerText())
        await button("Departure times").click()
      })
    }
  })
}
