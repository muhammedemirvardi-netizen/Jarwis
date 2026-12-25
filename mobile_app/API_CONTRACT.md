# JARWIS Mobile API Contract

Base URL:

```text
http://127.0.0.1:8888
```

Not:
- Varsayilan backend yalnizca lokal PC'ye baglidir.
- Gercek telefon baglantisi icin ileride guvenli LAN gateway acilmalidir.
- Mobil uygulama her authenticated istekte `device_id` ve `secret` gonderir.

## Pairing

### POST `/api/devices/pair/start`

Amac: PC tarafindan 5 dakika gecerli Pairing ID + PIN uretmek.

Guvenlik:
- Bu endpoint sadece lokal PC requestlerinden calisir.
- Telefon bu endpoint'e guvenli LAN gateway gelmeden dogrudan guvenmemelidir.

Request:

```json
{
  "label": "JARWIS Mobile Companion",
  "host": "http://127.0.0.1:8888"
}
```

Response:

```json
{
  "success": true,
  "pairing_id": "string",
  "pin": "000000",
  "expires_at": 1779735000.0,
  "qr_payload": {
    "type": "jarwis_pairing",
    "pairing_id": "string",
    "pin": "000000",
    "host": "http://127.0.0.1:8888",
    "expires_at": 1779735000.0
  },
  "mobile_url": "http://127.0.0.1:8888/mobile"
}
```

### POST `/api/devices/pair/confirm`

Amac: Telefonu guvenli cihaz olarak kaydetmek.

Request:

```json
{
  "pairing_id": "string",
  "pin": "000000",
  "device_name": "Telefon",
  "platform": "android-web",
  "capabilities": ["commands", "events", "clipboard", "file_upload", "websocket"]
}
```

Response:

```json
{
  "success": true,
  "device": {
    "id": "dev-...",
    "name": "Telefon",
    "platform": "android-web",
    "capabilities": ["commands"],
    "enabled": true,
    "paired_at": 1779735000.0,
    "last_seen": 1779735000.0
  },
  "device_id": "dev-...",
  "secret": "secret-token"
}
```

Mobil uygulama:
- `device_id` ve `secret` secure storage icinde saklanir.
- Secret UI'da gosterilmez.
- Logout/revoke halinde local secure storage temizlenir.

## Device Management

### GET `/api/devices`

Amac: Eslesmis cihazlari listelemek.

Response:

```json
{
  "success": true,
  "devices": [
    {
      "id": "dev-...",
      "name": "Telefon",
      "platform": "android-web",
      "capabilities": ["commands"],
      "enabled": true,
      "paired_at": 1779735000.0,
      "last_seen": 1779735000.0
    }
  ]
}
```

### DELETE `/api/devices/{device_id}`

Amac: Cihazi iptal etmek.

Response:

```json
{
  "success": true,
  "removed": 1
}
```

## Control Center

### GET `/api/mobile/control-center?device_id=...&secret=...`

Amac: Telefon icin JARWIS Kontrol Merkezi verisini almak.

Response:

```json
{
  "success": true,
  "cards": [
    {
      "id": "automation",
      "title": "Otomasyon Beyni",
      "status": "active",
      "metric": "3 profil / 1 kural"
    }
  ],
  "templates": [],
  "next_best_actions": []
}
```

## Mobile Templates

### GET `/api/mobile/templates`

Amac: Mobil otomasyon sablonlarini listelemek.

Response:

```json
{
  "success": true,
  "templates": [
    {
      "id": "phone-away-guard",
      "title": "Telefon uzaklasinca koruma",
      "description": "Telefon presence=away gonderirse Guardian optimizasyonunu yeniler.",
      "trigger": {"type": "presence", "state": "away"},
      "actions": [{"type": "guardian_apply"}],
      "installed": false
    }
  ]
}
```

### POST `/api/mobile/templates/{template_id}/install`

Request:

```json
{
  "device_id": "dev-...",
  "secret": "secret-token"
}
```

Response:

```json
{
  "success": true,
  "template": {
    "id": "nfc-focus-mode",
    "title": "NFC odak modu"
  }
}
```

