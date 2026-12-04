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
    return base, "⚡ Standart Saat"

async def run_browser_bot():
    cookie_raw = os.environ.get("TRENDYOL_COOKIE", "").strip()
    if not cookie_raw:
        return

    target_cpc, mode_name = calculate_target_cpc()
    time_str = get_tr_now().strftime("%H:%M")

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True,
            args=["--disable-blink-features=AutomationControlled", "--no-sandbox"]
        )
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
            viewport={"width": 1366, "height": 768},
            locale="tr-TR",
            timezone_id="Europe/Istanbul"
        )

        # Çerezleri hem .trendyol.com hem https://trendyol.com için eksiksiz yükle
        raw_list = json.loads(cookie_raw)
        formatted_cookies = []
        for c in raw_list:
            name = c.get("name", "")
            val = c.get("value", "")
            if not name or not val:
                continue
            ss = str(c.get("sameSite", "Lax")).capitalize()
            if ss not in ["Strict", "Lax", "None"]:
                ss = "Lax"
            for dom in [".trendyol.com", "https://trendyol.com"]:
                formatted_cookies.append({
                    "name": name,
                    "value": val,
                    "domain": dom,
                    "path": "/",
                    "secure": True,
                    "httpOnly": bool(c.get("httpOnly", False)),
                    "sameSite": ss
                })
        await context.add_cookies(formatted_cookies)

        page = await context.new_page()
        # Bot gizleme scripti
        await page.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")

        # Önce satıcı ana kontrol paneline gir, oturumu ısıt
        await page.goto("https://trendyol.com", wait_until="domcontentloaded", timeout=60000)
        await page.wait_for_timeout(5000)

        # Ardından Reklam Yönetimi sayfasına geç
        await page.goto("https://trendyol.com", wait_until="domcontentloaded", timeout=60000)
        await page.wait_for_timeout(6000)

        current_url = page.url
        if "https://trendyol.com" not in current_url or "login" in current_url:
            body_preview = " ".join((await page.inner_text("body")).split())[:150]
            send_notify("⚠️ Panel Giris Engeli", f"Adres: {current_url}\nNot: Trendyol guncel cerez veya TR IP istiyor. Icerik: {body_preview}")
            await browser.close()
            return

        # Satıcı paneli açıldı! Kampanyaya gir ve teklifleri güncelle
        clicked_camp = False
        rows = await page.locator("table tbody tr, [class*='campaign'] a").all()
        for row in rows:
            txt = await row.inner_text()
            if "Aktif" in txt or "Yayında" in txt or "Atlet" in txt or "TL" in txt:
                link = row.locator("a").first
                if await link.count() > 0:
                    await link.click()
                else:
                    await row.click()
                clicked_camp = True
                break

        await page.wait_for_timeout(5000)

        edit_btns = await page.locator("svg[data-icon='edit'], .anticon-edit, button:has-text('Düzenle'), [class*='edit']").all()
        for eb in edit_btns[:10]:
            try:
                if await eb.is_visible():
                    await eb.click()
                    await page.wait_for_timeout(800)
            except Exception:
                pass

        all_inputs = await page.locator("input:not([type='hidden']):not([type='checkbox']):not([type='radio'])").all()
        updated_count = 0
        for inp in all_inputs:
            try:
                if await inp.is_visible() and await inp.is_enabled():
                    val = await inp.input_value()
                    ph = (await inp.get_attribute("placeholder") or "").lower()
                    if "ara" in ph or "search" in ph or "barkod" in ph:
                        continue
                    if any(ch.isdigit() for ch in val) or "tbm" in ph or "teklif" in ph:
                        await inp.click()
                        await page.keyboard.press("Control+A")
                        await page.keyboard.press("Backspace")
                        await inp.fill(str(target_cpc))
                        await inp.press("Enter")
                        updated_count += 1
                        await page.wait_for_timeout(1000)
            except Exception:
                pass

        save_btns = await page.locator("button:has-text('Kaydet'), button:has-text('Güncelle'), button:has-text('Onayla'), svg[data-icon='check'], .anticon-check").all()
        for btn in save_btns:
            try:
                if await btn.is_visible():
                    await btn.click()
                    await page.wait_for_timeout(1500)
            except Exception:
                pass

        send_notify(
            "✅ Satici Paneli Baglandi!",
            f"Saat {time_str} ({mode_name}) | Kampanya: {clicked_camp} | Guncellenen alan: {updated_count} | Hedef TBM: {target_cpc} TL"
        )
        await browser.close()

if __name__ == "__main__":
    asyncio.run(run_browser_bot())
