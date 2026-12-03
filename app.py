import streamlit as st
from datetime import datetime, timezone, timedelta
import requests
import base64
import pandas as pd
import re
import json
import os

st.set_page_config(page_title="Charm İç Giyim • Reklam Botu", page_icon="👑", layout="centered")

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
saved_ntfy = get_secret("NTFY_TOPIC") or "charm_icgiyim_trendyol_reklam"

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
        "ntfy_topic": saved_ntfy,
        "action_history": [],
        "eligible_products": [],
        "rules": {
            "max_daily_budget": 200.0,
            "max_ad_products": 5,
            "base_cpc": 1.50,
            "min_stock": 15,
            "min_price": 120.0,
            "only_multipack": True,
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
if not state.get("ntfy_topic"):
    state["ntfy_topic"] = saved_ntfy

def send_mobile_push(topic, title, message):
    clean_topic = topic.strip()
    if not clean_topic:
        return False, "Kanal adı boş."
    try:
        payload = {
            "topic": clean_topic,
            "title": title,
            "message": message,
            "priority": 4
        }
        r = requests.post(
            "https://ntfy.sh",
            json=payload,
            headers={"User-Agent": "CharmIcGiyimBot/1.0"},
            timeout=15
        )
        if r.status_code == 200:
            return True, "Başarılı (HTTP 200)"
        return False, f"HTTP {r.status_code}: {r.text[:100]}"
    except Exception as e:
        return False, f"Bağlantı Hatası: {str(e)[:100]}"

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

def fetch_top_trendyol_products(supplier_id, api_key, api_secret, rules):
    full_url = "https://" + "apigw." + "trendyol." + "com" + "/integration/product/sellers/" + str(supplier_id) + "/products"
    params = {"approved": "true", "onSale": "true", "size": 100}
    b64_auth = base64.b64encode(f"{api_key}:{api_secret}".encode()).decode()
    headers = {"Authorization": f"Basic {b64_auth}", "User-Agent": f"{supplier_id} - SelfIntegration", "Accept": "application/json"}
    resp = requests.get(full_url, headers=headers, params=params, timeout=20)
    if resp.status_code != 200:
        raise Exception(f"HTTP {resp.status_code}")

    items = resp.json().get("content", [])
    candidates = []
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

        score = price + (stock * 0.5) + (150 if is_multipack else 0)
        candidates.append({
            "score": score,
            "Ürün Adı": title[:45],
            "Barkod": barcode,
            "Stok": stock,
            "Fiyat (TL)": price,
            "Paket": "Çoklu" if is_multipack else "Tekli"
        })

    candidates.sort(key=lambda x: x["score"], reverse=True)
    limit = int(rules.get("max_ad_products", 5))
    top_selected = [{k: v for k, v in c.items() if k != "score"} for c in candidates[:limit]]
    return top_selected, len(items)

def run_smart_automation(trigger_source="Manuel"):
    if not state["running"]:
        state["status"] = "Bot Durduruldu (Önce Başlatın)"
        save_persistent_data(state)
        return
    dynamic_cpc, mode_label, day_name, time_str = calculate_dynamic_cpc(state["rules"])
    try:
        top_products, total_count = fetch_top_trendyol_products(saved_supplier_id, saved_api_key, saved_api_secret, state["rules"])
        state["eligible_products"] = top_products
        record_action(f"7/24 Döngü ({trigger_source})", f"{day_name} {time_str}", f"{mode_label} -> TBM: {dynamic_cpc} TL", f"⭐ En İyi {len(top_products)} Ürün")
        state["status"] = f"{mode_label} • Anlık TBM: {dynamic_cpc} TL (En İyi {len(top_products)} Barkod)" if top_products else "Uygun Yıldız Ürün Bulunamadı"

        topic = state.get("ntfy_topic", saved_ntfy)
        if topic:
            send_mobile_push(
                topic,
                "Charm Ic Giyim Reklam Botu",
                f"Saat {time_str} ({day_name}): Anlik TBM {dynamic_cpc} TL | Secilen Urun: {len(top_products)} adet."
            )
    except Exception as e:
        state["status"] = f"Hata: {str(e)[:60]}"
        record_action(f"Hata ({trigger_source})", "API", str(e)[:40], "❌ Hata")
    state["last_run"] = get_tr_now().strftime("%d.%m %H:%M")
    save_persistent_data(state)

query_params = st.query_params
if query_params.get("auto_run") == "1":
    run_smart_automation(trigger_source="Otomatik 7/24")

st.title("👑 Charm İç Giyim • Reklam Botu")
st.caption("7/24 Akıllı Teklif & Yıldız Ürün Yönetim Merkezi")

dynamic_cpc, mode_label, day_name, time_str = calculate_dynamic_cpc(state["rules"])
m1, m2, m3 = st.columns(3)
m1.metric("Sistem", "🟢 7/24 AKTİF" if state["running"] else "🔴 DURDU")
m2.metric("Anlık TBM", f"{dynamic_cpc} TL")
m3.metric("TR Saati", time_str)

st.info(f"**Mod:** {mode_label} | **Son Kontrol:** {state['last_run']} | **Özet:** {state['status']}")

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

if st.button("⭐ Bütçeye Göre Yıldız Ürünleri Seç ve Analiz Et", use_container_width=True):
    with st.spinner("En kârlı yıldız ürünler seçiliyor..."):
        run_smart_automation(trigger_source="Manuel")
    st.rerun()

if state["eligible_products"]:
    barcodes_text = "\n".join([p["Barkod"] for p in state["eligible_products"]])
    st.success(f"⭐ En Kârlı {len(state['eligible_products'])} Barkod & **{dynamic_cpc} TL** TBM Hazır! Sağ üstten kopyalayın:")
    st.code(barcodes_text, language="text")

st.divider()

with st.expander("🔔 Telefon Bildirim Ayarı (ntfy)", expanded=True):
    ntfy_input = st.text_input("ntfy Kanal Adınız", value=state.get("ntfy_topic", "charm_icgiyim_trendyol_reklam"))
    if st.button("💾 Bildirimi Kaydet ve Test Mesajı Gönder", use_container_width=True):
        state["ntfy_topic"] = ntfy_input.strip()
        save_persistent_data(state)
        ok, info = send_mobile_push(ntfy_input.strip(), "Charm Ic Giyim Bot", "Test bildirimi basariyla ulasti!")
        if ok:
            st.success(f"✅ {info} - Bildirim ntfy uygulamanıza düştü!")
        else:
            st.error(f"❌ Gönderim Hatası: {info}")

with st.expander("🎯 Bütçe & Yıldız Ürün Seçim Kuralları", expanded=False):
    max_ad_products = st.number_input("Reklam Verilecek Maksimum Ürün Sayısı", 1, 50, int(state["rules"]["max_ad_products"]), 1)
    max_budget = st.number_input("Günlük Toplam Reklam Bütçesi (TL)", 50.0, 10000.0, float(state["rules"]["max_daily_budget"]), 25.0)
