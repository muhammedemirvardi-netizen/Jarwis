# JARWIS v1.0

**JARWIS**, Windows için geliştirilmiş; **gerçek zamanlı sesli sohbet**, **canlı ekran izleme ve masaüstü otomasyonu**, **yerel uyandırma/uyku kapısı**, **Telegram uzaktan kontrol**, **Wake-on-LAN (PC uyandırma)** ve **sistem yönetimi** özelliklerini tek bir modern arayüzde birleştiren yapay zeka masaüstü asistanıdır.

---

## Öne Çıkan Özellikler

### 1. Gerçek Zamanlı Sesli & Ekran Kontrollü Asistan (Gemini Live)
- **Canlı ekran takibi:** Ekranı düşük gecikmeli karelerle takip eder; uygulama açma, site açma, tıklama, kaydırma, yazma ve klavye kısayollarıyla bilgisayarı doğrudan yönetir.
- **Kısayol öncelikli hızlı akış:** Mümkün olan her işlemde fare aramak yerine doğrudan klavye kısayollarını (`f`, `k`, `j`, `l`, `m`, `esc`, `/`, `ctrl+l`, `ctrl+t`, `ctrl+w`, `alt+tab`, `media_play_pause`, `volume_*` vb.) ve toplu adım zincirlerini (`screen_sequence`) kullanır.
- **Yerel UI Automation + hızlı tıklama:** Önce yerel UI Automation ile öğeyi bulur; bulamazsa canlı koordinatla beklemeden tıklar.
- **Tek parça ekran kenarı animasyonu:** Bilgisayar kullanımına başladığında çerçeve bir kez açılır, tüm adımlar boyunca kesintisiz yanık kalır ve görev bitince otomatik kapanır.
- **Kullanıcı kontrolü (Takeover):** Fareyi hareket ettirirsen veya `ESC` tuşuna basarsan otomatik işlem anında duraklar ve kontrol sana geçer.

### 2. Sabit Ses Seçimi
- Ayarlar → **Ses** bölümünden canlı mod ve sesli yanıtlarda kullanılacak sesi sabitleyebilirsin:
  - **Kadın sesleri:** `Kore`, `Aoede`, `Zephyr`, `Leda`
  - **Erkek sesleri:** `Charon`, `Orus`, `Fenrir`, `Puck`
- Ses seçimi kalıcı olarak kaydedilir; konuşma sırasında kendiliğinden değişmez.

### 3. Yerel Akıllı Uyandırma, Uyku ve Sağır Mod (`local_wake_gate.py`)
- **Sürekli buluta ses gitmez:** Uyku modundayken mikrofon sesi yalnızca yerelde (`numpy`) analiz edilir; Gemini Live'a gönderilmez.
- **İlk kelime kesilmez:** Konuşma algılandığında son `640 ms` yerel pre-roll tamponu topluca iletilir.
- **Gürültülü ortam filtresi:** Adaptif gürültü tabanı (EMA noise floor), SNR eşiği, `300–3400 Hz` konuşma bandı FFT analizi ve sıfır geçiş oranı (ZCR) ile fan/klavye sesleri elenir.
- **Türkçe doğal komut algılama:** Sadece `"Jarwis"` diyerek değil; `"YouTube aç"`, `"sesi kıs"`, `"tam ekran yap"`, `"hava durumu nasıl"` gibi doğal Türkçe komutlarla da uyanır.
- **Uyku & sağır mod:** `"uyu"`, `"uyku moduna geç"`, `"kendini kapat"`, `"sus"`, `"bi sus"` ifadeleriyle sağır moda geçer; sıradan sohbetleri yok sayıp yalnızca `"Jarwis"` veya net bir komut geldiğinde tepki verir.

