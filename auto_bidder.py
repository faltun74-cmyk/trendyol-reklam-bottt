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

async def run_browser_bot():
    cookie_raw = os.environ.get("TRENDYOL_COOKIE", "").strip()
    if not cookie_raw:
        send_notify("Hata", "TRENDYOL_COOKIE bos!")
        return

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
            viewport={"width": 1440, "height": 900}
        )

        cookies = json.loads(cookie_raw)
        clean_cookies = [{"name": c["name"], "value": c["value"], "domain": c.get("domain", ".trendyol.com"), "path": c.get("path", "/")} for c in cookies]
        await context.add_cookies(clean_cookies)

        page = await context.new_page()
        await page.goto("https://trendyol.com", wait_until="domcontentloaded", timeout=60000)
        await page.wait_for_timeout(7000)

        current_url = page.url
        body_text = await page.inner_text("body")
        clean_preview = " ".join(body_text.split())[:220]

        send_notify(
            "👁️ Botun Ekranda Gordugu",
            f"Adres: {current_url}\nEkrandaki Yazi: {clean_preview}"
        )

        await browser.close()

if __name__ == "__main__":
    asyncio.run(run_browser_bot())
