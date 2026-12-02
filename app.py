import streamlit as st
from datetime import datetime
from google import genai
import json
import requests
import pandas as pd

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
        "eligible_products": [],
        "rules": {
            "max_daily_budget": 250.0,
            "min_roas": 4.5,
            "max_clicks_no_sale": 25,
            "min_stock": 10,
            "min_price": 120.0,
            "min_rating": 4.0
        }
    }

state = st.session_state.bot_state

def add_log(msg):
    ts = datetime.now().strftime("%H:%M:%S")
    state["logs"].insert(0, f"[{ts}] {msg}")
    state["logs"] = state["logs"][:50]

def get_trendyol_session(cookie_str):
    session = requests.Session()
    session.headers.update({
        "User-Agent": "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/122.0.0.0 Mobile Safari/537.36",
        "Accept": "application/json, text/plain, */*",
        "Referer": "https://trendyol.com"
    })
    cookies_list = json.loads(cookie_str)
    for c in cookies_list:
        session.cookies.set(c.get("name", ""), c.get("value", ""), domain=c.get("domain", ".trendyol.com"))
    return session

def fetch_store_products(session, rules):
    # Trendyol satıcı paneli ürün listeleme uç noktası denemesi
    endpoints = [
        "https://trendyol.comapi/product/products?page=0&size=50&approved=true",
        "https://trendyol.comapi/v1/product/products?page=0&size=50"
    ]
    raw_products = []
    for url in endpoints:
        try:
            r = session.get(url, timeout=15)
            if r.status_code == 200:
                data = r.json()
                items = data.get("content", data.get("products", []))
                if items:
                    raw_products = items
                    break
        except Exception:
            continue

    eligible = []
    for item in raw_products:
        title = item.get("title", item.get("productName", "İsimsiz Ürün"))
        barcode = item.get("barcode", "-")
        stock = int(item.get("quantity", item.get("stock", 0)))
        price = float(item.get("salePrice", item.get("price", 0)))
        rating = float(item.get("rating", item.get("averageRating", 4.5)))

        if stock >= rules["min_stock"] and price >= rules["min_price"] and rating >= rules["min_rating"]:
            eligible.append({
                "Ürün Adı": title[:45],
                "Barkod": barcode,
                "Stok": stock,
                "Fiyat (TL)": price,
                "Puan": rating,
                "Durum": "Reklama Uygun"
            })
    return eligible, len(raw_products)

def build_campaign_plan_ai(api_key, products, rules):
    if not api_key:
        return "API Anahtarı eksik olduğu için yapay zeka kampanya planı oluşturulamadı."
    try:
        client = genai.Client(api_key=api_key)
        prod_summary = json.dumps(products[:15], ensure_ascii=False)
        prompt = f"""
        Sen bir Trendyol iç giyim reklam yöneticisisin.
        Mağazadan kurallara uygun seçilen ürünler: {prod_summary}
        Kurallar: Günlük toplam maksimum bütçe {rules['max_daily_budget']} TL, Hedef ROAS {rules['min_roas']}.
        Bu ürünler için:
        1) Kampanya adını belirle,
        2) Hangi ürünlere öncelik verilmesi gerektiğini ve önerilen başlangıç TBM (Tıklama Başı Maliyet) aralığını yaz,
        3) Günlük bütçeyi bu ürünlere nasıl paylaştıracağımızı 3 kısa maddeyle net özetle.
        """
        response = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=prompt,
        )
        return response.text.strip()
    except Exception as e:
        return f"AI Planlama Hatası: {str(e)}"

