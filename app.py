import streamlit as st
from bot_engine import load_state, save_state, run_bot_cycle, add_log

st.set_page_config(page_title="Trendyol Reklam Botu", page_icon="🤖", layout="centered")

st.title("🤖 Trendyol Reklam Otomasyon Paneli")
st.caption("İç Giyim Mağazası • Hafif Bulut Kontrol Merkezi")

state = load_state()

col1, col2 = st.columns(2)
with col1:
    st.metric("Bot Durumu", "🟢 ÇALIŞIYOR" if state["running"] else "🔴 DURDURULDU")
with col2:
    st.metric("Son Kontrol", state["last_run"].split(" ")[-1])

st.info(f"**Sistem Mesajı:** {state['status']}")

btn_col1, btn_col2 = st.columns(2)
with btn_col1:
    if st.button("▶️ Botu Başlat", use_container_width=True, type="primary"):
        state["running"] = True
        state["status"] = "Aktif Edildi"
        save_state(state)
        add_log("Bot kullanıcı tarafından başlatıldı.")
        st.rerun()

with btn_col2:
    if st.button("⏹️ Botu Durdur", use_container_width=True):
        state["running"] = False
        state["status"] = "Durduruldu"
        save_state(state)
        add_log("Bot durduruldu.")
        st.rerun()

st.divider()

with st.expander("🔑 Trendyol & Yapay Zeka Bağlantı Ayarları", expanded=True):
    gemini_key = st.text_input("Gemini API Anahtarı (Google AI Studio)", type="password", key="gemini_key")
    session_cookie = st.text_area("Trendyol Oturum Çerezi (JSON Formatında - İsteğe Bağlı Test İçin Boş Bırakabilirsiniz)", height=90, key="cookie_input")
    
    if st.button("⚡ Şimdi Çalıştır ve Test Et", use_container_width=True):
        state["running"] = True
        save_state(state)
        with st.spinner("Analiz yapılıyor..."):
            run_bot_cycle(session_cookie, gemini_key)
        st.rerun()

with st.expander("⚙️ Otomatik Reklam Kuralları (İç Giyim)", expanded=True):
    max_budget = st.number_input("Günlük Maksimum Bütçe Sınırı (TL)", min_value=50.0, max_value=10000.0, value=float(state["rules"]["max_daily_budget"]), step=25.0)
    min_roas = st.number_input("Hedef Minimum ROAS (Reklam Getiri Oranı)", min_value=1.5, max_value=20.0, value=float(state["rules"]["min_roas"]), step=0.5)
    max_clicks = st.number_input("Satışsız Durdurma Eşiği (Tıklama Sayısı)", min_value=5, max_value=100, value=int(state["rules"]["max_clicks_no_sale"]), step=5)
    
    if st.button("💾 Kuralları Kaydet", use_container_width=True):
        state["rules"]["max_daily_budget"] = max_budget
        state["rules"]["min_roas"] = min_roas
        state["rules"]["max_clicks_no_sale"] = max_clicks
        save_state(state)
        add_log("Reklam kuralları güncellendi.")
        st.success("Kurallar başarıyla kaydedildi!")

st.divider()

st.subheader("📜 Canlı İşlem ve Karar Günlüğü")
if st.button("🔄 Ekranı Yenile"):
    st.rerun()

if state["logs"]:
    for log in state["logs"]:
        st.text(log)
else:
    st.caption("Henüz işlem kaydı bulunmuyor.")
