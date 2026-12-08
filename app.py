import streamlit as st
from datetime import datetime, timezone, timedelta
import requests, base64, pandas as pd, re, json, os

st.set_page_config(page_title="Charm İç Giyim • Reklam Botu", page_icon="👑", layout="centered")
LOG_FILE = "bot_v5.json"

def get_secret(k):
    try: return str(st.secrets.get(k, "")).strip()
    except: return ""

SUPPLIER_ID = "".join(re.findall(r"\d+", get_secret("TRENDYOL_SUPPLIER_ID")))
API_KEY = get_secret("TRENDYOL_API_KEY")
API_SECRET = get_secret("TRENDYOL_API_SECRET")
DEFAULT_NTFY = get_secret("NTFY_TOPIC") or "charm_icgiyim_trendyol_reklam"
DAYS_TR = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]

def get_now(): return datetime.now(timezone(timedelta(hours=3)))

def load_data():
    if os.path.exists(LOG_FILE):
        try:
            with open(LOG_FILE, "r", encoding="utf-8") as f: return json.load(f)
        except: pass
    return {
        "running": True, "status": "7/24 Aktif", "last_run": "-", "ntfy": DEFAULT_NTFY,
        "total_scanned": 0, "history": [], "active": [], "backup": [], "advice": "",
        "rules": {"budget": 200.0, "limit": 5, "roas": 4.5, "cpc": 3.27, "stock": 15, "price": 150.0, "multi": False,
                  "p_start": 19, "p_end": 0, "p_mult": 115, "q_start": 1, "q_end": 9, "q_mult": 100,
                  "p_days": ["Cuma", "Cumartesi", "Pazar"], "w_bonus": 5}
    }

def save_data(d):
    try:
        with open(LOG_FILE, "w", encoding="utf-8") as f: json.dump(d, f, ensure_ascii=False)
    except: pass

if "st_data" not in st.session_state: st.session_state.st_data = load_data()
S = st.session_state.st_data

def push_notify(topic, title, msg):
    if not topic.strip(): return False, "Kanal boş"
    try:
        r = requests.post("https://ntfy.sh", json={"topic": topic.strip(), "title": title, "message": msg, "priority": 4}, timeout=12)
        return r.status_code == 200, f"HTTP {r.status_code}"
    except Exception as e: return False, str(e)[:60]

def get_cpc(r):
    now = get_now()
    h, d, base = now.hour, DAYS_TR[now.weekday()], float(r["cpc"])
    in_peak = (r["p_start"] <= h <= r["p_end"]) if r["p_start"] <= r["p_end"] else (h >= r["p_start"] or h <= r["p_end"])
    in_quiet = (r["q_start"] <= h <= r["q_end"]) if r["q_start"] <= r["q_end"] else (h >= r["q_start"] or h <= r["q_end"])
    if in_peak: mode, mult = "🔥 Zirve Saat", r["p_mult"] / 100.0
    elif in_quiet: mode, mult = "🌙 Durgun Saat", r["q_mult"] / 100.0
    else: mode, mult = "⚡ Normal Saat", 1.0
    bonus = (r["w_bonus"] / 100.0) if d in r["p_days"] else 0.0
    return max(base, round(base * (mult + bonus), 2)), mode, d, now.strftime("%H:%M")

def log_act(act, tgt, det, res):
    S["history"].insert(0, {"Zaman": get_now().strftime("%d.%m %H:%M"), "İşlem": act, "Hedef": tgt, "Detay": det, "Sonuç": res})
    S["history"] = S["history"][:30]
    save_data(S)

def fetch_all_store_items():
    base_url = "https://" + "apigw." + "trendyol." + "com" + f"/integration/product/sellers/{SUPPLIER_ID}/products"
    auth = base64.b64encode(f"{API_KEY}:{API_SECRET}".encode()).decode()
    headers = {"Authorization": f"Basic {auth}", "User-Agent": f"{SUPPLIER_ID} - SelfIntegration"}
    all_items = []
    page = 0
    while page < 15:
        resp = requests.get(base_url, headers=headers, params={"approved": "true", "onSale": "true", "size": 100, "page": page}, timeout=20)
        if resp.status_code != 200:
            if page == 0: raise Exception(f"HTTP {resp.status_code}")
            break
        data = resp.json()
        content = data.get("content", [])
        if not content: break
        all_items.extend(content)
        if page + 1 >= data.get("totalPages", 1): break
        page += 1
    return all_items

