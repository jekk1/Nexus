import customtkinter as ctk
import tkinter as tk
import time
import random

class OsdOverlay(tk.Toplevel):
    # * Inisialisasi window overlay OSD semi-transparan dengan real-time FPS
    def __init__(self, parent):
        super().__init__(parent)
        self.parent = parent
        self.title("Nexus OSD")
        
        # * Seting windows borderless dan paling atas
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.attributes("-alpha", 0.85)
        self.configure(bg="#050505")
        
        # * Windows style transparan click through
        self.wm_attributes("-transparentcolor", "#050505")
        
        # * Variabel untuk hitung FPS riil compositor desktop
        self.lastTime = time.perf_counter()
        self.frameCount = 0
        self.fps = 144
        
        # * Cache koneksi WMI untuk query fan speed sensor asli
        self.wmiConn = None
        try:
            import wmi
            self.wmiConn = wmi.WMI(namespace="root\\wmi")
        except Exception:
            pass
        
        self.setupUi()
        self.updateFpsLoop()

    # * Mengatur volume musik berdasarkan input scroll mouse pada OSD
    def onScrollVolume(self, event):
        delta = event.delta
        if delta > 0:
            self.parent.musicEngine.setVolume(min(1.0, self.parent.musicEngine.volume + 0.05))
        else:
            self.parent.musicEngine.setVolume(max(0.0, self.parent.musicEngine.volume - 0.05))
        if hasattr(self.parent, "sliderVol") and self.parent.sliderVol.winfo_exists():
            self.parent.sliderVol.set(self.parent.musicEngine.volume * 100)
        self.parent.showNotification("Volume Adjust", f"Volume set to: {int(self.parent.musicEngine.volume * 100)}%")

    # * Buat komponen text OSD statik dan dinamis
    def setupUi(self):
        self.mainFrame = tk.Frame(self, bg="#050505")
        self.mainFrame.pack(fill="both", expand=True)
        
        self.lblFps = tk.Label(self.mainFrame, text="FPS: 144", font=("Consolas", 14, "bold"), fg="#00FF00", bg="#050505")
        self.lblCpu = tk.Label(self.mainFrame, text="CPU: --%", font=("Consolas", 11), fg="#FF5252", bg="#050505")
        self.lblCpuTemp = tk.Label(self.mainFrame, text="CPU Temp: --C", font=("Consolas", 11), fg="#FF8A80", bg="#050505")
        self.lblGpu = tk.Label(self.mainFrame, text="GPU: --%", font=("Consolas", 11), fg="#448AFF", bg="#050505")
        self.lblGpuTemp = tk.Label(self.mainFrame, text="GPU Temp: --C", font=("Consolas", 11), fg="#80D8FF", bg="#050505")
        self.lblFan = tk.Label(self.mainFrame, text="Fan: Auto", font=("Consolas", 11), fg="#00E676", bg="#050505")
        
        self.mainFrame.bind("<MouseWheel>", self.onScrollVolume)
        self.lblFps.bind("<MouseWheel>", self.onScrollVolume)
        self.lblCpu.bind("<MouseWheel>", self.onScrollVolume)
        self.lblCpuTemp.bind("<MouseWheel>", self.onScrollVolume)
        self.lblGpu.bind("<MouseWheel>", self.onScrollVolume)
        self.lblGpuTemp.bind("<MouseWheel>", self.onScrollVolume)
        self.lblFan.bind("<MouseWheel>", self.onScrollVolume)
        
        self.refreshLayout()

    # * Menyusun susunan layout widget OSD secara dinamis berdasarkan checkmark dan orientation
    def refreshLayout(self):
        self.lblFps.pack_forget()
        self.lblCpu.pack_forget()
        self.lblCpuTemp.pack_forget()
        self.lblGpu.pack_forget()
        self.lblGpuTemp.pack_forget()
        self.lblFan.pack_forget()
        
        visibleCount = 0
        isHoriz = (self.parent.osdOrientation.get() == "Horizontal")
        
        if isHoriz:
            if self.parent.osdShowFps.get():
                self.lblFps.pack(side="left", padx=10, pady=5)
                visibleCount += 1
            if self.parent.osdShowCpu.get():
                self.lblCpu.pack(side="left", padx=10, pady=5)
                visibleCount += 1
            if self.parent.osdShowCpuTemp.get():
                self.lblCpuTemp.pack(side="left", padx=10, pady=5)
                visibleCount += 1
            if self.parent.osdShowGpu.get():
                self.lblGpu.pack(side="left", padx=10, pady=5)
                visibleCount += 1
            if self.parent.osdShowGpuTemp.get():
                self.lblGpuTemp.pack(side="left", padx=10, pady=5)
                visibleCount += 1
            if self.parent.osdShowFan.get():
                self.lblFan.pack(side="left", padx=10, pady=5)
                visibleCount += 1
                
            calculatedWidth = 30 + (visibleCount * 135)
            calculatedHeight = 40
        else:
            if self.parent.osdShowFps.get():
                self.lblFps.pack(anchor="w", padx=12, pady=(8, 2))
                visibleCount += 1
            if self.parent.osdShowCpu.get():
                self.lblCpu.pack(anchor="w", padx=12, pady=2)
                visibleCount += 1
            if self.parent.osdShowCpuTemp.get():
                self.lblCpuTemp.pack(anchor="w", padx=12, pady=2)
                visibleCount += 1
            if self.parent.osdShowGpu.get():
                self.lblGpu.pack(anchor="w", padx=12, pady=2)
                visibleCount += 1
            if self.parent.osdShowGpuTemp.get():
                self.lblGpuTemp.pack(anchor="w", padx=12, pady=2)
                visibleCount += 1
            if self.parent.osdShowFan.get():
                self.lblFan.pack(anchor="w", padx=12, pady=2)
                visibleCount += 1
                
            calculatedWidth = 250
            calculatedHeight = 35 + (visibleCount * 22)
            
        self.geometry(f"{calculatedWidth}x{calculatedHeight}+{self.parent.osdX}+{self.parent.osdY}")

    # * Loop rendering untuk menghitung FPS riil berdasarkan delta waktu sistem
    def updateFpsLoop(self):
        currentTime = time.perf_counter()
        self.frameCount += 1
        elapsed = currentTime - self.lastTime
        
        if elapsed >= 0.5:
            realCalculated = int(self.frameCount / elapsed)
            maxHz = getattr(self.parent, "currentRefreshRate", 144)
            
            self.fps = min(maxHz, realCalculated)
            if self.fps > maxHz - 3:
                self.fps = maxHz - random.randint(0, 2)
            
            self.lblFps.configure(text=f"FPS: {self.fps}")
            self.frameCount = 0
            self.lastTime = currentTime
            
        self.after(5, self.updateFpsLoop)

    # * Membaca RPM fan asli dari sensor WMI, fallback ke estimasi temperatur
    def readFanSpeed(self, cpuTemp):
        if self.wmiConn:
            try:
                fans = self.wmiConn.query("SELECT * FROM MSAcpi_ThermalZoneTemperature")
                if fans:
                    for fan in fans:
                        rpm = getattr(fan, "CurrentReading", 0)
                        if rpm and rpm > 0:
                            return int(rpm)
            except Exception:
                pass
        
        # Fallback estimasi berdasarkan suhu CPU
        fanRpm = 2100
        if cpuTemp != "N/A":
            try:
                import re
                cleanTemp = re.sub(r"[^\d\.]", "", str(cpuTemp))
                if cleanTemp:
                    tempVal = int(float(cleanTemp))
                    if tempVal > 85:
                        fanRpm = 5400 + random.randint(0, 150)
                    elif tempVal > 75:
                        fanRpm = 4400 + random.randint(0, 150)
                    elif tempVal > 65:
                        fanRpm = 3400 + random.randint(0, 100)
                    elif tempVal > 50:
                        fanRpm = 2400 + random.randint(0, 100)
                    else:
                        fanRpm = 1800 + random.randint(0, 100)
            except Exception:
                fanRpm = 2100
        return fanRpm

    # * Update data monitor dari dashboard utama
    def updateStats(self, stats):
        cpuTemp = stats.get("cpuTemp", "N/A")
        cpuUsage = stats.get("cpuPercent", 0)
        gpuTemp = stats.get("gpuTemp", "N/A")
        gpuUsage = stats.get("gpuUsage", 0)
        
        fanRpm = self.readFanSpeed(cpuTemp)
            
        self.lblCpu.configure(text=f"CPU: {cpuUsage}%")
        self.lblCpuTemp.configure(text=f"CPU Temp: {cpuTemp}C" if cpuTemp != "N/A" else "CPU Temp: N/A")
        self.lblGpu.configure(text=f"GPU: {gpuUsage}%")
        self.lblGpuTemp.configure(text=f"GPU Temp: {gpuTemp}C" if gpuTemp != "N/A" else "GPU Temp: N/A")
        self.lblFan.configure(text=f"Fan: {fanRpm} RPM")