## Events

### POST `/api/mobile/event`

Amac: Telefon kaynakli olay gondermek.

Request:

```json
{
  "device_id": "dev-...",
  "secret": "secret-token",
  "type": "nfc",
  "payload": {
    "tag": "focus"
  }
}
```

Response:

```json
{
  "success": true,
  "automations": [
    {
      "template_id": "nfc-focus-mode",
      "actions": [
        {"success": true}
      ]
    }
  ]
}
```

Desteklenen ilk eventler:
- `presence`: `{ "state": "away" }`
- `location`: `{ "zone": "home" }`
- `nfc`: `{ "tag": "focus" }`
- `mic_ready`: `{}`

## Commands

### POST `/api/mobile/command`

Amac: Telefondan PC aksiyonu calistirmak.

Request:

```json
{
  "device_id": "dev-...",
  "secret": "secret-token",
  "action": "control_center",
  "params": {}
}
```

Desteklenen aksiyonlar:
- `control_center`
- `full_capacity_status`
- `full_capacity_apply`
- `guardian_apply`
- `ram_clean`
- `temp_clean`
- `panic`
- `open_url`
- `notify`
- `install_template`

Response:

```json
{
  "success": true,
  "action": "control_center",
  "result": {
    "success": true
  }
}
```

## Clipboard

### POST `/api/mobile/clipboard`

Request:

```json
{
  "device_id": "dev-...",
  "secret": "secret-token",
  "text": "Telefondan PC koprusune metin"
}
```

Response:

```json
{
  "success": true,
  "clipboard": {
    "device_id": "dev-...",
    "text": "Telefondan PC koprusune metin",
    "timestamp": 1779735000.0
  }
}
```

## File Upload

### POST `/api/mobile/file`

Limit:
- Maksimum 24 MB.

Request:

```json
{
  "device_id": "dev-...",
  "secret": "secret-token",
  "filename": "note.txt",
  "content_b64": "YmFzZTY0"
}
```

Response:

```json
{
  "success": true,
  "file": {
    "device_id": "dev-...",
    "filename": "note.txt",
    "path": "data/mobile_uploads/dev-.../note.txt",
    "bytes": 6,
    "timestamp": 1779735000.0
  }
}
```

Guvenlik:
- Backend dosya adinda path traversal'i `basename` ile temizler.
- Mobil uygulama dosya boyutunu upload oncesi kontrol etmelidir.

## WebSocket

### WS `/ws/device/{device_id}?secret=...`

Baglaninca ilk mesaj:

```json
{
  "type": "hello",
  "device_id": "dev-...",
  "control_center": {
    "success": true,
    "cards": []
  }
}
```

Ping:

```json
{
  "type": "ping"
}
```

Pong:

```json
{
  "type": "pong",
  "timestamp": 1779735000.0
}
```

Event:

```json
{
  "type": "event",
  "event": "presence",
  "payload": {
    "state": "away"
  }
}
```

Command:

```json
{
  "type": "command",
  "action": "ram_clean",
  "params": {}
}
```

Hata:

```json
{
  "type": "error",
  "error": "device auth failed"
}
```

## Error Model

Genel hata formatlari:

```json
{
  "detail": "device auth failed"
}
```

veya:

```json
{
  "success": false,
  "error": "scheduler_unavailable"
}
```

Mobil uygulama davranisi:
- `401`: Pairing yenileme ekranina yonlendir.
- `403`: Bu aksiyon PC tarafindan baslatilmali.
- `413`: Dosya cok buyuk.
- `5xx`: Kullaniciya yeniden deneme secenegi ver.

## Security Requirements

- Secret loglanmaz.
- Secret query param sadece WebSocket ve mevcut control-center GET icin kullanilir; native app fazinda POST auth wrapper veya bearer token'a gecis dusunulecek.
- Revoke edilen cihaz lokal storage'da kalsa bile backend kabul etmez.
- LAN gateway gelene kadar backend default `127.0.0.1` kalir.
- Riskli aksiyonlar icin mobil UI ayrica onay isteyebilir.