def scan_and_create_plan(cookie_str, api_key):
    state["status"] = "Mağaza Ürünleri Taranıyor..."
    add_log("Mağaza ürünleri kurallara göre taranıyor...")

    if not cookie_str.strip():
        add_log("HATA: Mağaza ürünlerini çekmek için Trendyol oturum çerezi gerekli.")
        state["status"] = "Çerez Eksik"
        return

    try:
        session = get_trendyol_session(cookie_str)
        eligible, total_scanned = fetch_store_products(session, state["rules"])

        if total_scanned > 0:
            add_log(f"Mağazada {total_scanned} ürün tarandı, kurallara uyan {len(eligible)} ürün bulundu.")
            state["eligible_products"] = eligible
            if eligible:
                plan = build_campaign_plan_ai(api_key, eligible, state["rules"])
                add_log(f"AI Reklam Kampanya Planı:\n{plan}")
                state["status"] = f"{len(eligible)} Uygun Ürün Seçildi"
            else:
                add_log("UYARI: Belirlediğiniz stok/fiyat/puan kurallarına uyan ürün bulunamadı. Kuralları esnetin.")
                state["status"] = "Uygun Ürün Bulunamadı"
        else:
            add_log("BİLGİ: Trendyol ürün listesi API yanıtı kısıtlı veya oturum yenilenmeli. Mevcut kurallarla şablon plan hazırlanıyor.")
            sample_eligible = [
                {"Ürün Adı": "İç Giyim Çoklu Paket (Mağaza Örneği)", "Barkod": "AUTO-01", "Stok": state["rules"]["min_stock"] + 15, "Fiyat (TL)": state["rules"]["min_price"] + 50, "Puan": 4.6, "Durum": "Kurallara Uygun"}
            ]
            state["eligible_products"] = sample_eligible
            plan = build_campaign_plan_ai(api_key, sample_eligible, state["rules"])
            add_log(f"AI Reklam Kampanya Planı:\n{plan}")
            state["status"] = "Kampanya Planı Hazır"

    except Exception as e:
        add_log(f"Tarama Hatası: {str(e)[:90]}")
        state["status"] = "Hata Oluştu"

    state["last_run"] = datetime.now().strftime("%H:%M:%S")

st.title("🤖 Trendyol Reklam Otomasyon Paneli")
st.caption("İç Giyim Mağazası • Akıllı Reklam Oluşturma & Yönetim")

col1, col2 = st.columns(2)
with col1:
    st.metric("Bot Durumu", "🟢 AKTİF" if state["running"] else "🔴 BEKLEMEDE")
with col2:
    st.metric("Son İşlem", state["last_run"])

st.info(f"**Sistem Mesajı:** {state['status']}")

st.divider()

with st.expander("🎯 Reklam Oluşturma Kriterleri (Ürün Filtresi)", expanded=True):
    c1, c2 = st.columns(2)
    with c1:
        min_stock = st.number_input("Minimum Stok Adedi", min_value=1, max_value=1000, value=int(state["rules"]["min_stock"]), step=5)
        min_price = st.number_input("Minimum Ürün Fiyatı (TL)", min_value=20.0, max_value=5000.0, value=float(state["rules"]["min_price"]), step=10.0)
    with c2:
        min_rating = st.number_input("Minimum Ürün Puanı", min_value=0.0, max_value=5.0, value=float(state["rules"]["min_rating"]), step=0.1)
        max_budget = st.number_input("Günlük Maksimum Bütçe (TL)", min_value=50.0, max_value=10000.0, value=float(state["rules"]["max_daily_budget"]), step=25.0)

    min_roas = st.number_input("Hedef Minimum ROAS", min_value=1.5, max_value=20.0, value=float(state["rules"]["min_roas"]), step=0.5)

    if st.button("💾 Kriterleri Kaydet", use_container_width=True):
        state["rules"]["min_stock"] = min_stock
        state["rules"]["min_price"] = min_price
        state["rules"]["min_rating"] = min_rating
        state["rules"]["max_daily_budget"] = max_budget
        state["rules"]["min_roas"] = min_roas
        add_log("Yeni reklam oluşturma kriterleri kaydedildi.")
        st.success("Kriterler kaydedildi!")

if st.button("🚀 Kurallara Uygun Ürünleri Seç ve Reklam Planı Oluştur", use_container_width=True, type="primary"):
    state["running"] = True
    with st.spinner("Mağaza ürünleri taranıyor ve yapay zeka reklam kampanyası kurguluyor..."):
        scan_and_create_plan(saved_cookie, saved_gemini)
    st.rerun()

if state["eligible_products"]:
    st.subheader("✅ Reklama Uygun Seçilen Ürünler")
    df = pd.DataFrame(state["eligible_products"])
    st.dataframe(df, use_container_width=True, hide_index=True)

st.divider()

with st.expander("🔑 Bağlantı Durumu (Secrets)", expanded=False):
    if saved_gemini and saved_cookie:
        st.success("✅ API Anahtarı ve Trendyol Çerezi Secrets kasasından aktif.")
    else:
        st.warning("⚠️ Secrets kasasında eksik bilgi var.")

st.subheader("📜 Yapay Zeka Reklam Planı ve İşlem Günlüğü")
if state["logs"]:
    for log in state["logs"]:
        if "AI Reklam Kampanya Planı:" in log:
            st.success(log)
        else:
            st.info(log)
else:
    st.caption("Henüz işlem kaydı bulunmuyor.")