def run_bot(src="Manuel", reset_active=False):
    if not S["running"]:
        S["status"] = "Durduruldu"; save_data(S); return
    cpc, mode, day, tm = get_cpc(S["rules"])
    try:
        items = fetch_all_store_items()
        S["total_scanned"] = len(items)
        cands, stocks = [], {}
        kws = ["2'li", "3'lü", "4'lü", "5'li", "6'lı", "10'lu", "12'li", "paket", "set"]
        for it in items:
            t, b, st_q, pr = it.get("title", ""), str(it.get("barcode", "")).strip(), int(it.get("quantity", 0)), float(it.get("salePrice", 0))
            cat = it.get("categoryName", "-")
            stocks[b] = st_q
            if not b or st_q < S["rules"]["stock"] or pr < S["rules"]["price"]: continue
            is_m = any(k in t.lower() for k in kws)
            if S["rules"]["multi"] and not is_m: continue
            score = (pr * 1.2) + (st_q * 0.4) + (120 if is_m else 0)
            cands.append({"sc": score, "Ürün": t[:38], "Kategori": cat[:20], "Barkod": b, "Stok": st_q, "Fiyat": pr})
        cands.sort(key=lambda x: x["sc"], reverse=True)
        clean = [{k: v for k, v in c.items() if k != "sc"} for c in cands]
        lim = int(S["rules"]["limit"])
        cur = [] if reset_active else S.get("active", [])
        if not cur:
            S["active"], S["backup"] = clean[:lim], clean[lim:lim*2]
            S["advice"] = f"Tüm {len(items)} ürün incelendi! Kriterlere uyan {len(clean)} adaydan en kârlı {len(S['active'])} ürün seçildi."
            swap = False
        else:
            act_b = {p["Barkod"] for p in cur}
            low = [p["Ürün"][:20] for p in cur if stocks.get(p["Barkod"], 0) < S["rules"]["stock"]]
            S["backup"] = [c for c in clean if c["Barkod"] not in act_b][:lim]
            swap = bool(low and S["backup"])
            S["advice"] = f"🔄 DEĞİŞİM ÖNERİSİ: {', '.join(low)} stoğu azaldı. Durdurup yedekteki {len(S['backup'])} yeni ürüne geçin!" if swap else f"✅ Tüm {len(items)} ürün tarandı. Mevcut {len(cur)} ürün sağlıklı, {len(S['backup'])} yedek hazır."
        S["status"] = f"{mode} • TBM: {cpc} TL"
        log_act(f"Tarama ({src})", f"{len(items)} Ürün", f"TBM: {cpc} TL", "🔄 Değişim Önerisi" if swap else f"⭐ {len(S['active'])} Seçildi")
        if S.get("ntfy") and (src == "Manuel" or swap):
            push_notify(S["ntfy"], "Charm Ic Giyim Bot", f"{tm}: {len(items)} urun tarandi. TBM {cpc} TL. {S['advice']}")
    except Exception as e:
        S["status"] = f"Hata: {str(e)[:50]}"
    S["last_run"] = get_now().strftime("%d.%m %H:%M")
    save_data(S)

if st.query_params.get("auto_run") == "1": run_bot("Otomatik 7/24")

st.title("👑 Charm İç Giyim • Reklam Botu")
cpc, mode, day, tm = get_cpc(S["rules"])
m1, m2, m3 = st.columns(3)
m1.metric("Bot Durumu", "🟢 AKTİF" if S["running"] else "🔴 DURDU")
m2.metric("Anlık TBM", f"{cpc} TL")
m3.metric("TR Saati", tm)
st.info(f"**Mod:** {mode} | **Son Çalışma:** {S['last_run']} | **Taranan:** {S.get('total_scanned', 0)} Ürün")
if S.get("advice"): st.warning(f"💡 **Bot Önerisi:** {S['advice']}")

b1, b2 = st.columns(2)
if b1.button("▶️ Başlat (7/24)", use_container_width=True, type="primary"):
    S["running"] = True; log_act("Sistem", "Bot", "Manuel başlatıldı", "🟢 Aktif"); st.rerun()
if b2.button("⏹️ Durdur", use_container_width=True):
    S["running"] = False; log_act("Sistem", "Bot", "Manuel durduruldu", "🔴 Durdu"); st.rerun()

c1, c2 = st.columns(2)
if c1.button("🔍 Tüm Mağazayı Tara & Öner", use_container_width=True):
    with st.spinner("Mağazadaki tüm sayfalar taranıyor..."): run_bot("Manuel", False)
    st.rerun()