### 4. Telegram Uzaktan Yönetim & Watchdog
- **Tam uzaktan kontrol (`telegram_bridge.py`):** Eşleştirilen Telegram hesabından komut gönderip sonucu ve güncel ekran görüntüsünü alabilirsin.
- **Sistem komutları:** Bilgisayarı kapatma (`shutdown`), yeniden başlatma (`restart`), kilitleme (`lock`), uyutma (`sleep`), hazırda bekletme (`hibernate`), kapatmayı iptal etme (`cancel_shutdown`) ve güç planı değiştirme.
- **Jarwis kapalıyken otomatik açılış (`telegram_watchdog.py`):** PC açık ama Jarwis kapalıysa arka plandaki hafif watchdog Telegram mesajını yakalar, `CALISTIR.bat` dosyasını otomatik başlatır. Jarwis açıkken `getUpdates` çağırmaz (`409 Conflict` oluşmaz).
- **PC tamamen kapalıyken açma (`wol_telegram_relay.py`):** Aynı ağda açık duran küçük bir cihazda (ör. eski Android telefon + Termux veya Raspberry Pi) çalışarak Telegram mesajıyla bilgisayara Wake-on-LAN sihirli paketi gönderir.

### 5. Çoklu AI Desteği ve Yerel Model Uyumu
- **Gemini** (canlı ses/ekran + hızlı araç çağrısı), **OpenAI uyumlu API'ler** ve **yerel `llama-server.exe`** modelleriyle çalışır.
- Açılışta ve model hazır olduktan sonra otomatik RAM temizliği (Standby/working set trim) yapabilir.

### 6. Sistem Yönetimi & Masaüstü Araçları
- Gerçek zamanlı CPU / RAM / GPU / Disk / sıcaklık telemetrisi (WebSocket).
- RAM temizleyici, geçici dosya temizleyici, ağ & güvenlik duvarı araçları, oyun modu algılama, otomasyon profilleri ve zamanlanmış görevler.
- Sistem tepsisinde arka planda çalışma ve global kısayollar (`Ctrl+Shift+J` arayüz, `Ctrl+Shift+V` pano, `Ctrl+Shift+N` hızlı not).

---

## Nasıl Çalışır?

1. **Masaüstü Kabuğu (`main.py`):** PyQt6 + QWebEngine arayüzünü açar ve arka plan thread'inde yerel FastAPI sunucusunu (`http://127.0.0.1:8888`) başlatır. `127.0.0.1` ve `localhost` için sistem proxy bypass otomatik uygulanır.
2. **Yerel Sunucu (`main_link.py`):** WebHUD arayüzünü, WebSocket telemetrisini, Gemini Live oturumunu, ses, Telegram ve sistem otomasyon API'lerini sunar.
3. **Canlı Ekran & Ses (`gemini_live_agent.py` + `screen_pilot.py`):**
   - Mikrofon sesi `LocalWakeGate` filtresinden geçer; uyku modunda buluta gitmez.
   - Aktif görevde ekran görüntüleri ve kısayol/tıklama araçları paralel çalışır; `skydive_overlay.py` ekran kenarında durum animasyonunu ve tıklama halkalarını çizer.
4. **Telegram & Watchdog:**
   - Jarwis açıkken `telegram_bridge.py` mesajları doğrudan işler.
   - Jarwis kapalıyken `telegram_watchdog.py` devreye girer ve `CALISTIR.bat` dosyasını başlatır.

---

## Kurulum ve İlk Çalıştırma

### Gereksinimler
- **Windows 10 / 11**
- **Python 3.11+** (önerilen: 3.12 veya 3.13)
- Gemini API anahtarı (Ayarlar panelinden girilir)

### Adım Adım
```powershell
git clone https://github.com/KULLANICI_ADIN/jarwis.git
cd jarwis
pip install -r requirements.txt
```

Ardından klasördeki **`CALISTIR.bat`** dosyasına çift tıkla.

### `CALISTIR.bat` İlk Açılışta Ne Yapar?
1. Windows açılışında otomatik başlaması için **`JarwisStartup`** (ve varsa **`JarwisTelegramWatchdog`**) görevini bir kez kaydeder.
2. Masaüstüne simgeli ve konsolsuz tek seferlik **`Jarwis.exe`** başlatıcısını oluşturur (işaret dosyası sayesinde bir daha tekrar oluşturmaz).
3. JARWIS'i arka planda başlatır.

