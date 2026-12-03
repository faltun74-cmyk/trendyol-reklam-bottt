import streamlit as st
from datetime import datetime, timezone, timedelta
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

raw_supplier_id = get_secret("TRENDYOL_SUPPLIER_ID")
saved_supplier_id = "".join(re.findall(r"\d+", raw_supplier_id))
saved_api_key = get_secret("TRENDYOL_API_KEY")
saved_api_secret = get_secret("TRENDYOL_API_SECRET")

def get_tr_now():
    tr_tz = timezone(timedelta(hours=3))
    return datetime.now(tr_tz)

DAYS_TR = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
PEAK_DAYS_DEFAULT = ["Cuma", "Cumartesi", "Pazar"]

if "bot_state" not in st.session_state:
    st.session_state.bot_state = {
        "running": True,
        "status": "7/24 Akıllı Mod Aktif",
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
            "peak_days": PEAK_DAYS_DEFAULT,
            "weekend_bonus": 10
        }
    }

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

    day_bonus = 0.0
    if day_name in rules["peak_days"]:
        day_bonus = int(rules["weekend_bonus"]) / 100.0

    final_cpc = round(base * (mult + day_bonus), 2)
    if final_cpc < 0.30:
        final_cpc = 0.30

    return final_cpc, mode, day_name, now.strftime("%H:%M")

def record_action(action_type, target, detail, result_status):
    ts = get_tr_now().strftime("%H:%M:%S")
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

def run_smart_automation():
    if not state["running"]:
        state["status"] = "Bot Manuel Durduruldu (Önce Başlatın)"
        record_action("Sistem Kontrolü", "Durum", "Bot kapalı konumda", "🔴 Durdu")
        return

    dynamic_cpc, mode_label, day_name, time_str = calculate_dynamic_cpc(state["rules"])

    try:
        eligible, total_count = fetch_real_trendyol_products(
            saved_supplier_id, saved_api_key, saved_api_secret, state["rules"]
        )
        state["eligible_products"] = eligible
        record_action("7/24 Akıllı Tarama", f"{day_name} {time_str}", f"{mode_label} -> TBM: {dynamic_cpc} TL", f"✅ {len(eligible)} Ürün")

        if eligible:
            camp_name = f"OTO-ICGIYIM-{get_tr_now().strftime('%d%m-%H%M')}"
            record_action("Dinamik Teklif Kararı", camp_name, f"Güncel TBM: {dynamic_cpc} TL | Bütçe: {state['rules']['max_daily_budget']} TL", "📋 Hazır")
            state["status"] = f"{mode_label} • Önerilen Anlık TBM: {dynamic_cpc} TL ({len(eligible)} Barkod)"
        else:
            state["status"] = "Uygun Ürün Bulunamadı"
    except Exception as e:
        state["status"] = f"Hata: {str(e)[:60]}"
    state["last_run"] = time_str

st.title("🤖 Trendyol 7/24 Akıllı Reklam Botu")

# 1. CANLI DURUM VE DİNAMİK TBM GÖSTERGESİ
dynamic_cpc, mode_label, day_name, time_str = calculate_dynamic_cpc(state["rules"])

m1, m2, m3 = st.columns(3)
with m1:
    st.metric("Bot Durumu", "🟢 7/24 AKTİF" if state["running"] else "🔴 DURDU")
with m2:
    st.metric("Anlık TBM Teklifi", f"{dynamic_cpc} TL")
with m3:
    st.metric("TR Saati", f"{time_str}")

st.info(f"**Aktif Mod:** {mode_label} | **Gün:** {day_name} | **Durum:** {state['status']}")

b1, b2 = st.columns(2)
with b1:
    if st.button("▶️ Botu Başlat (7/24)", use_container_width=True, type="primary"):
        state["running"] = True
        state["status"] = "7/24 Akıllı Mod Aktif"
        record_action("Sistem Kontrolü", "Bot Durumu", "7/24 akıllı mod başlatıldı", "🟢 Aktif")
        st.rerun()
