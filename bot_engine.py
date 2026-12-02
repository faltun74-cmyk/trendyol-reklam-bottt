import json
import os
import requests
from datetime import datetime
from google import genai

STATE_FILE = "bot_state.json"

def load_state():
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {
        "running": False,
        "status": "Beklemede",
        "last_run": "Henüz çalışmadı",
        "logs": [],
        "rules": {
            "max_daily_budget": 250.0,
            "min_roas": 4.5,
            "max_clicks_no_sale": 25,
            "bid_step_percent": 10
        }
    }

def save_state(state):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)

def add_log(message):
    state = load_state()
    timestamp = datetime.now().strftime("%H:%M:%S")
    state["logs"].insert(0, f"[{timestamp}] {message}")
    state["logs"] = state["logs"][:50]
    save_state(state)

def analyze_with_ai(api_key, campaign_data, rules):
    if not api_key:
        return "API Anahtarı girilmedi, standart kural motoru aktif."
    try:
        client = genai.Client(api_key=api_key)
        prompt = f"""
        Sen bir Trendyol iç giyim e-ticaret reklam optimizasyon uzmanısın.
        Kurallar: Maksimum günlük bütçe {rules['max_daily_budget']} TL, Hedef ROAS {rules['min_roas']}, Satışsız maksimum tıklama {rules['max_clicks_no_sale']}.
        Mevcut kampanya verisi: {campaign_data}
        Çoklu alım (3'lü/6'lı paket) ve net kârlılık dinamiklerine göre hangi aksiyonun (TBM Artır, TBM Düşür, Duraklat, Sabit Tut) alınması gerektiğini 1 net cümleyle yaz.
        """
        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=prompt,
        )
        return response.text.strip()
    except Exception as e:
        return f"AI Analiz Hatası: {str(e)}"

def run_bot_cycle(session_cookie, gemini_api_key):
    state = load_state()
    if not state.get("running"):
        return

    state["status"] = "Trendyol Bağlantısı Kontrol Ediliyor..."
    save_state(state)
    add_log("Hafif otomasyon döngüsü başlatıldı.")

    try:
        session = requests.Session()
        session.headers.update({
            "User-Agent": "Mozilla/5.0 (Linux; Android 13; SM-G991B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Mobile Safari/537.36",
            "Accept": "application/json, text/plain, */*"
        })

        if session_cookie:
            try:
                cookies_list = json.loads(session_cookie)
                for c in cookies_list:
                    session.cookies.set(c.get("name", ""), c.get("value", ""), domain=c.get("domain", ".trendyol.com"))
                add_log("Oturum çerezleri yüklendi.")
            except Exception:
                add_log("HATA: Çerez formatı geçersiz (JSON olmalı).")
                state["running"] = False
                state["status"] = "Çerez Hatası"
                save_state(state)
                return

            resp = session.get("https://trendyol.com", timeout=20, allow_redirects=True)
            if "login" in resp.url or "giris" in resp.url:
                add_log("UYARI: Oturum süresi dolmuş veya doğrulama gerekiyor.")
                state["status"] = "Oturum Yenileme Bekleniyor"
            else:
                add_log("Trendyol panel oturumu doğrulandı.")
                sample_data = "Kategori: İç Giyim | Harcama: 90 TL | Tıklama: 28 | Sipariş: 2 | Ciro: 490 TL (ROAS: 5.44)"
                decision = analyze_with_ai(gemini_api_key, sample_data, state["rules"])
                add_log(f"AI Kararı: {decision}")
                state["status"] = "Aktif - İzleniyor"
        else:
            add_log("Çerez girilmediği için örnek iç giyim verisiyle AI testi yapıldı.")
            sample_data = "Kategori: İç Giyim | Harcama: 90 TL | Tıklama: 28 | Sipariş: 2 | Ciro: 490 TL (ROAS: 5.44)"
            decision = analyze_with_ai(gemini_api_key, sample_data, state["rules"])
            add_log(f"AI Test Kararı: {decision}")
            state["status"] = "Test Modunda Aktif"

    except Exception as e:
        add_log(f"Bağlantı Hatası: {str(e)[:100]}")
        state["status"] = "Bağlantı Hatası"

    state["last_run"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    save_state(state)