---

## Kaldırma (`SIL.bat`)

Her şeyi tamamen silmek için klasördeki **`SIL.bat`** dosyasını çalıştırıp **`EVET`** yazman yeterlidir:
- Çalışan JARWIS işlemlerini durdurur.
- Tüm zamanlanmış görevleri (`JarwisStartup`, `JarwisTelegramWatchdog` vb.) siler.
- Masaüstü ve Başlat Menüsü kısayollarını (`Jarwis.exe`, `JARWIS.lnk`) siler.
- `AppData` veri klasörlerini ve proje klasörünün tamamını (yeni dosyalar ve `SIL.bat` dahil) kalıcı olarak kaldırır.

---

## Telegram ile PC Uyandırma (Wake-on-LAN)

1. Anakart BIOS'unda **`ErP Ready = Disabled`** ve **`Resume By PCI-E Device = Enabled`** ayarlarını aç.
2. Windows Aygıt Yöneticisi → Ethernet kartı → **Özellikler** → **Gelişmiş**:
   - **Sihirli Paket ile Uyandır / Wake on Magic Packet** → Etkin
   - **Kapatma Wake-On-Lan / Shutdown Wake-On-Lan** → Etkin
3. **Güç Yönetimi** sekmesinde *"Bu aygıtın bilgisayarı uyandırmasına izin ver"* ve *"Yalnızca sihirli paketin..."* kutularını işaretle; Güç Seçenekleri'nde **Hızlı başlatmayı aç** seçeneğini kapat.
4. `wol_telegram_relay.py` içindeki `TARGET_MAC`, `BROADCAST_IPS` ve `ALLOWED_CHAT_IDS` değerlerini kendine göre düzenleyip aynı ağda açık duran bir cihazda (ör. eski Android telefon / Termux) çalıştır:
   ```bash
   export WOL_BOT_TOKEN="BOT_TOKENIN"
   python wol_telegram_relay.py
   ```

---

## Proje Yapısı

| Dosya | Açıklama |
| --- | --- |
| `main.py` | Masaüstü kabuğu (PyQt6 + WebEngine), başlangıç ve RAM temizliği |
| `main_link.py` | Yerel FastAPI sunucusu, WebSocket telemetri ve tüm API uç noktaları |
| `gemini_live_agent.py` | Gerçek zamanlı Gemini Live sesli & ekran kontrollü masaüstü ajanı |
| `screen_pilot.py` | Ekran yakalama, UI Automation, fare/klavye ve kısayol yürütücü |
| `skydive_overlay.py` | Şeffaf, tıklanabilirliği engellemeyen ekran kenarı animasyonu ve imleç |
| `local_wake_gate.py` | Yerel uyandırma, gürültü filtresi, uyku ve sağır mod yöneticisi |
| `jarwis_voice.py` | Sabit sesli Gemini TTS / ses akışı |
| `telegram_bridge.py` | Telegram uzaktan kontrol köprüsü |
| `telegram_watchdog.py` | Jarwis kapalıyken Telegram'dan `CALISTIR.bat` başlatıcı |
| `wol_telegram_relay.py` | Başka cihazda çalışan Wake-on-LAN Telegram rölesi |
| `app.js` / `index.html` / `index.css` | WebHUD arayüzü |
| `CALISTIR.bat` | İlk kurulum, autostart, tek seferlik `Jarwis.exe` ve başlatıcı |
| `SIL.bat` | Tam kaldırma ve temizleme aracı |

---

## Güvenlik ve Gizlilik
- API anahtarları ve Telegram token'ları `secrets.json` / şifreli depoda tutulur; `.gitignore` sayesinde GitHub'a **yüklenmez**.
- Uyku modunda mikrofon sesi yerelde tutulur ve buluta gönderilmez.
- Riskli işlemler (dosya silme, kritik sistem komutları vb.) kullanıcı onayıyla korunur.

---

## Sürüm
`JARWIS v1.0`
