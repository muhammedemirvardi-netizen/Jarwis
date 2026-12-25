# JARWIS Mobile App Plan

## Faz 0 - Mevcut Temel

Durum: tamamlandi.

- `/mobile` PWA arayuzu var.
- PIN pairing var.
- Cihaz secret'i local storage tarafinda saklaniyor.
- Backend cihazlari `data/mobile_devices.json` icinde tutuyor.
- Komut/event/file/clipboard endpointleri calisiyor.
- `/ws/device/{device_id}` WebSocket kanali calisiyor.
- Test kapsami mobil pairing, komut, event, dosya, clipboard ve WebSocket'i dogruluyor.

## Faz 1 - Ayrik Mobil Uygulama Iskeleti

Hedef: mobil uygulamayi ana WebHUD'den ayirmak.

Yapilacaklar:
- `mobile_app/` altinda secilen teknolojiyle proje scaffold'u kur.
- Ortak API client katmani olustur.
- Pairing ekranini ayri uygulamada uygula.
- Cihaz secret'ini guvenli storage icinde sakla.
- PC host adresini manuel girme ve QR/PIN ile alma akisini kur.
- Baglanti durumunu online/offline olarak goster.
- WebSocket reconnect/backoff mekanizmasini ekle.

Kabul kriterleri:
- Uygulama PC tarafindan uretilen Pairing ID + PIN ile eslesir.
- Eslesen cihaz backend `/api/devices` icinde gorunur.
- Uygulama kapatilip acildiginda secret korunur.
- WebSocket kopunca otomatik geri baglanir.

## Faz 2 - Telefon Kontrol Merkezi

Hedef: telefondan PC durumunu izlemek ve temel aksiyonlari calistirmak.

Yapilacaklar:
- Kontrol Merkezi kartlari: otomasyon, ses/STT, guardian, guvenlik, kullanim, dosya analiz.
- Quick actions:
  - Guardian uygula
  - RAM temizle
  - Temp temizle
  - Tam kapasite uygula
  - Panik modu
  - Kontrol merkezini yenile
- Son komut sonucu ve hata gosterimi.
- Mobil bildirim tasarimi.

Kabul kriterleri:
- Her quick action backend sonucunu okunur sekilde gosterir.
- Hata durumunda uygulama crash etmez.
- Yetkisiz cihaz 401 alir ve yeniden pairing ekranina yonlenir.

## Faz 3 - Mobil Otomasyon Eventleri

Hedef: telefon durumlariyla PC otomasyonlarini tetiklemek.

Yapilacak eventler:
- `presence`: `away`, `near`, `charging`, `low_battery`
- `location`: `home`, `work`, `school`, custom zone
- `nfc`: `focus`, `game`, `stream`, custom tag
- `mic_ready`: telefon mikrofonu komuta hazir
- `headset`: kulaklik takildi/cikarildi
- `battery`: pil yuzdesi ve sarj durumu

Yapilacak UI:
- Event gonderme test paneli.
- Hazir otomasyon sablonlarini kurma paneli.
- Kurulu mobil otomasyonlari listeleme.
- Otomasyon calisma gecmisi.

Kabul kriterleri:
- NFC focus eventi `code-focus` otomasyon sablonunu tetikler.
- Eve gelme eventi Tam Kapasite modunu tetikler.
- Uzaklasma eventi Guardian/panik benzeri guvenlik aksiyonlarini tetikler.

## Faz 4 - Clipboard, Dosya ve Medya Koprusu

Hedef: telefon ve PC arasinda hizli veri akisidir.

Yapilacaklar:
- Telefon -> PC clipboard.
- PC -> telefon clipboard icin backend endpoint ekle.
- Telefon -> PC dosya yukleme.
- PC -> telefon dosya indirme linki.
- Paylas menusu entegrasyonu.
- Foto/video dosyalarinda boyut limiti ve progress bar.
- Dosya gecmisi ve tek tikla silme.