if c2.button("🔄 Yeni Ürünlere Geç", use_container_width=True):
    if S.get("backup"):
        S["active"], S["backup"] = S["backup"], []
        S["advice"] = "✅ Yeni ürün grubuna geçildi!"
        log_act("Rotasyon", "Yeni Grup", f"{len(S['active'])} ürüne geçildi", "🔄 Değişti")
        save_data(S); st.rerun()
    else:
        with st.spinner("Yeni ürünler aranıyor..."): run_bot("Manuel", True)
        st.rerun()

st.subheader("📊 Son İşlemler (Canlı Kayıt)")
st.dataframe(pd.DataFrame(S["history"]), use_container_width=True, hide_index=True)

if S["active"]:
    st.success(f"⭐ Seçilen Aktif {len(S['active'])} Barkod (TBM: **{cpc} TL**):")
    st.code("\n".join([p["Barkod"] for p in S["active"]]), language="text")
    if S["active"]:
  st.success(f"⭐ Seçilen Aktif {len(S['active'])} Barkod (TBM: **{cpc} TL**):")
  st.code("\n".join([p["Barkod"] for p in S["active"]]), language="text")

  # --- YENİ EKLENECEK KISIM BAŞLANGICI ---
  dinamik_veri = {
      "tbm": cpc,
      "barkodlar": [p["Barkod"] for p in S["active"]],
  }
  st.subheader("📲 Trendyol Reklam Paneline Aktar")
  st.info(
      "Sağ üstteki kopyala ikonuna basın ve Trendyol Reklam Paneli'ndeki turuncu"
      " butona tıklayın."
  )
  st.code(json.dumps(dinamik_veri), language="json")
  # --- YENİ EKLENECEK KISIM BİTİŞİ ---

# Buradan sonraki "if S['backup']:" ve diğer tüm kodlarınız AYNEN KALACAK
if S["backup"]:
  with st.expander(
      f"🆕 Önerilen Yedek Ürünler ({len(S['backup'])} Adet)", expanded=False
  ):
    st.code("\n".join([p["Barkod"] for p in S["backup"]]), language="text")


if S["backup"]:
    with st.expander(f"🆕 Önerilen Yedek Ürünler ({len(S['backup'])} Adet)", expanded=False):
        st.code("\n".join([p["Barkod"] for p in S["backup"]]), language="text")
        st.dataframe(pd.DataFrame(S["backup"]), use_container_width=True, hide_index=True)

with st.expander("📊 Performans & ROAS Kontrolü", expanded=False):
    sp = st.number_input("Harcama (TL)", 0.0, 50000.0, 100.0, 10.0)
    cl = st.number_input("Tıklama", 0, 50000, 30, 5)
    rv = st.number_input("Ciro (TL)", 0.0, 200000.0, 480.0, 20.0)
    if st.button("🧠 Karar Ver", use_container_width=True):
        roas = round(rv / sp, 2) if sp > 0 else 0
        dec = "🛑 DURDUR: 25+ tıklama satış yok, 'Yeni Ürünlere Geç' butonuna basın!" if (cl >= 25 and rv == 0) else (f"🚀 KÂRLI (ROAS: {roas}): Devam edin!" if roas >= S["rules"]["roas"] else f"⚠️ DÜŞÜK ROAS ({roas}): TBM düşürün veya ürün değiştirin.")
        st.warning(dec); log_act("ROAS", f"Harcama:{sp}", f"ROAS:{roas}", dec[:30])

with st.expander("🔔 Telefon Bildirim (ntfy)", expanded=False):
    nt = st.text_input("ntfy Kanalı", value=S.get("ntfy", DEFAULT_NTFY))
    if st.button("💾 Kaydet & Test Gönder", use_container_width=True):
        S["ntfy"] = nt.strip(); save_data(S)
        ok, inf = push_notify(nt, "Charm Ic Giyim Bot", "Test bildirimi basarili!")
        st.success(f"✅ {inf}") if ok else st.error(f"❌ {inf}")

with st.expander("🎯 Bütçe, Ürün & Saatlik TBM Ayarları", expanded=False):
    S["rules"]["limit"] = st.number_input("Maksimum Ürün Sayısı", 1, 50, int(S["rules"]["limit"]), 1)
    S["rules"]["budget"] = st.number_input("Günlük Bütçe (TL)", 50.0, 10000.0, float(S["rules"]["budget"]), 25.0)
    S["rules"]["cpc"] = st.number_input("Taban TBM (TL)", 0.30, 20.0, float(S["rules"]["cpc"]), 0.10)
    S["rules"]["stock"] = st.number_input("Minimum Stok", 1, 1000, int(S["rules"]["stock"]), 5)
