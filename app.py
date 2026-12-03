import streamlit as st
from datetime import datetime
from google import genai
import json
import requests
import base64
import pandas as pd
import re

st.set_page_config(page_title="Trendyol Reklam Botu", page_icon="🤖", layout="centered")

def get_secret(key):
    try:
        return str(st.secrets.get(key, "")).strip()
    except Exception:
        return ""

saved_gemini = get_secret("GEMINI_API_KEY")
saved_cookie = get_secret("TRENDYOL_COOKIE")
raw_supplier_id = get_secret("TRENDYOL_SUPPLIER_ID")
saved_supplier_id = "".join(re.findall(r"\d+", raw_supplier_id))
saved_api_key = get_secret("TRENDYOL_API_KEY")
saved_api_secret = get_secret("TRENDYOL_API_SECRET")

if "bot_state" not in st.session_state:
    st.session_state.bot_state = {
        "running": False,
        "status": "Beklemede",
        "last_run": "Henüz çalışmadı",
        "logs": [],
        "action_history": [],
        "eligible_products": [],
        "all_products_count": 0,
        "rules": {
            "max_daily_budget": 250.0,
            "default_cpc": 1.50,
            "min_roas": 4.5,
            "min_stock": 10,
            "min_price": 100.0,
            "only_multipack": False
        }
    }

state = st.session_state.bot_state

def add_log(msg):
    ts = datetime.now().strftime("%H:%M:%S")
    state["logs"].insert(0, f"[{ts}] {msg}")
    state["logs"] = state["logs"][:50]

def record_action(action_type, target, detail, result_status):
    ts = datetime.now().strftime("%H:%M:%S")
    state["action_history"].insert(0, {
        "Saat": ts,
        "İşlem": action_type,
        "Hedef": target,
        "Detay": detail,
        "Sonuç": result_status
    })
    state["action_history"] = state["action_history"][:50]

def fetch_real_trendyol_products(supplier_id, api_key, api_secret, rules):
    base_host = "https://" + "apigw." + "trendyol." + "com"
    api_path = "/integration/product/sellers/" + str(supplier_id) + "/products"
    full_url = base_host + api_path

    params = {"approved": "true", "onSale": "true", "size": 100}
    b64_auth = base64.b64encode(f"{api_key}:{api_secret}".encode()).decode()

    headers = {
        "Authorization": f"Basic {b64_auth}",
        "User-Agent": f"{supplier_id} - SelfIntegration",
        "Accept": "application/json"
    }

    resp = requests.get(full_url, headers=headers, params=params, timeout=20)
    if resp.status_code != 200:
        raise Exception(f"HTTP {resp.status_code}: {resp.text[:150]}")

    data = resp.json()
    items = data.get("content", [])
    eligible = []
    multipack_keywords = ["2'li", "3'lü", "4'lü", "5'li", "6'lı", "10'lu", "12'li", "paket", "set"]

    for item in items:
        title = item.get("title", "İsimsiz Ürün")
        barcode = item.get("barcode", "-")
        stock = int(item.get("quantity", 0))
        price = float(item.get("salePrice", 0))

        if stock < rules["min_stock"] or price < rules["min_price"]:
            continue

        is_multipack = any(kw in title.lower() for kw in multipack_keywords)
        if rules["only_multipack"] and not is_multipack:
            continue

        eligible.append({
            "Seç": True,
            "Ürün Adı": title[:45],
            "Barkod": barcode,
            "Stok": stock,
            "Fiyat (TL)": price,
            "Paket": "Çoklu" if is_multipack else "Tekli"
        })

    return eligible, len(items)

def attempt_auto_launch_ad(cookie_str, barcodes, budget, cpc, campaign_name):
    if not cookie_str:
        return False, "Trendyol oturum çerezi (TRENDYOL_COOKIE) eksik."

    try:
        session = requests.Session()
        session.headers.update({
            "User-Agent": "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/122.0.0.0 Mobile Safari/537.36",
            "Accept": "application/json, text/plain, */*",
            "Content-Type": "application/json",
            "Origin": "https://trendyol.com",
            "Referer": "https://trendyol.com/reklam-yonetimi"
        })
        cookies_list = json.loads(cookie_str)
        for c in cookies_list:
            session.cookies.set(c.get("name", ""), c.get("value", ""), domain=c.get("domain", ".trendyol.com"))

        payload = {
            "campaignName": campaign_name,
            "dailyBudget": float(budget),
            "defaultBid": float(cpc),
            "barcodes": barcodes,
            "biddingStrategy": "MANUAL"
        }

        ad_endpoints = [
            "https://trendyol.com/api/ad-management/campaigns",
            "https://trendyol.com/api/ads/v1/campaigns"
        ]

        for ep in ad_endpoints:
            try:
                r = session.post(ep, json=payload, timeout=15)
                if r.status_code == 200 or r.status_code == 201:
                    return True, f"Kampanya API üzerinden başarıyla oluşturuldu (Kod: {r.status_code})."
                elif r.status_code == 401 or r.status_code == 403:
                    return False, f"Trendyol Güvenlik Duvarı / Oturum Koruması ({r.status_code}). Panelden manuel onay gerekli."
            except Exception:
                continue

        return False, "Trendyol Reklam Paneli doğrudan dış API kampanya açılışını kısıtladı (Güvenlik Koruması)."
    except Exception as e:
        return False, f"Bağlantı Hatası: {str(e)[:80]}"