with b2:
    if st.button("⏹️ Botu Durdur", use_container_width=True):
        state["running"] = False
        state["status"] = "Durduruldu"
        record_action("Sistem Kontrolü", "Bot Durumu", "Bot durduruldu", "🔴 Durdu")
        st.rerun()

if st.button("⚡ Anlık Yoğunluk Analizi Yap ve Reklamı Hazırla", use_container_width=True):
    with st.spinner("Saatlik alışveriş yoğunluğu analiz ediliyor ve ürünler taranıyor..."):
        run_smart_automation()
    st.rerun()

# BARKOD KOPYALAMA KUTUSU
if state["eligible_products"]:
    barcodes_text = "\n".join([p["Barkod"] for p in state["eligible_products"]])
    st.success(f"✅ {len(state['eligible_products'])} Barkod & Anlık **{dynamic_cpc} TL** TBM Teklifi Hazır! Sağ üstten kopyalayın:")
    st.code(barcodes_text, language="text")

st.divider()

# 2. AKILLI SAATLİK TBM VE GÜN AYARLARI
with st.expander("📈 Akıllı Saatlik TBM & Yoğun Gün Ayarları", expanded=True):
    base_cpc = st.number_input("Normal Saat Standart TBM Teklifi (TL)", min_value=0.30, max_value=20.0, value=float(state["rules"]["base_cpc"]), step=0.10)

    st.markdown("**🔥 Akşam / Zirve Alışveriş Saatleri (Yüksek Teklif)**")
    p1, p2, p3 = st.columns(3)
    with p1:
        peak_start = st.number_input("Başlangıç", min_value=0, max_value=23, value=int(state["rules"]["peak_start"]))
    with p2:
        peak_end = st.number_input("Bitiş", min_value=0, max_value=23, value=int(state["rules"]["peak_end"]))
    with p3:
        peak_mult = st.number_input("Teklif %", min_value=100, max_value=250, value=int(state["rules"]["peak_multiplier"]), step=5)

    st.markdown("**🌙 Gece / Durgun Alışveriş Saatleri (Düşük TBM)**")
    q1, q2, q3 = st.columns(3)
    with q1:
        quiet_start = st.number_input("Başlangıç ", min_value=0, max_value=23, value=int(state["rules"]["quiet_start"]))
    with q2:
        quiet_end = st.number_input("Bitiş ", min_value=0, max_value=23, value=int(state["rules"]["quiet_end"]))
    with q3:
        quiet_mult = st.number_input("Teklif % ", min_value=20, max_value=100, value=int(state["rules"]["quiet_multiplier"]), step=5)

    peak_days = st.multiselect("Ekstra Yoğun Alışveriş Günleri", options=DAYS_TR, default=state["rules"]["peak_days"])
    weekend_bonus = st.number_input("Yoğun Gün Ekstra TBM Artışı (%)", min_value=0, max_value=50, value=int(state["rules"]["weekend_bonus"]), step=5)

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
        record_action("Akıllı TBM Ayarı", f"Baz: {base_cpc} TL", f"Zirve: %{peak_mult} | Durgun: %{quiet_mult}", "✅ Güncellendi")
        st.success("Akıllı teklif kuralları kaydedildi!")
        st.rerun()

# 3. ÜRÜN VE BÜTÇE KURALLARI
with st.expander("⚙️ Ürün ve Günlük Bütçe Kuralları", expanded=False):
    c1, c2 = st.columns(2)
    with c1:
        min_stock = st.number_input("Minimum Stok", min_value=1, max_value=1000, value=int(state["rules"]["min_stock"]), step=5)
        min_price = st.number_input("Minimum Fiyat (TL)", min_value=20.0, max_value=5000.0, value=float(state["rules"]["min_price"]), step=10.0)
    with c2:
