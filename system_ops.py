"""
JARWIS — System Operations
RAM, Temp, Network ve Firewall modüllerini sarar.
"""

import os
import sys
import json


def _try_import():
    """Load the standalone Jarwis core bundled with this project."""
    try:
        from jarwis_core import (
            BandwidthPrioritizer,
            DPIFirewall,
            LeakPreventer,
            RAMManager,
            TempCleaner,
            WifiOptimizer,
        )
        return RAMManager(), TempCleaner(), BandwidthPrioritizer(), WifiOptimizer(), LeakPreventer(), DPIFirewall()
    except Exception as e:
        print(f"[SysOps] Modüller yüklenemedi: {e}")
        return None, None, None, None, None, None


class SystemOps:
    def __init__(self):
        self.ram, self.temp, self.bw, self.wifi, self.leak, self.fw = _try_import()
        self.available = self.ram is not None
        if self.available:
            try:
                self.ram.start()
                self.fw.start()
            except Exception:
                pass

    # ── Telemetry ────────────────────────────────────────────
    def get_telemetry(self) -> dict:
        try:
            import psutil
            mem  = psutil.virtual_memory()
            disk_path = (
                os.environ.get("SystemDrive", "C:") + "\\"
                if sys.platform == "win32"
                else (os.path.expanduser("~") or "/")
            )
            disk = psutil.disk_usage(disk_path)
            return {
                "ram_percent":    round(mem.percent, 1),
                "ram_avail_gb":   round(mem.available / (1024**3), 1),
                "disk_percent":   round(disk.percent, 1),
                "disk_free_gb":   round(disk.free / (1024**3), 1),
                "temp_mb":        self.temp.get_temp_size() if self.temp else 0,
                "wifi_signal":    self.wifi.get_signal_strength() if self.wifi else 0,
                "blocked_ips":    self.fw.get_status().get("blocked_ips", 0) if self.fw else 0,
                "active_conns":   self.fw.get_status().get("connections_tracked", 0) if self.fw else 0,
            }
        except Exception as e:
            return {"error": str(e)}

    # ── Command Dispatch ─────────────────────────────────────
    def execute(self, command: dict) -> str:
        """jarwis_command dict alır, çalıştırır, sonuç mesajı döner."""
        module = command.get("module", "")
        action = command.get("action", "")
        params = command.get("params", {})

        try:
            if module == "ram":
                return self._ram(action)
            elif module == "temp":
                return self._temp(action)
            elif module == "network":
                return self._network(action)
            elif module == "firewall":
                return self._firewall(action, params)
            else:
                return f"Bilinmeyen modül: {module}"
        except Exception as e:
            return f"Hata: {e}"

    def _ram(self, action):
        if not self.ram:
            return "RAM modülü yüklenemedi."
        if action == "force_clean":
            ok = self.ram.force_clean()
            return "✅ RAM force clean tamamlandı!" if ok else "⚠️ RAM temizleme başarısız."
        if action == "clean_standby":
            ok = self.ram.clean_standby()
            return "✅ Standby bellek temizlendi!" if ok else "⚠️ Standby temizleme başarısız."
        return f"Bilinmeyen RAM aksiyonu: {action}"

    def _temp(self, action):
        if not self.temp:
            return "Temp modülü yüklenemedi."
        if action == "clean_all":
            mb = self.temp.clean_all()
            return f"✅ {mb} MB temp dosyası temizlendi!"
        return f"Bilinmeyen Temp aksiyonu: {action}"

    def _network(self, action):
        if action == "apply_qos":
            if not self.bw:
                return "Bandwidth modülü yüklenemedi."
            ok = self.bw.apply()
            return "✅ QoS öncelikleri uygulandı! Oyunlar hızlandı." if ok else "⚠️ QoS başarısız."
        if action == "remove_qos":
            if not self.bw:
                return "Bandwidth modülü yüklenemedi."
            ok = self.bw.remove()
            return "✅ QoS kuralları kaldırıldı." if ok else "⚠️ Kaldırma başarısız."
        if action == "enable_killswitch":
            if not self.leak:
                return "Leak preventer modülü yüklenemedi."
            ok = self.leak.enable_kill_switch()
            return "✅ VPN Kill Switch aktif! Tüm çıkış trafiği kesildi." if ok else "⚠️ Kill switch başarısız."
        if action == "disable_killswitch":
            if not self.leak:
                return "Leak preventer modülü yüklenemedi."
            ok = self.leak.disable_kill_switch()
            return "✅ Kill Switch devre dışı. Normal trafik açıldı." if ok else "⚠️ Devre dışı bırakma başarısız."
        return f"Bilinmeyen Network aksiyonu: {action}"

    def _firewall(self, action, params):
        if not self.fw:
            return "Firewall modülü yüklenemedi."
        ip = params.get("ip", "")
        if action == "block_ip":
            if not ip:
                return "IP adresi gerekli."
            self.fw._block_ip(ip)
            return f"🛡️ {ip} adresi engellendi!"
        if action == "unblock_ip":
            if not ip:
                return "IP adresi gerekli."
            self.fw.unblock_ip(ip)
            return f"✅ {ip} engeli kaldırıldı."
        return f"Bilinmeyen Firewall aksiyonu: {action}"