Kabul kriterleri:
- 24 MB limit asildiginda kullanici net hata gorur.
- Basarili yuklemede dosya yolu/adi gorunur.
- Dosya adinda path traversal engellenir.

## Faz 5 - Ses, Mikrofon ve Wake Bridge

Hedef: telefon mikrofonunu JARWIS komut girisi olarak kullanmak.

Yapilacaklar:
- Push-to-talk ekranini ekle.
- Telefon mikrofonundan ses kaydi al.
- Backend'e ses blob'u gondermek icin yeni endpoint tasarla.
- STT pipeline'a mobil kaynak etiketi ekle.
- Komut sonucunu mobilde yazili ve opsiyonel TTS olarak goster.
- Background wake icin native platform sinirlarini arastir.

Kabul kriterleri:
- Telefon mikrofonundan gelen ses Turkce STT'ye gider.
- Komut sonucu WebHUD chat history'ye dusmezse bile mobilde gorunur.
- Kullanici izin vermeden mikrofon calismaz.

## Faz 6 - Bildirim, Arama ve Mesaj Entegrasyonlari

Hedef: telefon olaylarini PC'de JARWIS'e anlamli sinyal olarak sunmak.

Yapilacaklar:
- Android notification listener opsiyonunu incele.
- Gelen arama bildirimi: kisi, uygulama, karar butonlari.
- WhatsApp/Telegram/Instagram icin resmi API veya deep-link sinirlari dokumante edilecek.
- Riskli/hesap bagimli aksiyonlar icin izin ve manuel onay modeli.

Kabul kriterleri:
- Uygulama kullanicidan acik izin almadan bildirim okumaz.
- Hesap veya mesaj icerigi ucuncu servise gonderilmez.
- Arama/mesaj aksiyonlari platform kurallarina uygun kalir.

## Faz 7 - Guvenli LAN Gateway

Hedef: telefonu PC ile ayni agda gercek cihaz olarak calistirmak.

Yapilacaklar:
- Backend host binding politikasini ayir:
  - default: `127.0.0.1`
  - mobile gateway: kullanici onayli LAN bind
- Gateway token'i, refresh modeli ve cihaz yetki kapsami.
- Cihaz iptal/revoke UI.
- Rate limit.
- Audit log.
- QR pairing.
- Opsiyonel mDNS/Bonjour discovery.

Kabul kriterleri:
- LAN bind default olarak kapali gelir.
- Kullanici acmadan telefon PC API'sine erisemez.
- Revoke edilen cihaz tum endpointlerde 401 alir.

## Faz 8 - Store/Release Hazirligi

Hedef: mobil uygulamayi dagitilabilir hale getirmek.

Yapilacaklar:
- App icon/splash.
- Release build pipeline.
- Privacy policy.
- Permission rationale ekranlari.
- Crash/log toplama sadece lokal veya opt-in olacak.
- Versiyon matrisi:
  - Backend API version
  - Mobile app version
  - Minimum JARWIS version

Kabul kriterleri:
- Temiz kurulumda pairing disinda manuel ayar gerektirmez.
- Uygulama eski backend ile uyumsuzsa net uyari verir.
- Sensitive secret loglara yazilmaz.

## Teknik Riskler

- iOS arka plan kisitlari Android'e gore daha serttir.
- WhatsApp/Instagram gibi platformlarda arka planda mesaj gonderme resmi API olmadan guvenilir ve kurallara uygun olmayabilir.
- Telefon mikrofonunu surekli dinlemek pil ve izin acisindan risklidir.
- PC API'sini LAN'a acmak guvenlik katmani olmadan kabul edilemez.

## Oncelikli Siralama

1. Native/cross-platform teknoloji secimi.
2. Pairing + secure storage.
3. Control Center + quick actions.
4. Mobil otomasyon eventleri.
5. Clipboard/file bridge.
6. LAN gateway.
7. Ses/mikrofon bridge.
8. Platform entegrasyonlari.
