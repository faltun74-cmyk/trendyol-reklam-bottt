import streamlit as st
from datetime import datetime, timezone, timedelta
import requests
import base64
import pandas as pd
import re
import json
import os

st.set_page_config(page_title="Trendyol Reklam Botu", page_icon="🤖", layout="centered")

LOG_FILE = "bot_history.json"

def get_secret(key):
    try:
        return str(st.secrets.get(key, "")).strip()
    except Exception:
        return ""

raw_supplier_id = get_secret("TRENDYOL_SUPPLIER_ID")
saved_supplier_id = "".join(re.findall(r"\d+", raw_supplier_id))
saved_api_key = get_secret("TRENDYOL_API_KEY")
saved_api_secret = get_secret("TRENDYOL_API_SECRET")

def get_tr_now():
    return datetime.now(timezone(timedelta(hours=3)))

DAYS_TR = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]

def load_persistent_data():
    if os.path.exists(LOG_FILE):
        try:
            with open(LOG_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {
        "running": True,
        "status": "7/24 Otomatik Mod Aktif",
        "last_run": "-",
        "action_history": [],
        "eligible_products": [],
        "rules": {
            "max_daily_budget": 250.0,
            "base_cpc": 1.50,
            "min_stock": 10,
            "min_price": 100.0,
            "only_multipack": False,
            "peak_start": 19,
            "peak_end": 0,
            "peak_multiplier": 125,
            "quiet_start": 1,
            "quiet_end": 9,
            "quiet_multiplier": 60,
            "peak_days": ["Cuma", "Cumartesi", "Pazar"],
            "weekend_bonus": 10
        }
    }

def save_persistent_data(data):
    try:
        with open(LOG_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception:
        pass

if "bot_state" not in st.session_state:
    st.session_state.bot_state = load_persistent_data()

state = st.session_state.bot_state

def is_hour_in_range(current_h, start_h, end_h):
    if start_h <= end_h:
        return start_h <= current_h <= end_h
    return current_h >= start_h or current_h <= end_h

def calculate_dynamic_cpc(rules):
    now = get_tr_now()
    h = now.hour
    day_name = DAYS_TR[now.weekday()]
    base = float(rules["base_cpc"])

    if is_hour_in_range(h, int(rules["peak_start"]), int(rules["peak_end"])):
        mode = "🔥 Zirve Saat (Yüksek Teklif)"
        mult = int(rules["peak_multiplier"]) / 100.0
    elif is_hour_in_range(h, int(rules["quiet_start"]), int(rules["quiet_end"])):
        mode = "🌙 Durgun Saat (Düşük TBM)"
        mult = int(rules["quiet_multiplier"]) / 100.0
    else:
        mode = "⚡ Normal Saat (Standart TBM)"
        mult = 1.0

    day_bonus = (int(rules["weekend_bonus"]) / 100.0) if day_name in rules["peak_days"] else 0.0
    final_cpc = max(0.30, round(base * (mult + day_bonus), 2))
    return final_cpc, mode, day_name, now.strftime("%H:%M")

def record_action(action_type, target, detail, result_status):
    ts = get_tr_now().strftime("%d.%m %H:%M")
    state["action_history"].insert(0, {"Zaman": ts, "İşlem": action_type, "Hedef": target, "Detay": detail, "Sonuç": result_status})
    state["action_history"] = state["action_history"][:50]
    save_persistent_data(state)

def fetch_real_trendyol_products(supplier_id, api_key, api_secret, rules):
    full_url = "https://" + "apigw." + "trendyol." + "com" + "/integration/product/sellers/" + str(supplier_id) + "/products"
    params = {"approved": "true", "onSale": "true", "size": 100}
    b64_auth = base64.b64encode(f"{api_key}:{api_secret}".encode()).decode()
    headers = {"Authorization": f"Basic {b64_auth}", "User-Agent": f"{supplier_id} - SelfIntegration", "Accept": "application/json"}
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
        eligible.append({"Ürün Adı": title[:45], "Barkod": barcode, "Stok": stock, "Fiyat (TL)": price, "Paket": "Çoklu" if is_multipack else "Tekli"})
    return eligible, len(items)

def run_smart_automation(trigger_source="Manuel"):
    if not state["running"]:
        state["status"] = "Bot Durduruldu (Önce Başlatın)"
        save_persistent_data(state)
        return
    dynamic_cpc, mode_label, day_name, time_str = calculate_dynamic_cpc(state["rules"])
    try:
        eligible, total_count = fetch_real_trendyol_products(saved_supplier_id, saved_api_key, saved_api_secret, state["rules"])
        state["eligible_products"] = eligible
        record_action(f"7/24 Döngü ({trigger_source})", f"{day_name} {time_str}", f"{mode_label} -> TBM: {dynamic_cpc} TL", f"✅ {len(eligible)} Ürün")
        state["status"] = f"{mode_label} • Anlık TBM: {dynamic_cpc} TL ({len(eligible)} Barkod)" if eligible else "Uygun Ürün Bulunamadı"
    except Exception as e:
        state["status"] = f"Hata: {str(e)[:60]}"
        record_action(f"Hata ({trigger_source})", "API", str(e)[:40], "❌ Hata")
    state["last_run"] = get_tr_now().strftime("%d.%m %H:%M")
    save_persistent_data(state)

# OTOMATİK ZAMANLAYICI (CRON-JOB) TETİKLEME KONTROLÜ
query_params = st.query_params
if query_params.get("auto_run") == "1":
    run_smart_automation(trigger_source="Otomatik 7/24")

st.title("🤖 Trendyol 7/24 Akıllı Reklam Botu")

dynamic_cpc, mode_label, day_name, time_str = calculate_dynamic_cpc(state["rules"])
m1, m2, m3 = st.columns(3)
m1.metric("Durum", "🟢 7/24 AKTİF" if state["running"] else "🔴 DURDU")
m2.metric("Anlık TBM", f"{dynamic_cpc} TL")
m3.metric("TR Saati", time_str)

st.info(f"**Aktif Mod:** {mode_label} | **Son Çalışma:** {state['last_run']} | **Durum:** {state['status']}")

b1, b2 = st.columns(2)
if b1.button("▶️ Botu Başlat (7/24)", use_container_width=True, type="primary"):
    state["running"] = True
    state["status"] = "7/24 Akıllı Mod Aktif"
    record_action("Sistem", "Bot Durumu", "7/24 mod başlatıldı", "🟢 Aktif")
    st.rerun()
if b2.button("⏹️ Botu Durdur", use_container_width=True):
    state["running"] = False
    state["status"] = "Durduruldu"
    record_action("Sistem", "Bot Durumu", "Bot durduruldu", "🔴 Durdu")
    st.rerun()

if st.button("⚡ Şimdi Manuel Çalıştır ve Test Et", use_container_width=True):
    with st.spinner("Analiz ediliyor ve ürünler taranıyor..."):
        run_smart_automation(trigger_source="Manuel")
    st.rerun()

if state["eligible_products"]:
    barcodes_text = "\n".join([p["Barkod"] for p in state["eligible_products"]])
    st.success(f"✅ {len(state['eligible_products'])} Barkod & Anlık **{dynamic_cpc} TL** TBM Hazır! Sağ üstten kopyalayın:")
    st.code(barcodes_text, language="text")

st.divider()

with st.expander("📈 Akıllı Saatlik TBM & Yoğun Gün Ayarları", expanded=False):
    base_cpc = st.number_input("Normal Saat Standart TBM (TL)", 0.30, 20.0, float(state["rules"]["base_cpc"]), 0.10)
    peak_start = st.number_input("🔥 Zirve Saat Başlangıç (0-23)", 0, 23, int(state["rules"]["peak_start"]), 1)
    peak_end = st.number_input("🔥 Zirve Saat Bitiş (0-23)", 0, 23, int(state["rules"]["peak_end"]), 1)
    peak_mult = st.number_input("🔥 Zirve Saat Teklif Yüzdesi (%)", 100, 250, int(state["rules"]["peak_multiplier"]), 5)
    quiet_start = st.number_input("🌙 Durgun Saat Başlangıç (0-23)", 0, 23, int(state["rules"]["quiet_start"]), 1)
    quiet_end = st.number_input("🌙 Durgun Saat Bitiş (0-23)", 0, 23, int(state["rules"]["quiet_end"]), 1)
    quiet_mult = st.number_input("🌙 Durgun Saat Düşük TBM Yüzdesi (%)", 20, 100, int(state["rules"]["quiet_multiplier"]), 5)
    peak_days = st.multiselect("Ekstra Yoğun Günler", DAYS_TR, state["rules"]["peak_days"])
    weekend_bonus = st.number_input("Yoğun Gün Ekstra Artış (%)", 0, 50, int(state["rules"]["weekend_bonus"]), 5)

    if st.button("💾 Akıllı Teklif Ayarlarını Kaydet", use_container_width=True):
        state["rules"]["base_cpc"] = base_cpc
        state["rules"]["peak_start"] = peak_start
        state["rules"]["peak_end"] = peak_end
        state["rules"]["peak_multiplier"] = peak_mult
        state["rules"]["quiet_start"] = quiet_start
        state["rules"]["quiet_end"] = quiet_end
        state["rules"]["quiet_multiplier"] = quiet_mult
        state["rules"]["peak_days"] = peak_days
        state["rules"]["weekend_bonus"] = weekend_bonus
        record_action("Akıllı TBM", f"Baz: {base_cpc} TL", f"Zirve: %{peak_mult} | Durgun: %{quiet_mult}", "✅ Kaydedildi")
        st.rerun()

with st.expander("⚙️ Ürün ve Bütçe Kuralları", expanded=False):
    min_stock = st.number_input("Minimum Stok", 1, 1000, int(state["rules"]["min_stock"]), 5)
    min_price = st.number_input("Minimum Fiyat (TL)", 20.0, 5000.0, float(state["rules"]["min_price"]), 10.0)
    max_budget = st.number_input("Günlük Bütçe (TL)", 50.0, 10000.0, float(state["rules"]["max_daily_budget"]), 25.0)
    only_multipack = st.checkbox("Sadece Çoklu Paketler", value=state["rules"]["only_multipack"])
    if st.button("💾 Ürün Kurallarını Kaydet", use_container_width=True):
        state["rules"]["min_stock"] = min_stock
        state["rules"]["min_price"] = min_price
        state["rules"]["max_daily_budget"] = max_budget
        state["rules"]["only_multipack"] = only_multipack
        save_persistent_data(state)
        st.success("Ürün kuralları kaydedildi!")

if state["action_history"]:
