import streamlit as st
from datetime import datetime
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
        "rules": {
            "max_daily_budget": 250.0,
            "default_cpc": 1.50,
            "min_stock": 10,
            "min_price": 100.0,
            "only_multipack": False
        }
    }

state = st.session_state.bot_state

def add_log(msg):
    ts = datetime.now().strftime("%H:%M:%S")
    state["logs"].insert(0, f"[{ts}] {msg}")
    state["logs"] = state["logs"][:30]

def record_action(action_type, target, detail, result_status):
    ts = datetime.now().strftime("%H:%M:%S")
    state["action_history"].insert(0, {
        "Saat": ts,
        "İşlem": action_type,
        "Hedef": target,
        "Detay": detail,
        "Sonuç": result_status
    })

def fetch_real_trendyol_products(supplier_id, api_key, api_secret, rules):
    full_url = "https://" + "apigw." + "trendyol." + "com" + "/integration/product/sellers/" + str(supplier_id) + "/products"
    params = {"approved": "true", "onSale": "true", "size": 100}
    b64_auth = base64.b64encode(f"{api_key}:{api_secret}".encode()).decode()
    headers = {
        "Authorization": f"Basic {b64_auth}",
        "User-Agent": f"{supplier_id} - SelfIntegration",
        "Accept": "application/json"
    }
    resp = requests.get(full_url, headers=headers, params=params, timeout=20)
    if resp.status_code != 200:
        raise Exception(f"HTTP {resp.status_code}")

    items = resp.json().get("content", [])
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
            "Ürün Adı": title[:45],
            "Barkod": barcode,
            "Stok": stock,
            "Fiyat (TL)": price,
            "Paket": "Çoklu" if is_multipack else "Tekli"
        })

    return eligible, len(items)

def run_full_automation():
    state["status"] = "Uygun Ürünler Taranıyor..."
    add_log("Mağaza ürünleri kurallara göre taranıyor...")
    try:
        eligible, total_count = fetch_real_trendyol_products(
            saved_supplier_id, saved_api_key, saved_api_secret, state["rules"]
        )
        state["eligible_products"] = eligible
        record_action("Ürün Taraması", f"{total_count} Ürün", f"Min Stok: {state['rules']['min_stock']}", f"✅ {len(eligible)} Uygun")
        if eligible:
            camp_name = f"OTO-ICGIYIM-{datetime.now().strftime('%d%m-%H%M')}"
            record_action("Reklam Hazırlığı", camp_name, f"{len(eligible)} Barkod | Bütçe: {state['rules']['max_daily_budget']} TL", "📋 Kopyalamaya Hazır")
            state["status"] = f"{len(eligible)} Uygun Ürün Hazır!"
            add_log(f"{len(eligible)} adet uygun ürün bulundu ve barkod listesi hazırlandı.")
        else:
            state["status"] = "Uygun Ürün Bulunamadı"
            add_log("Kriterlere uyan ürün bulunamadı.")
    except Exception as e:
        state["status"] = "Hata Oluştu"
        add_log(f"Hata: {str(e)[:80]}")
    state["last_run"] = datetime.now().strftime("%H:%M:%S")

st.title("🤖 Trendyol Reklam Botu")
st.info(f"**Durum:** {state['status']} (Son: {state['last_run']})")

if state["eligible_products"]:
    barcodes_text = "\n".join([p["Barkod"] for p in state["eligible_products"]])
    st.subheader("📋 Tek Tıkla Kopyalanacak Hazır Barkodlar")
    st.code(barcodes_text, language="text")

with st.expander("⚙️ Reklam Kuralları", expanded=True):
    c1, c2 = st.columns(2)
    with c1:
        min_stock = st.number_input("Minimum Stok", min_value=1, max_value=1000, value=int(state["rules"]["min_stock"]), step=5)
        min_price = st.number_input("Minimum Fiyat (TL)", min_value=20.0, max_value=5000.0, value=float(state["rules"]["min_price"]), step=10.0)
    with c2:
        max_budget = st.number_input("Günlük Bütçe (TL)", min_value=50.0, max_value=10000.0, value=float(state["rules"]["max_daily_budget"]), step=25.0)
        default_cpc = st.number_input("TBM Teklifi (TL)", min_value=0.30, max_value=20.0, value=float(state["rules"]["default_cpc"]), step=0.10)
    only_multipack = st.checkbox("Sadece Çoklu Paketler", value=state["rules"]["only_multipack"])
    if st.button("💾 Kuralları Kaydet", use_container_width=True):
        state["rules"]["min_stock"] = min_stock
        state["rules"]["min_price"] = min_price
        state["rules"]["max_daily_budget"] = max_budget
        state["rules"]["default_cpc"] = default_cpc
        state["rules"]["only_multipack"] = only_multipack
        st.success("Kaydedildi!")

if st.button("🚀 Uygun Ürünleri Bul ve Reklamı Hazırla", use_container_width=True, type="primary"):
    with st.spinner("Taranıyor..."):
        run_full_automation()
    st.rerun()

if state["action_history"]:
    st.subheader("📊 Botun Yaptığı İşlemler")
    st.dataframe(pd.DataFrame(state["action_history"]), use_container_width=True, hide_index=True)

if state["eligible_products"]:
    st.subheader(f"✅ Seçilen Ürünler ({len(state['eligible_products'])} Adet)")
    st.dataframe(pd.DataFrame(state["eligible_products"]), use_container_width=True, hide_index=True)

if state["logs"]:
    st.subheader("📜 Sistem Günlüğü")
    for log in state["logs"]:
        st.info(log)
