/* Website E2E: a guest buys Premium by card. Needs the same servers as ton_flow.mjs plus CLICK_* keys
   (CLICK_SERVICE_ID, CLICK_SECRET_KEY are read here too, to sign the webhooks Click would send).
   Env: BASE_URL, API_URL, CHROMIUM, SHOTS_DIR. */
import { chromium } from "playwright";
import { createHash } from "crypto";
import fs from "fs";
const BASE = process.env.BASE_URL ?? "http://localhost:3000";
const API = process.env.API_URL ?? "http://127.0.0.1:8000";
const out = process.env.SHOTS_DIR ?? "e2e-shots";
fs.mkdirSync(out, { recursive: true });
const ok = (c, m) => { console.log(c ? "PASS" : "FAIL", m); if (!c) process.exitCode = 1; };
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM, args: ["--no-sandbox"] });
const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 }, deviceScaleFactor: 2, locale: "uz-UZ" });
let payUrl = null;
await ctx.route("https://my.click.uz/**", (r) => { payUrl = new URL(r.request().url()); return r.fulfill({ contentType: "text/html", body: "<h1>Click</h1>" }); });
const page = await ctx.newPage();
const errors = []; page.on("pageerror", (e) => errors.push(e.message));
page.on("console", (m) => { if (m.type() === "error" && !/404|422/.test(m.text())) errors.push(m.text()); });
const requested = []; page.on("request", (r) => requested.push(r.url()));

await page.goto(BASE); await page.waitForSelector("[data-testid=site-plan-6]");
ok(!requested.some((u) => /telegram\.org|tonconnect/i.test(u)), "website loads nothing from Telegram or TON");
await page.click("[data-testid=site-plan-6]");
await page.fill("[data-testid=site-username]", "nouser_abc");
await page.waitForFunction(() => document.querySelector("[data-testid=site-check]").textContent.includes("topilmadi"));
ok(await page.isDisabled("[data-testid=site-pay]"), "unknown username blocks payment");
await page.fill("[data-testid=site-username]", "nopremium_abc");
await page.waitForFunction(() => document.querySelector("[data-testid=site-check]").textContent.includes("Premium bor"));
ok(await page.isDisabled("[data-testid=site-pay]"), "an account with Premium blocks payment");
await page.fill("[data-testid=site-username]", "https://t.me/valid_user");
await page.waitForFunction(() => document.querySelector("[data-testid=site-check]").textContent.includes("Topildi"));
await page.click("[data-testid=site-method-click]");
await page.screenshot({ path: `${out}/site-desktop.png`, fullPage: true });
const total = (await page.textContent("[data-testid=site-total]")).replace(/\D/g, "");
await page.click("[data-testid=site-pay]"); await page.waitForURL(/my\.click\.uz/);
const q = payUrl.searchParams;
ok(q.get("amount") === `${total}.00` && /^PM-/.test(q.get("transaction_param")), `Click link has the shown price: ${q.get("amount")}`);
const back = q.get("return_url");

const hook = async (action, extra = {}) => {
  const f = { click_trans_id: String(Date.now()).slice(-9), service_id: process.env.CLICK_SERVICE_ID, click_paydoc_id: "1", merchant_trans_id: q.get("transaction_param"), amount: q.get("amount"), action, error: "0", error_note: "Success", sign_time: "2026-12-23 12:00:00", ...extra };
  f.sign_string = createHash("md5").update(f.click_trans_id + f.service_id + process.env.CLICK_SECRET_KEY + f.merchant_trans_id + (f.merchant_prepare_id ?? "") + f.amount + f.action + f.sign_time).digest("hex");
  return [f, await (await fetch(`${API}/api/pay/click/${action === "0" ? "prepare" : "complete"}`, { method: "POST", body: new URLSearchParams(f) })).json()];
};
await page.goto(back); await page.waitForSelector("[data-testid=site-status]");
ok((await page.textContent("[data-testid=site-status]")).includes("kutilmoqda") && await page.isVisible("[data-testid=site-pay-now]"), "order page waits for payment and lets the buyer continue");
await page.screenshot({ path: `${out}/site-order-waiting.png`, fullPage: true });
const [sent, prep] = await hook("0"); ok(prep.error === 0, "prepare accepted");
const [, done] = await hook("1", { click_trans_id: sent.click_trans_id, merchant_prepare_id: String(prep.merchant_prepare_id) }); ok(done.error === 0, "complete accepted");
await page.waitForFunction(() => document.querySelector("[data-testid=site-status]").textContent.includes("Yetkazildi"), null, { timeout: 25000 });
ok(true, "order page turns to 'Yetkazildi' by itself");
await page.screenshot({ path: `${out}/site-order-done.png`, fullPage: true });
await page.goto(`${BASE}/my`); await page.waitForSelector("a[href^='/order/']"); ok(true, "the order is listed for this browser");

const phone = await browser.newContext({ viewport: { width: 360, height: 760 }, deviceScaleFactor: 2, locale: "ru-RU", colorScheme: "dark" });
const m = await phone.newPage(); await m.goto(BASE); await m.click("[data-testid=product-stars]"); await m.click("[data-testid=site-pkg-custom]");
await m.fill("[data-testid=site-custom]", "777"); await m.waitForFunction(() => /\d/.test(document.querySelector("[data-testid=site-total]").textContent));
ok((await m.textContent("h1")).includes("Telegram Premium и Stars"), "Russian browser gets Russian");
ok(await m.evaluate(() => document.documentElement.scrollWidth <= innerWidth), "no sideways scroll on a 360px phone");
await m.screenshot({ path: `${out}/site-mobile-dark.png`, fullPage: true });
await m.goto(`${BASE}/oferta`); await m.waitForSelector("h2"); await m.screenshot({ path: `${out}/site-oferta.png` });
ok((await phone.request.get(`${BASE}/order/nope`)).ok() && errors.length === 0, `no page errors ${errors.slice(0, 3).join(" | ")}`);
await browser.close();
