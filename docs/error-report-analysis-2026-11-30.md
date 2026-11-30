# Hata Raporu Analizi (2026-11-30)

- **Kaynak dosya:** `mibuds-errors-2026-11-30-00-57.xlsx`
- **Toplam kayıt:** 374
- **Karşılaştırılan kod tabanı:** `HEAD` (`v0.3.0`, `bluetooth_source_sha256: 2b83a0e29fcb388e859e5b59bb2cd3a21e2b461a3836573c61437dcdc8fdda45`)
- **Sürüm dağılımı:** `0.3.0` (360), `0.4.0` (8), `0.2.0` (3), `1.0.0` (2), `0.3.1` (1)
- **Hata türü dağılımı:** `ConnectionError` (189), `ConnectionResetError` (109), `TimeoutError` (32), `AuthError` (18), `ConnectionAbortedError` (12), `AttributeError` (5), `RuntimeError` (5), `TypeError` (2), `BrokenPipeError` (1), `OSError` (1)

---

## Mevcut Kodda Düzeltilmesi Gereken Sorunlar

### 1. Tekrar eden Bluetooth hata raporları engellenemiyor (99x rapor spam'i)

- **Konum:** `features/diagnostics/error_reports.py:279`
- **Sorun:** `ErrorReportManager.capture()` tekrar kontrolü (`self.seen`) için `('name', 'message', 'stack')` alanlarını hash'liyor. Ancak `stack` metnine gömülen `Bluetooth diagnostics` JSON'u her denemede değişen `elapsed` ve `remaining` değerlerini içeriyor (`0.56` / `8.94` vs `0.522` / `8.978`). Bu nedenle aynı hata her yeniden bağlanma denemesinde farklı imza üretiyor ve tekrar filtresi çalışmıyor.
- **Kanıt:** Linux'ta `Xiaomi Buds 5` tek oturumda aynı `ConnectionResetError: [Errno 104]` hatasını **99 kez** göndermiş.
- **Önerilen düzeltme:** Tekrar imzası (`signature`) hesaplanırken değişken zamanlama/teşhis bloklarını (veya `Bluetooth diagnostics:` bölümünü) hariç tutup yalnızca hata adı, mesajı, stack frame'leri ve sabit bağlamı (ör. `action`, `stage`, `device`) kullanmak.

---

### 2. `redact()` fonksiyonu firmware sürümlerini `[address]` olarak siliyor

- **Konum:** `features/diagnostics/error_reports.py:48`
- **Sorun:** IPv4 maskeleme ifadesi (`\b(?:\d{1,3}\.){3}\d{1,3}\b`), `1.2.3.4` formatındaki tüm 4 parçalı firmware sürümlerini IP adresi sanarak `"[address]"` ile değiştiriyor.
- **Kanıt:** İncelenen raporlardaki `identity.firmware_version` alanlarının tamamı (`Redmi Buds 5`, `Redmi Buds 6 Play`, `Redmi Buds 6 Lite`, `Redmi Buds 6 Pro`, `REDMI Buds 8 Active`, `REDMI Buds 8 Lite`, `REDMI Buds 8 Pro`) `"[address]"` olarak kaydedilmiş.
- **Önerilen düzeltme:** `firmware_version` alanını IPv4 redaction kapsamından korumak veya yapısal alanları redakte ederken firmware sürümünü bozmamak.

---

### 3. Windows SDP sorgusu soğuk başlatmada 4 sn timeout'a takılıp `fd2d`'yi atlıyor

- **Konum:** `infrastructure/bluetooth/link/sdp.py:30-137`, `infrastructure/bluetooth/link/connection.py:148`
- **Sorun:** Windows'ta `SERVICE_UUIDS` içindeki her bir UUID için ayrı bir `powershell.exe` süreci başlatılıyor ve `Add-Type` ile C# kodu derleniyor (`csc.exe`). Her sorguya `budget(4)` ile **4 saniye** ayrılıyor. İlk çağrıda (`0000fd2d-0000-1000-8000-00805f9b34fb`) PowerShell + C# derlemesi 4 saniyeyi aştığında `TimeoutError: SDP lookup timed out` oluşuyor.
- **Kanıt:** `REDMI Buds 8 Pro` (4x), `Redmi Buds 6 Play`, `Redmi Buds 6 Lite` ve `REDMI Buds 8 Lite` raporlarında `0000fd2d` timeout'a düşmüş. `REDMI Buds 8 Pro` bu yüzden `fd2d`'yi atlayıp standart SPP (`00001101`, kanal 17) servisine bağlanmış; cihaz `type=3` paketi gönderince `RawAuthSession` `AuthError: Unexpected raw auth message or stage` ile başarısız olmuş.
- **Önerilen düzeltme:** Windows SDP sorgusunu her UUID için ayrı `powershell.exe` + `Add-Type` başlatmak yerine tek çağrıda veya derleme gerektirmeyen bir yöntemle çözmek ve ilk çağrı zaman aşımı bütçesini buna göre ayarlamak.

---

