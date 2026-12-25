# JARWIS Mobile App

Bu klasor artik Android Studio ile acilabilen native Kotlin companion projesidir.

Mevcut durum:
- PC tarafindaki `/mobile` arayuzu native Android WebView icinde calisir.
- Uygulama PC URL'sini kalici saklar ve `/api/health` ile baglanti kontrolu yapar.
- Kamera, mikrofon ve bildirim izinleri tek seferde istenir.
- Backend tarafinda PIN/QR pairing, cihaz kaydi, secret auth, WebSocket, komut, event, clipboard ve dosya koprusu hazirdir.

Android Studio'da calistirma:
1. Android Studio > Open > `mobile_app` klasorunu sec.
2. Gradle sync tamamlaninca telefonu USB ile bagla.
3. PC'de JARWIS acik olsun ve API panelinden PIN/QR uret.
4. Telefonda PC URL alanina `http://PC-IP:8888` yaz ve Baglan'a bas.

Dosyalar:
- `settings.gradle.kts`
- `build.gradle.kts`
- `app/build.gradle.kts`
- `app/src/main/AndroidManifest.xml`
- `app/src/main/java/com/jarwis/omega/MainActivity.kt`
- `MOBILE_APP_PLAN.md`
- `API_CONTRACT.md`

Sonraki native faz:
- Kamera ile QR okuma icin ML Kit veya ZXing entegrasyonu.
- Arka planda wake word icin foreground service.
- Telefon mikrofonundan PC STT kanalina stream.
- NFC, lokasyon, widget ve quick actions.
