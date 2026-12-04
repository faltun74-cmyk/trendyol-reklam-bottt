import os
import json
import asyncio
import requests
from datetime import datetime, timezone, timedelta
from playwright.async_api import async_playwright

def get_tr_now():
    return datetime.now(timezone(timedelta(hours=3)))

def send_notify(title, msg):
    topic = os.environ.get("NTFY_TOPIC", "").strip()
    if not topic:
        return
    try:
        requests.post("https://ntfy.sh", json={"topic": topic, "title": title, "message": msg, "priority": 4}, timeout=10)
    except Exception:
        pass

def calculate_target_cpc():
    now = get_tr_now()
    h = now.hour
    base = float(os.environ.get("BASE_CPC", "3.27"))
    if h >= 19 or h == 0:
        return round(base * 1.15, 2), "🔥 Zirve Saat (Yüksek Teklif)"
    return base, "⚡ Standart / Tasarruf Saati"

async def run_browser_bot():
    cookie_raw = os.environ.get("TRENDYOL_COOKIE", "").strip()
    if not cookie_raw:
        print("TRENDYOL_COOKIE eksik!")
        return

    target_cpc, mode_name = calculate_target_cpc()
    time_str = get_tr_now().strftime("%H:%M")

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
            viewport={"width": 1366, "height": 768}
        )

        try:
            cookies = json.loads(cookie_raw)
            clean_cookies = []
            for c in cookies:
                clean_cookies.append({
                    "name": c["name"],
                    "value": c["value"],
                    "domain": c.get("domain", ".trendyol.com"),
                    "path": c.get("path", "/")
                })
            await context.add_cookies(clean_cookies)
        except Exception as e:
            send_notify("Cerez Hatasi", f"Trendyol cerezi okunamadi: {str(e)[:50]}")
            await browser.close()
            return

        page = await context.new_page()
        await page.goto("https://trendyol.com", wait_until="networkidle", timeout=60000)
        await page.wait_for_timeout(4000)

        if "login" in page.url or "giris" in page.url:
            send_notify("⚠️ Oturum Suresi Doldu!", "Trendyol cerezinizi yenileyip GitHub Secrets kismina yapistirmaniz gerekiyor.")
            await browser.close()
            return

        try:
            bid_inputs = await page.locator("input[type='number'], input[placeholder*='TBM'], input[name*='bid']").all()
            updated_count = 0
            for inp in bid_inputs:
                if await inp.is_visible() and await inp.is_enabled():
                    await inp.fill(str(target_cpc))
                    await inp.press("Enter")
                    updated_count += 1
                    await page.wait_for_timeout(1000)

            save_btns = await page.locator("button:has-text('Kaydet'), button:has-text('Güncelle'), button:has-text('Onayla')").all()
            for btn in save_btns:
                if await btn.is_visible() and await btn.is_enabled():
                    await btn.click()
                    await page.wait_for_timeout(2000)

            send_notify(
                "🤖 Otomatik Teklif Guncellendi",
                f"Saat {time_str} ({mode_name}): Paneldeki teklifler {target_cpc} TL olarak islendi ({updated_count} alan)."
            )
        except Exception as e:
            send_notify("Panel Islem Uyarisi", f"Sayfa acildi ancak buton yapisi farkli: {str(e)[:60]}")

        await browser.close()

if __name__ == "__main__":
    asyncio.run(run_browser_bot())