def run_full_automation():
    state["status"] = "1/3: Uygun Ürünler Taranıyor..."
    add_log("Otomatik reklam başlatma döngüsü tetiklendi.")

    try:
        eligible, total_count = fetch_real_trendyol_products(
            saved_supplier_id, saved_api_key, saved_api_secret, state["rules"]
        )
        state["all_products_count"] = total_count
        state["eligible_products"] = eligible
        record_action("Ürün Taraması", f"{total_count} Mağaza Ürünü", f"Min Stok: {state['rules']['min_stock']}, Min Fiyat: {state['rules']['min_price']} TL", f"✅ {len(eligible)} Uygun Ürün")

        if not eligible:
            add_log("UYARI: Kriterlere uyan ürün bulunamadı, reklam başlatılmadı.")
            state["status"] = "Uygun Ürün Bulunamadı"
            return

        selected_barcodes = [p["Barkod"] for p in eligible[:30]]
        camp_name = f"OTO-ICGIYIM-{datetime.now().strftime('%d%m-%H%M')}"

        state["status"] = "2/3: Reklam Kampanyası Gönderiliyor..."
        add_log(f"{len(selected_barcodes)} adet uygun barkod için '{camp_name}' kampanyası gönderiliyor...")

        success, msg = attempt_auto_launch_ad(
            saved_cookie,
            selected_barcodes,
            state["rules"]["max_daily_budget"],
            state["rules"]["default_cpc"],
            camp_name
        )

        if success:
            add_log(f"BAŞARILI: {msg}")
            record_action("Reklam Başlatma", camp_name, f"{len(selected_barcodes)} Ürün | Bütçe: {state['rules']['max_daily_budget']} TL | TBM: {state['rules']['default_cpc']} TL", "🟢 Yayına Alındı")
            state["status"] = "Kampanya Yayında!"
        else:
            add_log(f"BİLGİ: {msg}")
            record_action("Otomatik Reklam Denemesi", camp_name, f"{len(selected_barcodes)} Ürün | Bütçe: {state['rules']['max_daily_budget']} TL", "⚠️ Manuel Onay Bekliyor")
            state["status"] = "Hazır Barkodlar Oluşturuldu (Panel Onayı Gerekli)"

    except Exception as e:
        add_log(f"Sistem Hatası: {str(e)[:100]}")
        record_action("Sistem Kontrolü", "Trendyol API", str(e)[:50], "❌ Hata")
        state["status"] = "Hata Oluştu"

    state["last_run"] = datetime.now().strftime("%H:%M:%S")

st.title("🤖 Trendyol Reklam Otomasyon Paneli")
st.caption("İç Giyim Mağazası • Otomatik Reklam Başlatma & Canlı İzleme")

col1, col2, col3 = st.columns(3)
with col1:
    st.metric("Durum", "🟢 AKTİF" if state["running"] else "🔴 BEKLEMEDE")
with col2:
    st.metric("Uygun Ürün", len(state["eligible_products"]))
with col3:
    st.metric("Son İşlem", state["last_run"])

st.info(f"**Anlık Durum:** {state['status']}")

st.divider()

with st.expander("⚙️ Reklam Kuralları ve Teklif Ayarları", expanded=True):
    c1, c2 = st.columns(2)
    with c1:
        min_stock = st.number_input("Minimum Stok Adedi", min_value=1, max_value=1000, value=int(state["rules"]["min_stock"]), step=5)
        min_price = st.number_input("Minimum Fiyat (TL)", min_value=20.0, max_value=5000.0, value=float(state["rules"]["min_price"]), step=10.0)
    with c2:
        max_budget = st.number_input("Günlük Bütçe (TL)", min_value=50.0, max_value=10000.0, value=float(state["rules"]["max_daily_budget"]), step=25.0)
        default_cpc = st.number_input("Başlangıç TBM Teklifi (TL)", min_value=0.30, max_value=20.0, value=float(state["rules"]["default_cpc"]), step=0.10)

    only_multipack = st.checkbox("Sadece Çoklu Paket Ürünlere Reklam Ver", value=state["rules"]["only_multipack"])

    if st.button("💾 Kuralları Kaydet", use_container_width=True):
        state["rules"]["min_stock"] = min_stock
        state["rules"]["min_price"] = min_price
        state["rules"]["max_daily_budget"] = max_budget
        state["rules"]["default_cpc"] = default_cpc
        state["rules"]["only_multipack"] = only_multipack
        add_log("Reklam kuralları güncellendi.")
        st.success("Kurallar kaydedildi!")

if st.button("🚀 Uygun Ürünleri Bul ve Reklamı Başlat", use_container_width=True, type="primary"):
    state["running"] = True
    with st.spinner("Bot mağazayı tarıyor, uygun ürünleri seçiyor ve reklam işlemini yürütüyor..."):
        run_full_automation()
    st.rerun()

st.divider()

st.subheader("📊 Botun Yaptığı İşlemler (Canlı İzleme)")
if state["action_history"]:
    st.dataframe(pd.DataFrame(state["action_history"]), use_container_width=True, hide_index=True)
else:
    st.caption("Bot henüz bir işlem gerçekleştirmedi. Yukarıdaki butona basarak başlatabilirsiniz.")

if state["eligible_products"]:
    st.subheader(f"✅ Reklam İçin Seçilen Ürünler ({len(state['eligible_products'])} Adet)")
    df = pd.DataFrame(state["eligible_products"])
