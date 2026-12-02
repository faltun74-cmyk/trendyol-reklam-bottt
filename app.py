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
# Sadece rakamları ayıklar (örn: 'trendyol.com682865 ' -> '682865')
saved_supplier_id = "".join(re.findall(r"\d+", raw_supplier_id))
saved_api_key = get_secret("TRENDYOL_API_KEY")
saved_api_secret = get_secret("TRENDYOL_API_SECRET")

if "bot_state" not in st.session_state:
    st.session_state.bot_state = {
        "running": False,
        "status": "Beklemede",
        "last_run": "Henüz çalışmadı",
        "logs": [],
        "eligible_products": [],
        "all_products_count": 0,
        "rules": {
            "max_daily_budget": 250.0,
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

def fetch_real_trendyol_products(supplier_id, api_key, api_secret, rules):
    urls = [
        f"https://trendyol.com{supplier_id}/products?approved=true&onSale=true&size=100",
        f"https://trendyol.com{supplier_id}/products?approved=true&onSale=true&size=100"
    ]
    auth_str = f"{api_key}:{api_secret}"
    b64_auth = base64.b64encode(auth_str.encode()).decode()

    headers = {
        "Authorization": f"Basic {b64_auth}",
        "User-Agent": f"{supplier_id} - SelfIntegration",
        "Accept": "application/json"
    }

    data = None
    last_err = None
    for url in urls:
        try:
            resp = requests.get(url, headers=headers, timeout=20)
            resp.raise_for_status()
            data = resp.json()
            break
        except Exception as e:
            last_err = e
            continue

    if data is None:
        raise last_err

    items = data.get("content", [])
    eligible = []
    multipack_keywords = ["2'li", "3'lü", "4'lü", "5'li", "6'lı", "10'lu", "12'li", "paket", "set"]

    for item in items:
        title = item.get("title", "İsimsiz Ürün")
        barcode = item.get("barcode", "-")
        stock = int(item.get("quantity", 0))
        price = float(item.get("salePrice", 0))
        category = item.get("categoryName", "İç Giyim")

        if stock < rules["min_stock"] or price < rules["min_price"]:
            continue

        is_multipack = any(kw in title.lower() for kw in multipack_keywords)
        if rules["only_multipack"] and not is_multipack:
            continue

        eligible.append({
            "Ürün Adı": title[:50],
            "Barkod": barcode,
            "Kategori": category,
            "Stok": stock,
            "Fiyat (TL)": price,
            "Paket Tipi": "Çoklu Paket" if is_multipack else "Tekli"
        })

    return eligible, len(items)

def build_campaign_plan_ai(gemini_key, products, rules):
    if not gemini_key:
        return "Gemini API Anahtarı eksik olduğu için yapay zeka planı oluşturulamadı."
    try:
        client = genai.Client(api_key=gemini_key)
        prod_summary = json.dumps(products[:20], ensure_ascii=False)
        prompt = f"""
        Sen profesyonel bir Trendyol iç giyim reklam yöneticisisin.
        Mağazanın gerçek stok ve fiyat verilerinden kurallara göre süzülen ürünler:
        {prod_summary}

        Kurallar:
        - Günlük Toplam Maksimum Bütçe: {rules['max_daily_budget']} TL
        - Hedef Minimum ROAS: {rules['min_roas']}

        Bu gerçek ürünler için:
        1) En yüksek kâr ve dönüşüm potansiyeline sahip ilk 5 ürünü barkodlarıyla birlikte seç ve neden seçtiğini 1 cümleyle belirt.
        2) Bu ürünler için önerilen başlangıç TBM (tıklama başı maliyet) teklifini ve günlük bütçe dağılımını net yaz.
        3) Trendyol Reklam Yönetimi panelinde bu kampanyayı açarken dikkat edilmesi gereken en kritik iç giyim ayarını belirt.
        """
        response = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=prompt,
        )
        return response.text.strip()
    except Exception as e:
        return f"AI Planlama Hatası: {str(e)}"

def run_real_scan_and_plan():
    state["status"] = "Gerçek Mağaza Ürünleri Çekiliyor..."
    add_log(f"Satıcı ID ({saved_supplier_id}) üzerinden mağaza ürünleri sorgulanıyor...")

    if not (saved_supplier_id and saved_api_key and saved_api_secret):
        add_log("HATA: Secrets kasasında TRENDYOL_SUPPLIER_ID, API_KEY veya API_SECRET eksik!")
        state["status"] = "API Bilgileri Eksik"
        return

    try:
        eligible, total_count = fetch_real_trendyol_products(
            saved_supplier_id, saved_api_key, saved_api_secret, state["rules"]
        )
        state["all_products_count"] = total_count
        state["eligible_products"] = eligible
        add_log(f"BAŞARILI: Mağazanızda satışta olan {total_count} gerçek ürün çekildi.")
        add_log(f"Kurallara uyan {len(eligible)} adet ürün reklama uygun olarak filtrelendi.")

        if eligible:
            plan = build_campaign_plan_ai(saved_gemini, eligible, state["rules"])
            add_log(f"AI Reklam Kampanya Planı:\n{plan}")
            state["status"] = f"{len(eligible)} Gerçek Ürün Seçildi"
        else:
            add_log("UYARI: Belirlediğiniz stok/fiyat filtrelerine uyan ürün kalmadı. Kriterleri esnetip tekrar deneyin.")
            state["status"] = "Kriterlere Uyan Ürün Yok"

    except requests.exceptions.HTTPError as e:
        add_log(f"Trendyol API Yetki/Bağlantı Hatası ({e.response.status_code}): API Key ve Secret değerlerini kontrol edin.")
        state["status"] = "API Yetki Hatası"
    except Exception as e:
        add_log(f"Sistem Hatası: {str(e)[:100]}")
        state["status"] = "Hata Oluştu"

    state["last_run"] = datetime.now().strftime("%H:%M:%S")

st.title("🤖 Trendyol Reklam Otomasyon Paneli")
st.caption("İç Giyim Mağazası • Canlı API Ürün Tarama & Reklam Motoru")

col1, col2, col3 = st.columns(3)
with col1:
    st.metric("Durum", "🟢 AKTİF" if state["running"] else "🔴 BEKLEMEDE")
with col2:
    st.metric("Taranan Ürün", state["all_products_count"])
with col3:
    st.metric("Uygun Ürün", len(state["eligible_products"]))

st.info(f"**Sistem Mesajı:** {state['status']}")

st.divider()

with st.expander("🎯 Reklam Oluşturma Kriterleri (Mağaza Filtresi)", expanded=True):
    c1, c2 = st.columns(2)
    with c1:
        min_stock = st.number_input("Minimum Stok Adedi", min_value=1, max_value=1000, value=int(state["rules"]["min_stock"]), step=5)
        min_price = st.number_input("Minimum Satış Fiyatı (TL)", min_value=20.0, max_value=5000.0, value=float(state["rules"]["min_price"]), step=10.0)
    with c2:
        max_budget = st.number_input("Günlük Maksimum Bütçe (TL)", min_value=50.0, max_value=10000.0, value=float(state["rules"]["max_daily_budget"]), step=25.0)
        min_roas = st.number_input("Hedef Minimum ROAS", min_value=1.5, max_value=20.0, value=float(state["rules"]["min_roas"]), step=0.5)

    only_multipack = st.checkbox("Sadece Çoklu Paket Ürünleri Seç (2'li, 3'lü, 6'lı, 12'li vb.)", value=state["rules"]["only_multipack"])

    if st.button("💾 Kriterleri Kaydet", use_container_width=True):
        state["rules"]["min_stock"] = min_stock
        state["rules"]["min_price"] = min_price
        state["rules"]["max_daily_budget"] = max_budget
        state["rules"]["min_roas"] = min_roas
        state["rules"]["only_multipack"] = only_multipack
        add_log("Reklam oluşturma kriterleri güncellendi.")
        st.success("Kriterler kaydedildi!")

if st.button("🚀 Gerçek Mağaza Ürünlerini Çek ve Reklam Oluştur", use_container_width=True, type="primary"):
    state["running"] = True
    with st.spinner("Trendyol API'den gerçek ürünleriniz çekiliyor ve yapay zeka analiz yapıyor..."):
        run_real_scan_and_plan()
    st.rerun()

if state["eligible_products"]:
    st.subheader(f"✅ Reklama Uygun Seçilen Gerçek Ürünler ({len(state['eligible_products'])} Adet)")
    df = pd.DataFrame(state["eligible_products"])
    st.dataframe(df, use_container_width=True, hide_index=True)

    csv = df.to_csv(index=False).encode("utf-8-sig")
    st.download_button(
        label="📥 Seçilen Barkod Listesini İndir (CSV)",
        data=csv,
        file_name="reklam_uygun_urunler.csv",
        mime="text/csv",
        use_container_width=True
    )

st.divider()

with st.expander("🔑 API & Bağlantı Durumu (Secrets)", expanded=False):
    st.write(f"• **Satıcı ID:** {'✅ ' + saved_supplier_id if saved_supplier_id else '❌ Eksik'}")
    st.write(f"• **Trendyol API Key/Secret:** {'✅ Kayıtlı' if (saved_api_key and saved_api_secret) else '❌ Eksik'}")
    st.write(f"• **Gemini AI Anahtarı:** {'✅ Kayıtlı' if saved_gemini else '❌ Eksik'}")
    st.write(f"• **Oturum Çerezi:** {'✅ Kayıtlı' if saved_cookie else '⚠️ İsteğe Bağlı'}")

st.subheader("📜 Yapay Zeka Reklam Stratejisi ve İşlem Günlüğü")
if state["logs"]:
    for log in state["logs"]:
        if "AI Reklam Kampanya Planı:" in log:
            st.success(log)
        else:
            st.info(log)
else:
    st.caption("Henüz işlem kaydı bulunmuyor.")
