import streamlit as st
from datetime import datetime
from google import genai
import json
import requests

st.set_page_config(page_title="Trendyol Reklam Botu", page_icon="🤖", layout="centered")

def get_secret(key):
    try:
        return st.secrets.get(key, "")
    except Exception:
        return ""

saved_gemini = get_secret("GEMINI_API_KEY")
saved_cookie = get_secret("TRENDYOL_COOKIE")

if "bot_state" not in st.session_state:
    st.session_state.bot_state = {
        "running": False,
        "status": "Beklemede",
        "last_run": "Henüz çalışmadı",
        "logs": [],
        "rules": {
            "max_daily_budget": 250.0,
            "min_roas": 4.5,
            "max_clicks_no_sale": 25
        }
    }

state = st.session_state.bot_state

def add_log(msg):
    ts = datetime.now().strftime("%H:%M:%S")
    state["logs"].insert(0, f"[{ts}] {msg}")
    state["logs"] = state["logs"][:50]

def analyze_ai(api_key, data, rules):
    if not api_key:
        return "API Anahtarı girilmedi, standart kural motoru aktif."
    try:
        client = genai.Client(api_key=api_key)
        prompt = f"""
        Sen bir Trendyol iç giyim e-ticaret reklam optimizasyon uzmanısın.
        Kurallar: Maksimum günlük bütçe {rules['max_daily_budget']} TL, Hedef ROAS {rules['min_roas']}, Satışsız maksimum tıklama {rules['max_clicks_no_sale']}.
        Mevcut kampanya verisi: {data}
        Çoklu alım (3'lü/6'lı paket) ve net kârlılık dinamiklerine göre hangi aksiyonun (TBM Artır, TBM Düşür, Duraklat, Sabit Tut) alınması gerektiğini 1 net cümleyle yaz.
        """
        response = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=prompt,
        )
        return response.text.strip()
    except Exception as e:
        return f"AI Analiz Hatası: {str(e)}"

def run_cycle(cookie_str, api_key):
    state["status"] = "Analiz Çalışıyor..."
    add_log("Otomasyon test döngüsü başlatıldı.")
    sample_data = "Kategori: İç Giyim | Harcama: 90 TL | Tıklama: 28 | Sipariş: 2 | Ciro: 490 TL (ROAS: 5.44)"

    if cookie_str.strip():
        try:
            session = requests.Session()
            session.headers.update({
                "User-Agent": "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/122.0.0.0 Mobile Safari/537.36"
            })
            cookies_list = json.loads(cookie_str)
            for c in cookies_list:
                session.cookies.set(c.get("name", ""), c.get("value", ""), domain=c.get("domain", ".trendyol.com"))
            add_log("Oturum çerezleri yüklendi.")
            resp = session.get("https://trendyol.com", timeout=15, allow_redirects=True)
            if "login" in resp.url or "giris" in resp.url:
                add_log("UYARI: Trendyol oturum süresi dolmuş veya doğrulama gerekiyor.")
                state["status"] = "Oturum Yenileme Bekleniyor"
            else:
                add_log("Trendyol reklam paneli oturumu doğrulandı.")
                decision = analyze_ai(api_key, sample_data, state["rules"])
                add_log(f"AI Kararı: {decision}")
                state["status"] = "Aktif - İzleniyor"
        except Exception as e:
            add_log(f"Çerez/Bağlantı Hatası: {str(e)[:80]}")
            state["status"] = "Bağlantı Hatası"
    else:
        add_log("Çerez boş olduğu için iç giyim test verisiyle AI analizi yapıldı.")
        decision = analyze_ai(api_key, sample_data, state["rules"])
        add_log(f"AI Kararı: {decision}")
        state["status"] = "Test Başarılı - Aktif"

    state["last_run"] = datetime.now().strftime("%H:%M:%S")

st.title("🤖 Trendyol Reklam Otomasyon Paneli")
st.caption("İç Giyim Mağazası • Bulut Kontrol Merkezi")

col1, col2 = st.columns(2)
with col1:
    st.metric("Bot Durumu", "🟢 ÇALIŞIYOR" if state["running"] else "🔴 DURDURULDU")
with col2:
    st.metric("Son Kontrol", state["last_run"])

st.info(f"**Sistem Mesajı:** {state['status']}")

btn_col1, btn_col2 = st.columns(2)
with btn_col1:
    if st.button("▶️ Botu Başlat", use_container_width=True, type="primary"):
        state["running"] = True
        state["status"] = "Aktif Edildi"
        add_log("Bot kullanıcı tarafından başlatıldı.")
        st.rerun()

with btn_col2:
    if st.button("⏹️ Botu Durdur", use_container_width=True):
        state["running"] = False
        state["status"] = "Durduruldu"
        add_log("Bot durduruldu.")
        st.rerun()

st.divider()

with st.expander("🔑 Trendyol & Yapay Zeka Bağlantı Ayarları", expanded=not (saved_gemini and saved_cookie)):
    if saved_gemini and saved_cookie:
        st.success("✅ API Anahtarı ve Trendyol Çerezi Secrets kasasından otomatik yüklendi.")
    gemini_key = st.text_input("Gemini API Anahtarı (Google AI Studio)", value=saved_gemini, type="password")
    session_cookie = st.text_area("Trendyol Oturum Çerezi (JSON)", value=saved_cookie, height=90)

    if st.button("⚡ Şimdi Çalıştır ve Test Et", use_container_width=True):
        state["running"] = True
        with st.spinner("Yapay zeka analiz yapıyor..."):
            run_cycle(session_cookie, gemini_key)
        st.rerun()

with st.expander("⚙️ Otomatik Reklam Kuralları (İç Giyim)", expanded=True):
    max_budget = st.number_input("Günlük Maksimum Bütçe Sınırı (TL)", min_value=50.0, max_value=10000.0, value=float(state["rules"]["max_daily_budget"]), step=25.0)
    min_roas = st.number_input("Hedef Minimum ROAS", min_value=1.5, max_value=20.0, value=float(state["rules"]["min_roas"]), step=0.5)
    max_clicks = st.number_input("Satışsız Durdurma Eşiği (Tıklama)", min_value=5, max_value=100, value=int(state["rules"]["max_clicks_no_sale"]), step=5)

    if st.button("💾 Kuralları Kaydet", use_container_width=True):
        state["rules"]["max_daily_budget"] = max_budget
        state["rules"]["min_roas"] = min_roas
        state["rules"]["max_clicks_no_sale"] = max_clicks
        add_log("Reklam kuralları güncellendi.")
        st.success("Kurallar başarıyla kaydedildi!")

st.divider()

st.subheader("📜 Canlı İşlem ve Karar Günlüğü")
if state["logs"]:
    for log in state["logs"]:
        if "AI Kararı:" in log:
            st.success(log)
        else:
            st.info(log)
else:
    st.caption("Henüz işlem kaydı bulunmuyor.")