### 4. Linux SDP XML ayrıştırması ilgisiz bir kayıtta hata alırsa tüm aramayı iptal ediyor

- **Konum:** `infrastructure/bluetooth/link/sdp.py:222-249`
- **Sorun:** `00001101-0000-1000-8000-008584d01810` gibi 128-bit vendor UUID aramalarında `sdptool browse --xml` cihazdaki *tüm* SDP kayıtlarını döndürüyor. `_linux_record_channel()` döngüsünde ilgisiz başka bir kayıtta beklenmeyen XML/attribute/UUID formatı çıkarsa `except` bloğu o kaydı atlamak yerine `OSError("Invalid Linux SDP service record")` fırlatıp tüm aramayı kesiyor.
- **Kanıt:** Linux `Xiaomi Buds 5` raporlarında `00001101-0000-1000-8000-008584d01810` araması `OSError: Invalid Linux SDP service record` ile düşmüş.
- **Önerilen düzeltme:** Eşleşmeyen veya bozuk bir kaydı tüm browse çıktısını iptal etmek yerine atlamak (yalnızca hedeflenen UUID'ye ait kayıttaki geçersiz RFCOMM tanımlayıcılarında hata vermek).

---

### 5. Linux'ta `socket.AF_BLUETOOTH` olmayan Python derlemelerinde yakalanmayan `AttributeError`

- **Konum:** `infrastructure/bluetooth/link/sdp.py:202-203`
- **Sorun:** `create_rfcomm_socket()` doğrudan `socket.AF_BLUETOOTH` ve `socket.BTPROTO_RFCOMM` erişiyor. `libbluetooth` başlıkları olmadan derlenmiş Python ortamlarında (`pyenv`, `uv`, `conda` vb.) yakalanmayan `AttributeError: module 'socket' has no attribute 'AF_BLUETOOTH'` fırlıyor.
- **Kanıt:** Linux `REDMI Buds 8 Active` raporlarında 3 kez görüldü.
- **Önerilen düzeltme:** `hasattr(socket, "AF_BLUETOOTH")` ve `hasattr(socket, "BTPROTO_RFCOMM")` kontrolü ekleyip eksikse açıklayıcı bir `ConnectionError` / `OSError` fırlatmak.

---

### 6. Normal kulaklık kopmaları `bluetooth_receive` hatası olarak raporlanıyor

- **Konum:** `infrastructure/bluetooth/link/session.py:305-311`
- **Sorun:** Kulaklık kutuya konduğunda veya kapatıldığında RFCOMM soketi hemen `Received zero bytes from RFCOMM socket`, `Errno 103`, `Errno 104` veya `WinError 10053` ile kapanıyor. Ancak BlueZ/Windows o anda birkaç saniye daha `Connected: yes` raporlayabildiği için `_peer_is_disconnected()` `False` dönüyor ve normal bağlantı kopması otomatik hata raporu olarak gönderiliyor.
- **Kanıt:**
  - `REDMI Buds 8 Active` (Linux): `00:10:12`'de `receive` abort (`state: connected`) → 10 sn sonra `00:10:22`'de `state: disconnected`.
  - `Redmi Buds 6 Play` (Windows): 19x `Received zero bytes from RFCOMM socket`.
  - `Redmi Buds 5` (Linux): 8x `Errno 104`, 4x `Errno 103`.
- **Önerilen düzeltme:** Beklenen kopma hatalarında (`Received zero bytes`, `ConnectionResetError`, `ConnectionAbortedError`) rapor göndermeden önce kısa bir doğrulama gecikmesi eklemek veya bu normal transport kopmalarını otomatik hata raporlamasından hariç tutmak.

---

## Güncel Kodda Zaten Çözülmüş / Aksiyon Gerektirmeyen Kayıtlar

- **`No connected earbuds found in the catalog` (77+ kayıt):** Güncel `infrastructure/bluetooth/link/session.py:152-156` artık cihaz bulunamadığında otomatik hata raporu göndermiyor.
- **`profile_fallback` / `WinError 10060` (`Redmi Buds 6 Play`):** Güncel `infrastructure/bluetooth/link/connection.py` içinde `profile_fallback` kaldırılmış; yalnızca dinamik SDP UUID çözümü kullanılıyor.
- **`Darwin 24.6.0` (27 kayıt):** macOS deneme dalından gelen raporlar (`timed out opening macOS RFCOMM channel`, `Need 3 arguments, got 2`, `'super' object has no attribute 'init'`). Bu repoda yalnızca Windows ve Linux destekleniyor.
- **`v0.2.0` UI `WrapParentData` hatası (1 kayıt) ve `startup_test` kayıtları (4 kayıt):** Eski sürüm ve manuel test raporları. Mevcut UI kodunda `wrap=True` içinde `expand=True` kullanımı bulunmuyor.
- **`WinError 6: Handle non valido` (`Redmi Buds 6 Pro`, 1 kayıt):** `BluetoothDiscovery.connection_state()` içinde zaten yakalanıp güvenli şekilde `state: "unknown"` olarak döndürülüyor, çökme yaratmıyor.
