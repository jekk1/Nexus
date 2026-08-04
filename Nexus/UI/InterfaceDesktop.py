# pyrefly: ignore [missing-import]
import customtkinter as ctk
import tkinter as tk
from tkinter import filedialog
import os
import math
import hashlib
import win32api
import win32con
import io
import threading
import multiprocessing
import pygame
import random
import time
import numpy as np
# pyrefly: ignore [missing-import]
from PIL import Image, ImageTk
from Nexus.Core.SystemMonitor import SystemMonitor
from Nexus.Core.MusicEngine import MusicEngine
from Nexus.UI.OsdOverlay import OsdOverlay
# * Video decoding process (runs in separate process for true parallelism)
# Import from separate file to avoid tkinter pickling issues
from Nexus.Utils.video_decode_process import decode_video_process

def getAppBaseDir():
    import sys
    if getattr(sys, 'frozen', False):
        baseDir = os.path.dirname(sys.executable)
        if os.path.basename(baseDir).lower() == "dist":
            baseDir = os.path.dirname(baseDir)
        return baseDir
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

class NexusToast(tk.Toplevel):
    # * Window notifikasi kustom borderless dengan efek sliding transisi kiri/kanan
    def __init__(self, parent, title, message, targetX, targetY, width=300, height=65, borderColor="#00E676", duration=3000, slideSide="Left", opacity=0.90, coverData=None):
        # Create as independent window without parent to survive minimize
        super().__init__()
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.attributes("-alpha", opacity)
        self.configure(bg="#010101")
        self.wm_attributes("-transparentcolor", "#010101")
        
        # Store parent reference only for cleanup, not for window hierarchy
        self.parentRef = parent
        
        # Flag to track if toast was naturally expired
        self.naturallyExpired = False
        
        # Hitung tinggi box disesuaikan dengan settingan user sepenuhnya
        lines = len(message) // 35 + 1
        calculatedHeight = max(height, 75) if coverData else height
        
        self.frame = ctk.CTkFrame(self, fg_color="#0A0A0A", border_width=1, border_color=borderColor, corner_radius=8)
        self.frame.pack(fill="both", expand=True)
        
        if coverData:
            self.contentFrame = ctk.CTkFrame(self.frame, fg_color="transparent")
            self.contentFrame.pack(fill="both", expand=True, padx=10, pady=5)
            
            # Use place for precise positioning to prevent stretching
            try:
                pilImg = Image.open(io.BytesIO(coverData)).resize((45, 45), Image.LANCZOS)
                ctkImg = ctk.CTkImage(pilImg, size=(45, 45))
                self.lblCover = ctk.CTkLabel(self.contentFrame, image=ctkImg, text="", width=45, height=45)
                self.lblCover.image = ctkImg
                self.lblCover.place(x=10, y=10, width=45, height=45)
            except Exception:
                self.lblCover = ctk.CTkLabel(self.contentFrame, text="📀", font=("Roboto", 20), width=45, height=45)
                self.lblCover.place(x=10, y=10, width=45, height=45)
            
            self.textFrame = ctk.CTkFrame(self.contentFrame, fg_color="transparent")
            self.textFrame.pack(side="left", fill="both", expand=True, padx=(65, 0))
            
            self.lblTitle = ctk.CTkLabel(self.textFrame, text=title, font=("Roboto", 11, "bold"), text_color=borderColor, anchor="w")
            self.lblTitle.pack(fill="x", pady=(2, 0))
            
            self.lblMsg = ctk.CTkLabel(self.textFrame, text=message, font=("Roboto", 10), text_color="white", anchor="w", justify="left", wraplength=width - 85)
            self.lblMsg.pack(fill="x", pady=0)
        else:
            self.lblTitle = ctk.CTkLabel(self.frame, text=title, font=("Roboto", 12, "bold"), text_color=borderColor, anchor="w")
            self.lblTitle.pack(fill="x", padx=15, pady=(10, 2))
            
            self.lblMsg = ctk.CTkLabel(self.frame, text=message, font=("Roboto", 11), text_color="white", anchor="w", justify="left", wraplength=width - 30)
            self.lblMsg.pack(fill="x", padx=15, pady=(0, 10))
        
        self.targetX = targetX
        self.targetY = targetY
        self.width = width
        self.height = calculatedHeight
        self.duration = duration
        self.slideSide = slideSide
        self.screenWidth = self.winfo_screenwidth()
        
        self.geometry(f"{self.width}x{self.height}")
        
        if self.slideSide == "Left":
            self.currentX = -self.width
        else:
            self.currentX = self.screenWidth
            
        self.geometry(f"+{self.currentX}+{self.targetY}")
        self.slideIn()
        
    # * Animasi geser masuk dari sisi kiri atau kanan monitor
    def slideIn(self):
        if self.slideSide == "Left":
            if self.currentX < self.targetX:
                self.currentX += 25
                self.geometry(f"+{self.currentX}+{self.targetY}")
                self.after(10, self.slideIn)
            else:
                self.geometry(f"+{self.targetX}+{self.targetY}")
                self.after(self.duration, self.slideOut)
        else:
            if self.currentX > self.targetX:
                self.currentX -= 25
                self.geometry(f"+{self.currentX}+{self.targetY}")
                self.after(10, self.slideIn)
            else:
                self.geometry(f"+{self.targetX}+{self.targetY}")
                self.after(self.duration, self.slideOut)
            
    # * Animasi geser keluar kembali ke luar monitor
    def slideOut(self):
        # Don't clear _lastToastInfo - allow parent to recreate if needed
        if self.slideSide == "Left":
            if self.currentX > -self.width:
                self.currentX -= 25
                self.geometry(f"+{self.currentX}+{self.targetY}")
                self.after(10, self.slideOut)
            else:
                self.destroy()
        else:
            if self.currentX < self.screenWidth:
                self.currentX += 25
                self.geometry(f"+{self.currentX}+{self.targetY}")
                self.after(10, self.slideOut)
            else:
                self.destroy()

class NexusLyricOverlay(tk.Toplevel):
    # * Overlay lirik & progress bar yang selalu menyala (always-on-top) presisi tinggi
    def __init__(self, parent):
        super().__init__(parent)
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.attributes("-alpha", parent.toastOpacity.get())
        self.configure(bg="#010101")
        self.wm_attributes("-transparentcolor", "#010101")
        
        self.parent = parent
        
        self.frame = ctk.CTkFrame(self, fg_color="#0A0A0A", border_width=1, border_color=parent.toastBorderColor, corner_radius=8)
        self.frame.pack(fill="both", expand=True)
        
        # Header Frame to hold Title and Mini Cover Art horizontally
        self.headerFrame = ctk.CTkFrame(self.frame, fg_color="transparent")
        self.headerFrame.pack(fill="x", padx=15, pady=(6, 0))
        
        self.lblTitle = ctk.CTkLabel(self.headerFrame, text="No Song Playing", font=("Roboto", 10, "bold"), text_color=parent.toastBorderColor, anchor="w")
        self.lblTitle.pack(side="left", fill="x", expand=True)
        
        self.lblMiniCover = ctk.CTkLabel(self.headerFrame, text="", width=32, height=32)
        self.lblMiniCover.bind("<Button-1>", self.onCoverClick)
        self.lblMiniCover.bind("<Enter>", lambda e: self.setClickThrough(False))
        self.lblMiniCover.bind("<Leave>", lambda e: self.setClickThrough(True) if self.parent.clickThroughMode.get() else None)
        
        # Lyrics Container with fixed height to allow vertical sliding overlay
        self.lyricsClipFrame = ctk.CTkFrame(self.frame, fg_color="transparent", height=75)
        self.lyricsClipFrame.pack(fill="x", padx=15, pady=2)
        self.lyricsClipFrame.pack_propagate(False)
        
        # Previous Lyric line
        self.lblPrevLyric = ctk.CTkLabel(self.lyricsClipFrame, text="", font=("Roboto", 8, "normal"), text_color="#555555", anchor="w", justify="left")
        self.lblPrevLyric.place(x=10, y=2, relwidth=0.85)
        
        # Current Highlighted Lyric line
        self.lblCurrLyric = ctk.CTkLabel(self.lyricsClipFrame, text="Lirik sedang dimuat...", font=("Roboto", 10, "bold"), text_color="white", anchor="w", justify="left")
        self.lblCurrLyric.place(x=10, y=20, relwidth=0.85)
        self.lblCurrLyric.lift()  # always above prev/next lyric labels

        # Canvas untuk marquee pixel-smooth scroll (Spotify-style)
        import tkinter as tk
        self.marqueeCanvas = tk.Canvas(self.lyricsClipFrame, bg="#0A0A0A", height=28, highlightthickness=0)
        self.marqueeCanvas.place(x=10, y=20, relwidth=0.85)
        self.marqueeCanvas.place_forget()  # hidden by default
        self.marqueeTextId = None
        
        # Next Lyric line
        self.lblNextLyric = ctk.CTkLabel(self.lyricsClipFrame, text="", font=("Roboto", 8, "normal"), text_color="#555555", anchor="w", justify="left")
        self.lblNextLyric.place(x=10, y=42, relwidth=0.85)
        
        self.currentActiveIndex = -1
        self.animating = False
        self.active_jobs = []
        self._marqueeText = ""
        self._marqueePos = 0
        self._marqueeJob = None
        
        # Control Buttons Frame
        self.btnFrame = ctk.CTkFrame(self.frame, fg_color="transparent")
        self.btnFrame.pack(fill="x", padx=15, pady=(2, 4))
        
        self.btnPrev = ctk.CTkButton(self.btnFrame, text="⏮", width=30, height=22, fg_color="#1C1C1C", hover_color="#2C2C2C", font=("Roboto", 11, "bold"), text_color="white", command=self.onPrevClick)
        self.btnPrev.pack(side="left", expand=True, padx=2)
        self.btnPrev.bind("<Enter>", lambda e: self.setClickThrough(False))
        self.btnPrev.bind("<Leave>", lambda e: self.setClickThrough(True) if self.parent.clickThroughMode.get() else None)
        
        self.btnPlayPause = ctk.CTkButton(self.btnFrame, text="⏸", width=30, height=22, fg_color="#00E676", text_color="#0A0A0A", hover_color="#00C853", font=("Roboto", 11, "bold"), command=self.onPlayPauseClick)
        self.btnPlayPause.pack(side="left", expand=True, padx=2)
        self.btnPlayPause.bind("<Enter>", lambda e: self.setClickThrough(False))
        self.btnPlayPause.bind("<Leave>", lambda e: self.setClickThrough(True) if self.parent.clickThroughMode.get() else None)
        
        self.btnNext = ctk.CTkButton(self.btnFrame, text="⏭", width=30, height=22, fg_color="#1C1C1C", hover_color="#2C2C2C", font=("Roboto", 11, "bold"), text_color="white", command=self.onNextClick)
        self.btnNext.pack(side="left", expand=True, padx=2)
        self.btnNext.bind("<Enter>", lambda e: self.setClickThrough(False))
        self.btnNext.bind("<Leave>", lambda e: self.setClickThrough(True) if self.parent.clickThroughMode.get() else None)

        # * Tombol minimize untuk memperkecil overlay lirik UI
        self.btnMinimize = ctk.CTkButton(self.btnFrame, text="—", width=30, height=22, fg_color="#444444", hover_color="#555555", font=("Roboto", 11, "bold"), text_color="white", command=self.toggleLyricMinimize)
        self.btnMinimize.pack(side="left", expand=True, padx=2)
        self.btnMinimize.bind("<Enter>", lambda e: self.setClickThrough(False))
        self.btnMinimize.bind("<Leave>", lambda e: self.setClickThrough(True) if self.parent.clickThroughMode.get() else None)
        
        # Clean progress bar with seek capability
        self.parent = parent  # reference to main window for seeking
        self.musicEngine = parent.musicEngine
        self.progressBar = ctk.CTkProgressBar(self.frame, progress_color=parent.toastBorderColor, fg_color="#2C2C2C", height=3)
        self.progressBar.pack(fill="x", padx=15, pady=(0, 5))
        self.progressBar.set(0)
        self.progressBar.bind("<Button-1>", self._onToastSeek)
        self.progressBar.bind("<B1-Motion>", self._onToastSeek)

    # * Handle click/drag on toast progress bar to seek playback position
    def _onToastSeek(self, event):
        """Seek music based on mouse click position on toast progress bar.
        Event.x provides the x-coordinate relative to the widget."""
        track = self.musicEngine.getCurrentTrack()
        if not track or not track.get("duration"):
            return
        duration = track["duration"]
        widget = event.widget
        try:
            width = widget.winfo_width()
            if width <= 0:
                return
            fraction = max(0.0, min(1.0, event.x / width))
            new_sec = fraction * duration
            self.musicEngine.seek(new_sec)
            self.progressBar.set(fraction)
            self.lblTimeCurrentFooter.configure(text=self.musicEngine.formatTime(new_sec))
        except Exception:
            pass
        
        self.frame.bind("<MouseWheel>", self.setVolumeScroll)
        self.lblTitle.bind("<MouseWheel>", self.setVolumeScroll)
        self.lblPrevLyric.bind("<MouseWheel>", self.setVolumeScroll)
        self.lblCurrLyric.bind("<MouseWheel>", self.setVolumeScroll)
        self.lblNextLyric.bind("<MouseWheel>", self.setVolumeScroll)
        
        # Tinggi overlay lirik ditambah minimum agar button controls tidak terpotong
        overlayHeight = max(130, self.parent.toastHeight + 45)
        self.geometry(f"{self.parent.toastWidth}x{overlayHeight}+{self.parent.toastX}+{self.parent.toastY}")
        
        # Bind keyboard shortcuts locally ketika overlay lirik sedang aktif
        self.bind("<space>", lambda e: self.onPlayPauseClick())
        self.bind("<KeyPress>", self.onLocalKeyPress)

        # Subclassing WndProc to handle WM_APPCOMMAND natively for floating lyrics window
        # DISABLED due to RecursionError - re-enable with proper fix if needed
        # try:
        #     import win32gui
        #     import win32con
        #     
        #     _in_wndproc = False
        #     
        #     def customWndProcOverlay(hwnd, msg, wParam, lParam):
        #         nonlocal _in_wndproc
        #         if _in_wndproc:
        #             return win32gui.CallWindowProc(self.oldWndProcOverlay, hwnd, msg, wParam, lParam)
        #         _in_wndproc = True
        #         try:
        #             if msg == 0x0319:  # WM_APPCOMMAND
        #                 cmd = (lParam >> 16) & ~0xf000
        #                 if cmd == 13:  # APPCOMMAND_MEDIA_PLAY_PAUSE
        #                     self.parent.after(0, self.onPlayPauseClick)
        #                     return 1
        #                 elif cmd == 11:  # APPCOMMAND_MEDIA_NEXTTRACK
        #                     self.parent.after(0, self.onNextClick)
        #                     return 1
        #                 elif cmd == 12:  # APPCOMMAND_MEDIA_PREVTRACK
        #                     self.parent.after(0, self.onPrevClick)
        #                     return 1
        #                 elif cmd == 14:  # APPCOMMAND_MEDIA_STOP
        #                     self.parent.after(0, lambda: self.parent.musicEngine.stop())
        #                     return 1
        #             return win32gui.CallWindowProc(self.oldWndProcOverlay, hwnd, msg, wParam, lParam)
        #         finally:
        #             _in_wndproc = False
        #     
        #     hwnd = self.winfo_id()
        #     self.oldWndProcOverlay = win32gui.SetWindowLong(hwnd, win32con.GWL_WNDPROC, customWndProcOverlay)
        # except Exception:
        #     pass

        # Force window visibility, lifting, and topmost mapping on Windows
        self.deiconify()
        self.lift()
        self.attributes("-topmost", True)
        self.update_idletasks()
        
    def onPrevClick(self):
        self.parent.musicEngine.prev()
        self.parent.btnPlay.configure(text="⏸")
        
    def onPlayPauseClick(self):
        self.parent.musicEngine.togglePause()
        if self.parent.musicEngine.isPaused or not self.parent.musicEngine.isPlaying:
            self.parent.btnPlay.configure(text="▶")
            self.btnPlayPause.configure(text="▶")
        else:
            self.parent.btnPlay.configure(text="⏸")
            self.btnPlayPause.configure(text="⏸")
        
    def onNextClick(self):
        self.parent.musicEngine.next()
        self.parent.btnPlay.configure(text="⏸")
        
    # * Menangani input shortcut keyboard lokal ketika overlay lirik sedang aktif
    def onLocalKeyPress(self, event):
        # Simple cooldown to avoid rapid repeated key handling causing UI lag
        if getattr(self, "_overlayKeyCooldown", False):
            return
        self._overlayKeyCooldown = True
        self.after(100, lambda: setattr(self, "_overlayKeyCooldown", False))
        keycode = event.keycode
        # 179 = Play/Pause, 176 = Next, 177 = Prev, 178 = Stop
        if keycode == 179:
            self.onPlayPauseClick()
        elif keycode == 176:
            self.onNextClick()
        elif keycode == 177:
            self.onPrevClick()
        elif keycode == 178:
            self.parent.musicEngine.stop()
        elif keycode == 37:  # Left Arrow
            self.onPrevClick()
        elif keycode == 39:  # Right Arrow
            self.onNextClick()
        elif keycode == 38:  # Up Arrow
            newVol = min(1.0, self.parent.musicEngine.volume + 0.05)
            self.parent.musicEngine.setVolume(newVol)
            if hasattr(self.parent, "sliderVol") and self.parent.sliderVol.winfo_exists():
                self.parent.sliderVol.set(newVol * 100)
            self.parent.showNotification("Volume Up", f"Volume set to: {int(newVol * 100)}%")
        elif keycode == 40:  # Down Arrow
            newVol = max(0.0, self.parent.musicEngine.volume - 0.05)
            self.parent.musicEngine.setVolume(newVol)
            if hasattr(self.parent, "sliderVol") and self.sliderVol.winfo_exists():
                self.parent.sliderVol.set(newVol * 100)
            self.parent.showNotification("Volume Down", f"Volume set to: {int(newVol * 100)}%")

    # * Mengembalikan WNDPROC asli saat overlay lirik dihancurkan
    def destroy(self):
        if hasattr(self, "oldWndProcOverlay") and self.oldWndProcOverlay:
            try:
                import win32gui
                import win32con
                win32gui.SetWindowLong(self.winfo_id(), win32con.GWL_WNDPROC, self.oldWndProcOverlay)
            except Exception:
                pass
        super().destroy()

    # * Memperbarui data state lirik sebelum, sekarang, sesudah, & musik bar secara real-time
    def updateState(self, track, currSec, duration, lyricsList):
        try:
            # Always use current track from music engine to avoid stale data
            currentTrack = self.parent.musicEngine.getCurrentTrack()
            if currentTrack:
                track = currentTrack
                lyricsList = getattr(self.parent, "lyricsList", [])
                duration = track.get("duration", duration)
                currSec = self.parent.musicEngine.getPosition()
            
            if self.parent.musicEngine.isPlaying:
                if self.parent.musicEngine.isPaused:
                    self.btnPlayPause.configure(text="▶")
                else:
                    self.btnPlayPause.configure(text="⏸")
            else:
                self.btnPlayPause.configure(text="▶")
                
            if not track:
                self.lblTitle.configure(text="No Song Playing")
                self.lblMiniCover.pack_forget()
                if not self.parent.lyricOverlayMinimized:
                    self.lblPrevLyric.configure(text="")
                    self.lblCurrLyric.configure(text="")
                    self.lblNextLyric.configure(text="")
                self.progressBar.set(0)
                self._lastTrackPath = None  # Reset track cache
                return
                
            self.lblTitle.configure(text=f"{track['title']} - {track['artist']} ({MusicEngine.formatTime(currSec)})")
            
            # Cache cover art - only reload when track changes
            currentPath = track.get("path", "")
            if not hasattr(self, '_lastTrackPath'):
                self._lastTrackPath = None
            trackChanged = (currentPath != self._lastTrackPath)
            if trackChanged:
                self._lastTrackPath = currentPath
                coverData = self.parent.musicEngine.getCoverArt(track["path"])
                if coverData:
                    try:
                        coverSize = 64 if self.parent.lyricOverlayMinimized else 32
                        pilImg = Image.open(io.BytesIO(coverData)).resize((coverSize, coverSize), Image.LANCZOS)
                        ctkImg = ctk.CTkImage(pilImg, size=(coverSize, coverSize))
                        self.lblMiniCover.configure(image=ctkImg, text="", width=coverSize, height=coverSize)
                        self.lblMiniCover.image = ctkImg  # Mencegah garbage collection
                        if self.parent.lyricOverlayMinimized:
                            self.lblMiniCover.pack(expand=True)
                        else:
                            self.lblMiniCover.pack(side="right", padx=(5, 12), pady=(2, 0))
                    except Exception:
                        self.lblMiniCover.pack_forget()
                else:
                    self.lblMiniCover.pack_forget()
                
            if duration > 0:
                self.progressBar.set(currSec / duration)
                
            # Direct index search from current time (prevents desync during lag)
            activeIndex = -1
            if lyricsList:
                if currSec < 0:
                    currSec = 0
                for i, line in enumerate(lyricsList):
                    if currSec >= line["time"]:
                        activeIndex = i
                    else:
                        break
                if activeIndex < 0:
                    activeIndex = 0
                if activeIndex >= len(lyricsList):
                    activeIndex = len(lyricsList) - 1

            prevActive = getattr(self, '_lastActiveIndex', -1)
            if activeIndex != prevActive:
                self.cancelRunningAnimations()
                self._lastActiveIndex = activeIndex
                trackChanged = True

            # Calculate lyric duration for dynamic marquee speed
            lyricDuration = 5.0
            if lyricsList and activeIndex >= 0 and activeIndex < len(lyricsList) - 1:
                lyricDuration = lyricsList[activeIndex + 1]["time"] - lyricsList[activeIndex]["time"]
            elif lyricsList and activeIndex < 0 and len(lyricsList) > 0:
                lyricDuration = lyricsList[0]["time"] - currSec if lyricsList[0]["time"] > currSec else 5.0
            self._marqueeDuration = max(2.0, lyricDuration)

            prevText = ""
            currText = "No lyrics - Click 'Scrape Lyrics' to find online"
            nextText = ""
            
            if lyricsList:
                if activeIndex >= 0:
                    currText = lyricsList[activeIndex]["text"]
                    if self.parent.bilingualLyrics.get() and lyricsList[activeIndex].get("trans"):
                        currText += f"\n  {lyricsList[activeIndex]['trans']}"
                    
                    if activeIndex > 0:
                        prevText = lyricsList[activeIndex - 1]["text"]
                        if self.parent.bilingualLyrics.get() and lyricsList[activeIndex - 1].get("trans"):
                            prevText += f"  {lyricsList[activeIndex - 1]['trans']}"
                    if activeIndex < len(lyricsList) - 1:
                        nextText = lyricsList[activeIndex + 1]["text"]
                        if self.parent.bilingualLyrics.get() and lyricsList[activeIndex + 1].get("trans"):
                            nextText += f"  {lyricsList[activeIndex + 1]['trans']}"
                else:
                    currText = lyricsList[0]["text"]
                    if self.parent.bilingualLyrics.get() and lyricsList[0].get("trans"):
                        currText += f"\n  {lyricsList[0]['trans']}"
                    if len(lyricsList) > 1:
                        nextText = lyricsList[1]["text"]
                        if self.parent.bilingualLyrics.get() and lyricsList[1].get("trans"):
                            nextText += f"  {lyricsList[1]['trans']}"
                        
            # Skip update lyric labels dan geometry jika overlay sedang minimized
            if not self.parent.lyricOverlayMinimized:
                isParentIconic = (self.parent.state() == "iconic")
                if activeIndex != self.currentActiveIndex:
                    oldIndex = self.currentActiveIndex
                    self.currentActiveIndex = activeIndex
                    
                    if not isParentIconic and oldIndex != -1 and activeIndex == oldIndex + 1:
                        self.triggerScrollAnimation("up", prevText, currText, nextText)
                    elif not isParentIconic and oldIndex != -1 and activeIndex == oldIndex - 1:
                        self.triggerScrollAnimation("down", prevText, currText, nextText)
                    else:
                        self.updateInstant(prevText, currText, nextText, forceUpdate=True)
                else:
                    if isParentIconic or not self.animating:
                        self.updateInstant(prevText, currText, nextText)
    
                overlayHeight = max(130, self.parent.toastHeight + 45)
                self.geometry(f"{self.parent.toastWidth}x{overlayHeight}+{self.parent.toastX}+{self.parent.toastY}")
            else:
                self.currentActiveIndex = activeIndex
        except Exception as e:
            import traceback
            err_msg = "".join(traceback.format_exception(type(e), e, e.__traceback__))
            print(f"LYRIC OVERLAY ERROR: {err_msg}")
            self.lblTitle.configure(text="Error Updating Overlay")
            self.lblCurrLyric.configure(text=f"ERROR: {e}")

    # * Menghentikan semua thread/job animasi yang sedang berjalan
    def cancelRunningAnimations(self):
        if hasattr(self, "active_jobs"):
            for job in self.active_jobs:
                try:
                    self.after_cancel(job)
                except Exception:
                    pass
            self.active_jobs.clear()
        self.animating = False
        
        if hasattr(self, "lblTempAnim"):
            try:
                self.lblTempAnim.destroy()
            except Exception:
                pass
            delattr(self, "lblTempAnim")

    # * Marquee scroll animation — simple pixel scroll
    def _marqueeLog(self, msg):
        try:
            logPath = os.path.join(os.path.expanduser("~"), "Desktop", "marquee_debug.log")
            with open(logPath, "a", encoding="utf-8") as f:
                f.write(f"{msg}\n")
        except Exception:
            pass
    
    def _startMarquee(self, text):
        self._stopMarquee()
        if len(text) < 55:
            self._marqueeText = ""
            self._marqueeLog(f"SKIP: text too short ({len(text)} chars)")
            return
        self._marqueeText = text
        self._marqueePos = 0.0
        self._needsSpeedCalc = True
        self._marqueePause = 33  # ~1 second pause
        self._marqueeLog(f"START: '{text[:50]}' ({len(text)} chars) duration={getattr(self, '_marqueeDuration', 5.0):.1f}s")
        # Hide label, show canvas on top
        try:
            self.lblCurrLyric.place_forget()
            self.marqueeCanvas.delete("all")
            self.marqueeCanvas.place(x=0, y=25, relwidth=1)
            # Raise canvas above labels (Canvas.lift/tkraise are overridden for canvas items)
            self.marqueeCanvas.tk.call('raise', self.marqueeCanvas._w)
            self.marqueeTextId = self.marqueeCanvas.create_text(
                5, 18, text=text, anchor="w",
                fill="white", font=("Roboto", 10, "bold")
            )
            self._scrollSpeed = 2.0  # default speed until calculated
            self._marqueeLog(f"Canvas OK, textId={self.marqueeTextId}")
            self._marqueeJob = self.after(30, lambda: self._marqueeStep(30))
            self._marqueeLog(f"Job scheduled: {self._marqueeJob}")
        except Exception as e:
            self._marqueeLog(f"ERROR in _startMarquee: {e}")
            try:
                self.lblCurrLyric.place(x=0, y=20, relwidth=1)
            except Exception:
                pass

    def _stopMarquee(self):
        self._marqueeText = ""
        self._marqueePos = 0.0
        self._needsSpeedCalc = False
        if self._marqueeJob:
            try:
                self.after_cancel(self._marqueeJob)
            except Exception:
                pass
            self._marqueeJob = None
        try:
            self.marqueeCanvas.place_forget()
            self.lblCurrLyric.place(x=0, y=20, relwidth=1)
        except Exception:
            pass
        self.marqueeTextId = None

    def _marqueeStep(self, stepMs):
        if not self._marqueeText or not self.winfo_exists():
            return
        try:
            # Calculate speed on first deferred frame (canvas has proper width by then)
            if getattr(self, '_needsSpeedCalc', False) and self._marqueePause < 30:
                self._needsSpeedCalc = False
                self.marqueeCanvas.update_idletasks()
                canvasW = max(100, self.marqueeCanvas.winfo_width())
                bbox = self.marqueeCanvas.bbox(self.marqueeTextId)
                if bbox:
                    textW = bbox[2] - bbox[0]
                    scrollDistance = textW + 30  # full text width + 30px buffer untuk italic
                    duration = getattr(self, '_marqueeDuration', 5.0)
                    scrollTimeMs = max(1000, (duration - 1.0 - 0.5) * 1000)
                    scrollFrames = scrollTimeMs / 30.0
                    speed = scrollDistance / max(1, scrollFrames)
                    self._scrollSpeed = max(0.5, min(speed, 5.0))
                    self._marqueeLog(f"Speed calc: textW={textW} canvasW={canvasW} dist={scrollDistance} dur={duration:.1f}s speed={self._scrollSpeed:.1f}")

            if self._marqueePause > 0:
                self._marqueePause -= 1
                self._marqueeJob = self.after(stepMs, lambda: self._marqueeStep(stepMs))
                return

            # Scroll by calculated speed
            speed = getattr(self, '_scrollSpeed', 1.0)
            self._marqueePos += 1.0  # Fixed 1 pixel per step
            if self.marqueeTextId:
                self.marqueeCanvas.coords(self.marqueeTextId, 5 - self._marqueePos, 18)
                bbox = self.marqueeCanvas.bbox(self.marqueeTextId)
                if bbox and bbox[2] < 0:
                    self._marqueePos = 0.0
                    self._marqueePause = 33
                    self.marqueeCanvas.coords(self.marqueeTextId, 5, 18)

            self._marqueeJob = self.after(stepMs, lambda: self._marqueeStep(stepMs))
        except Exception as e:
            self._marqueeLog(f"ERROR in _marqueeStep: {e}")

    # * Memperbarui teks secara instan tanpa efek transisi
    def updateInstant(self, prevText, currText, nextText, forceUpdate=False):
        # Skip if already processed this lyric index (prevents marquee kill every frame)
        if not forceUpdate and hasattr(self, '_lastInstantIndex') and self._lastInstantIndex == self.currentActiveIndex:
            return
            
        self._lastInstantIndex = self.currentActiveIndex
        self.cancelRunningAnimations()
        self._stopMarquee()
        self.lblPrevLyric.configure(text=prevText, font=("Roboto", 8, "italic"), text_color="#555555")
        self.lblCurrLyric.configure(text=currText, font=("Roboto", 10, "bold"), text_color="white")
        self.lblNextLyric.configure(text=nextText, font=("Roboto", 8, "italic"), text_color="#555555")
        self.lblPrevLyric.place(x=0, y=2, relwidth=1)
        self.lblCurrLyric.place(x=0, y=20, relwidth=1)
        self.lblCurrLyric.lift()  # keep current lyric above prev/next
        self.lblNextLyric.place(x=0, y=42, relwidth=1)
        if len(currText) > 55:
            self._marqueeLog(f"updateInstant calling _startMarquee idx={self.currentActiveIndex}")
            self._startMarquee(currText)
        else:
            self._marqueeLog(f"updateInstant: text short ({len(currText)} chars) idx={self.currentActiveIndex}")

    # * Menjalankan animasi pergeseran (sliding) posisi lirik secara halus
    def triggerScrollAnimation(self, direction, prevText, currText, nextText):
        self.cancelRunningAnimations()
        self._stopMarquee()
        self.animating = True
        
        # Auto release flag animating agar tidak terkunci selamanya jika lag
        self.after(250, lambda: setattr(self, 'animating', False))
        
        steps = 8
        delay_ms = 18
        
        if direction == "up":
            self.lblTempAnim = ctk.CTkLabel(self.lyricsClipFrame, text=nextText, font=("Roboto", 8, "italic"), text_color="#555555", anchor="w")
            self.lblTempAnim.place(x=0, y=60, relwidth=1)
            
            self.lblPrevLyric.configure(text=self.lblPrevLyric.cget("text"))
            self.lblCurrLyric.configure(text=self.lblCurrLyric.cget("text"))
            self.lblNextLyric.configure(text=currText)
            
            def anim_step(step):
                if not self.winfo_exists():
                    return
                t = step / steps
                
                self.lblPrevLyric.place(x=0, y=2 - t * 22, relwidth=1)
                self.lblCurrLyric.place(x=0, y=20 - t * 18, relwidth=1)
                self.lblNextLyric.place(x=0, y=42 - t * 22, relwidth=1)
                self.lblTempAnim.place(x=0, y=60 - t * 18, relwidth=1)
                
                r_curr = int(255 - t * 170)
                color_curr = f"#{r_curr:02x}{r_curr:02x}{r_curr:02x}"
                self.lblCurrLyric.configure(text_color=color_curr)
                
                r_next = int(85 + t * 170)
                color_next = f"#{r_next:02x}{r_next:02x}{r_next:02x}"
                self.lblNextLyric.configure(text_color=color_next)
                
                size_curr = int(10 - t * 2)
                weight_curr = "bold" if t < 0.5 else "normal"
                slant_curr = "normal" if t < 0.5 else "italic"
                self.lblCurrLyric.configure(font=("Roboto", size_curr, weight_curr, slant_curr))
                
                size_next = int(8 + t * 2)
                weight_next = "normal" if t < 0.5 else "bold"
                slant_next = "italic" if t < 0.5 else "normal"
                self.lblNextLyric.configure(font=("Roboto", size_next, weight_next, slant_next))
                
                if step < steps:
                    job = self.after(delay_ms, lambda: anim_step(step + 1))
                    self.active_jobs.append(job)
                else:
                    self.lblPrevLyric.destroy()
                    
                    self.lblPrevLyric = self.lblCurrLyric
                    self.lblCurrLyric = self.lblNextLyric
                    self.lblNextLyric = self.lblTempAnim
                    
                    self.lblPrevLyric.configure(text=prevText, font=("Roboto", 8, "italic"), text_color="#555555")
                    self.lblCurrLyric.configure(text=currText, font=("Roboto", 10, "bold"), text_color="white")
                    self.lblNextLyric.configure(text=nextText, font=("Roboto", 8, "italic"), text_color="#555555")
                    
                    self.lblPrevLyric.place(x=0, y=2, relwidth=1)
                    self.lblCurrLyric.place(x=0, y=20, relwidth=1)
                    self.lblNextLyric.place(x=0, y=42, relwidth=1)
                    
                    delattr(self, "lblTempAnim")
                    self.animating = False
                    if len(currText) > 55:
                        self._startMarquee(currText)
                            
            job = self.after(delay_ms, lambda: anim_step(1))
            self.active_jobs.append(job)
                    
        elif direction == "down":
            self.lblTempAnim = ctk.CTkLabel(self.lyricsClipFrame, text=prevText, font=("Roboto", 8, "italic"), text_color="#555555", anchor="w")
            self.lblTempAnim.place(x=0, y=-20, relwidth=1)
            
            self.lblPrevLyric.configure(text=currText)
            self.lblCurrLyric.configure(text=self.lblCurrLyric.cget("text"))
            self.lblNextLyric.configure(text=self.lblNextLyric.cget("text"))
            
            def anim_step(step):
                if not self.winfo_exists():
                    return
                t = step / steps
                
                self.lblTempAnim.place(x=0, y=-20 + t * 22, relwidth=1)
                self.lblPrevLyric.place(x=0, y=2 + t * 18, relwidth=1)
                self.lblCurrLyric.place(x=0, y=20 + t * 22, relwidth=1)
                self.lblNextLyric.place(x=0, y=42 + t * 18, relwidth=1)
                
                r_prev = int(85 + t * 170)
                color_prev = f"#{r_prev:02x}{r_prev:02x}{r_prev:02x}"
                self.lblPrevLyric.configure(text_color=color_prev)
                
                r_curr = int(255 - t * 170)
                color_curr = f"#{r_curr:02x}{r_curr:02x}{r_curr:02x}"
                self.lblCurrLyric.configure(text_color=color_curr)
                
                size_prev = int(8 + t * 2)
                weight_prev = "normal" if t < 0.5 else "bold"
                slant_prev = "italic" if t < 0.5 else "normal"
                self.lblPrevLyric.configure(font=("Roboto", size_prev, weight_prev, slant_prev))
                
                size_curr = int(10 - t * 2)
                weight_curr = "bold" if t < 0.5 else "normal"
                slant_curr = "normal" if t < 0.5 else "italic"
                self.lblCurrLyric.configure(font=("Roboto", size_curr, weight_curr, slant_curr))
                
                if step < steps:
                    job = self.after(delay_ms, lambda: anim_step(step + 1))
                    self.active_jobs.append(job)
                else:
                    self.lblNextLyric.destroy()
                    
                    self.lblNextLyric = self.lblCurrLyric
                    self.lblCurrLyric = self.lblPrevLyric
                    self.lblPrevLyric = self.lblTempAnim
                    
                    self.lblPrevLyric.configure(text=prevText, font=("Roboto", 8, "italic"), text_color="#555555")
                    self.lblCurrLyric.configure(text=currText, font=("Roboto", 10, "bold"), text_color="white")
                    self.lblNextLyric.configure(text=nextText, font=("Roboto", 8, "italic"), text_color="#555555")
                    
                    self.lblPrevLyric.place(x=0, y=2, relwidth=1)
                    self.lblCurrLyric.place(x=0, y=20, relwidth=1)
                    self.lblNextLyric.place(x=0, y=42, relwidth=1)
                    
                    delattr(self, "lblTempAnim")
                    self.animating = False
                    if len(currText) > 55:
                        self._startMarquee(currText)
                    
            job = self.after(delay_ms, lambda: anim_step(1))
            self.active_jobs.append(job)

    # * Mengatur volume musik berdasarkan input scroll mouse pada overlay lirik
    def setVolumeScroll(self, event):
        delta = 1 if event.delta > 0 else -1
        newVol = max(0.0, min(1.0, self.musicEngine.volume + (delta * 0.05)))
        self.musicEngine.setVolume(newVol)

    # * Mengembalikan ukuran overlay jika cover diklik saat minimized
    def onCoverClick(self, event):
        if self.parent.lyricOverlayMinimized:
            self.toggleLyricMinimize()

    # * Fungsi toggle minimize overlay lirik
    def toggleLyricMinimize(self):
        """Toggle minimized state of the lyric overlay.
        When minimized, hide lyric text and enlarge cover and control buttons.
        When restored, show lyric text and revert sizes."""
        self.parent.lyricOverlayMinimized = not self.parent.lyricOverlayMinimized
        if self.parent.lyricOverlayMinimized:
            # Hide title, lyrics clip frame, progress bar
            self.lblTitle.pack_forget()
            self.lyricsClipFrame.pack_forget()
            self.progressBar.pack_forget()
            
            # Hide standard control buttons except minimize
            self.btnPrev.pack_forget()
            self.btnPlayPause.pack_forget()
            self.btnNext.pack_forget()
            
            # Repack parents inside self.frame
            self.headerFrame.pack_forget()
            self.btnFrame.pack_forget()
            
            # Change btnMinimize text to maximize symbol, e.g. "🗖"
            self.btnMinimize.configure(text="🗖", width=20, height=20)
            
            # Ensure proper internal layout of parents
            self.lblMiniCover.pack(expand=True)
            self.btnMinimize.pack(fill="both", expand=True)
            
            # Pack parent frames: headerFrame in center and btnFrame placed at corner
            self.headerFrame.pack(fill="both", expand=True, padx=10, pady=10)
            self.btnFrame.place(relx=1.0, rely=0.0, anchor="ne", x=-5, y=5)
            
            # Minimized window size: cover size (64) + vertical padding (10+10) = 84 height
            self.geometry(f"124x84+{self.parent.toastX}+{self.parent.toastY}")
            self.update_idletasks()
        else:
            # Unplace placed frames
            self.btnFrame.place_forget()
            
            # Unpack layout
            self.lblMiniCover.pack_forget()
            self.btnMinimize.pack_forget()
            self.headerFrame.pack_forget()
            self.btnFrame.pack_forget()
            
            # Restore containers packing
            self.headerFrame.pack(fill="x", padx=15, pady=(6, 0))
            self.lblTitle.pack(side="left", fill="x", expand=True)
            
            # Pack cover back into headerFrame
            self.lblMiniCover.pack(side="right", padx=(5, 12), pady=(2, 0))
            
            # Restore lyrics and progress bar
            self.lyricsClipFrame.pack(fill="x", padx=15, pady=2)
            self.progressBar.pack(fill="x", padx=15, pady=(0, 5))
            
            # Restore btnFrame and all control buttons
            self.btnFrame.pack(fill="x", padx=15, pady=(2, 4))
            self.btnPrev.pack(side="left", expand=True, padx=2)
            self.btnPlayPause.pack(side="left", expand=True, padx=2)
            self.btnNext.pack(side="left", expand=True, padx=2)
            self.btnMinimize.pack(side="left", expand=True, padx=2)
            
            # Reset sizes and texts
            self.btnMinimize.configure(text="—", width=30, height=22)
            self.lblMiniCover.configure(width=32, height=32)
            for btn in [self.btnPrev, self.btnPlayPause, self.btnNext]:
                btn.configure(width=30, height=22)
                
            # Restore original overlay height
            overlayHeight = max(130, self.parent.toastHeight + 45)
            self.geometry(f"{self.parent.toastWidth}x{overlayHeight}+{self.parent.toastX}+{self.parent.toastY}")
            
            # Restore lyric labels inside lyricsClipFrame
            self.lblPrevLyric.place(x=0, y=2, relwidth=1)
            self.lblCurrLyric.place(x=0, y=20, relwidth=1)
            self.lblNextLyric.place(x=0, y=42, relwidth=1)
            self.update_idletasks()

    # * Mengatur status transparansi click-through window lirik menggunakan ctypes
    def setClickThrough(self, enabled):
        try:
            import ctypes
            hwnd = self.winfo_id()
            GWL_EXSTYLE = -20
            WS_EX_TRANSPARENT = 0x00000020
            WS_EX_LAYERED = 0x00080000
            style = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            if enabled:
                style |= (WS_EX_TRANSPARENT | WS_EX_LAYERED)
            else:
                style &= ~(WS_EX_TRANSPARENT)
            ctypes.windll.user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)
            ctypes.windll.user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, 0x0027)
        except Exception:
            pass

class InterfaceDesktop(ctk.CTk):
    # * Inisialisasi window utama Nexus Suite dengan layout audio premium, OSD, & equalizer
    def __init__(self):
        super().__init__()
        self.title("Nexus")
        self.geometry("1200x840")
        self.after(150, self.enableFullscreenOnStartup)
        
        self.themes = {
            "Matrix": ("#00E676", "#00C853", False),
            "Arctic Pulse": ("#00B0FF", "#0091EA", False),
            "Inferno": ("#FF5252", "#D50000", False),
            "Ultraviolet": ("#D500F9", "#AA00FF", False),
            "Hotline": ("#FF4081", "#F50057", False),
            "Ember": ("#FF9100", "#FF6D00", False),
            "Lightning": ("#FFEA00", "#FFD600", False),
            "Cobalt": ("#2979FF", "#2962FF", False),
            "Ghost": ("#FFFFFF", "#CCCCCC", False),
            
            # 10 Tema Duo-Tone
            "Cyberpunk Edge": ("#FF0055", "#00FFCC", False),
            "Abyss": ("#00F2FE", "#4FACFE", False),
            "Biohazard": ("#A3E635", "#15803D", False),
            "Solar Flare": ("#F97316", "#FACC15", False),
            "Nebula": ("#D946EF", "#701A75", False),
            "Rose Quartz": ("#FBCFE8", "#FFF1F2", False),
            "Gilded Dusk": ("#F59E0B", "#78350F", False),
            "Bloodline": ("#EF4444", "#7F1D1D", False),
            "Frostbite": ("#93C5FD", "#1E3A8A", False),
            "Hazmat": ("#FACC15", "#22C55E", False),
            
            # 2 Tema Gradient
            "Borealis": ("#43E97B", "#38F9D7", True),
            "Cosmic Ray": ("#F43F5E", "#8B5CF6", True)
        }
        self.activeTheme = "Matrix"
        
        # * Set custom calm window icon (.ico) secara native untuk Taskbar & Title bar
        try:
            baseDir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            icoPath = os.path.join(baseDir, "logo.ico")
            if os.path.exists(icoPath):
                self.iconbitmap(icoPath)
        except Exception:
            pass
            
        ctk.set_appearance_mode("Dark")
        ctk.set_default_color_theme("blue")
        
        self.update_idletasks()
        self.toastX = 40
        self.toastY = self.winfo_screenheight() - 150
        self.toastWidth = 300
        self.toastHeight = 65
        self.toastBorderColor = "#00E676"
        self.toastDuration = 3000
        self.toastCustomTitle = "Nexus Control Alert"
        self.toastCustomMsg = "Testing smooth sliding transition animation"
        self.toastDirection = "Left"
        self.toastOpacity = tk.DoubleVar(value=0.90)
        
        self.osdX = 30
        self.osdY = 30
        self.osdOpacity = tk.DoubleVar(value=0.85)
        self.osdOrientation = tk.StringVar(value="Vertical")
        
        self.osdShowFps = tk.BooleanVar(value=True)
        self.osdShowCpu = tk.BooleanVar(value=True)
        self.osdShowGpu = tk.BooleanVar(value=True)
        self.osdShowFan = tk.BooleanVar(value=True)
        self.osdShowCpuTemp = tk.BooleanVar(value=True)
        self.osdShowGpuTemp = tk.BooleanVar(value=True)
        
        self.spatialAudio3D = tk.BooleanVar(value=False)
        self.bilingualLyrics = tk.BooleanVar(value=True)
        self.autoTranslateID = tk.BooleanVar(value=False)
        self._translatedLyrics = {}  # {time: translated_text}
        self._translateGen = 0  # generation counter for race prevention
        self.clickThroughMode = tk.BooleanVar(value=False)
        self.lyricOverlayEnabled = tk.BooleanVar(value=False)
        # State for minimized lyric overlay (not persisted)
        self.lyricOverlayMinimized = False
        self.benchmarkAuto = tk.BooleanVar(value=False)
        self.soundTheme = tk.StringVar(value="Cyberpunk")
        self.dnsServer = tk.StringVar(value="Default DHCP")
        self.spotiProcess = None
        self.isDownloadingSpoti = False
        self.videoResolution = "720p"  # Default video resolution
        self._coverArtCache = {}  # Cache cover art images to avoid re-decoding
        self._coverArtDiskCacheDir = os.path.join(getAppBaseDir(), "cover_art_cache")  # Disk cache directory
        os.makedirs(self._coverArtDiskCacheDir, exist_ok=True)  # Create cache directory
        self._loadingOverlay = None  # Loading screen overlay
        self._loadingProgressVal = 0.0  # Overall loading progress
        self._loadingArtistsDone = False
        self._loadingPlaylistDone = False
        self.videoFrameQueue = []  # Frame buffer for smoother playback
        self.videoDecodingThread = None  # Thread for video decoding
        self.videoDecodeProcess = None  # Multiprocessing process for decoding
        self.videoFramePipe = None  # Pipe for frame transfer
        
        # API Keys
        self.youtubeApiKey = tk.StringVar(value="")
        
        self.isBenchmarking = False
        self.benchmarkLog = []
        self.benchmarkStartTime = 0
        
        self.sysMonitor = SystemMonitor()
        self.musicEngine = MusicEngine()
        self.musicEngine.loadPlayHistory()
        self.musicEngine.seedPlayHistory()
        self.osdOverlay = None
        self.lyricOverlay = None
        self.currentRefreshRate = 30  # Reduced from 144 for better low-end compatibility
        self.lowPowerMode = False  # Low power mode for battery/quiet mode
        self.performanceMode = True  # Aggressive performance mode by default
        self.visualizerStep = 0
        self.playlistItems = []
        self.playlistItemMap = {}
        self._lazyLoadedCount = 0  # Track lazy loading progress
        self._lazyLoadChunkSize = 20  # Load 20 items at a time
        self._searchTimer = None
        self._marqueeActive = False
        self._marqueeJob = None
        self.activeToast = None
        self.lastActiveLyricIndex = -1
        self.isDraggingConfig = False
        self._lastWindowState = None  # Track window state changes
        
        # Variabel fitur Repeat Best Part
        self.bestPartActive = False
        self.bestPartSelectState = None
        self.bestPartStartTime = None
        self.bestPartEndTime = None
        self.bestPartLoopUntil = None
        self.bestPartStartIdx = -1
        self.bestPartEndIdx = -1
        
        # Load cache settingan user terlebih dahulu
        self.loadUserSettings()
        
        # Setup UI first (lightweight)
        self.setupUi()
        
        # Show loading overlay AFTER setupUi to prevent blocking during widget creation
        self._showLoadingOverlay()
        self.update()  # Force full UI refresh to render overlay immediately
        
        # Move heavy loading operations to background thread to prevent UI blocking
        import threading
        def _loadInBackground():
            try:
                # Small delay to ensure loading overlay is rendered
                import time
                time.sleep(0.1)
                
                # Refresh output device list
                self.after(0, self.refreshOutputDevices)
                
                def onTrackChangeCallback(track):
                    self.after(0, lambda: self.onTrackChanged(track))
                
                self.musicEngine.onTrackChange = onTrackChangeCallback
                self.musicEngine.onTrackEnd = lambda: self.after(50, self._onTrackEndedAutoNext)
                
                self.sysMonitor.addListener(self.onSystemUpdate)
                self.sysMonitor.start()
                
                # Bind window state change
                self.after(0, lambda: self.bind("<Configure>", self.onWindowConfigure))
                
                # Apply saved audio settings
                if hasattr(self, "_savedSampleRate"):
                    self.musicEngine.setTargetSampleRate(self._savedSampleRate)
                    if hasattr(self, "optSampleRate"):
                        self.after(0, lambda: self.optSampleRate.set(f"{self._savedSampleRate} Hz"))
                if hasattr(self, "_savedOutputDevice") and self._savedOutputDevice is not None:
                    # Validate saved device masih ada sebelum diterapkan
                    devices = self.musicEngine.getOutputDevices()
                    validDevice = any(d['index'] == self._savedOutputDevice for d in devices)
                    if validDevice:
                        self.musicEngine.setOutputDevice(self._savedOutputDevice)
                        for device in devices:
                            if device['index'] == self._savedOutputDevice:
                                self.after(0, lambda d=device: self.optOutputDevice.set(d['name']))
                                break
                
                # Apply saved DSP settings
                if hasattr(self, "_savedHarmonicExciterEnabled") and hasattr(self, "switchHarmonicExciter"):
                    if self._savedHarmonicExciterEnabled:
                        self.after(0, lambda: self.switchHarmonicExciter.select())
                    else:
                        self.after(0, lambda: self.switchHarmonicExciter.deselect())
                    self.musicEngine.harmonicExciter.setEnabled(self._savedHarmonicExciterEnabled)
                if hasattr(self, "_savedHarmonicExciterAmount") and hasattr(self, "sliderHarmonicAmount"):
                    self.after(0, lambda: self.sliderHarmonicAmount.set(self._savedHarmonicExciterAmount))
                    self.musicEngine.harmonicExciter.setParameters(amount=self._savedHarmonicExciterAmount)
                if hasattr(self, "_savedDynamicExpanderEnabled") and hasattr(self, "switchDynamicExpander"):
                    if self._savedDynamicExpanderEnabled:
                        self.after(0, lambda: self.switchDynamicExpander.select())
                    else:
                        self.after(0, lambda: self.switchDynamicExpander.deselect())
                    self.musicEngine.dynamicRangeExpander.setEnabled(self._savedDynamicExpanderEnabled)
                if hasattr(self, "_savedDynamicExpanderRatio") and hasattr(self, "sliderDynamicRatio"):
                    self.after(0, lambda: self.sliderDynamicRatio.set(self._savedDynamicExpanderRatio))
                    self.musicEngine.dynamicRangeExpander.setParameters(ratio=self._savedDynamicExpanderRatio)
                if hasattr(self, "_savedSubBassEnabled") and hasattr(self, "switchSubBass"):
                    if self._savedSubBassEnabled:
                        self.after(0, lambda: self.switchSubBass.select())
                    else:
                        self.after(0, lambda: self.switchSubBass.deselect())
                    self.musicEngine.subBassSynthesizer.setEnabled(self._savedSubBassEnabled)
                if hasattr(self, "_savedSubBassAmount") and hasattr(self, "sliderSubBassAmount"):
                    self.after(0, lambda: self.sliderSubBassAmount.set(self._savedSubBassAmount))
                    self.musicEngine.subBassSynthesizer.setParameters(amount=self._savedSubBassAmount)
                if hasattr(self, "_savedSubBassFreq") and hasattr(self, "sliderSubBassFreq"):
                    self.after(0, lambda: self.sliderSubBassFreq.set(self._savedSubBassFreq))
                    self.musicEngine.subBassSynthesizer.setParameters(freq=self._savedSubBassFreq)
                if hasattr(self, "_savedMultibandCompEnabled") and hasattr(self, "switchMultibandComp"):
                    if self._savedMultibandCompEnabled:
                        self.after(0, lambda: self.switchMultibandComp.select())
                    else:
                        self.after(0, lambda: self.switchMultibandComp.deselect())
                    self.musicEngine.multibandCompressor.setEnabled(self._savedMultibandCompEnabled)
                
                # Auto load music folder
                baseDir = getAppBaseDir()
                localMusicPath = os.path.join(baseDir, "music")
                os.makedirs(localMusicPath, exist_ok=True)
                os.makedirs(os.path.join(baseDir, "Lyric"), exist_ok=True)
                
                if os.path.exists(localMusicPath):
                    self.after(0, lambda: self.loadMusicFolder(localMusicPath))
                
                # Restore favorites and refresh UI after folder load (schedule on main thread)
                self.after(0, self.restoreFavorites)
                self.after(0, self.refreshPlaylistUI)
                
                # Restore last played song (schedule on main thread)
                if self.musicEngine.lastPlayedSong:
                    lastPath = self.musicEngine.lastPlayedSong.get("path", "")
                    for idx, track in enumerate(self.musicEngine.playlist):
                        if track.get("path") == lastPath:
                            self.musicEngine.currentIndex = idx
                            self.after(400, lambda t=track: self.onTrackChanged(t))
                            break
                
                # Start monitoring lazy loading progress
                self.after(0, self._checkLoadingComplete)
                
            except Exception as e:
                print(f"Error in background loading: {e}")
                self.after(0, self._checkLoadingComplete)  # Still start monitoring even on error
        
        threading.Thread(target=_loadInBackground, daemon=True).start()
        
        # Start visualizer animation
        self.animateVisualizer()
        
        # Apply accent color dynamically on startup
        self.applyAccentColor(self.toastBorderColor)
        
        # Loop timer musik independen dari SystemMonitor (200ms interval)
        self.updateMusicTimer()
        
        # Setup global media keys (TWS/Keyboard multimedia buttons)
        self.setupGlobalMediaKeys()
        
        # Bind keyboard shortcuts locally when the window is focused/fullscreen
        self.bind("<space>", lambda e: self.togglePlay())
        self.bind("<KeyPress>", self.onLocalKeyPress)
        self.bind("<Control-Shift-t>", lambda e: self.toggleDebugConsole())

    # * Daftarkan listener keyboard global untuk nangkap media keys OS dan pintasan kustom
    def setupGlobalMediaKeys(self):
        try:
            import keyboard
            # VK_MEDIA_PLAY_PAUSE (179)
            keyboard.on_press_key(179, lambda _: self.after(0, self.togglePlay), suppress=False)
            # VK_MEDIA_NEXT_TRACK (176)
            keyboard.on_press_key(176, lambda _: self.after(0, self.musicEngine.next), suppress=False)
            # VK_MEDIA_PREV_TRACK (177)
            keyboard.on_press_key(177, lambda _: self.after(0, self.musicEngine.prev), suppress=False)
            
            # Pintasan keyboard global kustom
            keyboard.add_hotkey('ctrl+alt+p', lambda: self.after(0, self.togglePlay))
            keyboard.add_hotkey('ctrl+alt+n', lambda: self.after(0, lambda: self.musicEngine.next()))
            keyboard.add_hotkey('ctrl+alt+b', lambda: self.after(0, lambda: self.musicEngine.prev()))
            keyboard.add_hotkey('ctrl+alt+o', lambda: self.after(0, self.toggleOsdOverlay))
        except Exception as e:
            print(f"Failed to bind global media keys: {e}")

        # Subclassing WndProc to handle WM_APPCOMMAND natively (TWS Earbuds and Multimedia Keyboards)
        # DISABLED due to RecursionError - re-enable with proper fix if needed
        # try:
        #     import win32gui
        #     import win32con
        #     
        #     _in_wndproc_main = False
        #     
        #     def customWndProc(hwnd, msg, wParam, lParam):
        #         nonlocal _in_wndproc_main
        #         if _in_wndproc_main:
        #             return win32gui.CallWindowProc(self.oldWndProc, hwnd, msg, wParam, lParam)
        #         _in_wndproc_main = True
        #         try:
        #             if msg == 0x0319:  # WM_APPCOMMAND
        #                 cmd = (lParam >> 16) & ~0xf000
        #                 if cmd == 13:  # APPCOMMAND_MEDIA_PLAY_PAUSE
        #                     self.after(0, self.togglePlay)
        #                     return 1
        #                 elif cmd == 11:  # APPCOMMAND_MEDIA_NEXTTRACK
        #                     self.after(0, lambda: self.musicEngine.next())
        #                     return 1
        #                 elif cmd == 12:  # APPCOMMAND_MEDIA_PREVTRACK
        #                     self.after(0, lambda: self.musicEngine.prev())
        #                     return 1
        #                 elif cmd == 14:  # APPCOMMAND_MEDIA_STOP
        #                     self.after(0, lambda: self.musicEngine.stop())
        #                     return 1
        #             return win32gui.CallWindowProc(self.oldWndProc, hwnd, msg, wParam, lParam)
        #         finally:
        #             _in_wndproc_main = False
        #     
        #     hwnd = self.winfo_id()
        #     self.oldWndProc = win32gui.SetWindowLong(hwnd, win32con.GWL_WNDPROC, customWndProc)
        # except Exception as e:
        #     print(f"Failed to hook WM_APPCOMMAND: {e}")

    # * Menangani input shortcut keyboard lokal ketika window sedang aktif / fokus
    def onLocalKeyPress(self, event):
        # Simple cooldown to avoid handling rapid repeated key events that cause lag
        if getattr(self, "_keyCooldown", False):
            return
        self._keyCooldown = True
        self.after(100, lambda: setattr(self, "_keyCooldown", False))
        keycode = event.keycode
        # 179 = Play/Pause, 176 = Next, 177 = Prev, 178 = Stop
        if keycode == 179:
            self.togglePlay()
        elif keycode == 176:
            self.musicEngine.next()
        elif keycode == 177:
            self.musicEngine.prev()
        elif keycode == 178:
            self.musicEngine.stop()
        elif keycode == 37:  # Left Arrow
            self.musicEngine.prev()
        elif keycode == 39:  # Right Arrow
            self.musicEngine.next()
        elif keycode == 38:  # Up Arrow
            newVol = min(1.0, self.musicEngine.volume + 0.05)
            self.musicEngine.setVolume(newVol)
            if hasattr(self, "sliderVol") and self.sliderVol.winfo_exists():
                self.sliderVol.set(newVol * 100)
            self.showNotification("Volume Up", f"Volume set to: {int(newVol * 100)}%")
        elif keycode == 40:  # Down Arrow
            newVol = max(0.0, self.musicEngine.volume - 0.05)
            self.musicEngine.setVolume(newVol)
            if hasattr(self, "sliderVol") and self.sliderVol.winfo_exists():
                self.sliderVol.set(newVol * 100)
            self.showNotification("Volume Down", f"Volume set to: {int(newVol * 100)}%")
        elif keycode == 122:  # F11 Key
            is_fs = self.attributes("-fullscreen")
            self.attributes("-fullscreen", not is_fs)
        elif keycode == 27:  # Escape Key
            self.attributes("-fullscreen", False)

    # * Mengatur status fullscreen murni saat inisialisasi awal
    def enableFullscreenOnStartup(self):
        self.state('zoomed')  # Use zoomed instead of true fullscreen to allow taskbar access

    # * Handle window state changes to restore LyricOverlay button layout
    def onWindowConfigure(self, event):
        currentState = self.state()
        if self._lastWindowState != currentState:
            # Force full UI update when restoring from minimized (prevent widgets appearing one by one)
            if self._lastWindowState == 'iconic' and currentState in ('normal', 'zoomed'):
                self.update_idletasks()
            self._lastWindowState = currentState
            # If transitioning from minimized to normal/zoomed, restore LyricOverlay layout
            if currentState in ('normal', 'zoomed') and self.lyricOverlay and self.lyricOverlay.winfo_exists():
                # Force restore button layout if it was in minimized state
                if self.lyricOverlayMinimized:
                    # Call toggle to restore full layout
                    self.lyricOverlay.toggleLyricMinimize()
                else:
                    # Even if not minimized, ensure buttons are properly packed
                    try:
                        self.lyricOverlay.btnFrame.pack(fill="x", padx=15, pady=(2, 4))
                        self.lyricOverlay.btnPrev.pack(side="left", expand=True, padx=2)
                        self.lyricOverlay.btnPlayPause.pack(side="left", expand=True, padx=2)
                        self.lyricOverlay.btnNext.pack(side="left", expand=True, padx=2)
                        self.lyricOverlay.btnMinimize.pack(side="left", expand=True, padx=2)
                        self.lyricOverlay.update_idletasks()
                    except Exception:
                        pass
                
                # Refresh lyric overlay content
                track = self.musicEngine.getCurrentTrack()
                if track:
                    currSec = self.musicEngine.getPosition()
                    duration = track.get("duration", 0)
                    lyricsList = getattr(self, "lyricsList", [])
                    self.lyricOverlay.updateState(track, currSec, duration, lyricsList)

    def toggleDebugConsole(self):
        """Toggle debug console window"""
        try:
            import ctypes
            import sys
            
            if not hasattr(self, '_consoleAllocated'):
                # Allocate console
                ctypes.windll.kernel32.AllocConsole()
                sys.stdout = open("CONOUT$", "w", encoding="utf-8")
                sys.stderr = open("CONOUT$", "w", encoding="utf-8")
                sys.stdin = open("CONIN$", "r", encoding="utf-8")
                self._consoleAllocated = True
                self.showNotification("Debug", "Console opened")
                print("[Debug] Console allocated")
            else:
                # Free console
                ctypes.windll.kernel32.FreeConsole()
                self._consoleAllocated = False
                self.showNotification("Debug", "Console closed")
        except Exception as e:
            print(f"[Debug] Error toggling console: {e}")

    # * Loop timer independen 200ms untuk sinkronisasi detik, seekbar, lirik, dan overlay
    def updateMusicTimer(self):
        track = self.musicEngine.getCurrentTrack()
        currSec = self.musicEngine.getPosition()
        dur = track["duration"] if track and track.get("duration") else 0

        if self.musicEngine.isPlaying:
            if track and dur > 0:
                # Periksa Repeat Best Part Loop saat lagu sedang berjalan
                if getattr(self, 'bestPartActive', False) and getattr(self, 'bestPartStartTime', None) is not None:
                    loopUntil = getattr(self, 'bestPartLoopUntil', None)
                    if loopUntil is not None and (currSec >= loopUntil or currSec < (self.bestPartStartTime - 1.0)):
                        self.musicEngine.seek(self.bestPartStartTime)
                        currSec = self.bestPartStartTime

                # Update widget UI utama hanya jika window tidak minimized
                if self.state() != "iconic":
                    if not getattr(self, "isSeeking", False):
                        self.progressBar.set((currSec / dur) * 100)
                    self.lblTimeCurrentFooter.configure(text=self.musicEngine.formatTime(currSec))
                    self.updateLyricsHighlight(currSec)

                # Crossfade: gradual fade out volume saat sisa waktu <= crossfadeDuration
                # Disabled untuk PyAudio callback - menyebabkan volume hilang
                # crossfade = self.musicEngine.crossfadeDuration
                # if crossfade > 0 and dur > crossfade and not self.musicEngine.isPaused:
                #     remaining = dur - currSec
                #     if remaining <= crossfade and remaining > 0:
                #         if not getattr(self.musicEngine, "_crossfading", False):
                #             self.musicEngine._crossfading = True
                #         # Gradual fade: volume decreases as remaining decreases
                #         fadeRatio = max(0.0, remaining / crossfade)
                #         self.musicEngine._fadeVolume(self.musicEngine.volume * fadeRatio)
                #     if self.musicEngine._crossfading and remaining <= 0.5:
                #         # Track almost done, stop current and start next
                #         self.musicEngine._crossfading = False
                #         self.musicEngine._monitoring = False
                #         pygame.mixer.music.stop()
                #         self.musicEngine.next()
            else:
                pass

        # Always update overlay regardless of playback state
        if self.lyricOverlay:
            self.lyricOverlay.updateState(track, currSec, dur, getattr(self, "lyricsList", []))
        
        self.after(200, self.updateMusicTimer)  # 200ms for smooth timer updates

    # * Mengikat scrollwheel mouse dari sub-komponen anak ke canvas scrollable frame induk
    def _bindScrollRecursively(self, widget, scrollFrame):
        def _onScroll(event):
            try:
                # Get current scroll position
                current_y = scrollFrame._parent_canvas.yview()[0]
                # Calculate scroll amount
                scroll_amount = int(-1 * (event.delta / 120))
                # Apply scroll
                scrollFrame._parent_canvas.yview_scroll(scroll_amount, "units")
                # Get new scroll position
                new_y = scrollFrame._parent_canvas.yview()[0]
                # If scroll didn't change (at boundary), prevent overshoot
                if new_y == current_y and scroll_amount != 0:
                    # Try smaller scroll amount
                    scrollFrame._parent_canvas.yview_scroll(scroll_amount // 2, "units")
            except Exception:
                pass
        widget.bind("<MouseWheel>", _onScroll)
        for child in widget.winfo_children():
            self._bindScrollRecursively(child, scrollFrame)

    # * Menyimpan cache koordinat and semua settingan penting user ke file JSON lokal
    def saveUserSettings(self):
        import json
        favorites = [track["path"] for track in self.musicEngine.playlist if track.get("favorite", False)]
        # Ambil nilai slider secara aman untuk mengantisipasi widget yang sudah dihancurkan saat destroy
        eqVals = [0.0] * 10
        if hasattr(self, "eqSliders") and self.eqSliders:
            try:
                eqVals = [float(s.get()) for s in self.eqSliders]
            except Exception:
                if hasattr(self.musicEngine, "eqBandValues") and self.musicEngine.eqBandValues:
                    eqVals = [float(v) for v in self.musicEngine.eqBandValues]
        elif hasattr(self.musicEngine, "eqBandValues") and self.musicEngine.eqBandValues:
            eqVals = [float(v) for v in self.musicEngine.eqBandValues]

        eqPreset = "Flat"
        if hasattr(self, "optPreset"):
            try:
                eqPreset = self.optPreset.get()
            except Exception:
                eqPreset = getattr(self, "_savedEqPreset", "Flat")

        settings = {
            "toastX": self.toastX,
            "toastY": self.toastY,
            "toastWidth": self.toastWidth,
            "toastHeight": self.toastHeight,
            "toastBorderColor": self.toastBorderColor,
            "toastDuration": self.toastDuration,
            "toastDirection": self.toastDirection,
            "toastOpacity": self.toastOpacity.get(),
            "osdX": self.osdX,
            "osdY": self.osdY,
            "osdOpacity": self.osdOpacity.get(),
            "osdOrientation": self.osdOrientation.get(),
            "osdShowFps": self.osdShowFps.get(),
            "osdShowCpu": self.osdShowCpu.get(),
            "osdShowGpu": self.osdShowGpu.get(),
            "osdShowFan": self.osdShowFan.get(),
            "osdShowCpuTemp": self.osdShowCpuTemp.get(),
            "osdShowGpuTemp": self.osdShowGpuTemp.get(),
            "volume": self.musicEngine.volume,
            "playbackMode": self.musicEngine.playbackMode,
            "favChanceBoost": self.musicEngine.favChanceBoost,
            "spatialAudio3D": self.spatialAudio3D.get(),
            "bilingualLyrics": self.bilingualLyrics.get(),
            "autoTranslateID": self.autoTranslateID.get(),
            "crossfadeDuration": self.musicEngine.crossfadeDuration,
            "wrappedBonusMinutes": self.musicEngine.wrappedBonusMinutes,
            "clickThroughMode": self.clickThroughMode.get(),
            "benchmarkAuto": self.benchmarkAuto.get(),
            "soundTheme": self.soundTheme.get(),
            "dnsServer": self.dnsServer.get(),
            "activeTheme": self.activeTheme,
            "favorites": favorites,
            "customThemePrimary": self.themes["Custom Theme"][0] if "Custom Theme" in self.themes else None,
            "customThemeSecondary": self.themes["Custom Theme"][1] if "Custom Theme" in self.themes else None,
            "eqBandValues": eqVals,
            "eqPreset": eqPreset,
            "sampleRate": self.musicEngine.targetSampleRate,
            "outputDevice": getattr(self.musicEngine, "outputDeviceIndex", None),
            "harmonicExciterEnabled": self.switchHarmonicExciter.get() if hasattr(self, "switchHarmonicExciter") else False,
            "harmonicExciterAmount": self.sliderHarmonicAmount.get() if hasattr(self, "sliderHarmonicAmount") else 0.3,
            "dynamicExpanderEnabled": self.switchDynamicExpander.get() if hasattr(self, "switchDynamicExpander") else False,
            "dynamicExpanderRatio": self.sliderDynamicRatio.get() if hasattr(self, "sliderDynamicRatio") else 2.0,
            "subBassEnabled": self.switchSubBass.get() if hasattr(self, "switchSubBass") else False,
            "subBassAmount": self.sliderSubBassAmount.get() if hasattr(self, "sliderSubBassAmount") else 0.4,
            "subBassFreq": self.sliderSubBassFreq.get() if hasattr(self, "sliderSubBassFreq") else 50,
            "multibandCompEnabled": self.switchMultibandComp.get() if hasattr(self, "switchMultibandComp") else False,
            "youtubeApiKey": self.youtubeApiKey.get(),
            "lastPlayedSong": self.musicEngine.lastPlayedSong
        }
        try:
            baseDir = getAppBaseDir()
            path = os.path.join(baseDir, "nexus_settings.json")
            with open(path, "w") as f:
                json.dump(settings, f)
        except Exception as e:
            try:
                with open(os.path.join(getAppBaseDir(), "nexus_save_error.log"), "a") as err_file:
                    import traceback
                    err_file.write(f"Error saving settings: {str(e)}\n")
                    traceback.print_exc(file=err_file)
            except:
                pass

    # * Memuat kembali settingan koordinat and preferensi user terakhir saat startup
    def loadUserSettings(self):
        import json
        baseDir = getAppBaseDir()
        path = os.path.join(baseDir, "nexus_settings.json")
        if os.path.exists(path):
            try:
                with open(path, "r") as f:
                    settings = json.load(f)
                self.toastX = settings.get("toastX", self.toastX)
                self.toastY = settings.get("toastY", self.toastY)
                self.toastWidth = settings.get("toastWidth", self.toastWidth)
                self.toastHeight = settings.get("toastHeight", self.toastHeight)
                self.toastBorderColor = settings.get("toastBorderColor", self.toastBorderColor)
                self.toastDuration = settings.get("toastDuration", self.toastDuration)
                self.toastDirection = settings.get("toastDirection", self.toastDirection)
                self.toastOpacity.set(settings.get("toastOpacity", self.toastOpacity.get()))
                self.osdX = settings.get("osdX", self.osdX)
                self.osdY = settings.get("osdY", self.osdY)
                self.osdOpacity.set(settings.get("osdOpacity", self.osdOpacity.get()))
                self.osdOrientation.set(settings.get("osdOrientation", self.osdOrientation.get()))
                
                self.osdShowFps.set(settings.get("osdShowFps", self.osdShowFps.get()))
                self.osdShowCpu.set(settings.get("osdShowCpu", self.osdShowCpu.get()))
                self.osdShowGpu.set(settings.get("osdShowGpu", self.osdShowGpu.get()))
                self.osdShowFan.set(settings.get("osdShowFan", self.osdShowFan.get()))
                self.osdShowCpuTemp.set(settings.get("osdShowCpuTemp", self.osdShowCpuTemp.get()))
                self.osdShowGpuTemp.set(settings.get("osdShowGpuTemp", self.osdShowGpuTemp.get()))
                
                self.musicEngine.volume = settings.get("volume", self.musicEngine.volume)
                self.musicEngine.playbackMode = settings.get("playbackMode", self.musicEngine.playbackMode)
                self.musicEngine.favChanceBoost = settings.get("favChanceBoost", self.musicEngine.favChanceBoost)
                self.spatialAudio3D.set(settings.get("spatialAudio3D", self.spatialAudio3D.get()))
                self.musicEngine.setSpatial3D(self.spatialAudio3D.get())
                self.bilingualLyrics.set(settings.get("bilingualLyrics", self.bilingualLyrics.get()))
                self.autoTranslateID.set(settings.get("autoTranslateID", self.autoTranslateID.get()))
                self.musicEngine.crossfadeDuration = settings.get("crossfadeDuration", self.musicEngine.crossfadeDuration)
                self.musicEngine.wrappedBonusMinutes = settings.get("wrappedBonusMinutes", 78000)
                if hasattr(self, "sliderCrossfade"):
                    self.sliderCrossfade.set(self.musicEngine.crossfadeDuration)
                    self.lblCrossfadeVal.configure(text=f"{self.musicEngine.crossfadeDuration:.1f}s")
                self.clickThroughMode.set(settings.get("clickThroughMode", self.clickThroughMode.get()))
                self.benchmarkAuto.set(settings.get("benchmarkAuto", self.benchmarkAuto.get()))
                self.soundTheme.set(settings.get("soundTheme", self.soundTheme.get()))
                self.dnsServer.set(settings.get("dnsServer", self.dnsServer.get()))
                
                customPrimary = settings.get("customThemePrimary")
                customSecondary = settings.get("customThemeSecondary")
                if customPrimary and customSecondary:
                    self.themes["Custom Theme"] = (customPrimary, customSecondary, False)
                    
                self.activeTheme = settings.get("activeTheme", "Matrix")
                if self.activeTheme not in self.themes:
                    self.activeTheme = "Matrix"
                self.toastBorderColor = self.themes[self.activeTheme][0]
                self.savedFavorites = settings.get("favorites", [])
                self._savedEqBandValues = settings.get("eqBandValues", None)
                self._savedEqPreset = settings.get("eqPreset", "Flat")
                self._savedSampleRate = settings.get("sampleRate", 44100)
                self._savedOutputDevice = settings.get("outputDevice", None)
                self._savedHarmonicExciterEnabled = settings.get("harmonicExciterEnabled", False)
                self._savedHarmonicExciterAmount = settings.get("harmonicExciterAmount", 0.3)
                self._savedDynamicExpanderEnabled = settings.get("dynamicExpanderEnabled", False)
                self._savedDynamicExpanderRatio = settings.get("dynamicExpanderRatio", 2.0)
                self._savedSubBassEnabled = settings.get("subBassEnabled", False)
                self._savedSubBassAmount = settings.get("subBassAmount", 0.4)
                self._savedSubBassFreq = settings.get("subBassFreq", 50)
                self._savedMultibandCompEnabled = settings.get("multibandCompEnabled", False)
                self.youtubeApiKey.set(settings.get("youtubeApiKey", ""))
                self.musicEngine.lastPlayedSong = settings.get("lastPlayedSong", None)
            except Exception:
                pass

    # * Menampilkan overlay loading screen dengan progress bar
    def _showLoadingOverlay(self):
        """Show a fullscreen semi-transparent loading overlay with progress bar."""
        try:
            self._loadingOverlay = ctk.CTkToplevel(self)
            self._loadingOverlay.transient(self)  # Keep above main window but not other apps
            self._loadingOverlay.overrideredirect(True)  # Borderless
            self._loadingOverlay.configure(fg_color="#0A0A0A")
            
            # Position to cover the main window
            self.update_idletasks()
            x = self.winfo_x()
            y = self.winfo_y()
            w = max(400, self.winfo_width())
            h = max(300, self.winfo_height())
            self._loadingOverlay.geometry(f"{w}x{h}+{x}+{y}")
            
            # Main frame centered content
            frame = ctk.CTkFrame(self._loadingOverlay, fg_color="#0A0A0A", corner_radius=0)
            frame.pack(fill="both", expand=True)
            
            # Center frame for vertical centering
            centerFrame = ctk.CTkFrame(frame, fg_color="transparent")
            centerFrame.place(relx=0.5, rely=0.5, anchor="center")
            
            # Nexus logo text
            lblLogo = ctk.CTkLabel(centerFrame, text="N E X U S", font=("Roboto", 42, "bold"), text_color="#00E676")
            lblLogo.pack(pady=(0, 8))
            
            # Subtitle
            lblSub = ctk.CTkLabel(centerFrame, text="Loading your music library...", font=("Roboto", 13), text_color="#666666")
            lblSub.pack(pady=(0, 30))
            
            # Progress bar
            self._loadingProgress = ctk.CTkProgressBar(centerFrame, progress_color="#00E676", fg_color="#1C1C1C", height=4, width=280)
            self._loadingProgress.pack(pady=(0, 8))
            self._loadingProgress.set(0)
            
            # Status label
            self._loadingStatus = ctk.CTkLabel(centerFrame, text="Preparing...", font=("Roboto", 10), text_color="#888888")
            self._loadingStatus.pack()
            
            # Force redraw
            self._loadingOverlay.update_idletasks()
        except Exception:
                pass
    
    def _updateLoadingProgress(self, progress=None, status=""):
        """Update the loading overlay progress bar and status text."""
        if progress is not None:
            self._loadingProgressVal = max(0.0, min(1.0, progress))
        if self._loadingOverlay:
            try:
                if progress is not None:
                    self._loadingProgress.set(self._loadingProgressVal)
                if status:
                    self._loadingStatus.configure(text=status)
                self._loadingOverlay.update_idletasks()
            except Exception:
                pass
    
    # * Memeriksa status penyelesaian pengunduhan dan pembuatan UI secara menyeluruh sebelum menutup layar loading
    def _checkLoadingComplete(self):
        folderDone = getattr(self, '_folderScanDone', False)
        playlistDone = getattr(self, '_loadingPlaylistDone', False)
        artistsDone = getattr(self, '_loadingArtistsDone', False)
        
        totalPlaylist = len(self.musicEngine.playlist) if hasattr(self, 'musicEngine') else 0
        totalArtists = len(getattr(self, '_allArtists', []))
        
        isFullyComplete = folderDone and (playlistDone or totalPlaylist == 0) and (artistsDone or totalArtists == 0)
        
        if isFullyComplete:
            if not getattr(self, '_loadingFinalizing', False):
                self._loadingFinalizing = True
                self._updateLoadingProgress(progress=1.0, status="Library 100% Loaded! Finalizing UI...")
                self.update_idletasks()
                self.after(700, self._hideLoadingOverlay)
        else:
            progFolder = 0.3 if folderDone else 0.1
            progPlaylist = (self._lazyLoadedCount / max(1, totalPlaylist)) * 0.45 if totalPlaylist > 0 else 0.0
            progArtists = (self._loadedArtistCount / max(1, totalArtists)) * 0.25 if totalArtists > 0 else 0.0
            
            totalProg = min(0.98, progFolder + progPlaylist + progArtists)
            statusMsg = f"Loading music library... ({self._lazyLoadedCount}/{totalPlaylist} tracks)" if folderDone else "Scanning music folder..."
            self._updateLoadingProgress(progress=totalProg, status=statusMsg)
            self.after(150, self._checkLoadingComplete)
    
    def _hideLoadingOverlay(self):
        """Close the loading overlay and maximize window."""
        if self._loadingOverlay:
            try:
                self._loadingOverlay.destroy()
            except Exception:
                pass
            self._loadingOverlay = None
        # Maximize window after loading completes
        try:
            self.state('zoomed')
        except Exception:
            pass
    
    # * Menggambar struktur grid layout dan panel navigation sidebar
    def setupUi(self):
        self.grid_columnconfigure(0, weight=0)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=0)
        
        # * Sidebar Frame
        self.sidebar = ctk.CTkFrame(self, width=210, fg_color="#080808", corner_radius=0, border_width=0)
        self.sidebar.grid(row=0, column=0, sticky="nsew")
        self.sidebar.grid_rowconfigure(10, weight=1)
        
        self.lblLogo = ctk.CTkLabel(self.sidebar, text="N E X U S", font=("Roboto", 22, "bold"), text_color=self.toastBorderColor)
        self.lblLogo.pack(pady=(28, 18))
        
        # Separator line
        sidebarSep = ctk.CTkFrame(self.sidebar, height=1, fg_color="#1C1C1C")
        sidebarSep.pack(fill="x", padx=20, pady=(0, 14))
            
        self.tabs = {}
        
        sidebarBtnFont = ("Roboto", 12, "bold")
        sidebarBtnH = 36
        
        self.btnTabDash = ctk.CTkButton(self.sidebar, text="  Dashboard", height=sidebarBtnH, fg_color="#121212", hover_color="#1A1A1A", anchor="w", font=sidebarBtnFont, corner_radius=6, command=lambda: self.switchTab("dash"))
        self.btnTabDash.pack(fill="x", padx=12, pady=2)
        
        self.btnTabMusic = ctk.CTkButton(self.sidebar, text="  Music Hub", height=sidebarBtnH, fg_color="transparent", hover_color="#1A1A1A", anchor="w", font=sidebarBtnFont, corner_radius=6, command=lambda: self.switchTab("music"))
        self.btnTabMusic.pack(fill="x", padx=12, pady=2)
        
        self.btnTabEq = ctk.CTkButton(self.sidebar, text="  Equalizer Studio", height=sidebarBtnH, fg_color="transparent", hover_color="#1A1A1A", anchor="w", font=sidebarBtnFont, corner_radius=6, command=lambda: self.switchTab("equalizer"))
        self.btnTabEq.pack(fill="x", padx=12, pady=2)
        
        self.btnTabCtrl = ctk.CTkButton(self.sidebar, text="  Control Center", height=sidebarBtnH, fg_color="transparent", hover_color="#1A1A1A", anchor="w", font=sidebarBtnFont, corner_radius=6, command=lambda: self.switchTab("control"))
        self.btnTabCtrl.pack(fill="x", padx=12, pady=2)
        
        self.btnTabDiag = ctk.CTkButton(self.sidebar, text="  Diagnostics Hub", height=sidebarBtnH, fg_color="transparent", hover_color="#1A1A1A", anchor="w", font=sidebarBtnFont, corner_radius=6, command=lambda: self.switchTab("diag"))
        self.btnTabDiag.pack(fill="x", padx=12, pady=2)
        
        self.btnTabSpoti = ctk.CTkButton(self.sidebar, text="  Spotify Download", height=sidebarBtnH, fg_color="transparent", hover_color="#1A1A1A", anchor="w", font=sidebarBtnFont, corner_radius=6, command=lambda: self.switchTab("spoti"))
        self.btnTabSpoti.pack(fill="x", padx=12, pady=2)
        
        self.btnTabWrapped = ctk.CTkButton(self.sidebar, text="  Wrapped", height=sidebarBtnH, fg_color="transparent", hover_color="#1A1A1A", anchor="w", font=sidebarBtnFont, corner_radius=6, command=lambda: self.switchTab("wrapped"))
        self.btnTabWrapped.pack(fill="x", padx=12, pady=2)
        
        self.btnTabGames = ctk.CTkButton(self.sidebar, text="  Minigames", height=sidebarBtnH, fg_color="transparent", hover_color="#1A1A1A", anchor="w", font=sidebarBtnFont, corner_radius=6, command=lambda: self.switchTab("games"))
        self.btnTabGames.pack(fill="x", padx=12, pady=2)
        
        # Spacer
        sidebarSpacer = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        sidebarSpacer.pack(fill="both", expand=True)
        
        # * Content Area
        self.contentArea = ctk.CTkFrame(self, fg_color="#0D0D0D", corner_radius=0)
        self.contentArea.grid(row=0, column=1, sticky="nsew")

        # * Footer Player (full width)
        self.footerPlayer = ctk.CTkFrame(self, fg_color="#0A0A0A", height=92, corner_radius=0)
        self.footerPlayer.grid(row=1, column=0, columnspan=2, sticky="ew")
        self.footerPlayer.pack_propagate(False)
        
        # Create critical tabs immediately for fast startup
        self.createDashboardTab()
        self.createMusicTab()
        self.createEqualizerTab()
        self.createControlTab()
        
        # Defer non-critical tabs to lazy loading (created on first access)
        self._tabsCreated = {"dash": True, "music": True, "equalizer": True, "control": True}
        self._tabsCreated.update({tab: False for tab in ["diag", "spoti", "wrapped", "games"]})
        
        self.switchTab("dash")
        # Restore EQ state tersimpan setelah semua tab terbuat
        self.after(300, self._applyLastSavedEq)

    # * Membuat UI panel Dashboard performa real-time hardware
    def createDashboardTab(self):
        tab = ctk.CTkFrame(self.contentArea, fg_color="transparent")
        self.tabs["dash"] = tab
        
        # Header area with title and subtitle
        dashHeaderFrame = ctk.CTkFrame(tab, fg_color="transparent")
        dashHeaderFrame.pack(anchor="w", pady=(0, 20))
        
        lblTitle = ctk.CTkLabel(dashHeaderFrame, text="System Overview", font=("Roboto", 28, "bold"), text_color="white")
        lblTitle.pack(anchor="w")
        
        lblSub = ctk.CTkLabel(dashHeaderFrame, text="Real-time hardware performance monitoring", font=("Roboto", 12), text_color="#555555")
        lblSub.pack(anchor="w", pady=(2, 0))
        
        self.gridContainer = ctk.CTkFrame(tab, fg_color="transparent")
        self.gridContainer.pack(fill="both", expand=True)
        
        self.gridContainer.grid_columnconfigure(0, weight=1)
        self.gridContainer.grid_columnconfigure(1, weight=1)
        self.gridContainer.grid_rowconfigure(0, weight=1)
        self.gridContainer.grid_rowconfigure(1, weight=1)
        
        self.createMonitorCard(self.gridContainer, "CPU Usage", "0%", "#FF5252", 0, 0)
        self.createMonitorCard(self.gridContainer, "RAM Usage", "0%", "#448AFF", 0, 1)
        self.createMonitorCard(self.gridContainer, "CPU Temperature", "0 C", "#FF8A80", 1, 0)
        self.createMonitorCard(self.gridContainer, "GPU Temperature", "0 C", "#80D8FF", 1, 1)

    # * Helper untuk membuat panel performa card di grid
    def createMonitorCard(self, parent, title, val, color, row, col):
        card = ctk.CTkFrame(parent, fg_color="#0F0F0F", corner_radius=10, border_width=1, border_color="#1A1A1A")
        card.grid(row=row, column=col, padx=8, pady=8, sticky="nsew")
        
        # Accent top line
        accentLine = ctk.CTkFrame(card, height=3, fg_color=color, corner_radius=2)
        accentLine.pack(fill="x", padx=20, pady=(14, 0))
        
        lblTitle = ctk.CTkLabel(card, text=title.upper(), font=("Roboto", 11, "bold"), text_color="#666666")
        lblTitle.pack(anchor="w", padx=20, pady=(10, 5))
        
        lblVal = ctk.CTkLabel(card, text=val, font=("Consolas", 40, "bold"), text_color=color)
        lblVal.pack(anchor="w", padx=20, pady=(0, 12))
        
        if not hasattr(self, "monitorWidgets"):
            self.monitorWidgets = {}
        self.monitorWidgets[title] = lblVal
        return card

    # * Membuat UI panel music player split layout dengan cover art, visualizer, & playlist
    def createMusicTab(self):
        tab = ctk.CTkFrame(self.contentArea, fg_color="transparent")
        self.tabs["music"] = tab
        
        # Main container with 2 columns matching HTML: PopularContainer | FeaturedVideo
        self.musicMainContainer = ctk.CTkFrame(tab, fg_color="transparent")
        self.musicMainContainer.pack(fill="both", expand=True)
        
        # Grid layout: Main Content (1fr) | Right Panel (380px)
        self.musicMainContainer.grid_columnconfigure(0, weight=1, minsize=400)
        self.musicMainContainer.grid_columnconfigure(1, weight=0, minsize=380)
        self.musicMainContainer.grid_rowconfigure(0, weight=1)
        
        # * Left Column: PopularContainer (Main Content)
        self.musicPopularContainer = ctk.CTkFrame(self.musicMainContainer, fg_color="transparent")
        self.musicPopularContainer.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        
        # Header with sub navigation tabs FIRST (matches HTML order)
        self.musicHeader = ctk.CTkFrame(self.musicPopularContainer, fg_color="transparent")
        self.musicHeader.pack(fill="x", pady=(0, 8))
        
        self.musicTabsFrame = ctk.CTkFrame(self.musicHeader, fg_color="transparent")
        self.musicTabsFrame.pack(fill="x")
        
        self.btnFeaturedTab = ctk.CTkButton(self.musicTabsFrame, text="Featured", height=24, fg_color=self.toastBorderColor, text_color="#0A0A0A", hover_color=self.themes[self.activeTheme][1], font=("Roboto", 10, "bold"), corner_radius=6, command=lambda: self.switchMusicSubTab("featured"))
        self.btnFeaturedTab.pack(side="left", padx=(0, 4), fill="x", expand=True)
        
        self.btnLyricsTab = ctk.CTkButton(self.musicTabsFrame, text="Lyrics", height=24, fg_color="#1A1A1A", text_color="white", hover_color="#2A2A2A", font=("Roboto", 10, "bold"), corner_radius=6, command=lambda: self.switchMusicSubTab("lyrics"))
        self.btnLyricsTab.pack(side="left", padx=4, fill="x", expand=True)
        
        # Page title AFTER tabs (matches HTML order)
        self.lblMusicHubTitle = ctk.CTkLabel(self.musicHeader, text="Music Hub", font=("Roboto", 22, "bold"), text_color="white")
        self.lblMusicHubTitle.pack(anchor="w", pady=(4, 1))
        
        self.lblMusicHubSub = ctk.CTkLabel(self.musicHeader, text="Premium digital audio experience", font=("Roboto", 11), text_color="#888888")
        self.lblMusicHubSub.pack(anchor="w")
        
        # Featured View Container (matches HTML: musicHubCenter > musicHubView)
        self.featuredView = ctk.CTkFrame(self.musicPopularContainer, fg_color="transparent")
        self.featuredView.pack(fill="both", expand=True)
        
        # PopularContainer (matches HTML: musicHubPopularContainer)
        self.popularContainer = ctk.CTkFrame(self.featuredView, fg_color="transparent")
        self.popularContainer.pack(fill="both", expand=True)
        
        # Popular Tracks Section (header + search + list)
        self.popularTracksFrame = ctk.CTkFrame(self.popularContainer, fg_color="#0F0F0F", corner_radius=12, border_width=1, border_color="#1A1A1A")
        self.popularTracksFrame.pack(fill="both", expand=True, pady=(0, 8))
        
        # Section header row
        self.popularHeader = ctk.CTkFrame(self.popularTracksFrame, fg_color="transparent")
        self.popularHeader.pack(fill="x", padx=16, pady=(12, 4))
        
        self.lblPopularTracks = ctk.CTkLabel(self.popularHeader, text="Popular Tracks", font=("Roboto", 11, "bold"), text_color="#888888")
        self.lblPopularTracks.pack(side="left")
        
        self.btnSortFav = ctk.CTkButton(self.popularHeader, text="Sort Favorites", width=100, height=24, fg_color="#141414", hover_color="#1E1E1E", text_color="#FF5252", font=("Roboto", 9, "bold"), corner_radius=6, command=self.sortPlaylistByFavorite)
        self.btnSortFav.pack(side="right")
        
        # Search Bar (inside Popular Tracks section like HTML)
        self.searchVar = tk.StringVar()
        self.searchVar.trace_add("write", self.onSearchTextChanged)
        self.entrySearch = ctk.CTkEntry(self.popularTracksFrame, placeholder_text="Search music by name...", textvariable=self.searchVar, height=32, border_color="#1A1A1A", fg_color="#141414", text_color="white", corner_radius=8)
        self.entrySearch.pack(fill="x", padx=16, pady=(0, 8))
        
        # Popular List (matches HTML: musicHubPopularList)
        self.scrollPlaylist = ctk.CTkScrollableFrame(self.popularTracksFrame, fg_color="transparent")
        self.scrollPlaylist.pack(fill="both", expand=True, padx=16, pady=(0, 12))
        
        # Audio Visualizer (between tracks and albums, matches HTML: musicHubVizOverlay)
        self.vizFrame = ctk.CTkFrame(self.popularContainer, fg_color="#0F0F0F", corner_radius=12, border_width=1, border_color="#1A1A1A")
        self.vizFrame.pack(fill="x", pady=(0, 8))
        
        self.vizBarsCanvas = tk.Canvas(self.vizFrame, bg="#0F0F0F", highlightthickness=0, height=60)  # Fixed canvas height for visualizer rendering
        self.vizBarsCanvas.pack(fill="x", padx=16, pady=8)  # Removed expand=True to prevent excessive space
        
        # Initialize visualizer blocks (16 bars with many thin segments each for LED equalizer style)
        self.vizBlocks = []
        self.numBassBars = 4
        self.numVocalBars = 6
        self.numInstrumentBars = 6
        self.numVizBars = self.numBassBars + self.numVocalBars + self.numInstrumentBars
        self.blocksPerBar = 25  # Increased number of thin segments per bar for LED equalizer style
        self.blockStates = []  # Track block states for falling animation
        
        for i in range(self.numVizBars):
            barBlocks = []
            barStates = []
            for j in range(self.blocksPerBar):
                block = self.vizBarsCanvas.create_rectangle(0, 0, 0, 0, fill=self.toastBorderColor, outline="")
                barBlocks.append(block)
                barStates.append({'active': False, 'falling': False, 'y': 0})
            self.vizBlocks.append(barBlocks)
            self.blockStates.append(barStates)
        
        # Start visualizer animation
        self.animateMusicHubVisualizer()
        
        # Albums Section inside PopularContainer (matches HTML: musicHubAlbumsContainer)
        self.albumsFrame = ctk.CTkFrame(self.popularContainer, fg_color="#0F0F0F", corner_radius=12, border_width=1, border_color="#1A1A1A")
        self.albumsFrame.pack(fill="x", pady=(0, 8))
        self.albumsFrame.configure(height=140)
        
        self.albumsHeader = ctk.CTkFrame(self.albumsFrame, fg_color="transparent")
        self.albumsHeader.pack(fill="x", padx=16, pady=(12, 4))
        
        self.lblAlbums = ctk.CTkLabel(self.albumsHeader, text="Featured Artists", font=("Roboto", 10, "bold"), text_color="#888888")
        self.lblAlbums.pack(anchor="w")
        
        # Horizontal carousel (matches HTML: musicHubAlbumsCarousel)
        self.albumsCarousel = ctk.CTkScrollableFrame(self.albumsFrame, fg_color="transparent", orientation="horizontal")
        self.albumsCarousel.pack(fill="both", expand=True, padx=16, pady=(0, 12))
        
        # Populate albums carousel
        self.populateAlbumsCarousel()
        
        # Lyrics View Container (hidden by default)
        self.lyricsView = ctk.CTkFrame(self.musicPopularContainer, fg_color="transparent")
        
        self.lyricsMainFrame = ctk.CTkFrame(self.lyricsView, fg_color="#0F0F0F", corner_radius=12, border_width=1, border_color="#1A1A1A")
        self.lyricsMainFrame.pack(fill="both", expand=True)
        
        self.lyricsHeader = ctk.CTkFrame(self.lyricsMainFrame, fg_color="transparent")
        self.lyricsHeader.pack(fill="x", padx=16, pady=(16, 12))
        
        self.lblSyncedLyrics = ctk.CTkLabel(self.lyricsHeader, text="Synced Lyrics", font=("Roboto", 14, "bold"), text_color="white")
        self.lblSyncedLyrics.pack(side="left")
        
        # Language selector dropdown for translation
        self.translateLangVar = tk.StringVar(value="Indonesian")
        self.translateLangCombo = ctk.CTkOptionMenu(
            self.lyricsHeader, 
            values=["Indonesian", "English", "Japanese", "Korean", "Spanish", "French", "German"],
            variable=self.translateLangVar,
            fg_color="#141414",
            button_color="#141414",
            button_hover_color="#1E1E1E",
            dropdown_fg_color="#141414",
            width=120,
            height=24,
            font=("Roboto", 9),
            corner_radius=6
        )
        self.translateLangCombo.pack(side="right", padx=(0, 8))
        
        self.switchTranslateID = ctk.CTkSwitch(self.lyricsHeader, text="Translate", variable=self.autoTranslateID, font=("Roboto", 10, "bold"), progress_color=self.toastBorderColor, command=self.toggleAutoTranslate)
        self.switchTranslateID.pack(side="right")
        
        # Tombol Repeat Best Part di sebelah kiri opsi Translate
        self.btnRepeatBestPart = ctk.CTkButton(
            self.lyricsHeader,
            text="Repeat Best Part",
            font=("Roboto", 10, "bold"),
            fg_color="#141414",
            hover_color="#2C2C2C",
            text_color="#AAAAAA",
            height=24,
            corner_radius=6,
            command=self.toggleRepeatBestPartMode
        )
        self.btnRepeatBestPart.pack(side="right", padx=(0, 8))
        
        self.scrollLyrics = ctk.CTkScrollableFrame(self.lyricsMainFrame, fg_color="transparent")
        self.scrollLyrics.pack(fill="both", expand=True, padx=16, pady=(0, 16))
        
        # * Right Column: FeaturedVideo (380px)
        self.musicFeaturedVideo = ctk.CTkFrame(self.musicMainContainer, fg_color="transparent")
        self.musicFeaturedVideo.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        
        # Video Container (fullscreen with rounded corners)
        self.videoFrame = ctk.CTkFrame(self.musicFeaturedVideo, fg_color="#0F0F0F", corner_radius=12, border_width=1, border_color="#1A1A1A")
        self.videoFrame.pack(fill="both", expand=True, pady=(0, 8))
        
        # Video canvas for embedded player (with padding for rounded corners)
        self.videoCanvas = tk.Canvas(self.videoFrame, bg="#000000", highlightthickness=0)
        self.videoCanvas.pack(fill="both", expand=True, padx=0, pady=0)
        self.videoCanvas.bind("<Button-1>", self.onVideoCanvasClick)
        self.drawDefaultVideoCanvas()
        
        # Video maximize state
        self.videoMaximized = False
        self.videoOriginalGrid = None  # Store original grid config
        
        # Video player state
        self.videoPlaying = False
        self.videoThread = None
        self.videoCap = None
        self.videoFramePending = False  # Prevent frame stacking during lag
        
        # Right Details (Track Info + Artist Card)
        self.rightDetails = ctk.CTkFrame(self.musicFeaturedVideo, fg_color="#0F0F0F", corner_radius=12, border_width=1, border_color="#1A1A1A")
        self.rightDetails.pack(fill="x")
        
        # Track Info Row
        self.trackInfoRow = ctk.CTkFrame(self.rightDetails, fg_color="transparent")
        self.trackInfoRow.pack(fill="x", padx=12, pady=(12, 8))
        
        self.trackMetaCol = ctk.CTkFrame(self.trackInfoRow, fg_color="transparent")
        self.trackMetaCol.pack(side="left", fill="x", expand=True)
        
        self.lblMusicTitle = ctk.CTkLabel(self.trackMetaCol, text="No Song Playing", font=("Roboto", 13, "bold"), text_color=self.toastBorderColor, anchor="w")
        self.lblMusicTitle.pack(fill="x", pady=(0, 2))
        
        self.lblMusicArtist = ctk.CTkLabel(self.trackMetaCol, text="Artist: Unknown", font=("Roboto", 10), text_color="#888888", anchor="w")
        self.lblMusicArtist.pack(fill="x")
        
        self.lblMusicHeart = ctk.CTkLabel(self.trackInfoRow, text="", font=("Roboto", 14), text_color="#FFD700")
        self.lblMusicHeart.pack(side="right")
        
        # Artist Card
        self.artistCard = ctk.CTkFrame(self.rightDetails, fg_color="#141414", corner_radius=8)
        self.artistCard.pack(fill="x", padx=12, pady=(0, 12))
        
        self.artistCardLeft = ctk.CTkFrame(self.artistCard, fg_color="transparent")
        self.artistCardLeft.pack(side="left", padx=8, pady=8)
        
        self.lblArtistArt = ctk.CTkLabel(self.artistCardLeft, text="👤", font=("Roboto", 18), width=40, height=40)
        self.lblArtistArt.pack()
        
        self.artistCardRight = ctk.CTkFrame(self.artistCard, fg_color="transparent")
        self.artistCardRight.pack(side="left", fill="x", expand=True, padx=(8, 8), pady=8)
        
        self.lblArtistGenre = ctk.CTkLabel(self.artistCardRight, text="Unknown Genre", font=("Roboto", 10, "bold"), text_color="white", anchor="w")
        self.lblArtistGenre.pack(fill="x", pady=(0, 2))
        
        self.lblArtistBio = ctk.CTkLabel(self.artistCardRight, text="Artist Biography", font=("Roboto", 9), text_color="#888888", wraplength=200, anchor="w")
        self.lblArtistBio.pack(fill="x")
        
        # * Full-width Footer Player (using global footer from setupUi)
        # self.footerPlayer is already placed at row=1, column=0, columnspan=2
        
        # Footer Left: Cover + Track Info
        self.footerLeft = ctk.CTkFrame(self.footerPlayer, fg_color="transparent")
        self.footerLeft.pack(side="left", padx=16, pady=12)
        
        self.lblMusicCover = ctk.CTkLabel(self.footerLeft, text="", width=48, height=48)
        self.lblMusicCover.pack(side="left", padx=(0, 12))
        self.drawDefaultCover()
        
        self.footerTrackInfo = ctk.CTkFrame(self.footerLeft, fg_color="transparent")
        self.footerTrackInfo.pack(side="left")
        
        self.lblMusicTitleFooter = ctk.CTkLabel(self.footerTrackInfo, text="No Song Playing", font=("Roboto", 12, "bold"), text_color="white", anchor="w")
        self.lblMusicTitleFooter.pack(fill="x")
        
        self.lblMusicArtistFooter = ctk.CTkLabel(self.footerTrackInfo, text="Artist: Unknown", font=("Roboto", 10), text_color="#888888", anchor="w")
        self.lblMusicArtistFooter.pack(fill="x")
        
        # Footer Center: Controls + Progress + Dropdowns
        self.footerCenter = ctk.CTkFrame(self.footerPlayer, fg_color="transparent")
        self.footerCenter.pack(side="left", fill="x", expand=True, padx=16, pady=12)
        
        # Playback Controls - Row 1 (buttons + progress)
        self.footerControls = ctk.CTkFrame(self.footerCenter, fg_color="transparent")
        self.footerControls.pack(fill="x")
        
        btnFooterFont = ("Roboto", 11, "bold")
        self.btnPrev = ctk.CTkButton(self.footerControls, text="⏮", width=36, height=32, fg_color="#1A1A1A", hover_color="#2A2A2A", font=btnFooterFont, corner_radius=6, command=self.musicEngine.prev)
        self.btnPrev.pack(side="left", padx=2)
        
        self.btnPlay = ctk.CTkButton(self.footerControls, text="▶", width=36, height=32, fg_color=self.toastBorderColor, text_color="#0A0A0A", hover_color=self.themes[self.activeTheme][1], font=btnFooterFont, corner_radius=6, command=self.togglePlay)
        self.btnPlay.pack(side="left", padx=2)
        
        self.btnNext = ctk.CTkButton(self.footerControls, text="⏭", width=36, height=32, fg_color="#1A1A1A", hover_color="#2A2A2A", font=btnFooterFont, corner_radius=6, command=self.musicEngine.next)
        self.btnNext.pack(side="left", padx=2)
        
        # Time labels
        self.lblTimeCurrentFooter = ctk.CTkLabel(self.footerControls, text="0:00", font=("Consolas", 9), text_color="#888888", width=35)
        self.lblTimeCurrentFooter.pack(side="left", padx=(8, 2))
        
        # Progress Bar
        self.progressBar = ctk.CTkSlider(self.footerControls, from_=0, to=100, number_of_steps=1000, progress_color=self.toastBorderColor, button_color=self.toastBorderColor, button_hover_color=self.themes[self.activeTheme][1], height=6)
        self.progressBar.pack(side="left", padx=2, fill="x", expand=True)
        self.progressBar.set(0)
        
        def onDragStart(event):
            self.isSeeking = True
        def onDragRelease(event):
            self.isSeeking = False
            self.onSeekChanged(event)
        self.progressBar.bind("<Button-1>", onDragStart)
        self.progressBar.bind("<ButtonRelease-1>", onDragRelease)
        
        self.lblTimeMaxFooter = ctk.CTkLabel(self.footerControls, text="0:00", font=("Consolas", 9), text_color="#888888", width=35)
        self.lblTimeMaxFooter.pack(side="left", padx=(2, 8))
        
        # Dropdowns (in single row with controls)
        # Song dropdown (fixed label)
        self.songOptionVar = tk.StringVar(value="Song")
        self.songOptionMenu = ctk.CTkOptionMenu(
            self.footerControls,
            values=["Folder Location"],
            variable=self.songOptionVar,
            fg_color="#141414",
            button_color="#141414",
            button_hover_color="#1E1E1E",
            dropdown_fg_color="#141414",
            width=40,
            height=24,
            font=("Roboto", 8),
            corner_radius=4,
            command=self.onSongOptionSelected,
            dynamic_resizing=False
        )
        self.songOptionMenu.pack(side="left", padx=1)
        
        # Lyric dropdown (fixed label)
        self.lyricOptionVar = tk.StringVar(value="Lyric")
        self.lyricOptionMenu = ctk.CTkOptionMenu(
            self.footerControls,
            values=["Folder Location", "This Song", "All Song"],
            variable=self.lyricOptionVar,
            fg_color="#141414",
            button_color="#141414",
            button_hover_color="#1E1E1E",
            dropdown_fg_color="#141414",
            width=40,
            height=24,
            font=("Roboto", 8),
            corner_radius=4,
            command=self.onLyricOptionSelected,
            dynamic_resizing=False
        )
        self.lyricOptionMenu.pack(side="left", padx=1)
        
        # Translate dropdown (fixed label, wider)
        self.translateOptionVar = tk.StringVar(value="Trans")
        self.translateOptionMenu = ctk.CTkOptionMenu(
            self.footerControls,
            values=["This Song", "All Song"],
            variable=self.translateOptionVar,
            fg_color="#141414",
            button_color="#141414",
            button_hover_color="#1E1E1E",
            dropdown_fg_color="#141414",
            width=50,
            height=24,
            font=("Roboto", 8),
            corner_radius=4,
            command=self.onTranslateOptionSelected,
            dynamic_resizing=False
        )
        self.translateOptionMenu.pack(side="left", padx=1)
        
        # Video dropdown (merged with resolution options)
        self.videoVar = tk.StringVar(value="Video")
        self.videoMenu = ctk.CTkOptionMenu(
            self.footerControls,
            values=["360p", "480p", "720p", "1080p", "2K", "This Song", "All Song"],
            variable=self.videoVar,
            fg_color="#141414",
            button_color="#141414",
            button_hover_color="#1E1E1E",
            dropdown_fg_color="#141414",
            width=60,
            height=24,
            font=("Roboto", 8),
            corner_radius=4,
            command=self.onVideoSelected,
            dynamic_resizing=False
        )
        self.videoMenu.pack(side="left", padx=1)
        
        # Artist dropdown (fixed label, wider)
        self.artistOptionVar = tk.StringVar(value="Artist")
        self.artistOptionMenu = ctk.CTkOptionMenu(
            self.footerControls,
            values=["This Song", "All Song"],
            variable=self.artistOptionVar,
            fg_color="#141414",
            button_color="#141414",
            button_hover_color="#1E1E1E",
            dropdown_fg_color="#141414",
            width=60,
            height=24,
            font=("Roboto", 8),
            corner_radius=4,
            command=self.onArtistOptionSelected,
            dynamic_resizing=False
        )
        self.artistOptionMenu.pack(side="left", padx=1)
        
        # Playtype dropdown
        self.playtypeVar = tk.StringVar(value="Normal")
        self.playtypeMenu = ctk.CTkOptionMenu(
            self.footerControls,
            values=["Normal", "Repeat Song", "End After Current", "Fav Boost"],
            variable=self.playtypeVar,
            fg_color="#141414",
            button_color="#141414",
            button_hover_color="#1E1E1E",
            dropdown_fg_color="#141414",
            width=100,
            height=24,
            font=("Roboto", 8),
            corner_radius=4,
            command=self.onPlaytypeSelected
        )
        self.playtypeMenu.set(self.musicEngine.playbackMode)
        self.playtypeMenu.pack(side="left", padx=(8, 1))
        
        # Lyric Overlay switch (checkmark toggle)
        self.lyricOverlayVar = tk.BooleanVar(value=False)
        self.switchLyricOverlay = ctk.CTkSwitch(self.footerControls, text="Lyric Overlay", variable=self.lyricOverlayVar, progress_color=self.toastBorderColor, font=("Roboto", 8), command=self.toggleLyricOverlay)
        self.switchLyricOverlay.pack(side="left", padx=1)
        
        # Footer Right: Volume only
        self.footerRight = ctk.CTkFrame(self.footerPlayer, fg_color="transparent")
        self.footerRight.pack(side="right", padx=16, pady=12)
        
        self.lblVol = ctk.CTkLabel(self.footerRight, text="VOL:", font=("Roboto", 8, "bold"), text_color="#888888")
        self.lblVol.pack(side="left", padx=(0, 4))
        
        self.sliderVol = ctk.CTkSlider(self.footerRight, from_=0, to=100, width=100, progress_color=self.toastBorderColor, button_color=self.toastBorderColor, height=4, command=self.onVolumeChanged)
        self.sliderVol.set(80)
        self.sliderVol.pack(side="left")
        
        # Show featured view by default
        self.featuredView.pack(fill="both", expand=True)

    # * Callback for Song dropdown
    def onSongOptionSelected(self, value):
        # Reset label back to "Song" after selection
        self.songOptionVar.set("Song")
        
        if value == "Folder Location":
            self.scrapeActiveTrackMetadata()
    
    # * Callback for Lyric dropdown
    def onLyricOptionSelected(self, value):
        # Reset label back to "Lyric" after selection
        self.lyricOptionVar.set("Lyric")
        
        if value == "Folder Location":
            # TODO: Implement folder location lyric scrape
            pass
        elif value == "This Song":
            self.scrapeActiveTrackLyrics()
        elif value == "All Song":
            self.batchScrapeAllLyrics()
    
    # * Callback for Translate dropdown
    def onTranslateOptionSelected(self, value):
        # Reset label back to "Trans" after selection
        self.translateOptionVar.set("Trans")
        
        if value == "This Song":
            self.translateCurrentTrackLyrics()
        elif value == "All Song":
            self.batchTranslateAllLyrics()
    
    # * Callback for merged Video dropdown (resolutions + actions)
    def onVideoSelected(self, value):
        # Reset label back to "Video" after selection
        self.videoVar.set("Video")
        
        # Check if it's a resolution value
        resolutions = ["360p", "480p", "720p", "1080p", "2K"]
        if value in resolutions:
            self.videoResolution = value
            self.showNotification("Video Resolution", f"Resolution set to: {value}")
        elif value == "This Song":
            self.scrapeActiveTrackVideo()
        elif value == "All Song":
            self.batchScrapeAllVideos()
    
    # * Callback for Artist dropdown
    def onArtistOptionSelected(self, value):
        # Reset label back to "Artist" after selection
        self.artistOptionVar.set("Artist")
        
        if value == "This Song":
            self.scrapeActiveTrackArtist()
        elif value == "All Song":
            self.batchScrapeAllArtists()
    
    # * Scrape artist info for current track
    def scrapeActiveTrackArtist(self):
        track = self.musicEngine.getCurrentTrack()
        if not track:
            self.showNotification("Artist", "No track playing")
            return
        
        artist = track.get("artist", "")
        if not artist:
            self.showNotification("Artist", "No artist info")
            return
        
        self.showNotification("Artist", f"Fetching info for {artist}...")
        threading.Thread(target=self._scrapeArtistBackground, args=(artist,), daemon=True).start()
    
    # * Background thread for artist scrape
    def _scrapeArtistBackground(self, artist):
        try:
            from Nexus.Core.ArtistAPI import ArtistAPI
            import json
            
            # Check cache first
            baseDir = getAppBaseDir()
            artistCacheFile = os.path.join(baseDir, "artist_cache.json")
            artistCache = {}
            
            if os.path.exists(artistCacheFile):
                try:
                    with open(artistCacheFile, "r", encoding="utf-8") as f:
                        artistCache = json.load(f)
                except:
                    pass
            
            # Check if artist already cached
            if artist in artistCache:
                result = artistCache[artist]
                if self.winfo_exists():
                    self.after(0, lambda: self._updateArtistCard(artist, result))
                    self.after(0, lambda: self.showNotification("Artist", f"Loaded from cache: {artist}"))
                return
            
            # Scrape from Wikipedia
            artistApi = ArtistAPI()
            result = artistApi.getArtistInfoNoKey(artist)
            
            if result:
                # Save to cache
                artistCache[artist] = result
                try:
                    with open(artistCacheFile, "w", encoding="utf-8") as f:
                        json.dump(artistCache, f, indent=2)
                except:
                    pass
                
                if self.winfo_exists():
                    self.after(0, lambda: self._updateArtistCard(artist, result))
                    self.after(0, lambda: self.showNotification("Artist", f"Found: {artist}"))
            elif self.winfo_exists():
                self.after(0, lambda: self.showNotification("Artist", "No artist info found"))
        except Exception as e:
            print(f"[Artist] Error: {e}")
            if self.winfo_exists():
                self.after(0, lambda: self.showNotification("Artist", f"Error: {str(e)}"))
    
    # * Update artist card UI with fetched info
    def _updateArtistCard(self, artistName, artistInfo):
        try:
            # Update genre
            genre = artistInfo.get("genre", "Unknown Genre")
            if genre:
                self.lblArtistGenre.configure(text=genre)
            
            # Update bio/description
            description = artistInfo.get("description", "Artist Biography")
            if description:
                self.lblArtistBio.configure(text=description[:200] + "..." if len(description) > 200 else description)
            
            # Update artist image if available
            imageUrl = artistInfo.get("imageUrl", "")
            if imageUrl:
                try:
                    import urllib.request
                    import io
                    from PIL import Image
                    req = urllib.request.Request(imageUrl, headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'})
                    with urllib.request.urlopen(req) as response:
                        image_data = response.read()
                    image = Image.open(io.BytesIO(image_data))
                    image = image.resize((40, 40), Image.LANCZOS)
                    ctkImage = ctk.CTkImage(image, size=(40, 40))
                    self.lblArtistArt.configure(image=ctkImage, text="")
                except Exception as e:
                    print(f"[Artist] Error loading image: {e}")
        except Exception as e:
            print(f"[Artist] Error updating card: {e}")
    
    # * Batch scrape all artists
    def batchScrapeAllArtists(self):
        self.showNotification("Artist", "Batch scrape starting in background...")
        threading.Thread(target=self._batchScrapeArtistsBackground, daemon=True).start()
    
    # * Background thread for batch artist scrape
    def _batchScrapeArtistsBackground(self):
        try:
            from Nexus.Core.ArtistAPI import ArtistAPI
            import json
            
            playlist = self.musicEngine.playlist
            if not playlist:
                return
            
            # Load cache
            baseDir = getAppBaseDir()
            artistCacheFile = os.path.join(baseDir, "artist_cache.json")
            artistCache = {}
            
            if os.path.exists(artistCacheFile):
                try:
                    with open(artistCacheFile, "r", encoding="utf-8") as f:
                        artistCache = json.load(f)
                except:
                    pass
            
            # Get unique artists
            uniqueArtists = set()
            for track in playlist:
                artist = track.get("artist", "")
                if artist:
                    uniqueArtists.add(artist)
            
            # Scrape only uncached artists
            for artist in uniqueArtists:
                if artist in artistCache:
                    continue  # Skip cached artists
                
                try:
                    result = ArtistAPI().getArtistInfoNoKey(artist)
                    if result:
                        artistCache[artist] = result
                    time.sleep(2.5)  # Longer delay to avoid 429
                except:
                    pass
            
            # Save cache
            try:
                with open(artistCacheFile, "w", encoding="utf-8") as f:
                    json.dump(artistCache, f, indent=2)
            except:
                pass
            
            if self.winfo_exists():
                self.after(0, lambda: self.showNotification("Artist", "Batch scrape completed!"))
        except Exception as e:
            print(f"[Batch Artist] Error: {e}")
    
    # * Callback for Playtype dropdown
    def onPlaytypeSelected(self, value):
        if value == "Fav Boost":
            self.musicEngine.favChanceBoost = True
            self.musicEngine.playbackMode = "Normal"
            self.showNotification("Fav Boost", "Favorite songs now have higher chance!")
        else:
            self.musicEngine.favChanceBoost = False
            self.updatePlaybackMode(value)
    
    # * Batch scrape all lyrics
    def batchScrapeAllLyrics(self):
        self.showNotification("Lyrics", "Batch scrape starting in background...")
        threading.Thread(target=self._batchScrapeLyricsBackground, daemon=True).start()
    
    # * Background thread for batch lyric scrape
    def _batchScrapeLyricsBackground(self):
        try:
            playlist = self.musicEngine.playlist
            if not playlist:
                print("[Batch Lyrics] Playlist is empty")
                return
            
            print(f"[Batch Lyrics] Starting batch scrape for {len(playlist)} tracks")
            
            for idx, track in enumerate(playlist):
                try:
                    artist = track.get("artist", "")
                    title = track.get("title", "")
                    path = track.get("path", "")
                    print(f"[Batch Lyrics] [{idx+1}/{len(playlist)}] Scraping: {artist} - {title}")
                    self._scrapeBackground(artist, title, path)
                    time.sleep(0.5)
                except Exception as e:
                    print(f"[Batch Lyrics] Error for {track.get('title', 'Unknown')}: {e}")
            
            if self.winfo_exists():
                self.after(0, lambda: self.showNotification("Lyrics", "Batch scrape completed!"))
        except Exception as e:
            print(f"[Batch Lyrics] Error: {e}")
    
    # * Batch scrape all videos
    def batchScrapeAllVideos(self):
        self.showNotification("Video", "Batch scrape starting in background...")
        threading.Thread(target=self._batchScrapeVideosBackground, daemon=True).start()
    
    # * Background thread for batch video scrape
    def _batchScrapeVideosBackground(self):
        try:
            playlist = self.musicEngine.playlist
            if not playlist:
                return
            
            # Check API key
            apiKey = self.youtubeApiKey.get()
            if not apiKey:
                if self.winfo_exists():
                    self.after(0, lambda: self.showNotification("Video", "YouTube API Key not set"))
                return
            
            for track in playlist:
                try:
                    artist = track.get("artist", "")
                    title = track.get("title", "")
                    if artist and title:
                        self._scrapeVideoBackground(artist, title, apiKey, targetTrack=track, skipIfExists=True)
                        time.sleep(3.0)  # Longer delay for YouTube API rate limit + download
                except Exception as e:
                    print(f"[Batch Video] Error for {track.get('title', 'Unknown')}: {e}")
            
            if self.winfo_exists():
                self.after(0, lambda: self.showNotification("Video", "Batch scrape completed!"))
        except Exception as e:
            print(f"[Batch Video] Error: {e}")

    # * Animate audio visualizer blocks (Music Hub) - 16 bars with 8 blocks each, frequency-based with gaps and falling animation
    def animateMusicHubVisualizer(self):
        if not hasattr(self, 'vizBarsCanvas') or not self.vizBarsCanvas.winfo_exists():
            return
        
        try:
            width = self.vizBarsCanvas.winfo_width()
            height = self.vizBarsCanvas.winfo_height()
            
            if width <= 0 or height <= 0:
                self.after(50, self.animateMusicHubVisualizer)  # Reverted to 20fps for smoother animation
                return
            
            barWidth = width / self.numVizBars
            gap = 1  # Horizontal gap between bars
            segmentHeight = 2  # Thin segments for LED equalizer style (2-3 pixels)
            verticalGap = 1  # Small vertical spacing between segments
            blockGap = 1  # Horizontal gap between segments
            
            # Get audio amplitude
            amp = getattr(self.musicEngine, 'amplitude', 0.0)
            isPlaying = self.musicEngine.isPlaying and not self.musicEngine.isPaused
            
            # Calculate active blocks for each bar based on frequency grouping
            for i, barBlocks in enumerate(self.vizBlocks):
                activeBlocks = 0
                
                if isPlaying:
                    # Bass bars (0-3): more responsive to low frequencies
                    if i < self.numBassBars:
                        bassMultiplier = 2.0 + (i * 0.2)  # Higher multiplier for bass
                        activeBlocks = int(amp * self.blocksPerBar * bassMultiplier * 1.2)
                    
                    # Vocal bars (4-9): mid-range frequencies (less affected by bass)
                    elif i < self.numBassBars + self.numVocalBars:
                        vocalIndex = i - self.numBassBars
                        vocalMultiplier = 1.5 + (vocalIndex * 0.1)  # Increased vocal multiplier
                        activeBlocks = int(amp * self.blocksPerBar * vocalMultiplier * 1.2)
                        activeBlocks = max(2, activeBlocks)  # Minimum 2 blocks untuk vocal visibility
                    
                    # Instrument bars (10-15): high frequencies (minimal bass impact)
                    else:
                        instrumentIndex = i - self.numBassBars - self.numVocalBars
                        instrumentMultiplier = 1.2 + (instrumentIndex * 0.08)  # Increased instrument multiplier
                        activeBlocks = int(amp * self.blocksPerBar * instrumentMultiplier * 1.0)
                        activeBlocks = max(2, activeBlocks)  # Minimum 2 blocks untuk instrument visibility
                else:
                    # Idle animation with random blocks
                    import random
                    if i < self.numBassBars:
                        activeBlocks = random.randint(2, 4)
                    elif i < self.numBassBars + self.numVocalBars:
                        activeBlocks = random.randint(2, 3)  # Minimum 2 blocks untuk vocal
                    else:
                        activeBlocks = random.randint(2, 3)  # Minimum 2 blocks untuk instrument
                
                # Clamp active blocks
                activeBlocks = max(0, min(activeBlocks, self.blocksPerBar))
                
                # Update block positions (stack from bottom with gaps)
                x1 = i * barWidth + gap / 2
                x2 = x1 + barWidth - gap
                
                for j, block in enumerate(barBlocks):
                    state = self.blockStates[i][j]
                    
                    if j < activeBlocks:
                        # Block is active - calculate target position
                        targetY2 = height - 2 - (j * (segmentHeight + verticalGap))
                        targetY1 = targetY2 - segmentHeight
                        
                        # Smooth transition to target position
                        if not hasattr(state, 'targetY1'):
                            state['targetY1'] = targetY1
                            state['targetY2'] = targetY2
                        
                        state['targetY1'] = targetY1
                        state['targetY2'] = targetY2
                        
                        # Smooth interpolation (lerp)
                        lerpFactor = 0.3  # Smooth transition speed
                        if not hasattr(state, 'currentY1'):
                            state['currentY1'] = targetY1
                            state['currentY2'] = targetY2
                        
                        state['currentY1'] = state['currentY1'] + (targetY1 - state['currentY1']) * lerpFactor
                        state['currentY2'] = state['currentY2'] + (targetY2 - state['currentY2']) * lerpFactor
                        
                        self.vizBarsCanvas.coords(block, x1, state['currentY1'], x2, state['currentY2'])
                        self.vizBarsCanvas.itemconfig(block, state='normal')
                        state['active'] = True
                        state['falling'] = False
                        state['y'] = state['currentY1']
                    else:
                        # Block is inactive - check if it should fall
                        if state['active'] and not state['falling']:
                            # Start falling animation
                            state['falling'] = True
                            state['y'] = height - 5
                        
                        if state['falling']:
                            # Animate falling dengan sand-like delay effect (gravity acceleration)
                            if not hasattr(state, 'falling_time'):
                                state['falling_time'] = 0
                            state['falling_time'] += 1
                            
                            # Ultra-fast falling - minimal delay
                            if state['falling_time'] < 1:
                                state['currentY1'] += 3  # Instant start
                                state['currentY2'] += 3
                            elif state['falling_time'] < 3:
                                state['currentY1'] += 6  # Fast acceleration
                                state['currentY2'] += 6
                            else:
                                fallSpeed = 8 + int((state['falling_time'] - 3) * 0.8)  # Very fast gravity
                                state['currentY1'] += fallSpeed
                                state['currentY2'] += fallSpeed
                            
                            if state['currentY1'] > height:
                                # Block fell off screen, hide it
                                self.vizBarsCanvas.itemconfig(block, state='hidden')
                                state['falling'] = False
                                state['active'] = False
                                state['falling_time'] = 0
                            else:
                                # Show falling block
                                self.vizBarsCanvas.coords(block, x1, state['currentY1'], x2, state['currentY2'])
                                self.vizBarsCanvas.itemconfig(block, state='normal')
                        else:
                            # Hide inactive block
                            self.vizBarsCanvas.itemconfig(block, state='hidden')
                            state['active'] = False
            
            self.after(50, self.animateMusicHubVisualizer)  # Reverted to 20fps for smoother animation
        except Exception:
            self.after(50, self.animateMusicHubVisualizer)

    # * Populate artists carousel with data (horizontal layout)
    def populateAlbumsCarousel(self):
        # Clear existing albums
        for widget in self.albumsCarousel.winfo_children():
            widget.destroy()
        
        # Generate artist cards from playlist
        playlist = self.musicEngine.playlist
        if not playlist:
            # Show placeholder
            placeholder = ctk.CTkLabel(self.albumsCarousel, text="No artists available", font=("Roboto", 12), text_color="#888888")
            placeholder.pack(pady=20)
            return
        
        # Extract unique artists from playlist with complete info
        artistMap = {}
        for track in playlist:
            artist = track.get("artist", "Unknown Artist")
            path = track.get("path", "")
            title = track.get("title", "")
            
            if artist not in artistMap:
                artistMap[artist] = {
                    "name": artist,
                    "path": path,
                    "title": title,
                    "tracks": []
                }
            artistMap[artist]["tracks"].append(track)
        
        self._allArtists = list(artistMap.values())
        self._loadedArtistCount = 0
        self._artistChunkSize = 5  # Load 5 artists at a time
        
        # Start lazy loading
        self._lazyLoadArtistChunk()
    
    def _lazyLoadArtistChunk(self):
        if not hasattr(self, '_allArtists') or not self._allArtists:
            return
        
        startIdx = self._loadedArtistCount
        endIdx = min(startIdx + self._artistChunkSize, len(self._allArtists))
        
        for i in range(startIdx, endIdx):
            artist = self._allArtists[i]
            self._createArtistCard(artist)
            self._loadedArtistCount += 1
            
            # Update loading progress
            total_artists = len(self._allArtists)
            if total_artists > 0:
                prog = self._loadedArtistCount / total_artists
                self._updateLoadingProgress(progress=0.5 + prog * 0.5, status=f"Loading artists... {self._loadedArtistCount}/{total_artists}")
        
        # Schedule next chunk if more artists remain
        if self._loadedArtistCount < len(self._allArtists):
            self.after(100, self._lazyLoadArtistChunk)
        else:
            # Artists loading complete
            self._loadingArtistsDone = True
            self._updateLoadingProgress(status="Artists loaded!")
            self.after(300, self._checkLoadingComplete)
    
    def _createArtistCard(self, artist):
        artistCard = ctk.CTkFrame(self.albumsCarousel, fg_color="#141414", corner_radius=8, width=100, cursor="hand2")
        artistCard.pack(side="left", padx=6)
        
        # Add click event to filter by artist
        artistCard.bind("<Button-1>", lambda e, a=artist: self.filterByArtist(a))
        
        # Try to get cover art from first track of this artist
        coverData = self.musicEngine.getCoverArt(artist["path"])
        if coverData:
            from PIL import Image, ImageTk
            import io
            try:
                image = Image.open(io.BytesIO(coverData))
                image = image.resize((60, 60), Image.LANCZOS)
                ctkImage = ctk.CTkImage(image, size=(60, 60))
                artistArt = ctk.CTkLabel(artistCard, image=ctkImage, text="", width=60, height=60)
                artistArt.bind("<Button-1>", lambda e, a=artist: self.filterByArtist(a))
            except:
                artistArt = ctk.CTkLabel(artistCard, text="🎤", font=("Roboto", 18), width=60, height=60)
                artistArt.bind("<Button-1>", lambda e, a=artist: self.filterByArtist(a))
        else:
            artistArt = ctk.CTkLabel(artistCard, text="🎤", font=("Roboto", 18), width=60, height=60)
            artistArt.bind("<Button-1>", lambda e, a=artist: self.filterByArtist(a))
        
        artistArt.pack(pady=(8, 4))
        
        # Truncate artist name if too long
        display_name = artist["name"][:10] + ".." if len(artist["name"]) > 10 else artist["name"]
        artistTitle = ctk.CTkLabel(artistCard, text=display_name, font=("Roboto", 9, "bold"), text_color="white")
        artistTitle.pack()
        artistTitle.bind("<Button-1>", lambda e, a=artist: self.filterByArtist(a))

    # * Filter playlist by artist
    def filterByArtist(self, artist):
        artist_name = artist["name"]
        
        # Filter playlist to show only tracks from this artist
        filtered_tracks = [track for track in self.musicEngine.playlist 
                          if track.get("artist") == artist_name]
        
        if filtered_tracks:
            # Temporarily replace playlist with filtered tracks
            self.originalPlaylist = self.musicEngine.playlist.copy()
            self.musicEngine.playlist = filtered_tracks
            self.refreshPlaylistUI()
            self.showBackButton()
            self.showNotification("Artist", f"Showing {len(filtered_tracks)} tracks from '{artist_name}'")
        else:
            self.showNotification("Artist", "No tracks found for this artist")

    # * Show back button after filtering
    def showBackButton(self):
        # Check if back button already exists
        if hasattr(self, 'backButton') and self.backButton.winfo_exists():
            return
        
        # Create back button in popular header
        self.backButton = ctk.CTkButton(self.popularHeader, text="← Back", width=60, height=24, 
                                        font=("Roboto", 9, "bold"), fg_color="#141414", hover_color="#1E1E1E",
                                        text_color="white", corner_radius=6, command=self.restorePlaylist)
        self.backButton.pack(side="right", padx=(8, 0))

    # * Restore original playlist
    def restorePlaylist(self):
        if hasattr(self, 'originalPlaylist'):
            self.musicEngine.playlist = self.originalPlaylist
            self.refreshPlaylistUI()
            if hasattr(self, 'backButton') and self.backButton.winfo_exists():
                self.backButton.destroy()
            self.showNotification("Playlist", "Showing all tracks")

    # * Switch between Featured and Lyrics sub-tabs
    def switchMusicSubTab(self, tab):
        if tab == "featured":
            # Show Featured: PopularContainer (Tracks + Visualizer + Albums)
            self.featuredView.pack(fill="both", expand=True)
            self.lyricsView.pack_forget()
            self.btnFeaturedTab.configure(fg_color=self.toastBorderColor, text_color="#0A0A0A")
            self.btnLyricsTab.configure(fg_color="#1A1A1A", text_color="white")
        else:
            # Show Lyrics: Only Synced Lyrics panel, hide Popular/Albums/Visualizer
            self.featuredView.pack_forget()
            self.lyricsView.pack(fill="both", expand=True)
            self.btnFeaturedTab.configure(fg_color="#1A1A1A", text_color="white")
            self.btnLyricsTab.configure(fg_color=self.toastBorderColor, text_color="#0A0A0A")
            
            # Refresh lyrics display
            self.displayLyrics()

    # * Menggambar placeholder logo default cover art jika lagu tidak memiliki metadata cover
    def drawDefaultCover(self):
        try:
            logoPath = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "logo.png")
            if os.path.exists(logoPath):
                pilImg = Image.open(logoPath).resize((48, 48), Image.LANCZOS)
                ctkImg = ctk.CTkImage(pilImg, size=(48, 48))
                self.lblMusicCover.configure(image=ctkImg, text="")
            else:
                self.lblMusicCover.configure(text="🎵", font=("Roboto", 24))
        except Exception:
            self.lblMusicCover.configure(text="🎵", font=("Roboto", 24))

    # * Menggambar placeholder untuk video canvas
    def drawDefaultVideoCanvas(self):
        try:
            self.videoCanvas.delete("all")
            w = self.videoCanvas.winfo_width()
            h = self.videoCanvas.winfo_height()
            if w < 10 or h < 10:
                self.after(100, self.drawDefaultVideoCanvas)
                return
            
            # Draw full rectangle background instead of line-by-line gradient
            bg_color = "#141414"
            self.videoCanvas.create_rectangle(0, 0, w, h, fill=bg_color, outline="")
            
            # Draw placeholder text centered
            self.videoCanvas.create_text(w//2, h//2, text="No Video", fill="#666666", font=("Roboto", 14))
            self.videoCanvas.create_text(w//2, h//2 + 25, text="Click 'Scrape Video' to fetch official music video", fill="#444444", font=("Roboto", 10))
        except Exception:
            pass

    # * Menggambar cover art kustom dari data bytes metadata
    def drawCoverForTrack(self, track):
        path = track["path"]
        # Generate cache key from file path
        cacheKey = hashlib.md5(path.encode()).hexdigest()
        cachePath = os.path.join(self._coverArtDiskCacheDir, f"{cacheKey}_48.png")
        
        coverData = None
        
        # Check memory cache first
        if path in self._coverArtCache:
            coverData = self._coverArtCache[path]
        # Check disk cache
        elif os.path.exists(cachePath):
            try:
                with open(cachePath, 'rb') as f:
                    coverData = f.read()
                self._coverArtCache[path] = coverData  # Load into memory cache
            except Exception:
                pass
        
        # If not in cache, extract and save
        if not coverData:
            coverData = self.musicEngine.getCoverArt(path)
            if coverData:
                # Save to disk cache
                try:
                    with open(cachePath, 'wb') as f:
                        f.write(coverData)
                except Exception:
                    pass
                self._coverArtCache[path] = coverData
        
        if coverData:
            try:
                pilImg = Image.open(io.BytesIO(coverData))
                # Limit image size to prevent memory issues
                if pilImg.size[0] > 1024 or pilImg.size[1] > 1024:
                    pilImg.thumbnail((1024, 1024), Image.LANCZOS)
                pilImg = pilImg.resize((48, 48), Image.LANCZOS)
                ctkImg = ctk.CTkImage(pilImg, size=(48, 48))
                self.lblMusicCover.configure(image=ctkImg, text="")
            except Exception:
                self.drawDefaultCover()
        else:
            self.drawDefaultCover()

    # * Membuat UI panel Equalizer Studio interaktif dengan Neon Curve yang mengikuti Hz bar
    def createEqualizerTab(self):
        tab = ctk.CTkFrame(self.contentArea, fg_color="transparent")
        self.tabs["equalizer"] = tab
        
        # Header with subtitle
        eqHeaderFrame = ctk.CTkFrame(tab, fg_color="transparent")
        eqHeaderFrame.pack(anchor="w", pady=(0, 15))
        
        lblTitle = ctk.CTkLabel(eqHeaderFrame, text="Equalizer Studio", font=("Roboto", 28, "bold"), text_color="white")
        lblTitle.pack(anchor="w")
        
        lblSub = ctk.CTkLabel(eqHeaderFrame, text="Fine-tune audio frequency bands", font=("Roboto", 12), text_color="#555555")
        lblSub.pack(anchor="w", pady=(2, 0))
        
        self.eqContainer = ctk.CTkFrame(tab, fg_color="#0F0F0F", corner_radius=10, border_width=1, border_color="#1A1A1A")
        self.eqContainer.pack(fill="both", expand=True, padx=10, pady=10)
        
        # Header preset selector
        presetFrame = ctk.CTkFrame(self.eqContainer, fg_color="transparent")
        presetFrame.pack(fill="x", padx=30, pady=(20, 10))
        
        lblPreset = ctk.CTkLabel(presetFrame, text="PRESETS:", font=("Roboto", 11, "bold"), text_color="#555555")
        lblPreset.pack(side="left", padx=(0, 10))
        
        self.optPreset = ctk.CTkOptionMenu(presetFrame, values=["Flat", "Bass Boost", "Vocal Boost", "Electronic", "Rock", "V-Shape", "Custom"], fg_color="#141414", button_color="#141414", button_hover_color="#1E1E1E", dropdown_fg_color="#141414", command=self.applyEqPreset)
        self.optPreset.pack(side="left")
        # Don't set preset here - let _applyLastSavedEq handle it to avoid resetting to Flat
        
        # Audio settings frame (sample rate + output device)
        audioSettingsFrame = ctk.CTkFrame(self.eqContainer, fg_color="transparent")
        audioSettingsFrame.pack(fill="x", padx=30, pady=(10, 10))
        
        # Sample rate selector
        lblSampleRate = ctk.CTkLabel(audioSettingsFrame, text="Sample Rate:", font=("Roboto", 11, "bold"), text_color="#555555")
        lblSampleRate.pack(side="left", padx=(0, 10))
        
        self.optSampleRate = ctk.CTkOptionMenu(audioSettingsFrame, values=["44100 Hz", "48000 Hz", "96000 Hz", "192000 Hz"], fg_color="#141414", button_color="#141414", button_hover_color="#1E1E1E", dropdown_fg_color="#141414", command=self.onSampleRateChanged, width=120)
        self.optSampleRate.pack(side="left", padx=(0, 20))
        self.optSampleRate.set("44100 Hz")
        
        # Output device selector
        lblOutputDevice = ctk.CTkLabel(audioSettingsFrame, text="Output Device:", font=("Roboto", 11, "bold"), text_color="#555555")
        lblOutputDevice.pack(side="left", padx=(0, 10))
        
        self.optOutputDevice = ctk.CTkOptionMenu(audioSettingsFrame, values=["Default"], fg_color="#141414", button_color="#141414", button_hover_color="#1E1E1E", dropdown_fg_color="#141414", command=self.onOutputDeviceChanged, width=200)
        self.optOutputDevice.pack(side="left")
        self.optOutputDevice.set("Default")
        
        # Advanced DSP frame
        advDspFrame = ctk.CTkFrame(self.eqContainer, fg_color="transparent")
        advDspFrame.pack(fill="x", padx=30, pady=(10, 10))
        
        # Harmonic Exciter
        harmonicFrame = ctk.CTkFrame(advDspFrame, fg_color="transparent")
        harmonicFrame.pack(side="left", padx=(0, 20))
        
        self.switchHarmonicExciter = ctk.CTkSwitch(harmonicFrame, text="Harmonic", variable=ctk.BooleanVar(value=False), font=("Roboto", 10, "bold"), progress_color=self.toastBorderColor, command=self.onHarmonicExciterToggle)
        self.switchHarmonicExciter.pack(anchor="w")
        
        harmonicControls = ctk.CTkFrame(harmonicFrame, fg_color="transparent")
        harmonicControls.pack(anchor="w", pady=(5, 0))
        
        lblHarmonicAmount = ctk.CTkLabel(harmonicControls, text="Amount:", font=("Roboto", 9), text_color="#888888")
        lblHarmonicAmount.pack(side="left", padx=(0, 3))
        
        self.sliderHarmonicAmount = ctk.CTkSlider(harmonicControls, from_=0, to=1, width=50, command=self.onHarmonicAmountChanged)
        self.sliderHarmonicAmount.set(0.3)
        self.sliderHarmonicAmount.pack(side="left")
        
        # Dynamic Range Expander
        dynamicFrame = ctk.CTkFrame(advDspFrame, fg_color="transparent")
        dynamicFrame.pack(side="left", padx=(0, 20))
        
        self.switchDynamicExpander = ctk.CTkSwitch(dynamicFrame, text="Dynamic", variable=ctk.BooleanVar(value=False), font=("Roboto", 10, "bold"), progress_color=self.toastBorderColor, command=self.onDynamicExpanderToggle)
        self.switchDynamicExpander.pack(anchor="w")
        
        dynamicControls = ctk.CTkFrame(dynamicFrame, fg_color="transparent")
        dynamicControls.pack(anchor="w", pady=(5, 0))
        
        lblDynamicRatio = ctk.CTkLabel(dynamicControls, text="Ratio:", font=("Roboto", 9), text_color="#888888")
        lblDynamicRatio.pack(side="left", padx=(0, 3))
        
        self.sliderDynamicRatio = ctk.CTkSlider(dynamicControls, from_=1, to=10, width=50, command=self.onDynamicRatioChanged)
        self.sliderDynamicRatio.set(2.0)
        self.sliderDynamicRatio.pack(side="left")
        
        # Sub-bass Synthesis
        subBassFrame = ctk.CTkFrame(advDspFrame, fg_color="transparent")
        subBassFrame.pack(side="left", padx=(0, 20))
        
        self.switchSubBass = ctk.CTkSwitch(subBassFrame, text="Sub-Bass", variable=ctk.BooleanVar(value=False), font=("Roboto", 10, "bold"), progress_color=self.toastBorderColor, command=self.onSubBassToggle)
        self.switchSubBass.pack(anchor="w")
        
        subBassControls = ctk.CTkFrame(subBassFrame, fg_color="transparent")
        subBassControls.pack(anchor="w", pady=(5, 0))
        
        lblSubBassAmount = ctk.CTkLabel(subBassControls, text="Amount:", font=("Roboto", 9), text_color="#888888")
        lblSubBassAmount.pack(side="left", padx=(0, 3))
        
        self.sliderSubBassAmount = ctk.CTkSlider(subBassControls, from_=0, to=1, width=50, command=self.onSubBassAmountChanged)
        self.sliderSubBassAmount.set(0.4)
        self.sliderSubBassAmount.pack(side="left", padx=(0, 8))
        
        lblSubBassFreq = ctk.CTkLabel(subBassControls, text="Freq:", font=("Roboto", 9), text_color="#888888")
        lblSubBassFreq.pack(side="left", padx=(0, 3))
        
        self.sliderSubBassFreq = ctk.CTkSlider(subBassControls, from_=20, to=100, width=50, command=self.onSubBassFreqChanged)
        self.sliderSubBassFreq.set(50)
        self.sliderSubBassFreq.pack(side="left")
        
        # Multiband Compressor
        self.switchMultibandComp = ctk.CTkSwitch(advDspFrame, text="Multiband Comp", variable=ctk.BooleanVar(value=False), font=("Roboto", 10, "bold"), progress_color=self.toastBorderColor, command=self.onMultibandCompToggle)
        self.switchMultibandComp.pack(side="left", padx=(0, 20))
        
        # Vocal Remover
        vocalRemoverFrame = ctk.CTkFrame(advDspFrame, fg_color="transparent")
        vocalRemoverFrame.pack(side="left")
        
        self.switchVocalRemover = ctk.CTkSwitch(vocalRemoverFrame, text="Vocal", variable=ctk.BooleanVar(value=False), font=("Roboto", 10, "bold"), progress_color=self.toastBorderColor, command=self.onVocalRemoverToggle)
        self.switchVocalRemover.pack(anchor="w")
        
        vocalControls = ctk.CTkFrame(vocalRemoverFrame, fg_color="transparent")
        vocalControls.pack(anchor="w", pady=(5, 0))
        
        self.vocalModeVar = tk.StringVar(value="remove")
        self.vocalModeMenu = ctk.CTkOptionMenu(vocalControls, values=["Remove", "Isolate"], variable=self.vocalModeVar, width=65, height=22, font=("Roboto", 9), corner_radius=4, command=self.onVocalModeChange)
        self.vocalModeMenu.pack(side="left", padx=(0, 5))
        
        self.vocalAttSlider = ctk.CTkSlider(vocalControls, from_=0, to=100, width=50, command=self.onVocalAttenuationChange)
        self.vocalAttSlider.set(75)
        self.vocalAttSlider.pack(side="left", padx=(0, 5))
        
        self.vocalAttLabel = ctk.CTkLabel(vocalControls, text="75%", font=("Roboto", 9), text_color="#888888", width=25)
        self.vocalAttLabel.pack(side="left")
        
        # Frame untuk aksi custom preset (Save, List dropdown, Delete)
        self.customPresetActionsFrame = ctk.CTkFrame(presetFrame, fg_color="transparent")
        # Secara default disembunyikan karena preset awal adalah Flat
        
        self.btnSavePreset = ctk.CTkButton(self.customPresetActionsFrame, text="Save", width=60, height=28, fg_color="#00E676", hover_color="#00C853", font=("Roboto", 10, "bold"), text_color="black", command=self.saveCustomEqPresetByName)
        self.btnSavePreset.pack(side="left", padx=(10, 5))
        
        self.customPresetCombo = ctk.CTkOptionMenu(self.customPresetActionsFrame, values=["No Custom Presets"], fg_color="#141414", button_color="#141414", button_hover_color="#1E1E1E", dropdown_fg_color="#141414", command=self.applyCustomPresetByName, width=120)
        self.customPresetCombo.pack(side="left", padx=5)
        
        self.btnDeletePreset = ctk.CTkButton(self.customPresetActionsFrame, text="Delete", width=60, height=28, fg_color="#FF1744", hover_color="#D50000", font=("Roboto", 10, "bold"), text_color="white", command=self.deleteCustomEqPresetByName)
        self.btnDeletePreset.pack(side="left", padx=5)
        
        # Neon frequency graph curve
        self.eqCanvas = tk.Canvas(self.eqContainer, bg="#0C0C0C", height=160, highlightthickness=0)
        self.eqCanvas.pack(fill="x", padx=30, pady=10)
        
        # Sliders grid
        self.slidersGrid = ctk.CTkFrame(self.eqContainer, fg_color="transparent")
        self.slidersGrid.pack(fill="both", expand=True, padx=30, pady=20)
        
        self.eqBands = ["31 Hz", "62 Hz", "125 Hz", "250 Hz", "500 Hz", "1 kHz", "2 kHz", "4 kHz", "8 kHz", "16 kHz"]
        self.eqSliders = []
        
        for idx, band in enumerate(self.eqBands):
            self.slidersGrid.grid_columnconfigure(idx, weight=1)
            
            bandFrame = ctk.CTkFrame(self.slidersGrid, fg_color="transparent")
            bandFrame.grid(row=0, column=idx, sticky="nsew")
            
            lblVal = ctk.CTkLabel(bandFrame, text="0 dB", font=("Consolas", 10), text_color="#00E676")
            lblVal.pack(pady=(0, 5))
            
            slider = ctk.CTkSlider(bandFrame, from_=-12, to=12, number_of_steps=24, orientation="vertical", width=20, height=220, progress_color="#00E676", button_color="#00E676", command=lambda val, i=idx, l=lblVal: self.onEqSliderMoved(val, i, l))
            slider.pack()
            # Don't set slider to 0 here - let _applyLastSavedEq handle it
            slider.set(0)
            
            lblBand = ctk.CTkLabel(bandFrame, text=band, font=("Roboto", 11, "bold"), text_color="#888888")
            lblBand.pack(pady=(5, 0))
            
            self.eqSliders.append(slider)
            
        self.eqCanvas.bind("<Configure>", lambda e: self.drawEqCurve())
        self.drawEqCurve()

    # * Memperbarui angka desibel visual dan menggambar ulang kurva grafik equalizer
    def onEqSliderMoved(self, val, idx, labelWidget):
        dbVal = int(val)
        labelWidget.configure(text=f"{dbVal} dB" if dbVal <= 0 else f"+{dbVal} dB")
        self.drawEqCurve()
        self.optPreset.set("Custom")
        self.customPresetActionsFrame.pack(side="left", padx=10)
        
        if hasattr(self.musicEngine, "equalizerEngine"):
            self.musicEngine.equalizerEngine.setBandGain(idx, float(dbVal))
        if not hasattr(self.musicEngine, "eqBandValues"):
            self.musicEngine.eqBandValues = [0.0] * 10
        self.musicEngine.eqBandValues[idx] = float(dbVal)
        if idx == 0:
            self.musicEngine.eqBassVal = float(dbVal)
        self.saveUserSettings()

    # * Menggambar kurva neon hijau meliuk yang presisi mengikuti tingkat slider dB band Hz
    def drawEqCurve(self):
        if not hasattr(self, "eqCanvas") or not self.eqCanvas.winfo_exists():
            return
            
        self.eqCanvas.delete("all")
        width = self.eqCanvas.winfo_width()
        height = self.eqCanvas.winfo_height()
        if width < 10:
            width = 600
        if height < 10:
            height = 160
            
        numSliders = len(self.eqSliders)
        if numSliders == 0:
            return
            
        # Lebar per kolom berdasarkan ukuran canvas yang sudah diketahui
        colWidth = width / numSliders
        
        # Menggambar garis grid horizontal latar belakang
        for db in [-12, -6, 0, 6, 12]:
            y = int((12 - db) / 24 * (height - 40)) + 20
            self.eqCanvas.create_line(0, y, width, y, fill="#252525", dash=(4, 4))
            self.eqCanvas.create_text(25, y, text=f"{db:+} dB" if db != 0 else "0 dB", fill="#666666", font=("Consolas", 8))
            
        # Hitung titik berdasarkan kolom - lebih akurat dari winfo_rootx
        points = []
        for i, slider in enumerate(self.eqSliders):
            val = slider.get()
            x = (i + 0.5) * colWidth
            y = int((12 - val) / 24 * (height - 40)) + 20
            points.append((x, y))
            self.eqCanvas.create_line(x, 0, x, height, fill="#202020", dash=(2, 2))
            
        # Menggambar kurva spline neon hijau dinamis yang bergelombang mulus
        if len(points) > 1:
            flatPoints = []
            for x, y in points:
                flatPoints.extend([x, y])
            
            self.eqCanvas.create_line(flatPoints, fill="#00FF88", width=5, smooth=True, splinesteps=36)
            self.eqCanvas.create_line(flatPoints, fill="#00E676", width=3, smooth=True, splinesteps=36)
            
            # Menggambar lingkaran bersinar pada titik node
            for x, y in points:
                self.eqCanvas.create_oval(x-5, y-5, x+5, y+5, fill="#00FF88", outline="")
                self.eqCanvas.create_oval(x-2, y-2, x+2, y+2, fill="white", outline="")

    # * Mengubah sample rate audio
    def onSampleRateChanged(self, value):
        rate = int(value.replace(" Hz", ""))
        success = self.musicEngine.setTargetSampleRate(rate)
        if success:
            self.showNotification("Audio Settings", f"Sample rate set to {rate} Hz")
            self.saveUserSettings()
        else:
            self.showNotification("Audio Settings", "Failed to change sample rate")

    # * Mengubah output device audio
    def onOutputDeviceChanged(self, value):
        if value == "Default":
            success = self.musicEngine.setOutputDevice(None)
            if success:
                self.showNotification("Audio Settings", "Output device set to Default")
                self.saveUserSettings()
        else:
            # Parse device index from value (format: "Device Name (Index)")
            try:
                idx = int(value.split("(")[-1].rstrip(")"))
                success = self.musicEngine.setOutputDevice(idx)
                if success:
                    self.showNotification("Audio Settings", f"Output device changed")
                    self.saveUserSettings()
                else:
                    self.showNotification("Audio Settings", "Failed to change output device")
            except Exception:
                pass

    # * Refresh output device list
    def refreshOutputDevices(self):
        devices = self.musicEngine.getOutputDevices()
        deviceNames = ["Default"]
        for device in devices:
            deviceNames.append(f"{device['name']} ({device['index']})")
        if hasattr(self, "optOutputDevice"):
            self.optOutputDevice.configure(values=deviceNames)

    # * Harmonic Exciter toggle
    def onHarmonicExciterToggle(self):
        enabled = self.switchHarmonicExciter.get()
        self.musicEngine.harmonicExciter.setEnabled(enabled)
        self.saveUserSettings()

    # * Harmonic Exciter amount
    def onHarmonicAmountChanged(self, val):
        self.musicEngine.harmonicExciter.setParameters(amount=float(val))
        self.saveUserSettings()

    # * Dynamic Range Expander toggle
    def onDynamicExpanderToggle(self):
        enabled = self.switchDynamicExpander.get()
        self.musicEngine.dynamicRangeExpander.setEnabled(enabled)
        self.saveUserSettings()

    # * Dynamic Range Expander ratio
    def onDynamicRatioChanged(self, val):
        self.musicEngine.dynamicRangeExpander.setParameters(ratio=float(val))
        self.saveUserSettings()

    # * Sub-bass Synthesis toggle
    def onSubBassToggle(self):
        enabled = self.switchSubBass.get()
        self.musicEngine.subBassSynthesizer.setEnabled(enabled)
        self.saveUserSettings()

    # * Sub-bass amount
    def onSubBassAmountChanged(self, val):
        self.musicEngine.subBassSynthesizer.setParameters(amount=float(val))
        self.saveUserSettings()

    # * Sub-bass frequency
    def onSubBassFreqChanged(self, val):
        self.musicEngine.subBassSynthesizer.setParameters(freq=float(val))
        self.saveUserSettings()

    # * Multiband Compressor toggle
    def onMultibandCompToggle(self):
        enabled = self.switchMultibandComp.get()
        self.musicEngine.multibandCompressor.setEnabled(enabled)
        self.saveUserSettings()

    # * Vocal Remover toggle
    def onVocalRemoverToggle(self):
        enabled = self.switchVocalRemover.get()
        self.musicEngine.vocalRemoverEnabled = enabled
        self.musicEngine.vocalRemover.setEnabled(enabled)
        
        # Update mode when toggled
        mode = self.vocalModeVar.get().lower()
        self.musicEngine.vocalRemover.setMode(mode)
        
        if enabled:
            mode_text = "Vocal remover" if mode == "remove" else "Vocal isolator"
            self.showNotification("Vocal", f"{mode_text} enabled (Phase Cancellation)")
        else:
            self.showNotification("Vocal", "Vocal processing disabled")
        self.saveUserSettings()
    
    # * Vocal mode change
    def onVocalModeChange(self, value):
        mode = value.lower()
        self.musicEngine.vocalRemover.setMode(mode)
        
        # If vocal remover is enabled, show notification
        if self.switchVocalRemover.get():
            mode_text = "Vocal remover" if mode == "remove" else "Vocal isolator"
            self.showNotification("Vocal", f"Switched to {mode_text}")
        
        self.saveUserSettings()
    
    # * Vocal attenuation change
    def onVocalAttenuationChange(self, value):
        # value: 0 to 100 (percentage)
        attenuation = value / 100.0
        self.musicEngine.vocalRemover.setAttenuation(attenuation)
        self.vocalAttLabel.configure(text=f"{int(value)}%")
        self.saveUserSettings()

    # * Menerapkan nilai desibel preset audio kustom secara instan
    def applyEqPreset(self, preset):
        if preset == "Custom":
            self.customPresetActionsFrame.pack(side="left", padx=10)
            self.updateCustomPresetCombo()
            selected = self.customPresetCombo.get()
            if selected and selected not in ["No Custom Presets", "Pilih Preset"]:
                self.applyCustomPresetByName(selected)
            return
        else:
            if hasattr(self, "customPresetActionsFrame"):
                self.customPresetActionsFrame.pack_forget()

        presets = {
            "Flat": [0, 0, 0, 0, 0, 0, 0, 0, 0, 0],
            "Bass Boost": [8, 7, 5, 2, 0, 0, 0, 0, 0, 0],
            "Vocal Boost": [-3, -2, -1, 1, 3, 5, 6, 4, 2, -1],
            "Electronic": [6, 5, 3, 0, -2, 1, 3, 5, 6, 7],
            "Rock": [5, 4, 2, -1, -2, 0, 1, 3, 4, 5],
            "V-Shape": [9.1, 10.7, 6.5, 2.7, 1.5, -2.2, 3.1, 5.1, 6.5, 8.1]
        }
        
        values = presets.get(preset, [0, 0, 0, 0, 0, 0, 0, 0, 0, 0])
        for idx, val in enumerate(values):
            if idx < len(self.eqSliders):
                self.eqSliders[idx].set(val)
                for child in self.slidersGrid.winfo_children():
                    info = child.grid_info()
                    if info.get("column") == idx:
                        for subchild in child.winfo_children():
                            if isinstance(subchild, ctk.CTkLabel) and "Hz" not in subchild.cget("text"):
                                subchild.configure(text=f"{int(val)} dB" if val <= 0 else f"+{int(val)} dB")
                                
        self.drawEqCurve()
        if hasattr(self.musicEngine, "equalizerEngine"):
            self.musicEngine.equalizerEngine.setAllGains(values)
        if not hasattr(self.musicEngine, "eqBandValues"):
            self.musicEngine.eqBandValues = [0.0] * 10
        self.musicEngine.eqBandValues = [float(v) for v in values]
        self.musicEngine.eqBassVal = float(values[0])
        self.saveUserSettings()

    # * Membaca daftar preset kustom tersimpan dari berkas JSON kustom
    def loadCustomPresetsList(self):
        import json
        import os
        presetPath = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "nexus_custom_presets_dict.json")
        if not os.path.exists(presetPath):
            return {}
        try:
            with open(presetPath, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}

    # * Menyimpan seluruh preset kustom tersimpan ke berkas JSON kustom
    def saveCustomPresetsList(self, presetsDict):
        import json
        import os
        presetPath = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "nexus_custom_presets_dict.json")
        try:
            with open(presetPath, "w", encoding="utf-8") as f:
                json.dump(presetsDict, f, ensure_ascii=False)
            return True
        except Exception:
            return False

    # * Menyimpan preset equalizer kustom baru dengan dialog input nama
    def saveCustomEqPresetByName(self):
        dialog = ctk.CTkInputDialog(text="Masukkan nama preset kustom:", title="Simpan Preset")
        presetName = dialog.get_input()
        if not presetName or not presetName.strip():
            return
        presetName = presetName.strip()
        
        values = [slider.get() for slider in self.eqSliders]
        presets = self.loadCustomPresetsList()
        presets[presetName] = values
        if self.saveCustomPresetsList(presets):
            self.showNotification("Equalizer", f"Preset '{presetName}' berhasil disimpan!")
            self.updateCustomPresetCombo()
            self.customPresetCombo.set(presetName)
        else:
            self.showNotification("Equalizer", "Gagal menyimpan preset kustom!")

    # * Menghapus preset equalizer kustom yang terpilih saat ini
    def deleteCustomEqPresetByName(self):
        selectedName = self.customPresetCombo.get()
        if not selectedName or selectedName in ["No Custom Presets", "Pilih Preset"]:
            self.showNotification("Equalizer", "Tidak ada preset yang dipilih untuk dihapus!")
            return
            
        presets = self.loadCustomPresetsList()
        if selectedName in presets:
            del presets[selectedName]
            self.saveCustomPresetsList(presets)
            self.showNotification("Equalizer", f"Preset '{selectedName}' berhasil dihapus!")
            self.updateCustomPresetCombo()
            if hasattr(self, "optPreset"):
                self.optPreset.set("Flat")
                self.applyEqPreset("Flat")
        else:
            self.showNotification("Equalizer", "Preset tidak ditemukan!")

    # * Menerapkan nilai preset kustom berdasarkan nama preset yang dipilih
    def applyCustomPresetByName(self, presetName):
        if presetName in ["No Custom Presets", "Pilih Preset"]:
            return
            
        presets = self.loadCustomPresetsList()
        if presetName not in presets:
            return
            
        values = presets[presetName]
        if len(values) != len(self.eqSliders):
            self.showNotification("Equalizer", "Format data preset tidak cocok!")
            return
            
        for idx, val in enumerate(values):
            self.eqSliders[idx].set(val)
            for child in self.slidersGrid.winfo_children():
                info = child.grid_info()
                if info.get("column") == idx:
                    for subchild in child.winfo_children():
                        if isinstance(subchild, ctk.CTkLabel) and "Hz" not in subchild.cget("text"):
                            subchild.configure(text=f"{int(val)} dB" if val <= 0 else f"+{int(val)} dB")
                            
        self.drawEqCurve()
        if hasattr(self.musicEngine, "equalizerEngine"):
            self.musicEngine.equalizerEngine.setAllGains(values)
        self.musicEngine.eqBandValues = [float(v) for v in values]
        self.musicEngine.eqBassVal = float(values[0])
        self.saveUserSettings()

    # * Memperbarui daftar opsi pada dropdown preset kustom tersimpan
    def updateCustomPresetCombo(self):
        presets = self.loadCustomPresetsList()
        names = list(presets.keys())
        if not names:
            self.customPresetCombo.configure(values=["No Custom Presets"])
            self.customPresetCombo.set("No Custom Presets")
        else:
            self.customPresetCombo.configure(values=names)
            self.customPresetCombo.set(names[0])

    # * Restore EQ state terakhir dari nexus_settings.json saat startup
    def _applyLastSavedEq(self):
        try:
            savedVals = getattr(self, "_savedEqBandValues", None)
            savedPreset = getattr(self, "_savedEqPreset", "Flat")
            if savedVals and len(savedVals) == len(self.eqSliders):
                for idx, val in enumerate(savedVals):
                    self.eqSliders[idx].set(val)
                    for child in self.slidersGrid.winfo_children():
                        info = child.grid_info()
                        if info.get("column") == idx:
                            for subchild in child.winfo_children():
                                if isinstance(subchild, ctk.CTkLabel) and "Hz" not in subchild.cget("text"):
                                    subchild.configure(text=f"{int(val)} dB" if val <= 0 else f"+{int(val)} dB")
                if hasattr(self.musicEngine, "equalizerEngine"):
                    self.musicEngine.equalizerEngine.setAllGains(savedVals)
                self.musicEngine.eqBandValues = [float(v) for v in savedVals]
                self.musicEngine.eqBassVal = float(savedVals[0])
            if hasattr(self, "optPreset"):
                self.optPreset.set(savedPreset)
                if savedPreset == "Custom":
                    self.customPresetActionsFrame.pack(side="left", padx=10)
                    self.updateCustomPresetCombo()
            self.drawEqCurve()
        except Exception:
            pass

    # * Membuat UI panel Control Center berisi modifikasi Toast Notification & OSD
    def createControlTab(self):
        tab = ctk.CTkFrame(self.contentArea, fg_color="transparent")
        self.tabs["control"] = tab
        
        # Header with subtitle
        ctrlHeaderFrame = ctk.CTkFrame(tab, fg_color="transparent")
        ctrlHeaderFrame.pack(anchor="w", pady=(0, 15))
        
        lblTitle = ctk.CTkLabel(ctrlHeaderFrame, text="Control Center", font=("Roboto", 28, "bold"), text_color="white")
        lblTitle.pack(anchor="w")
        
        lblSub = ctk.CTkLabel(ctrlHeaderFrame, text="Hardware settings, themes, notifications & network", font=("Roboto", 12), text_color="#555555")
        lblSub.pack(anchor="w", pady=(2, 0))
        
        # * CTkScrollableFrame to avoid cutoff issues on lower resolution screens
        self.ctrlContainer = ctk.CTkScrollableFrame(tab, fg_color="#0F0F0F", corner_radius=10, border_width=1, border_color="#1A1A1A")
        self.ctrlContainer.pack(fill="both", expand=True, padx=10, pady=10)
        self._bindScrollRecursively(self.ctrlContainer, self.ctrlContainer)
        
        # Global Theme Config
        self.themeConfigFrame = ctk.CTkFrame(self.ctrlContainer, fg_color="#181818", border_width=1, border_color="#2C2C2C", corner_radius=8)
        self.themeConfigFrame.pack(fill="x", padx=30, pady=(15, 5))
        
        lblTheme = ctk.CTkLabel(self.themeConfigFrame, text="GLOBAL THEME COLOR:", font=("Roboto", 12, "bold"), text_color="white")
        lblTheme.pack(side="left", padx=15, pady=15)
        
        theme_names = list(self.themes.keys())
        self.optThemeColor = ctk.CTkOptionMenu(self.themeConfigFrame, values=theme_names, fg_color="#1C1C1C", button_color="#1C1C1C", button_hover_color="#2C2C2C", dropdown_fg_color="#1C1C1C", command=self.updateAccentColor)
        self.optThemeColor.pack(side="left", padx=10, pady=15)
        self.optThemeColor.set(getattr(self, "activeTheme", "Matrix"))

        # Aesthetic Customization Studio (Dynamic Theme Creator)
        self.themeCreatorFrame = ctk.CTkFrame(self.ctrlContainer, fg_color="#181818", border_width=1, border_color="#2C2C2C", corner_radius=8)
        self.themeCreatorFrame.pack(fill="x", padx=30, pady=(5, 5))
        
        lblCreator = ctk.CTkLabel(self.themeCreatorFrame, text="Aesthetic Customization Studio:", font=("Roboto", 12, "bold"), text_color="white")
        lblCreator.pack(side="left", padx=15, pady=15)
        
        lblPrimary = ctk.CTkLabel(self.themeCreatorFrame, text="Primary Accent (Hex):", font=("Roboto", 11, "bold"), text_color="#888888")
        lblPrimary.pack(side="left", padx=(10, 5), pady=15)
        
        self.entryPrimaryHex = ctk.CTkEntry(self.themeCreatorFrame, width=90, placeholder_text="#FF007F", fg_color="#0E0E0E", border_color="#2C2C2C")
        self.entryPrimaryHex.pack(side="left", padx=5, pady=15)
        self.entryPrimaryHex.insert(0, "#FF007F")
        
        lblSecondary = ctk.CTkLabel(self.themeCreatorFrame, text="Secondary Accent (Hex):", font=("Roboto", 11, "bold"), text_color="#888888")
        lblSecondary.pack(side="left", padx=(15, 5), pady=15)
        
        self.entrySecondaryHex = ctk.CTkEntry(self.themeCreatorFrame, width=90, placeholder_text="#7F00FF", fg_color="#0E0E0E", border_color="#2C2C2C")
        self.entrySecondaryHex.pack(side="left", padx=5, pady=15)
        self.entrySecondaryHex.insert(0, "#7F00FF")
        
        self.btnApplyCustomTheme = ctk.CTkButton(self.themeCreatorFrame, text="Create Theme", width=120, fg_color=self.toastBorderColor, text_color="#0A0A0A", hover_color=self.themes[self.activeTheme][1], font=("Roboto", 11, "bold"), command=self.applyCustomTheme)
        self.btnApplyCustomTheme.pack(side="left", padx=15, pady=15)

        # Benchmark Config Frame
        self.benchmarkConfigFrame = ctk.CTkFrame(self.ctrlContainer, fg_color="#181818", border_width=1, border_color="#2C2C2C", corner_radius=8)
        self.benchmarkConfigFrame.pack(fill="x", padx=30, pady=(5, 5))
        
        lblBench = ctk.CTkLabel(self.benchmarkConfigFrame, text="BENCHMARK CONTROLLER:", font=("Roboto", 12, "bold"), text_color="white")
        lblBench.pack(side="left", padx=15, pady=15)
        
        self.btnToggleBench = ctk.CTkButton(self.benchmarkConfigFrame, text="Start Benchmark", width=120, fg_color="#1C1C1C", hover_color="#2C2C2C", command=self.toggleManualBenchmark)
        self.btnToggleBench.pack(side="left", padx=10, pady=15)
        
        self.switchAutoBench = ctk.CTkSwitch(self.benchmarkConfigFrame, text="Auto-Detect Gaming", variable=self.benchmarkAuto, font=("Roboto", 11, "bold"), progress_color=self.toastBorderColor)
        self.switchAutoBench.pack(side="left", padx=15, pady=15)

        # Audio Enhancements Frame
        self.audioEnhanceFrame = ctk.CTkFrame(self.ctrlContainer, fg_color="#181818", border_width=1, border_color="#2C2C2C", corner_radius=8)
        self.audioEnhanceFrame.pack(fill="x", padx=30, pady=(5, 5))
        
        lblAudio = ctk.CTkLabel(self.audioEnhanceFrame, text="AUDIO ENGINE ENHANCEMENTS:", font=("Roboto", 12, "bold"), text_color="white")
        lblAudio.pack(side="left", padx=15, pady=15)
        
        self.switchSpatial = ctk.CTkSwitch(self.audioEnhanceFrame, text="Spatial 3D Surround", variable=self.spatialAudio3D, font=("Roboto", 11, "bold"), progress_color=self.toastBorderColor, command=self.toggleSpatialAudio)
        self.switchSpatial.pack(side="left", padx=15, pady=15)
        
        self.switchBilingual = ctk.CTkSwitch(self.audioEnhanceFrame, text="Bilingual Sync Lyrics", variable=self.bilingualLyrics, font=("Roboto", 11, "bold"), progress_color=self.toastBorderColor, command=self.toggleBilingualLyrics)
        self.switchBilingual.pack(side="left", padx=15, pady=15)

        self.switchClickThrough = ctk.CTkSwitch(self.audioEnhanceFrame, text="Click-Through Lyrics", variable=self.clickThroughMode, font=("Roboto", 11, "bold"), progress_color=self.toastBorderColor, command=self.toggleClickThroughLyrics)
        self.switchClickThrough.pack(side="left", padx=15, pady=15)

        # Crossfade Config Frame
        self.crossfadeFrame = ctk.CTkFrame(self.ctrlContainer, fg_color="#181818", border_width=1, border_color="#2C2C2C", corner_radius=8)
        self.crossfadeFrame.pack(fill="x", padx=30, pady=(5, 5))
        
        lblCrossfade = ctk.CTkLabel(self.crossfadeFrame, text="CROSSFADE:", font=("Roboto", 12, "bold"), text_color="white")
        lblCrossfade.pack(side="left", padx=15, pady=15)
        
        self.lblCrossfadeVal = ctk.CTkLabel(self.crossfadeFrame, text=f"{self.musicEngine.crossfadeDuration:.1f}s", font=("Consolas", 11, "bold"), text_color=self.toastBorderColor)
        self.lblCrossfadeVal.pack(side="right", padx=(5, 15), pady=15)
        
        self.sliderCrossfade = ctk.CTkSlider(self.crossfadeFrame, from_=0, to=8, number_of_steps=16, command=self.onCrossfadeChange)
        self.sliderCrossfade.set(self.musicEngine.crossfadeDuration)
        self.sliderCrossfade.pack(side="right", fill="x", expand=True, padx=10, pady=15)

        # Sound Theme & Network Frame
        self.soundNetFrame = ctk.CTkFrame(self.ctrlContainer, fg_color="#181818", border_width=1, border_color="#2C2C2C", corner_radius=8)
        self.soundNetFrame.pack(fill="x", padx=30, pady=(5, 5))
        
        lblSoundNet = ctk.CTkLabel(self.soundNetFrame, text="SOUND THEME & NETWORK:", font=("Roboto", 12, "bold"), text_color="white")
        lblSoundNet.pack(side="left", padx=15, pady=15)
        
        self.optSoundTheme = ctk.CTkOptionMenu(self.soundNetFrame, values=["Cyberpunk", "Retro", "Minimal", "Epic"], variable=self.soundTheme, fg_color="#1C1C1C", button_color="#1C1C1C", button_hover_color="#2C2C2C", dropdown_fg_color="#1C1C1C")
        self.optSoundTheme.pack(side="left", padx=10, pady=15)
        
        self.optDns = ctk.CTkOptionMenu(self.soundNetFrame, values=["Default DHCP", "Google DNS (8.8.8.8)", "Cloudflare (1.1.1.1)", "OpenDNS (208.67.222.222)"], variable=self.dnsServer, fg_color="#1C1C1C", button_color="#1C1C1C", button_hover_color="#2C2C2C", dropdown_fg_color="#1C1C1C")
        self.optDns.pack(side="left", padx=10, pady=15)

        # API Keys Configuration Frame
        self.apiKeysFrame = ctk.CTkFrame(self.ctrlContainer, fg_color="#181818", border_width=1, border_color="#2C2C2C", corner_radius=8)
        self.apiKeysFrame.pack(fill="x", padx=30, pady=(5, 15))
        
        lblApiKeys = ctk.CTkLabel(self.apiKeysFrame, text="API KEYS CONFIGURATION:", font=("Roboto", 12, "bold"), text_color="white")
        lblApiKeys.pack(anchor="w", padx=15, pady=(12, 8))
        
        # YouTube API Key
        lblYoutubeKey = ctk.CTkLabel(self.apiKeysFrame, text="YouTube Data API Key:", font=("Roboto", 10, "bold"), text_color="#888888")
        lblYoutubeKey.pack(anchor="w", padx=15, pady=(5, 2))
        
        self.entryYoutubeKey = ctk.CTkEntry(self.apiKeysFrame, placeholder_text="Get from https://console.cloud.google.com/", textvariable=self.youtubeApiKey, fg_color="#0E0E0E", border_color="#2C2C2C")
        self.entryYoutubeKey.pack(fill="x", padx=15, pady=(0, 12))

        self.toastConfigFrame = ctk.CTkFrame(self.ctrlContainer, fg_color="transparent")
        self.toastConfigFrame.pack(fill="x", padx=30, pady=15)
        
        self.lblToastHeader = ctk.CTkLabel(self.toastConfigFrame, text="TOAST NOTIFICATION STUDIO (CUSTOMIZE EVERYTHING)", font=("Roboto", 16, "bold"), text_color=self.toastBorderColor)
        self.lblToastHeader.pack(anchor="w", pady=(0, 5))
        
        self.editorGrid = ctk.CTkFrame(self.toastConfigFrame, fg_color="#181818", border_width=1, border_color="#2C2C2C", corner_radius=8)
        self.editorGrid.pack(fill="x", pady=5)
        
        # Row 1: Width & Height Controllers
        lblW = ctk.CTkLabel(self.editorGrid, text="Width (px):", font=("Roboto", 11, "bold"), text_color="#888888")
        lblW.grid(row=0, column=0, padx=15, pady=10, sticky="e")
        self.sliderToastW = ctk.CTkSlider(self.editorGrid, from_=250, to=450, number_of_steps=20, progress_color="#00E676", button_color="#00E676", command=self.updateToastWidth)
        self.sliderToastW.grid(row=0, column=1, padx=10, pady=10, sticky="w")
        self.sliderToastW.set(self.toastWidth)
        
        lblH = ctk.CTkLabel(self.editorGrid, text="Height (px):", font=("Roboto", 11, "bold"), text_color="#888888")
        lblH.grid(row=0, column=2, padx=15, pady=10, sticky="e")
        self.sliderToastH = ctk.CTkSlider(self.editorGrid, from_=50, to=150, number_of_steps=20, progress_color="#00E676", button_color="#00E676", command=self.updateToastHeight)
        self.sliderToastH.grid(row=0, column=3, padx=10, pady=10, sticky="w")
        self.sliderToastH.set(self.toastHeight)
        
        # Row 2: Title & Message inputs
        lblTitleInput = ctk.CTkLabel(self.editorGrid, text="Title Text:", font=("Roboto", 11, "bold"), text_color="#888888")
        lblTitleInput.grid(row=1, column=0, padx=15, pady=10, sticky="e")
        self.entryToastTitle = ctk.CTkEntry(self.editorGrid, width=140, fg_color="#0E0E0E", border_color="#2C2C2C")
        self.entryToastTitle.grid(row=1, column=1, padx=10, pady=10, sticky="w")
        self.entryToastTitle.insert(0, "Nexus Alert")
        
        lblMsgInput = ctk.CTkLabel(self.editorGrid, text="Message:", font=("Roboto", 11, "bold"), text_color="#888888")
        lblMsgInput.grid(row=1, column=2, padx=15, pady=10, sticky="e")
        self.entryToastMsg = ctk.CTkEntry(self.editorGrid, width=180, fg_color="#0E0E0E", border_color="#2C2C2C")
        self.entryToastMsg.grid(row=1, column=3, padx=10, pady=10, sticky="w")
        self.entryToastMsg.insert(0, "Testing custom notification live!")
        
        # Row 3: Slide Side
        lblToastDir = ctk.CTkLabel(self.editorGrid, text="Slide Side:", font=("Roboto", 11, "bold"), text_color="#888888")
        lblToastDir.grid(row=2, column=2, padx=15, pady=10, sticky="e")
        self.optToastDir = ctk.CTkOptionMenu(self.editorGrid, values=["Left", "Right"], fg_color="#1C1C1C", button_color="#1C1C1C", button_hover_color="#2C2C2C", dropdown_fg_color="#1C1C1C", command=self.updateToastDirection)
        self.optToastDir.grid(row=2, column=3, padx=10, pady=10, sticky="w")
        self.optToastDir.set(self.toastDirection)
        
        # Row 4: Duration & Opacity
        lblDuration = ctk.CTkLabel(self.editorGrid, text="Duration:", font=("Roboto", 11, "bold"), text_color="#888888")
        lblDuration.grid(row=3, column=0, padx=15, pady=10, sticky="e")
        self.optToastDuration = ctk.CTkOptionMenu(self.editorGrid, values=["2 Seconds", "3 Seconds", "5 Seconds"], fg_color="#1C1C1C", button_color="#1C1C1C", button_hover_color="#2C2C2C", dropdown_fg_color="#1C1C1C", command=self.updateToastDuration)
        self.optToastDuration.grid(row=3, column=1, padx=10, pady=10, sticky="w")
        
        durMapping = {2000: "2 Seconds", 3000: "3 Seconds", 5000: "5 Seconds"}
        self.optToastDuration.set(durMapping.get(self.toastDuration, "3 Seconds"))
        
        lblToastOpacity = ctk.CTkLabel(self.editorGrid, text="Opacity:", font=("Roboto", 11, "bold"), text_color="#888888")
        lblToastOpacity.grid(row=3, column=2, padx=15, pady=10, sticky="e")
        self.sliderToastOpacity = ctk.CTkSlider(self.editorGrid, from_=0.2, to=1.0, number_of_steps=80, progress_color="#00E676", button_color="#00E676", command=self.updateToastOpacity)
        self.sliderToastOpacity.grid(row=3, column=3, padx=10, pady=10, sticky="w")
        self.sliderToastOpacity.set(self.toastOpacity.get())
        
        self.actionFrame = ctk.CTkFrame(self.toastConfigFrame, fg_color="transparent")
        self.actionFrame.pack(fill="x", pady=10)
        
        self.btnOpenConfig = ctk.CTkButton(self.actionFrame, text="⚡ Drag & Drop Screen Position", fg_color="#1C1C1C", hover_color="#2C2C2C", height=40, command=self.openToastConfigurator)
        self.btnOpenConfig.pack(side="left", padx=(0, 10))
        
        self.btnTestToast = ctk.CTkButton(self.actionFrame, text="Test Custom Notification", fg_color="#1C1C1C", hover_color="#2C2C2C", height=40, command=self.testCustomNotification)
        self.btnTestToast.pack(side="left", padx=(0, 10))
        
        self.btnSaveConfig = ctk.CTkButton(self.actionFrame, text="💾 Save Configuration", fg_color="#00E676", text_color="#0A0A0A", hover_color="#00C853", height=40, command=self.manualSaveSettings)
        self.btnSaveConfig.pack(side="left")
        
        # Display Refresh Rate
        self.refreshFrame = ctk.CTkFrame(self.ctrlContainer, fg_color="transparent")
        self.refreshFrame.pack(fill="x", padx=30, pady=15)
        
        lblRefresh = ctk.CTkLabel(self.refreshFrame, text="DISPLAY REFRESH RATE", font=("Roboto", 16, "bold"), text_color="white")
        lblRefresh.pack(anchor="w")
        
        lblRefreshSub = ctk.CTkLabel(self.refreshFrame, text="Switch screen Hz rate dynamically", font=("Roboto", 12), text_color="#888888")
        lblRefreshSub.pack(anchor="w", pady=(2, 10))
        
        self.btnRate60 = ctk.CTkButton(self.refreshFrame, text="60 Hz (Battery Saver)", width=180, height=40, fg_color="#1C1C1C", hover_color="#2C2C2C", command=lambda: self.switchRefreshRate(60))
        self.btnRate60.pack(side="left", padx=(0, 10))
        
        self.btnRate144 = ctk.CTkButton(self.refreshFrame, text="144 Hz (Ultimate Gaming)", width=180, height=40, fg_color="#00E676", text_color="#0A0A0A", hover_color="#00C853", command=lambda: self.switchRefreshRate(144))
        self.btnRate144.pack(side="left")
        
        # OSD Setup Configurator Position & Transparency
        self.osdSettingsFrame = ctk.CTkFrame(self.ctrlContainer, fg_color="transparent")
        self.osdSettingsFrame.pack(fill="x", padx=30, pady=15)
        
        lblOsdHead = ctk.CTkLabel(self.osdSettingsFrame, text="⚡ OSD OVERLAY CONFIGURATOR ⚡", font=("Roboto", 16, "bold"), text_color="white")
        lblOsdHead.pack(anchor="w")
        
        lblOsdSubText = ctk.CTkLabel(self.osdSettingsFrame, text="Adjust position coordinates, layout style and opacity of OSD HUD", font=("Roboto", 12), text_color="#888888")
        lblOsdSubText.pack(anchor="w", pady=(2, 10))
        
        self.osdGrid = ctk.CTkFrame(self.osdSettingsFrame, fg_color="#181818", border_width=1, border_color="#2C2C2C", corner_radius=8)
        self.osdGrid.pack(fill="x", pady=5)
        
        lblPosX = ctk.CTkLabel(self.osdGrid, text="Position X (px):", font=("Roboto", 11, "bold"), text_color="#888888")
        lblPosX.grid(row=0, column=0, padx=15, pady=10, sticky="e")
        self.sliderOsdX = ctk.CTkSlider(self.osdGrid, from_=10, to=self.winfo_screenwidth() - 300, number_of_steps=100, progress_color="#00E676", button_color="#00E676", command=self.updateOsdX)
        self.sliderOsdX.grid(row=0, column=1, padx=10, pady=10, sticky="w")
        self.sliderOsdX.set(self.osdX)
        
        lblPosY = ctk.CTkLabel(self.osdGrid, text="Position Y (px):", font=("Roboto", 11, "bold"), text_color="#888888")
        lblPosY.grid(row=0, column=2, padx=15, pady=10, sticky="e")
        self.sliderOsdY = ctk.CTkSlider(self.osdGrid, from_=10, to=self.winfo_screenheight() - 250, number_of_steps=100, progress_color="#00E676", button_color="#00E676", command=self.updateOsdY)
        self.sliderOsdY.grid(row=0, column=3, padx=10, pady=10, sticky="w")
        self.sliderOsdY.set(self.osdY)
        
        lblOsdLayout = ctk.CTkLabel(self.osdGrid, text="Layout Mode:", font=("Roboto", 11, "bold"), text_color="#888888")
        lblOsdLayout.grid(row=1, column=0, padx=15, pady=10, sticky="e")
        self.optOsdOrient = ctk.CTkOptionMenu(self.osdGrid, values=["Vertical (Berdiri)", "Horizontal (Tidur)"], fg_color="#1C1C1C", button_color="#1C1C1C", button_hover_color="#2C2C2C", dropdown_fg_color="#1C1C1C", command=self.updateOsdOrientation)
        self.optOsdOrient.grid(row=1, column=1, padx=10, pady=10, sticky="w")
        
        orientMap = {"Vertical": "Vertical (Berdiri)", "Horizontal": "Horizontal (Tidur)"}
        self.optOsdOrient.set(orientMap.get(self.osdOrientation.get(), "Vertical (Berdiri)"))
        
        lblOpacity = ctk.CTkLabel(self.osdGrid, text="OSD Opacity:", font=("Roboto", 11, "bold"), text_color="#888888")
        lblOpacity.grid(row=1, column=2, padx=15, pady=10, sticky="e")
        self.sliderOsdOpacity = ctk.CTkSlider(self.osdGrid, from_=0.2, to=1.0, number_of_steps=80, progress_color="#00E676", button_color="#00E676", command=self.updateOsdOpacity)
        self.sliderOsdOpacity.grid(row=1, column=3, padx=10, pady=10, sticky="w")
        self.sliderOsdOpacity.set(self.osdOpacity.get())
        
        # OSD Switches
        self.osdFrame = ctk.CTkFrame(self.ctrlContainer, fg_color="transparent")
        self.osdFrame.pack(fill="x", padx=30, pady=15)
        
        self.switchOsd = ctk.CTkSwitch(self.osdFrame, text="OSD Overlay Off", font=("Roboto", 13, "bold"), progress_color="#00E676", command=self.toggleOsdOverlay)
        self.switchOsd.pack(anchor="w")
        
        self.osdChecksFrame = ctk.CTkFrame(self.osdFrame, fg_color="transparent")
        self.osdChecksFrame.pack(anchor="w", pady=(10, 0))
        
        self.chkFps = ctk.CTkCheckBox(self.osdChecksFrame, text="FPS", variable=self.osdShowFps, fg_color="#00E676", text_color="white", font=("Roboto", 11, "bold"), command=self.refreshOsdLayout)
        self.chkFps.grid(row=0, column=0, padx=(0, 15), pady=5, sticky="w")
        
        self.chkCpu = ctk.CTkCheckBox(self.osdChecksFrame, text="CPU Usage", variable=self.osdShowCpu, fg_color="#00E676", text_color="white", font=("Roboto", 11, "bold"), command=self.refreshOsdLayout)
        self.chkCpu.grid(row=0, column=1, padx=15, pady=5, sticky="w")
        
        self.chkGpu = ctk.CTkCheckBox(self.osdChecksFrame, text="GPU Usage", variable=self.osdShowGpu, fg_color="#00E676", text_color="white", font=("Roboto", 11, "bold"), command=self.refreshOsdLayout)
        self.chkGpu.grid(row=0, column=2, padx=15, pady=5, sticky="w")
        
        self.chkCpuTemp = ctk.CTkCheckBox(self.osdChecksFrame, text="CPU Temp", variable=self.osdShowCpuTemp, fg_color="#00E676", text_color="white", font=("Roboto", 11, "bold"), command=self.refreshOsdLayout)
        self.chkCpuTemp.grid(row=1, column=0, padx=(0, 15), pady=5, sticky="w")
        
        self.chkGpuTemp = ctk.CTkCheckBox(self.osdChecksFrame, text="GPU Temp", variable=self.osdShowGpuTemp, fg_color="#00E676", text_color="white", font=("Roboto", 11, "bold"), command=self.refreshOsdLayout)
        self.chkGpuTemp.grid(row=1, column=1, padx=15, pady=5, sticky="w")
        
        self.chkFan = ctk.CTkCheckBox(self.osdChecksFrame, text="Fan Speed", variable=self.osdShowFan, fg_color="#00E676", text_color="white", font=("Roboto", 11, "bold"), command=self.refreshOsdLayout)
        self.chkFan.grid(row=1, column=2, padx=15, pady=5, sticky="w")

    # * Menerapkan tema visual kustom berdasarkan input Hex warna dari user
    def applyCustomTheme(self):
        primaryHex = self.entryPrimaryHex.get().strip()
        secondaryHex = self.entrySecondaryHex.get().strip()
        
        import re
        hexPattern = re.compile(r'^#[0-9A-Fa-f]{6}$')
        if not hexPattern.match(primaryHex) or not hexPattern.match(secondaryHex):
            self.showNotification("Theme Creator", "Format warna tidak valid. Gunakan kode Hex 6-digit standar diawali #")
            return
            
        self.themes["Custom Theme"] = (primaryHex, secondaryHex, False)
        self.activeTheme = "Custom Theme"
        self.toastBorderColor = primaryHex
        
        self.applyAccentColor(self.toastBorderColor)
        self.saveUserSettings()
        
        currValues = list(self.optThemeColor.cget("values"))
        if "Custom Theme" not in currValues:
            currValues.append("Custom Theme")
            self.optThemeColor.configure(values=currValues)
        self.optThemeColor.set("Custom Theme")
        
        self.showNotification("Theme Creator", "Custom theme successfully created and applied!")

    # * Menangani perubahan status click-through pada overlay lirik
    def toggleClickThroughLyrics(self):
        self.saveUserSettings()
        if self.lyricOverlay:
            self.lyricOverlay.setClickThrough(self.clickThroughMode.get())

    # * Membuka window preview transparan untuk drag-and-drop set koordinat notifikasi (start dari posisi terakhir and single-lock)
    def openToastConfigurator(self):
        self.isDraggingConfig = True
        self.btnOpenConfig.configure(state="disabled")
        
        if self.activeToast:
            try:
                self.activeToast.destroy()
            except Exception:
                pass
            self.activeToast = None
            
        hadLyricOverlay = False
        if self.lyricOverlay:
            hadLyricOverlay = True
            try:
                self.lyricOverlay.destroy()
            except Exception:
                pass
            self.lyricOverlay = None
            
        config = tk.Toplevel(self)
        config.title("Drag to position Toast")
        config.geometry(f"{self.toastWidth}x{self.toastHeight + 40}+{self.toastX}+{self.toastY}")
        config.configure(bg="#0A0A0A")
        config.attributes("-topmost", True)
        config.overrideredirect(True)
        
        borderFrame = ctk.CTkFrame(config, fg_color="#0A0A0A", border_width=2, border_color="#00E676", corner_radius=8)
        borderFrame.pack(fill="both", expand=True)
        
        lblHint = ctk.CTkLabel(borderFrame, text="DRAG ME TO SET NOTIFICATION AREA", font=("Roboto", 10, "bold"), text_color="#00E676")
        lblHint.pack(fill="both", expand=True, pady=(10, 5))
        
        def startDrag(event):
            config.startX = event.x
            config.startY = event.y
            
        def onDrag(event):
            x = config.winfo_x() - config.startX + event.x
            y = config.winfo_y() - config.startY + event.y
            config.geometry(f"{self.toastWidth}x{self.toastHeight + 40}+{x}+{y}")
            self.toastX = x
            self.toastY = y
            
        def lockPosition():
            self.toastX = config.winfo_x()
            self.toastY = config.winfo_y()
            self.toastWidth = int(self.sliderToastW.get())
            self.toastHeight = int(self.sliderToastH.get())
            config.destroy()
            self.btnOpenConfig.configure(state="normal")
            self.isDraggingConfig = False
            self.saveUserSettings()
            
            if hadLyricOverlay or self.chkLyricOverlay.get() == 1:
                self.lyricOverlay = NexusLyricOverlay(self)
                self.lyricOverlay.attributes("-alpha", self.toastOpacity.get())
                track = self.musicEngine.getCurrentTrack()
                currSec = self.musicEngine.getPosition()
                dur = track["duration"] if track else 0
                self.lyricOverlay.updateState(track, currSec, dur, getattr(self, "lyricsList", []))
                
            self.showNotification("Position Locked", f"Coordinates saved: X:{self.toastX}, Y:{self.toastY}")
            
        btnLock = ctk.CTkButton(borderFrame, text="Lock Position (OK)", height=28, fg_color="#00E676", text_color="#0A0A0A", hover_color="#00C853", font=("Roboto", 11, "bold"), command=lockPosition)
        btnLock.pack(fill="x", padx=15, pady=(5, 10))
        
        config.bind("<Button-1>", startDrag)
        config.bind("<B1-Motion>", onDrag)

    # * Membuka folder lyric yang diunduh
    def openLyricsFolder(self):
        baseDir = getAppBaseDir()
        lyricsFolder = os.path.join(baseDir, "Lyric")
        os.makedirs(lyricsFolder, exist_ok=True)
        import subprocess
        subprocess.Popen(['explorer', lyricsFolder], creationflags=subprocess.CREATE_NO_WINDOW)

    # * Batch translate semua lyrics yang ada
    def batchTranslateAllLyrics(self):
        self.showNotification("Translate All", "Batch translation starting in background...")
        threading.Thread(target=self._batchTranslateBackground, daemon=True).start()

    # * Translate lyrics untuk lagu yang sedang playing
    def translateCurrentTrackLyrics(self):
        track = self.musicEngine.getCurrentTrack()
        if not track:
            self.showNotification("Translate", "No track is playing right now")
            return
        
        lyrics = getattr(self, 'lyricsList', [])
        if not lyrics:
            self.showNotification("Translate", "No lyrics loaded. Scrape lyrics first.")
            return
        
        self.showNotification("Translate", f"Translating lyrics for '{track['title']}'...")
        _gen = self._translateGen + 1
        self._translateGen = _gen
        _lyrics = lyrics
        _path = track.get('path', '')
        _artist = track.get('artist', None)
        _title = track.get('title', None)
        
        def doTranslate(gen=_gen, lyrics=_lyrics, path=_path, artist=_artist, title=_title):
            import time
            start_time = time.time()
            result = self.musicEngine.translateLyricsToIndonesian(lyrics, path, artist, title)
            elapsed = time.time() - start_time
            print(f"[Manual Translate] Translation result: {len(result)} entries (took {elapsed:.2f}s)")
            if gen == self._translateGen and self.winfo_exists():
                self._translatedLyrics = result
                print(f"[Manual Translate] Set _translatedLyrics with {len(result)} entries")
                self.after(0, self.displayLyrics)
                # Only show completion notification if it was a real translation (not cache hit)
                if elapsed > 0.1:  # Cache hits are usually < 0.1s
                    delay = max(3000, int(elapsed * 1000))  # At least 3 seconds
                    self.after(delay, lambda: self.showNotification("Translate", "Translation completed!"))
                else:
                    # For cache hits, don't show notification since it's instant
                    print("[Manual Translate] Cache hit - skipping notification")
        
        threading.Thread(target=doTranslate, daemon=True).start()

    def _batchTranslateBackground(self):
        count = self.musicEngine.batchTranslateAllLyrics()
        self.after(0, lambda: self.showNotification("Translate All", f"Completed! {count} lyrics translated."))
        track = self.musicEngine.getCurrentTrack()
        if track:
            self.lyricsList = self.musicEngine.loadLyrics(track["path"])
            cacheKey = track["path"]
            self._translatedLyrics = self.musicEngine._translationCache.get(cacheKey, {})
            print(f"[Batch Translate] Track: {track['title']}, Cache key: {cacheKey[:50] if cacheKey else 'None'}...")
            print(f"[Batch Translate] Translations loaded from cache: {len(self._translatedLyrics)} entries")
            self.after(0, self.displayLyrics)

    # * Memilih folder musik lokal via tk filedialog
    def selectMusicFolder(self):
        folder = filedialog.askdirectory()
        if folder:
            self.loadMusicFolder(folder)

    # * Restore favorite status dari settings
    def restoreFavorites(self):
        saved_favs = getattr(self, "savedFavorites", [])
        if saved_favs:
            for track in self.musicEngine.playlist:
                if track["path"] in saved_favs:
                    track["favorite"] = True

    # * Membaca semua list track MP3 dari folder yang dipilih dan mempopulasikan UI playlist
    def loadMusicFolder(self, folderPath):
        self._folderScanDone = False
        playlist = self.musicEngine.loadFolder(folderPath)
        self.restoreFavorites()
        self.refreshPlaylistUI()
        self.populateAlbumsCarousel()
        self._folderScanDone = True
        
        if playlist:
            self.showNotification("Playlist Manager", f"Successfully loaded {len(playlist)} songs from folder!")
            # Auto load track pertama agar tidak "No Song Playing" saat baru startup
            if self.musicEngine.currentIndex < 0:
                self.musicEngine.currentIndex = 0
                track = self.musicEngine.playlist[0]
                self.lblMusicTitle.configure(text=track["title"])
                self.lblMusicArtist.configure(text=f"Artist: {track['artist']}")
                self.lblTimeMaxFooter.configure(text=self.musicEngine.formatTime(track["duration"]))
                
                favSymbol = "★" if track.get("favorite", False) else ""
                self.lblMusicHeart.configure(text=favSymbol)
                
                self.drawCoverForTrack(track)
                self.lyricsList = self.musicEngine.loadLyrics(track["path"])
                self.displayLyrics()
            
    # * Memperbarui tampilan daftar lagu berdasarkan kata kunci pencarian yang dimasukkan user.
    def onSearchTextChanged(self, *args):
        if hasattr(self, "_searchTimer") and self._searchTimer:
            self.after_cancel(self._searchTimer)
        self._searchTimer = self.after(500, self._doSearchRefresh)  # Increased debounce to 500ms
    
    def _doSearchRefresh(self):
        self._searchTimer = None
        self.refreshPlaylistUI()
        # Scroll playlist back to top on search
        if hasattr(self, 'scrollPlaylist'):
            try:
                self.scrollPlaylist._parent_canvas.yview_moveto(0.0)
            except Exception:
                pass

    # * Menggambar ulang item baris playlist dengan tombol edit metadata dan status favorit
    def refreshPlaylistUI(self):
        for widget in self.playlistItems:
            widget.destroy()
        self.playlistItems = []
        self.playlistItemMap = {}
        self._lazyLoadedCount = 0  # Reset lazy loading counter
        
        # Start lazy loading in chunks
        self._lazyLoadPlaylistChunk()
    
    def _lazyLoadPlaylistChunk(self):
        playlist = self.musicEngine.playlist
        searchText = self.searchVar.get().strip().lower() if hasattr(self, "searchVar") else ""
        
        # Pre-filter playlist once to avoid multiple scans
        if not hasattr(self, '_filteredIndices') or not hasattr(self, '_lastSearchText') or self._lastSearchText != searchText:
            self._filteredIndices = [idx for idx, track in enumerate(playlist) 
                                   if not searchText or searchText in track["title"].lower() or searchText in track["artist"].lower()]
            self._lastSearchText = searchText
            self._lazyLoadedCount = 0  # Reset when search changes
        
        filteredIndices = self._filteredIndices
        displayIdx = 1
        loadedCount = 0
        chunkSize = self._lazyLoadChunkSize
        
        # Load next chunk from filtered indices
        startIdx = self._lazyLoadedCount
        for i in range(startIdx, min(len(filteredIndices), startIdx + chunkSize)):
            idx = filteredIndices[i]
            track = playlist[idx]
            
            if loadedCount >= chunkSize:
                break
                
            itemFrame = ctk.CTkFrame(self.scrollPlaylist, fg_color="#1C1C1C", corner_radius=6, height=36, cursor="hand2")
            itemFrame.pack(fill="x", pady=1, padx=5)
            itemFrame.pack_propagate(False)
            
            lblNum = ctk.CTkLabel(itemFrame, text=f"{displayIdx:02d}", font=("Consolas", 11, "bold"), text_color="#00E676", width=30, cursor="hand2")
            lblNum.pack(side="left", padx=10)
            displayIdx += 1
            
            lblTitle = ctk.CTkLabel(itemFrame, text=track["title"], font=("Roboto", 12, "bold"), text_color="white", anchor="w", cursor="hand2")
            lblTitle.pack(side="left", fill="x", expand=True, padx=5)
            
            # Tombol Edit Metadata (...)
            btnEdit = ctk.CTkButton(itemFrame, text="...", width=20, height=24, fg_color="transparent", hover_color="#3C3C3C", font=("Roboto", 12, "bold"), cursor="hand2", command=lambda i=idx: self.showTrackMenu(i, btnEdit))
            btnEdit.pack(side="right", padx=5)
            
            # Tombol Favorite (★ / ☆) - Gunakan standard unicode star agar tidak render kotak merah di Windows
            favSymbol = "★" if track.get("favorite", False) else "☆"
            favColor = "#FFD700" if track.get("favorite", False) else "#555555"
            btnFav = ctk.CTkButton(itemFrame, text=favSymbol, width=20, height=24, fg_color="transparent", hover_color="#3C3C3C", text_color=favColor, font=("Roboto", 14, "bold"), cursor="hand2", command=lambda i=idx: self.toggleFavoriteTrack(i))
            btnFav.pack(side="right", padx=5)
            
            lblTime = ctk.CTkLabel(itemFrame, text=self.musicEngine.formatTime(track["duration"]), font=("Consolas", 11), text_color="#888888", cursor="hand2")
            lblTime.pack(side="right", padx=10)
            
            # Hover highlight effect for playlist item frame & children
            def onPlaylistEnter(e, frame=itemFrame, i=idx):
                if i != self.musicEngine.currentIndex:
                    frame.configure(fg_color="#282828", border_width=1, border_color=self.toastBorderColor)
            def onPlaylistLeave(e, frame=itemFrame, i=idx):
                if i != self.musicEngine.currentIndex:
                    frame.configure(fg_color="#1C1C1C", border_width=0, border_color="#1C1C1C")
            
            itemFrame.bind("<Enter>", onPlaylistEnter)
            itemFrame.bind("<Leave>", onPlaylistLeave)
            lblNum.bind("<Enter>", onPlaylistEnter)
            lblNum.bind("<Leave>", onPlaylistLeave)
            lblTitle.bind("<Enter>", onPlaylistEnter)
            lblTitle.bind("<Leave>", onPlaylistLeave)
            lblTime.bind("<Enter>", onPlaylistEnter)
            lblTime.bind("<Leave>", onPlaylistLeave)
            
            itemFrame.bind("<Button-1>", lambda e, i=idx: self.playTrackDirectly(i))
            lblNum.bind("<Button-1>", lambda e, i=idx: self.playTrackDirectly(i))
            lblTitle.bind("<Button-1>", lambda e, i=idx: self.playTrackDirectly(i))
            lblTime.bind("<Button-1>", lambda e, i=idx: self.playTrackDirectly(i))
            
            self._bindScrollRecursively(itemFrame, self.scrollPlaylist)
            self.playlistItemMap[idx] = itemFrame
            self.playlistItems.append(itemFrame)
            
            loadedCount += 1
            self._lazyLoadedCount += 1
            
            # Update loading progress (use cached filtered count)
            totalFiltered_local = len(filteredIndices)
            if totalFiltered_local > 0:
                prog = self._lazyLoadedCount / totalFiltered_local
                self._updateLoadingProgress(progress=prog * 0.5, status=f"Loading playlist... {self._lazyLoadedCount}/{totalFiltered_local}")
        
        # Schedule next chunk if more items remain
        totalFiltered = len(filteredIndices)
        if self._lazyLoadedCount < totalFiltered:
            self.after(30, self._lazyLoadPlaylistChunk)  # Reduced delay for faster chunk loading
        else:
            # Playlist loading complete
            self._loadingPlaylistDone = True
            self._updateLoadingProgress(status="Playlist loaded! Initializing...")
            self.after(300, self._checkLoadingComplete)

    # * Mengurutkan isi playlist antrean berdasarkan lagu terfavorit diletakkan di paling atas
    def sortPlaylistByFavorite(self):
        self.musicEngine.playlist.sort(key=lambda x: not x.get("favorite", False))
        self.refreshPlaylistUI()
        self.saveUserSettings()
        self.showNotification("Playlist Sorted", "Favorite tracks are now grouped at the top of the queue!")

    # * Menandai/menghilangkan tanda favorit pada lagu tertentu untuk menaikkan chance boost
    def toggleFavoriteTrack(self, idx):
        track = self.musicEngine.playlist[idx]
        track["favorite"] = not track.get("favorite", False)
        
        # Force refresh to ensure UI updates correctly
        self.refreshPlaylistUI()
        
        status = "added to favorites" if track["favorite"] else "removed from favorites"
        self.showNotification("Favorites Boost", f"'{track['title']}' has been {status}!")
        self.saveUserSettings()
        
        # Update live player heart if this track is currently loaded
        if self.musicEngine.currentIndex == idx:
            favSymbol = "★" if track["favorite"] else ""
            self.lblMusicHeart.configure(text=favSymbol)

    # * Dialog input kustom untuk merubah Judul dan Artist lagu secara manual
    def editTrackMetadata(self, idx):
        track = self.musicEngine.playlist[idx]
        titleDialog = ctk.CTkInputDialog(text=f"Enter new title for '{track['title']}':", title="Edit Title")
        newTitle = titleDialog.get_input()
        
        if newTitle is not None and newTitle.strip():
            artistDialog = ctk.CTkInputDialog(text=f"Enter new artist for '{track['artist']}':", title="Edit Artist")
            newArtist = artistDialog.get_input()
            if newArtist is not None:
                self.musicEngine.playlist[idx]["title"] = newTitle.strip()
                self.musicEngine.playlist[idx]["artist"] = newArtist.strip()
                self.refreshPlaylistUI()
                
                if self.musicEngine.currentIndex == idx:
                    self.lblMusicTitle.configure(text=newTitle.strip())
                    self.lblMusicArtist.configure(text=f"Artist: {newArtist.strip()}")

    # * Show context menu for track options
    def showTrackMenu(self, idx, button):
        import tkinter as tk
        track = self.musicEngine.playlist[idx]
        
        menu = tk.Menu(self, tearoff=0, bg="#1C1C1C", fg="white", activebackground="#00E676", activeforeground="black")
        menu.add_command(label="Edit Metadata", command=lambda: [menu.destroy(), self.editTrackMetadata(idx)])
        menu.add_command(label="Delete Song", command=lambda: [menu.destroy(), self.deleteTrack(idx)])
        
        x = button.winfo_rootx()
        y = button.winfo_rooty() + button.winfo_height()
        menu.post(x, y)

    # * Delete track from playlist
    def deleteTrack(self, idx):
        track = self.musicEngine.playlist[idx]
        
        # Confirm deletion
        confirmDialog = ctk.CTkInputDialog(text=f"Type 'DELETE' to confirm removing '{track['title']}':", title="Confirm Delete")
        confirmation = confirmDialog.get_input()
        
        if confirmation == "DELETE":
            # Remove from playlist
            self.musicEngine.playlist.pop(idx)
            
            # Adjust current index if needed
            if self.musicEngine.currentIndex >= idx:
                self.musicEngine.currentIndex = max(0, self.musicEngine.currentIndex - 1)
            
            # Refresh UI
            self.refreshPlaylistUI()
            self.saveUserSettings()
            self.showNotification("Song Deleted", f"'{track['title']}' has been removed from your library")

    # * Memutar lagu secara instan tanpa proses antrean rumit
    def playTrackDirectly(self, idx):
        track = self.musicEngine.playlist[idx]
        # Load lyrics sebelum play untuk menghindari delay
        self.lyricsList = self.musicEngine.loadLyrics(track["path"])
        self._translateGen += 1
        print(f"[Play Track] Resetting _translatedLyrics to empty dict (gen={self._translateGen})")
        self._translatedLyrics = {}
        if self.autoTranslateID.get() and self.lyricsList:
            _gen = self._translateGen
            _lyrics = self.lyricsList
            _path = track.get('path', '')
            _artist = track.get('artist', None)
            _title = track.get('title', None)
            def doTranslate(gen=_gen, lyrics=_lyrics, path=_path, artist=_artist, title=_title):
                result = self.musicEngine.translateLyricsToIndonesian(lyrics, path, artist, title)
                print(f"[Auto Translate] Translation result: {len(result)} entries")
                if gen == self._translateGen and self.winfo_exists():
                    self._translatedLyrics = result
                    print(f"[Auto Translate] Set _translatedLyrics with {len(result)} entries")
                    self.after(0, self.displayLyrics)
            threading.Thread(target=doTranslate, daemon=True).start()
        else:
            # Try to load from cache if auto-translate is off
            cacheKey = track.get('path', '')
            self._translatedLyrics = self.musicEngine._translationCache.get(cacheKey, {})
            print(f"[Play Track] Loaded from cache: {len(self._translatedLyrics)} entries for key: {cacheKey[:50] if cacheKey else 'None'}")
            self.displayLyrics()
        
        self.musicEngine.play(idx)
        self.btnPlay.configure(text="⏸")

    # * Aksi saat toggle tombol utama play/pause
    def togglePlay(self):
        self.musicEngine.togglePause()
        if self.musicEngine.isPlaying and not self.musicEngine.isPaused:
            self.btnPlay.configure(text="⏸")
        else:
            self.btnPlay.configure(text="▶")

    # * Skip playback ke detik tertentu saat user berinteraksi dengan seekbar (CTkSlider)
    def onSeekChanged(self, event):
        track = self.musicEngine.getCurrentTrack()
        if track and track["duration"] > 0:
            percentage = self.progressBar.get() / 100.0
            targetSec = percentage * track["duration"]
            self.musicEngine.seek(targetSec)
            # Sinkronkan lirik and time-label secara instant pasca seek
            self.lblTimeCurrentFooter.configure(text=self.musicEngine.formatTime(targetSec))
            self.updateLyricsHighlight(targetSec)

    # * Mengaktifkan atau menghancurkan overlay lirik terapung di layar game
    def toggleLyricOverlay(self):
        if self.lyricOverlayVar.get():
            self.lyricOverlayEnabled.set(True)
            if not self.lyricOverlay:
                self.lyricOverlay = NexusLyricOverlay(self)
                self.lyricOverlay.attributes("-alpha", self.toastOpacity.get())
                self.lyricOverlay.setClickThrough(self.clickThroughMode.get())
                self.lyricOverlay.deiconify()
                self.lyricOverlay.lift()
                self.lyricOverlay.attributes("-topmost", True)
                self.lyricOverlay.update_idletasks()
            # Force immediate update
            track = self.musicEngine.getCurrentTrack()
            currSec = self.musicEngine.getPosition()
            dur = track["duration"] if track else 0
            self.lyricOverlay.updateState(track, currSec, dur, getattr(self, "lyricsList", []))
        else:
            self.lyricOverlayEnabled.set(False)
            if self.lyricOverlay:
                self.lyricOverlay.destroy()
                self.lyricOverlay = None
        self.saveUserSettings()

    # * Mengembalikan overlay lirik secara otomatis saat startup dari settingan terakhir
    def restoreLyricOverlay(self):
        if not self.lyricOverlay:
            self.lyricOverlay = NexusLyricOverlay(self)
            self.lyricOverlay.attributes("-alpha", self.toastOpacity.get())
            self.lyricOverlay.setClickThrough(self.clickThroughMode.get())
            self.lyricOverlay.deiconify()
            self.lyricOverlay.lift()
            self.lyricOverlay.attributes("-topmost", True)
            self.lyricOverlay.update_idletasks()
        if hasattr(self, "chkLyricOverlay") and self.chkLyricOverlay.winfo_exists():
            self.chkLyricOverlay.select()
        track = self.musicEngine.getCurrentTrack()
        currSec = self.musicEngine.getPosition()
        dur = track["duration"] if track else 0
        self.lyricOverlay.updateState(track, currSec, dur, getattr(self, "lyricsList", []))

    # * Mengubah volume mixer berdasarkan pergeseran slider
    def onVolumeChanged(self, val):
        self.musicEngine.setVolume(val / 100.0)
        self.saveUserSettings()

    # * Mengubah mode playback musik (Normal, Repeat, dll)
    def updatePlaybackMode(self, mode):
        self.musicEngine.playbackMode = mode
        self.saveUserSettings()

    # * Mengaktifkan status chance favorit boost saat shuffle / next song
    def toggleFavBoost(self):
        self.musicEngine.favChanceBoost = self.switchFavBoost.get() == 1
        self.saveUserSettings()

    # * Event handler saat lagu berhasil dimuat atau diganti (mengextract cover art real)
    def onTrackChanged(self, track):
        if track:
            # Clear toast info to prevent recreation of old toast
            self._lastToastInfo = None
            
            # Prevent duplicate toast for same track
            currentTrack = self.musicEngine.getCurrentTrack()
            if currentTrack and currentTrack.get("path") == track.get("path"):
                # Same track, skip toast but update UI
                pass
            else:
                # New track, show toast
                coverData = self.musicEngine.getCoverArt(track["path"])
                self.showNotification("Now Playing", f"'{track['title']}' by {track['artist']}", coverData=coverData)
            
            # Stop and clear video when track changes
            if self.videoCap is not None:
                self.videoCap.release()
                self.videoCap = None
            self.videoPlaying = False
            self.drawDefaultVideoCanvas()
            
            self.lblMusicTitle.configure(text=track["title"])
            self.lblMusicArtist.configure(text=f"Artist: {track['artist']}")
            self.lblTimeMaxFooter.configure(text=self.musicEngine.formatTime(track["duration"]))
            
            favSymbol = "★" if track.get("favorite", False) else ""
            self.lblMusicHeart.configure(text=favSymbol)
            
            self.drawCoverForTrack(track)
            
            # Auto-load lyrics for new track
            self.lyricsList = self.musicEngine.loadLyrics(track["path"])
            
            # Reset terjemahan kalau translate toggle nyala, fetch ulang
            self._translateGen += 1
            self._translatedLyrics = {}
            
            # Clear translation cache in MusicEngine to prevent contamination
            self.musicEngine._translationCache.clear()
            
            # Display lyrics immediately (without translation first)
            self.displayLyrics()
            
            if self.autoTranslateID.get() and self.lyricsList:
                _gen = self._translateGen
                _lyrics = self.lyricsList
                _path = track.get('path', '')
                _artist = track.get('artist', None)
                _title = track.get('title', None)
                def doTranslate(gen=_gen, lyrics=_lyrics, path=_path, artist=_artist, title=_title):
                    result = self.musicEngine.translateLyricsToIndonesian(lyrics, path, artist, title)
                    if gen == self._translateGen and self.winfo_exists():
                        self._translatedLyrics = result
                        # Reload lyrics from current track to ensure we display the right song
                        currentTrack = self.musicEngine.getCurrentTrack()
                        if currentTrack:
                            self.lyricsList = self.musicEngine.loadLyrics(currentTrack["path"])
                            # Update lyric overlay with current track lyrics
                            if self.lyricOverlay:
                                currSec = self.musicEngine.getPosition()
                                self.lyricOverlay.updateState(currentTrack, currSec, currentTrack.get("duration", 0), self.lyricsList)
                        self.after(0, self.displayLyrics)
                threading.Thread(target=doTranslate, daemon=True).start()
            
            # Update footer labels
            self.lblMusicTitleFooter.configure(text=track["title"])
            self.lblMusicArtistFooter.configure(text=f"Artist: {track['artist']}")
            
            # Save last played song to settings
            self.saveUserSettings()
            
            # Auto-update video panel from cache
            self.loadVideoFromCache(track)
            
            # Force update lyric overlay immediately dengan position 0
            if self.lyricOverlay:
                # Reset overlay's track cache to force refresh
                if hasattr(self.lyricOverlay, '_lastTrackPath'):
                    self.lyricOverlay._lastTrackPath = None
                if hasattr(self.lyricOverlay, '_lastActiveIndex'):
                    self.lyricOverlay._lastActiveIndex = -1
                self.lyricOverlay.updateState(track, 0, track["duration"], self.lyricsList)
            
            # Highlight item yang aktif di playlist
            for idx, itemFrame in enumerate(self.playlistItems):
                if idx == self.musicEngine.currentIndex:
                    itemFrame.configure(fg_color="#2A2A2A")
                else:
                    itemFrame.configure(fg_color="#1C1C1C")

    # * Event handler saat lagu selesai diputar penuh
    def onTrackEnded(self):
        self.progressBar.set(0)

    # * Auto-advance ke lagu berikutnya dari UI thread saat lagu habis dengan jeda 500ms
    def _onTrackEndedAutoNext(self):
        self.onTrackEnded()
        self.after(500, self.musicEngine.next)

    # * Toggle auto-translate lirik ke Bahasa Indonesia (sidebar only)
    def toggleAutoTranslate(self):
        if self.autoTranslateID.get():
            lyrics = getattr(self, 'lyricsList', [])
            track = self.musicEngine.getCurrentTrack()
            trackPath = track.get('path', '') if track else ''
            artist = track.get('artist', None) if track else None
            title = track.get('title', None) if track else None
            if lyrics:
                self._translateGen += 1
                _gen = self._translateGen
                _lyrics = lyrics
                _path = trackPath
                def doTranslate(gen=_gen, lyrics=_lyrics, path=_path, artist=artist, title=title):
                    result = self.musicEngine.translateLyricsToIndonesian(lyrics, path, artist, title)
                    if gen == self._translateGen and self.winfo_exists():
                        self._translatedLyrics = result
                        self.after(0, self.displayLyrics)
                threading.Thread(target=doTranslate, daemon=True).start()
            else:
                self.displayLyrics()
        else:
            self._translateGen += 1
            self._translatedLyrics = {}
            self.displayLyrics()
    # * Update translation labels without recreating entire lyrics display
    def updateTranslationLabels(self):
        translations = getattr(self, "_translatedLyrics", {})
        if not translations or not self._transLabelMap:
            return
        translationsStr = {str(k): v for k, v in translations.items()}
        
        for idx, transLabel in self._transLabelMap.items():
            if idx < len(self.lyricsList):
                lineTime = self.lyricsList[idx].get("time", -1)
                translated = translationsStr.get(str(lineTime), "")
                
                if translated and translated != "...":
                    transLabel.configure(text=translated)
                    transLabel.pack(fill="x", pady=(0, 4), padx=10)
                else:
                    transLabel.pack_forget()

    # * Menggambar lirik lagu yang sinkron ke scroll view panel kanan
    def displayLyrics(self):
        self.lastActiveLyricIndex = -1
        if not hasattr(self, "activeLyricLabels"):
            self.activeLyricLabels = []
        else:
            for widget in self.activeLyricLabels:
                try: widget.destroy()
                except Exception: pass
            self.activeLyricLabels = []
        if hasattr(self, "_transLabelMap"):
            for w in self._transLabelMap.values():
                try: w.destroy()
                except: pass
        self._transLabelMap = {}
        
        # Reset scroll position to top
        if self.scrollLyrics and self.scrollLyrics.winfo_exists():
            try:
                self.scrollLyrics._parent_canvas.yview_moveto(0.0)
            except Exception:
                pass
        
        lyrics = getattr(self, "lyricsList", [])
        if not lyrics:
            print("[Display Lyrics] No lyrics to display")
            return

        translations = getattr(self, "_translatedLyrics", {})
        # Normalisasi semua key ke string sekali saja untuk lookup konsisten
        translationsStr = {str(k): v for k, v in translations.items()}
        
        for idx, line in enumerate(lyrics):
            text = line["text"]
            if self.bilingualLyrics.get() and line.get("trans"):
                text += f"\n  [{line['trans']}]"
                
            isBestPartRange = False
            if getattr(self, 'bestPartActive', False) or self.bestPartSelectState == 'select_end':
                if self.bestPartStartIdx >= 0 and self.bestPartEndIdx >= 0:
                    isBestPartRange = (self.bestPartStartIdx <= idx <= self.bestPartEndIdx)
                elif self.bestPartStartIdx >= 0:
                    isBestPartRange = (idx == self.bestPartStartIdx)

            textColor = "#555555"
            if isBestPartRange:
                textColor = self.toastBorderColor
            if self.bestPartSelectState == 'select_end' and idx == self.bestPartStartIdx:
                textColor = "#FFB300"

            lbl = ctk.CTkLabel(self.scrollLyrics, text=text, font=("Roboto", 13), text_color=textColor, anchor="w", justify="left", cursor="hand2")
            lbl.pack(fill="x", pady=(4, 0), padx=10)
            lbl.bind("<Button-1>", lambda e, t=line["time"], i=idx: self.onLyricLineClicked(t, i))
            
            # Tampilkan terjemahan Indonesia di bawah lirik asli (sidebar only)
            lineTime = line.get("time", -1)
            translated = translationsStr.get(str(lineTime), "")


            lblTrans = None
            if translated and translated != text and translated != "...":
                # Tambahkan spasi ekstra di akhir agar teks miring (italic) tidak terpotong bounding box Tk Engine
                paddedTrans = f"{translated}  "
                lblTrans = ctk.CTkLabel(self.scrollLyrics, text=paddedTrans, font=("Roboto", 10, "italic"), text_color="#888888", anchor="w", justify="left", cursor="hand2")
                lblTrans.pack(fill="x", pady=(0, 4), padx=10)
                lblTrans.bind("<Button-1>", lambda e, t=line["time"], i=idx: self.onLyricLineClicked(t, i))
            else:
                lbl.pack_configure(pady=4)
            
            def onHover(e, i=idx, l=lbl, lt=lblTrans):
                if i != self.lastActiveLyricIndex:
                    l.configure(text_color="#FFFFFF")
                    if lt:
                        lt.configure(text_color="#BBBBBB")
            def onLeave(e, i=idx, l=lbl, lt=lblTrans):
                if i != self.lastActiveLyricIndex:
                    l.configure(text_color="#555555")
                    if lt:
                        lt.configure(text_color="#888888")
            lbl.bind("<Enter>", onHover)
            lbl.bind("<Leave>", onLeave)
            if lblTrans:
                lblTrans.bind("<Enter>", onHover)
                lblTrans.bind("<Leave>", onLeave)
            
            self._bindScrollRecursively(lbl, self.scrollLyrics)
            if lblTrans:
                self._bindScrollRecursively(lblTrans, self.scrollLyrics)
            self.activeLyricLabels.append(lbl)
            if lblTrans:
                self._transLabelMap[idx] = lblTrans

    # * Mengubah status mode seleksi dan pemutaran ulang lirik bagian terbaik (Repeat Best Part)
    def toggleRepeatBestPartMode(self):
        if self.bestPartActive or self.bestPartSelectState is not None:
            self.bestPartActive = False
            self.bestPartSelectState = None
            self.bestPartStartTime = None
            self.bestPartEndTime = None
            self.bestPartLoopUntil = None
            self.bestPartStartIdx = -1
            self.bestPartEndIdx = -1
            self.btnRepeatBestPart.configure(text="Repeat Best Part", fg_color="#141414", text_color="#AAAAAA")
            self.showNotification("Repeat Best Part", "Fitur Repeat Best Part dinonaktifkan")
            self.displayLyrics()
        else:
            self.bestPartSelectState = 'select_start'
            self.bestPartStartIdx = -1
            self.bestPartEndIdx = -1
            self.btnRepeatBestPart.configure(text="Click Start Lyric...", fg_color="#FFB300", text_color="#0A0A0A")
            self.showNotification("Repeat Best Part", "Klik baris lirik PERTAMA untuk awal bagian terbaik")

    # * Menangani penekanan baris lirik untuk melompat lagu atau menentukan rentang Repeat Best Part
    def onLyricLineClicked(self, targetTime, lyricIndex):
        if self.bestPartSelectState == 'select_start':
            self.bestPartStartIdx = lyricIndex
            self.bestPartStartTime = targetTime
            self.bestPartSelectState = 'select_end'
            self.btnRepeatBestPart.configure(text="Click End Lyric...", fg_color="#FF8F00", text_color="#0A0A0A")
            self.showNotification("Repeat Best Part", "Klik baris lirik TERAKHIR untuk akhir bagian terbaik")
            self.displayLyrics()
        elif self.bestPartSelectState == 'select_end':
            if lyricIndex < self.bestPartStartIdx:
                startIdx = lyricIndex
                endIdx = self.bestPartStartIdx
                startTime = targetTime
                endTime = self.bestPartStartTime
            else:
                startIdx = self.bestPartStartIdx
                endIdx = lyricIndex
                startTime = self.bestPartStartTime
                endTime = targetTime
                
            self.bestPartStartIdx = startIdx
            self.bestPartEndIdx = endIdx
            self.bestPartStartTime = startTime
            self.bestPartEndTime = endTime
            
            lyricsList = getattr(self, "lyricsList", [])
            nextIdx = endIdx + 1
            if nextIdx < len(lyricsList):
                self.bestPartLoopUntil = lyricsList[nextIdx]["time"]
            else:
                self.bestPartLoopUntil = endTime + 4.0
                
            self.bestPartActive = True
            self.bestPartSelectState = None
            self.btnRepeatBestPart.configure(text="Repeat Best Part ON", fg_color=self.toastBorderColor, text_color="#0A0A0A")
            self.showNotification("Repeat Best Part", "Repeat Best Part Aktif! Looping bagian terpilih")
            self.musicEngine.seek(self.bestPartStartTime)
            self.displayLyrics()
        else:
            self.seekToLyricTime(targetTime)

    # * Melompat ke detik lirik lagu yang di-klik user
    def seekToLyricTime(self, targetTime):
        track = self.musicEngine.getCurrentTrack()
        if track and track["duration"] > 0:
            self.musicEngine.seek(targetTime)
            pct = (targetTime / track["duration"]) * 100.0
            self.progressBar.set(pct)
            self.lblTimeCurrentFooter.configure(text=self.musicEngine.formatTime(targetTime))
            self.updateLyricsHighlight(targetTime)
 
    # * Mensinkronisasi highlight baris lirik lagu berdasarkan runtime track player dengan transisi smooth
    def updateLyricsHighlight(self, currentSec):
        lyrics = getattr(self, "lyricsList", [])
        if not lyrics or not self.activeLyricLabels:
            return
            
        activeIndex = -1
        for i, line in enumerate(lyrics):
            if currentSec >= line["time"]:
                activeIndex = i
            else:
                break
                
        oldActive = getattr(self, "lastActiveLyricIndex", -1)
        # Only update if the index actually changed
        if oldActive != activeIndex:
            # Cancel any pending animations
            self._cancelPendingLyricAnimations()
            
            # 1. Fade out old highlight (instant for faster response)
            if oldActive >= 0 and oldActive < len(self.activeLyricLabels):
                old_lbl = self.activeLyricLabels[oldActive]
                old_lbl.configure(font=("Roboto", 13), text_color="#555555")
                old_trans = self._transLabelMap.get(oldActive)
                if old_trans:
                    old_trans.configure(text_color="#888888")
            
            self.lastActiveLyricIndex = activeIndex
            
            # 2. Fade in new highlight (instant for faster response)
            if activeIndex >= 0 and activeIndex < len(self.activeLyricLabels):
                new_lbl = self.activeLyricLabels[activeIndex]
                new_lbl.configure(font=("Roboto", 14, "bold"), text_color=self.toastBorderColor)
                new_trans = self._transLabelMap.get(activeIndex)
                if new_trans:
                    new_trans.configure(text_color="#BBBBBB")
                
                # 3. Animate scroll viewport (Spotify-style inertia)
                try:
                    self.scrollLyrics.update_idletasks()
                    widget_y = new_lbl.winfo_y()
                    canvas_h = self.scrollLyrics._parent_canvas.winfo_height()
                    bbox = self.scrollLyrics._parent_canvas.bbox('all')
                    total_h = bbox[3] if bbox else canvas_h
                    if total_h > canvas_h:
                        target_y = max(0.0, (widget_y - canvas_h * 0.3) / total_h)
                    else:
                        target_y = 0.0
                    current_y = self.scrollLyrics._parent_canvas.yview()[0]
                    # Use faster scroll animation
                    self.animateScroll(current_y, target_y, 0, 8)  # Reduced from 15 to 8 steps
                except Exception:
                    pass
    
    def _cancelPendingLyricAnimations(self):
        # Cancel any pending color or scroll animations
        if hasattr(self, '_pendingLyricAnimations'):
            for anim_id in self._pendingLyricAnimations:
                try:
                    self.after_cancel(anim_id)
                except Exception:
                    pass
        self._pendingLyricAnimations = []

    # * Menjalankan animasi smooth scroll untuk centering lirik lagu (Spotify-style)
    def animateScroll(self, start_y, end_y, step=0, max_steps=12):
        if not self.scrollLyrics or not self.scrollLyrics.winfo_exists():
            return
        if step > max_steps:
            try:
                self.scrollLyrics._parent_canvas.yview_moveto(end_y)
            except Exception:
                pass
            return
            
        t = step / max_steps
        easing = t * t * (3.0 - 2.0 * t)  # Smoothstep easing
        current = start_y + (end_y - start_y) * easing
        try:
            self.scrollLyrics._parent_canvas.yview_moveto(current)
        except Exception:
            pass
        anim_id = self.after(15, lambda: self.animateScroll(start_y, end_y, step + 1, max_steps))
        if not hasattr(self, '_pendingLyricAnimations'):
            self._pendingLyricAnimations = []
        self._pendingLyricAnimations.append(anim_id)

    # * Animasi smooth color transition (Spotify-style fade highlight)
    def animateColor(self, label, start_hex, end_hex, step=0, max_steps=10):
        if not label or not label.winfo_exists():
            return
        if step > max_steps:
            try:
                label.configure(text_color=end_hex)
            except Exception:
                pass
            return
            
        try:
            # Parse RGB
            r1, g1, b1 = int(start_hex[1:3], 16), int(start_hex[3:5], 16), int(start_hex[5:7], 16)
            r2, g2, b2 = int(end_hex[1:3], 16), int(end_hex[3:5], 16), int(end_hex[5:7], 16)
            
            t = step / max_steps
            r = int(r1 + (r2 - r1) * t)
            g = int(g1 + (g2 - g1) * t)
            b = int(b1 + (b2 - b1) * t)
            
            color_hex = f"#{r:02x}{g:02x}{b:02x}"
            label.configure(text_color=color_hex)
        except Exception:
            pass
        self.after(20, lambda: self.animateColor(label, start_hex, end_hex, step + 1, max_steps))

    # * Mengambil lirik lagu aktif menggunakan scraper multi-api tangguh
    def scrapeActiveTrackLyrics(self):
        track = self.musicEngine.getCurrentTrack()
        if not track:
            self.showNotification("Lyrics Scraper", "No track is playing right now")
            return
            
        self.showNotification("Lyrics Scraper", f"Searching lyrics online for '{track['title']}'...")
        threading.Thread(target=self._scrapeBackground, args=(track["artist"], track["title"], track["path"]), daemon=True).start()

    # * Scrape song metadata (description, singer image) untuk lagu aktif
    def scrapeActiveTrackMetadata(self):
        from Nexus.Core.ArtistAPI import ArtistAPI
        
        track = self.musicEngine.getCurrentTrack()
        if not track:
            self.showNotification("Metadata Scraper", "No track is playing right now")
            return
        
        self.showNotification("Metadata Scraper", f"Fetching artist info for '{track['artist']}'...")
        threading.Thread(target=self._scrapeMetadataBackground, args=(track["artist"],), daemon=True).start()

    # * Thread background scraper untuk artist metadata
    def _scrapeMetadataBackground(self, artist):
        from Nexus.Core.ArtistAPI import ArtistAPI
        import json
        
        try:
            artistApi = ArtistAPI()
            result = artistApi.getArtistInfoNoKey(artist)
            
            if result:
                # Save artist info to all tracks by this artist
                playlist = self.musicEngine.playlist
                for track in playlist:
                    if track.get("artist") == artist:
                        track["artistDescription"] = result["description"]
                        track["artistImage"] = result["imageUrl"]
                        track["artistGenre"] = result["genre"]
                        track["artistListeners"] = result["listeners"]
                
                # Save to cache file
                baseDir = getAppBaseDir()
                artistCacheFile = os.path.join(baseDir, "Lyric", "artist_cache.json")
                os.makedirs(os.path.dirname(artistCacheFile), exist_ok=True)
                
                artistCache = {}
                if os.path.exists(artistCacheFile):
                    try:
                        with open(artistCacheFile, "r", encoding="utf-8") as f:
                            artistCache = json.load(f)
                    except:
                        pass
                
                artistCache[artist] = result
                
                with open(artistCacheFile, "w", encoding="utf-8") as f:
                    json.dump(artistCache, f, indent=2, ensure_ascii=False)
                
                self.after(0, lambda: self.showNotification("Metadata Scraper", f"Updated: {artist}"))
                self.after(0, lambda: self.updateArtistDisplay(result))
            else:
                self.after(0, lambda: self.showNotification("Metadata Scraper", "No artist info found"))
                
        except Exception as e:
            print(f"[Metadata Scraper] Error: {e}")
            self.after(0, lambda: self.showNotification("Metadata Scraper", f"Error: {str(e)}"))

    # * Update artist display di UI
    def updateArtistDisplay(self, artistData):
        # Update artist info panel di UI
        # Ini akan diimplementasikan nanti saat update UI layout
        pass

    # * Thread background scraper mandiri agar window utama UI tidak mengalami freeze
    def _scrapeBackground(self, artist, title, trackPath):
        import urllib.request
        import urllib.parse
        import json
        import re
        
        def cleanName(name):
            if not name: return ""
            name = re.sub(r'\(.*?\)', '', name)
            name = re.sub(r'\[.*?\]', '', name)
            name = re.sub(r'(?i)\b(feat|featuring|official|video|music|lyrics|remix|audio|hd)\b.*', '', name)
            return name.strip()

        cArtist = cleanName(artist)
        cTitle = cleanName(title)
        
        # Get album info for better search accuracy
        cAlbum = ""
        try:
            track = self.musicEngine.getCurrentTrack()
            if track:
                album = track.get("album", "")
                if album:
                    cAlbum = cleanName(album)
        except Exception:
            pass
        
        print(f"[Lyrics Scraper] Starting scrape for: {cArtist} - {cTitle} (Album: {cAlbum if cAlbum else 'N/A'})")
        
        baseDir = getAppBaseDir()
        lyricsFolder = os.path.join(baseDir, "Lyric")
        os.makedirs(lyricsFolder, exist_ok=True)
        
        lyricsText = ""
        
        # Service 1: lrclib.net (Scraper utama)
        try:
            # Try multiple query variations for better matching
            queries = []
            if cAlbum:
                queries.append(f"{cArtist} {cTitle} {cAlbum}".strip())
            queries.append(f"{cArtist} {cTitle}".strip())
            queries.append(f"{cTitle}".strip())  # Title-only fallback
            
            for query in queries:
                url = f"https://lrclib.net/api/search?q={urllib.parse.quote(query)}"
                req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
                with urllib.request.urlopen(req, timeout=5) as resp:
                    data = json.loads(resp.read().decode('utf-8'))
                    if data and isinstance(data, list) and len(data) > 0:
                        # Prefer syncedLyrics over plain lyrics
                        syncedLyrics = data[0].get("syncedLyrics", "")
                        plainLyrics = data[0].get("lyrics", "")
                        lyricsText = syncedLyrics if syncedLyrics else plainLyrics
                        if syncedLyrics:
                            print(f"[Lyrics Scraper] lrclib.net: Found SYNCED lyrics for {query}")
                            break
                        elif plainLyrics:
                            print(f"[Lyrics Scraper] lrclib.net: Found PLAIN lyrics for {query} (no timestamps)")
                            break
        except Exception as e:
            print(f"[Lyrics Scraper] lrclib.net error: {e}")
            pass
            
        # Service 2: lyrics.ovh (Fallback cadangan)
        if not lyricsText:
            try:
                url = f"https://api.lyrics.ovh/v1/{urllib.parse.quote(cArtist)}/{urllib.parse.quote(cTitle)}"
                req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
                with urllib.request.urlopen(req, timeout=5) as resp:
                    data = json.loads(resp.read().decode('utf-8'))
                    lyricsText = data.get("lyrics", "")
                    print(f"[Lyrics Scraper] lyrics.ovh: Found lyrics for {cArtist} - {cTitle}")
            except Exception as e:
                print(f"[Lyrics Scraper] lyrics.ovh error: {e}")
                pass

        # Service 3: ChartLyrics (Fallback ketiga)
        if not lyricsText:
            try:
                url = f"https://api.chartlyrics.com/apiv1.asmx/SearchLyricDirect?artist={urllib.parse.quote(cArtist)}&song={urllib.parse.quote(cTitle)}"
                req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
                with urllib.request.urlopen(req, timeout=5) as resp:
                    data = resp.read().decode('utf-8')
                    # ChartLyrics returns XML, parse it
                    import xml.etree.ElementTree as ET
                    root = ET.fromstring(data)
                    lyricElem = root.find('Lyric')
                    if lyricElem is not None and lyricElem.text:
                        lyricsText = lyricElem.text
                        print(f"[Lyrics Scraper] ChartLyrics: Found lyrics for {cArtist} - {cTitle}")
            except Exception as e:
                print(f"[Lyrics Scraper] ChartLyrics error: {e}")
                pass

        # Post-process: ganti baris kosong (gap instrumental) dengan "..."
        if lyricsText:
            processed = []
            for line in lyricsText.split('\n'):
                stripped = line.strip()
                # Baris LRC kosong: cuma ada timestamp tanpa teks, misal "[00:15.30] " atau "[00:15.30]"
                lrc_match = re.match(r'^(\[\d+:\d+(?:\.\d+)?\])\s*$', stripped)
                if lrc_match:
                    processed.append(f"{lrc_match.group(1)} ...")
                elif stripped == '':
                    processed.append('...')
                else:
                    processed.append(line)
            lyricsText = '\n'.join(processed)
                
        if lyricsText:
            safeFilename = f"{artist} - {title}.txt".replace("/", "_").replace("\\", "_")
            savePath = os.path.join(lyricsFolder, safeFilename)
            
            # Check if file already exists and add "..." at 00:00.00
            if os.path.exists(savePath):
                with open(savePath, "r", encoding="utf-8") as f:
                    existingLyrics = f.read()
                
                # Check if "..." at 00:00.00 already exists
                if not re.search(r'^\[00:00\.00\]\s*\.\.\.', existingLyrics, re.MULTILINE):
                    # Prepend "[00:00.00] ..." to existing lyrics
                    lyricsText = "[00:00.00] ...\n" + existingLyrics
                else:
                    lyricsText = existingLyrics
            else:
                # Add "[00:00.00] ..." at the beginning for new lyrics
                lyricsText = "[00:00.00] ...\n" + lyricsText
            
            with open(savePath, "w", encoding="utf-8") as f:
                f.write(lyricsText)
                
            # Jadwalkan update GUI secara aman di main thread
            self.after(0, lambda: self.showNotification("Lyrics Scraper", "Lyrics found & saved successfully!"))
            self.lyricsList = self.musicEngine.loadLyrics(trackPath)
            self.after(0, self.displayLyrics)
            
            # Auto-translate lyrics ke Indonesia
            self.musicEngine.translateLyricsToIndonesian(self.lyricsList, trackPath)
            self._translatedLyrics = self.musicEngine._translationCache.get(trackPath, {})
            self.after(0, self.displayLyrics)
        else:
            self.after(0, lambda: self.showNotification("Lyrics Scraper", "Could not find lyrics online for this song"))

    # * Bulk Scraper untuk mengunduh semua lirik lagu yang ada di playlist sekaligus
    def scrapeAllTrackLyrics(self):
        playlist = self.musicEngine.playlist
        if not playlist:
            self.showNotification("Lyrics Scraper", "Playlist is empty")
            return
        self.showNotification("Lyrics Scraper", "Bulk lyrics download starting in background...")
        threading.Thread(target=self._scrapeAllBackground, daemon=True).start()

    # * Scrape official video dari YouTube untuk lagu aktif
    def scrapeActiveTrackVideo(self):
        from Nexus.Core.YouTubeAPI import YouTubeAPI
        
        track = self.musicEngine.getCurrentTrack()
        if not track:
            self.showNotification("Video Scraper", "No track is playing right now")
            return
        
        # Check API key
        apiKey = self.youtubeApiKey.get()
        if not apiKey:
            self.showNotification("Video Scraper", "YouTube API Key not set. Please set it in Control Center.")
            return
        
        self.showNotification("Video Scraper", f"Searching official video for '{track['title']}'...")
        threading.Thread(target=self._scrapeVideoBackground, args=(track["artist"], track["title"], apiKey, None, False, True), daemon=True).start()

    # * Thread background scraper untuk YouTube video
    def _scrapeVideoBackground(self, artist, title, apiKey, targetTrack=None, skipIfExists=False, forceReplace=False):
        from Nexus.Core.YouTubeAPI import YouTubeAPI
        import json
        
        try:
            # Find target track in playlist or use current track
            track = targetTrack
            if not track:
                track = self.musicEngine.getCurrentTrack()
            
            if not track:
                return
            
            # Skip if video already exists and skipIfExists is True (for "All Song" mode)
            if skipIfExists and track.get("videoId") and not forceReplace:
                print(f"[Video Scraper] Skipping {artist} - {title} (video already exists)")
                return
            
            # Force replace: delete old video file if exists
            if forceReplace and track.get("videoId"):
                oldVideoId = track.get("videoId")
                baseDir = getAppBaseDir()
                videoDir = os.path.join(baseDir, "video")
                artistFolder = artist.replace("/", "_").replace("\\", "_").replace(":", "_").replace("*", "_").replace("?", "_").replace('"', "_").replace("<", "_").replace(">", "_").replace("|", "_")
                artistDir = os.path.join(videoDir, artistFolder)
                oldCachePath = os.path.join(artistDir, f"{oldVideoId}.mp4")
                if os.path.exists(oldCachePath):
                    try:
                        os.remove(oldCachePath)
                        print(f"[Video Scraper] Deleted old video: {oldCachePath}")
                    except Exception as e:
                        print(f"[Video Scraper] Failed to delete old video: {e}")
            
            youtube = YouTubeAPI(apiKey=apiKey)
            result = youtube.searchOfficialVideo(artist, title, preferLyricVideo=False)
            
            if result:
                if track:
                    track["videoId"] = result["videoId"]
                    track["videoTitle"] = result["title"]
                    track["videoThumbnail"] = result["thumbnailUrl"]
                    track["videoDescription"] = result["description"]
                    track["videoChannel"] = result["channelTitle"]
                    
                    # Create video cache folder with artist subfolder
                    baseDir = getAppBaseDir()
                    videoDir = os.path.join(baseDir, "video")
                    os.makedirs(videoDir, exist_ok=True)
                    
                    # Create artist-specific folder (sanitize artist name)
                    artistFolder = artist.replace("/", "_").replace("\\", "_").replace(":", "_").replace("*", "_").replace("?", "_").replace('"', "_").replace("<", "_").replace(">", "_").replace("|", "_")
                    artistDir = os.path.join(videoDir, artistFolder)
                    os.makedirs(artistDir, exist_ok=True)
                    
                    # Save to cache file
                    videoCacheFile = os.path.join(videoDir, "video_cache.json")
                    videoCache = {}
                    if os.path.exists(videoCacheFile):
                        try:
                            with open(videoCacheFile, "r", encoding="utf-8") as f:
                                videoCache = json.load(f)
                        except:
                            pass
                    
                    cacheKey = f"{artist} - {title}"
                    videoCache[cacheKey] = result
                    
                    with open(videoCacheFile, "w", encoding="utf-8") as f:
                        json.dump(videoCache, f, indent=2, ensure_ascii=False)
                    
                    # Download video preview using yt-dlp (save to artist folder)
                    videoId = result["videoId"]
                    cachePath = os.path.join(artistDir, f"{videoId}.mp4")
                    
                    # Delete old video if exists (overwrite behavior)
                    if os.path.exists(cachePath):
                        try:
                            # Stop video playback if currently playing this file
                            if hasattr(self, 'videoPlayer') and self.videoPlayer:
                                self.videoPlayer.stop()
                                self.videoPlayer = None
                            
                            # Wait a bit for file handles to release
                            time.sleep(0.5)
                            
                            os.remove(cachePath)
                            print(f"[Video Scraper] Deleted old video: {cachePath}")
                        except Exception as e:
                            print(f"[Video Scraper] Error deleting old video: {e}")
                            # If file is locked, try to rename it instead
                            try:
                                backupPath = cachePath + ".old"
                                if os.path.exists(backupPath):
                                    os.remove(backupPath)
                                os.rename(cachePath, backupPath)
                                print(f"[Video Scraper] Moved old video to backup: {backupPath}")
                            except Exception as e2:
                                print(f"[Video Scraper] Could not move old video: {e2}")
                    
                    self.downloadVideoPreview(videoId, cachePath)
                    
                    self.after(0, lambda: self.showNotification("Video Scraper", f"Found: {result['title']}"))
                    # Only update display if this is the current playing track (compare by path)
                    currentTrack = self.musicEngine.getCurrentTrack()
                    if currentTrack and currentTrack.get("path") == track.get("path"):
                        self.after(0, lambda: self.updateVideoDisplay(result))
                    else:
                        # For non-current tracks, just update the track data
                        print(f"[Video Scraper] Video data saved for {artist} - {title} (not currently playing)")
            else:
                self.after(0, lambda: self.showNotification("Video Scraper", "No official video found"))
                
        except Exception as e:
            print(f"[Video Scraper] Error: {e}")
            self.after(0, lambda: self.showNotification("Video Scraper", f"Error: {str(e)}"))
    
    # * Download video preview using yt-dlp (cut to 15 seconds from middle)
    def downloadVideoPreview(self, videoId, cachePath):
        try:
            import yt_dlp
            import subprocess
            
            # Get selected resolution from dropdown
            resolution = getattr(self, 'videoResolution', '720p')
            print(f"[Video] User selected resolution: {resolution}")
            
            # Check if ffmpeg is available
            import shutil
            ffmpeg_available = shutil.which('ffmpeg') is not None
            print(f"[Video] FFmpeg available: {ffmpeg_available}")
            
            # Map resolution to height and format string with bitrate limits
            if ffmpeg_available:
                # With ffmpeg: can merge video+audio for best quality
                res_map = {
                    "360p": (360, 'bestvideo[height<=360]+bestaudio/best[height<=360]', '500k'),
                    "480p": (480, 'bestvideo[height<=480]+bestaudio/best[height<=480]', '800k'),
                    "720p": (720, 'bestvideo[height<=720]+bestaudio/best[height<=720]', '1500k'),
                    "1080p": (1080, 'bestvideo[height<=1080]+bestaudio/best[height<=1080]', '3000k'),
                    "2K": (1440, 'bestvideo+bestaudio/best', '5000k')
                }
            else:
                # Without ffmpeg: use single-file formats only (no merge needed)
                # YouTube single-file MP4 formats: 18 (360p), 22 (720p)
                # Higher resolutions require merging video+audio streams
                print(f"[Video] FFmpeg not available - limited to 720p max resolution")
                res_map = {
                    "360p": (360, '18', '500k'),  # Format 18 = 360p MP4
                    "480p": (480, '18', '800k'),  # Fallback to 360p
                    "720p": (720, '22', '1500k'),  # Format 22 = 720p MP4
                    "1080p": (720, '22', '3000k'),  # Fallback to 720p
                    "2K": (720, '22', '5000k')  # Fallback to 720p
                }
            
            target_height, format_str, bitrate = res_map.get(resolution, (720, '22', '1500k'))
            print(f"[Video] Using format: {format_str} (target height: {target_height})")
            
            # Temporary download path
            tempPath = cachePath.replace(".mp4", "_temp.mp4")
            
            # Ensure directory exists
            os.makedirs(os.path.dirname(tempPath), exist_ok=True)
            
            ydl_opts = {
                'format': format_str,
                'outtmpl': tempPath,
                'quiet': False,  # Enable logging to see errors
                'no_warnings': False,
                'ignoreerrors': False,  # Don't ignore errors
            }
            
            # Only set merge_output_format if ffmpeg is available
            if ffmpeg_available:
                ydl_opts['merge_output_format'] = 'mp4'
            
            print(f"[Video] Downloading video with resolution: {resolution} (target height: {target_height}, max bitrate: {bitrate})")
            
            try:
                with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                    ydl.download([f"https://www.youtube.com/watch?v={videoId}"])
            except Exception as e:
                print(f"[Video] yt-dlp download error: {e}")
                # Try with simpler format as fallback (single file only)
                print(f"[Video] Retrying with simpler format...")
                ydl_opts['format'] = 'best[ext=mp4]/best'
                if ffmpeg_available:
                    ydl_opts['merge_output_format'] = 'mp4'
                with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                    ydl.download([f"https://www.youtube.com/watch?v={videoId}"])
            
            # Check if temp file was actually created
            if not os.path.exists(tempPath):
                print(f"[Video] Download failed - temp file not created: {tempPath}")
                return
            
            # Check if file is too small (corrupted/incomplete)
            file_size = os.path.getsize(tempPath)
            if file_size < 1024:  # Less than 1KB
                print(f"[Video] Download failed - file too small: {file_size} bytes")
                if os.path.exists(tempPath):
                    os.remove(tempPath)
                return
            
            # Wait for file to be fully written (important for large files)
            print(f"[Video] Download complete, file size: {file_size / (1024 * 1024):.2f}MB")
            time.sleep(1)  # Wait 1 second for file handles to release
            
            # Check actual downloaded resolution
            try:
                import cv2
                cap = cv2.VideoCapture(tempPath)
                actual_width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
                actual_height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
                file_size = os.path.getsize(tempPath) / (1024 * 1024)  # MB
                cap.release()
                print(f"[Video] Actual downloaded resolution: {actual_width}x{actual_height}, Size: {file_size:.2f}MB")
                
                # If resolution is much lower than expected, try again with different format
                if actual_height < target_height * 0.8 and target_height > 720:
                    print(f"[Video] Resolution too low ({actual_height} vs target {target_height}), retrying with different format...")
                    os.remove(tempPath)
                    
                    # Try alternative format for higher resolutions (single file only if no ffmpeg)
                    if ffmpeg_available:
                        ydl_opts['format'] = f'bestvideo[ext=mp4][height>={target_height}]+bestaudio[ext=m4a]/bestvideo[ext=mp4]+bestaudio[ext=m4a]/best'
                    else:
                        # Without ffmpeg, try best quality single file
                        ydl_opts['format'] = 'best[ext=mp4][height>=720]/best[ext=mp4]/best'
                    
                    print(f"[Video] Retry format: {ydl_opts['format']}")
                    
                    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                        ydl.download([f"https://www.youtube.com/watch?v={videoId}"])
                    
                    cap = cv2.VideoCapture(tempPath)
                    actual_width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
                    actual_height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
                    file_size = os.path.getsize(tempPath) / (1024 * 1024)
                    cap.release()
                    print(f"[Video] Retry - Actual resolution: {actual_width}x{actual_height}, Size: {file_size:.2f}MB")
                    
            except Exception as e:
                print(f"[Video] Could not determine actual resolution: {e}")
            
            # Get video duration
            try:
                import cv2
                cap = cv2.VideoCapture(tempPath)
                fps = cap.get(cv2.CAP_PROP_FPS)
                frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
                duration = frame_count / fps if fps > 0 else 60
                cap.release()
            except:
                duration = 60
            
            # Pick random 20-second segment from middle-ish of video
            if duration > 30:
                start_time = random.uniform(duration * 0.1, duration * 0.75)
            elif duration > 20:
                start_time = random.uniform(3, duration - 18)
            else:
                start_time = 0
            
            # Cut video using FFmpeg (preferred for quality) or cv2 fallback
            try:
                import shutil
                ffmpeg_path = shutil.which('ffmpeg')
                
                if ffmpeg_path:
                    # Try stream copy first (faster, no re-encoding)
                    try:
                        subprocess.run([
                            ffmpeg_path, '-i', tempPath,
                            '-ss', str(start_time),
                            '-t', '30',
                            '-c', 'copy',  # Stream copy, no re-encoding
                            '-movflags', '+faststart',  # Better MP4 compatibility
                            '-y',
                            cachePath
                        ], check=True, capture_output=True, timeout=60, creationflags=subprocess.CREATE_NO_WINDOW)
                        
                        if os.path.exists(tempPath):
                            os.remove(tempPath)
                        
                        # Check final file size
                        final_size = os.path.getsize(cachePath) / (1024 * 1024)
                        print(f"[Video] Cut 20s preview (FFmpeg stream copy) to: {cachePath}, Size: {final_size:.2f}MB")
                    except subprocess.TimeoutExpired:
                        print(f"[Video] FFmpeg stream copy timeout, trying re-encoding...")
                        raise
                    except Exception as e:
                        print(f"[Video] FFmpeg stream copy failed: {e}, trying re-encoding...")
                        # Fallback to re-encoding
                        subprocess.run([
                            ffmpeg_path, '-i', tempPath,
                            '-ss', str(start_time),
                            '-t', '30',
                            '-c:v', 'libx264',  # Re-encode with H.264
                            '-preset', 'medium',  # Medium preset
                            '-crf', '23',  # Quality factor
                            '-b:v', bitrate,  # Limit video bitrate
                            '-pix_fmt', 'yuv420p',  # Pixel format compatibility
                            '-movflags', '+faststart',  # MP4 compatibility
                            '-c:a', 'aac',  # Re-encode audio
                            '-b:a', '128k',  # Audio bitrate
                            '-y',
                            cachePath
                        ], check=True, capture_output=True, timeout=120, creationflags=subprocess.CREATE_NO_WINDOW)
                        
                        if os.path.exists(tempPath):
                            os.remove(tempPath)
                        
                        final_size = os.path.getsize(cachePath) / (1024 * 1024)
                        print(f"[Video] Cut 20s preview (FFmpeg re-encode) to: {cachePath}, Size: {final_size:.2f}MB")
                else:
                    # Fallback: cv2 with mp4v codec (compatible with MP4)
                    import cv2
                    
                    cap = cv2.VideoCapture(tempPath)
                    fps = cap.get(cv2.CAP_PROP_FPS)
                    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
                    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
                    
                    # Reduce resolution for cv2 fallback to save space
                    if width > 1920:
                        scale = 1920 / width
                        width = 1920
                        height = int(height * scale)
                    elif width > 1280 and resolution in ["720p", "2K"]:
                        scale = 1280 / width
                        width = 1280
                        height = int(height * scale)
                    
                    cap.set(cv2.CAP_PROP_POS_MSEC, start_time * 1000)
                    
                    # Use mp4v codec (compatible with MP4 format)
                    fourcc = cv2.VideoWriter_fourcc(*'mp4v')
                    out = cv2.VideoWriter(cachePath, fourcc, fps, (width, height))
                    
                    target_frames = int(20 * fps)
                    frames_written = 0
                    
                    while frames_written < target_frames:
                        ret, frame = cap.read()
                        if not ret:
                            break
                        # Resize frame if needed
                        if frame.shape[1] != width or frame.shape[0] != height:
                            frame = cv2.resize(frame, (width, height))
                        out.write(frame)
                        frames_written += 1
                    
                    cap.release()
                    out.release()
                    
                    # Wait a bit for file handles to release
                    time.sleep(0.5)
                    
                    if os.path.exists(tempPath):
                        os.remove(tempPath)
                    
                    # Check final file size
                    final_size = os.path.getsize(cachePath) / (1024 * 1024)
                    print(f"[Video] Cut 20s preview (cv2 mp4v, resized to {width}x{height}) to: {cachePath}, Size: {final_size:.2f}MB")
                    
                    # Validate video file
                    try:
                        import cv2
                        test_cap = cv2.VideoCapture(cachePath)
                        if not test_cap.isOpened():
                            print(f"[Video] Corrupted file detected, deleting: {cachePath}")
                            if os.path.exists(cachePath):
                                os.remove(cachePath)
                        test_cap.release()
                    except:
                        print(f"[Video] Validation failed, deleting: {cachePath}")
                        if os.path.exists(cachePath):
                            os.remove(cachePath)
            except Exception as e:
                print(f"[Video] Cut failed, using full video: {e}")
                # Fallback: rename temp to cache
                if os.path.exists(tempPath):
                    try:
                        # Wait for file handles to release
                        time.sleep(0.5)
                        os.rename(tempPath, cachePath)
                    except:
                        pass
            
        except ImportError:
            print("[Video] yt-dlp not installed, skipping download")
        except Exception as e:
            print(f"[Video Download] Error: {e}")
            # Don't crash on 403 or other download errors

    # * Update video display di UI
    def updateVideoDisplay(self, videoData):
        try:
            print(f"[Video Display] Updating display for: {videoData.get('title', 'Unknown')}")
            
            # Create video cache folder
            baseDir = getAppBaseDir()
            videoDir = os.path.join(baseDir, "video")
            os.makedirs(videoDir, exist_ok=True)

            # Check if video already cached (try artist folder first)
            videoId = videoData.get("videoId", "")
            artist = videoData.get("channelTitle", "") or videoData.get("artist", "")
            
            # Sanitize artist name for folder
            artistFolder = artist.replace("/", "_").replace("\\", "_").replace(":", "_").replace("*", "_").replace("?", "_").replace('"', "_").replace("<", "_").replace(">", "_").replace("|", "_")
            artistDir = os.path.join(videoDir, artistFolder)
            
            # Try artist folder first
            cachePath = os.path.join(artistDir, f"{videoId}.mp4")
            
            # If not in artist folder, try main video folder (backward compatibility)
            if not os.path.exists(cachePath):
                cachePath = os.path.join(videoDir, f"{videoId}.mp4")

            print(f"[Video Display] Checking cache path: {cachePath}")
            
            if os.path.exists(cachePath):
                print(f"[Video Display] Video found in cache, playing...")
                # Load from cache
                self.playVideoFromCache(cachePath)
            else:
                print(f"[Video Display] Video not in cache, downloading...")
                # Download preview clip using yt-dlp (save to artist folder)
                os.makedirs(artistDir, exist_ok=True)
                cachePath = os.path.join(artistDir, f"{videoId}.mp4")
                self.downloadVideoPreview(videoId, cachePath)
                # After download, play it
                if os.path.exists(cachePath):
                    print(f"[Video Display] Download complete, playing...")
                    self.playVideoFromCache(cachePath)
                else:
                    print(f"[Video Display] Download failed, showing thumbnail...")
                    # Fallback to thumbnail if download failed
                    self.showVideoThumbnail(videoData)

            # Store video data
            self.currentVideoData = videoData

        except Exception as e:
            print(f"[Video Display] Error: {e}")
            self.drawDefaultVideoCanvas()
    
    # * Show video thumbnail with play button
    def showVideoThumbnail(self, videoData):
        try:
            thumbnailUrl = videoData.get("thumbnailUrl", "")
            if thumbnailUrl:
                import urllib.request
                import io
                from PIL import Image, ImageTk
                try:
                    with urllib.request.urlopen(thumbnailUrl) as response:
                        image_data = response.read()
                    image = Image.open(io.BytesIO(image_data))
                    image = image.resize((300, 170), Image.LANCZOS)
                    ctkImage = ctk.CTkImage(image, size=(300, 170))
                    
                    self.videoCanvas.delete("all")
                    self.videoCanvas.create_image(0, 0, image=ctkImage, anchor="nw")
                    
                    # Draw play button overlay
                    self.videoCanvas.create_oval(130, 65, 170, 105, fill="white", outline="")
                    self.videoCanvas.create_polygon(145, 75, 145, 95, 165, 85, fill="#FF0000", outline="")
                except Exception as e:
                    print(f"[Video Display] Error loading thumbnail: {e}")
                    self.drawDefaultVideoCanvas()
            else:
                self.drawDefaultVideoCanvas()
        except Exception as e:
            print(f"[Video Display] Error loading thumbnail: {e}")
            self.drawDefaultVideoCanvas()
    
    # * Load video from cache for current track
    def loadVideoFromCache(self, track):
        try:
            baseDir = getAppBaseDir()
            videoDir = os.path.join(baseDir, "video")
            os.makedirs(videoDir, exist_ok=True)
            
            # Check if video exists in cache for this track
            videoCacheFile = os.path.join(videoDir, "video_cache.json")
            if os.path.exists(videoCacheFile):
                import json
                try:
                    with open(videoCacheFile, "r", encoding="utf-8") as f:
                        videoCache = json.load(f)
                    
                    cacheKey = f"{track.get('artist', '')} - {track.get('title', '')}"
                    if cacheKey in videoCache:
                        videoData = videoCache[cacheKey]
                        videoId = videoData.get("videoId", "")
                        artist = track.get("artist", "")
                        
                        # Sanitize artist name for folder
                        artistFolder = artist.replace("/", "_").replace("\\", "_").replace(":", "_").replace("*", "_").replace("?", "_").replace('"', "_").replace("<", "_").replace(">", "_").replace("|", "_")
                        artistDir = os.path.join(videoDir, artistFolder)
                        
                        # Try artist folder first
                        cachePath = os.path.join(artistDir, f"{videoId}.mp4")
                        
                        # If not in artist folder, try main video folder (backward compatibility)
                        if not os.path.exists(cachePath):
                            cachePath = os.path.join(videoDir, f"{videoId}.mp4")
                        
                        if os.path.exists(cachePath):
                            self.playVideoFromCache(cachePath)
                        else:
                            self.showVideoThumbnail(videoData)
                except json.JSONDecodeError:
                    print(f"[Video Cache] JSON file corrupted, skipping cache")
                except Exception as e:
                    print(f"[Video Cache] Error loading cache: {e}")
        except Exception as e:
            print(f"[Video Cache] Error: {e}")

    # * Play video from local cache with multiprocessing for true parallelism
    def playVideoFromCache(self, cachePath):
        try:
            import cv2
            from PIL import Image, ImageTk
            
            # Stop any existing video
            if self.videoCap is not None:
                self.videoCap.release()
                self.videoCap = None
            if self.videoDecodingThread is not None and self.videoDecodingThread.is_alive():
                self.videoPlaying = False  # Signal thread to stop
                self.videoDecodingThread.join(timeout=1.0)
            
            # Stop existing decode process
            if self.videoDecodeProcess is not None:
                try:
                    if self.videoFramePipe and self.videoFramePipe[1]:
                        self.videoFramePipe[1].send("STOP")
                    self.videoDecodeProcess.join(timeout=1)
                    if self.videoDecodeProcess.is_alive():
                        self.videoDecodeProcess.terminate()
                except:
                    pass
                self.videoDecodeProcess = None
                self.videoFramePipe = None
            
            self.videoPlaying = False
            self.videoFrameQueue = None  # Disable threading
            
            # Use FFmpeg with NVIDIA CUDA hardware decoder (REAL GPU decoding)
            print("[Video] Using FFmpeg with NVIDIA CUDA hardware decoder (h264_cuvid)")
            
            import subprocess
            import shutil
            import numpy as np
            from PIL import Image, ImageTk
            
            ffmpeg_path = shutil.which('ffmpeg')
            if not ffmpeg_path:
                print("[Video] FFmpeg not found, falling back to OpenCV")
                self.videoCap = cv2.VideoCapture(cachePath)
                self.videoCap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                self.videoCap.set(cv2.CAP_PROP_FPS, 30)
                self.videoFrameDelay = int(1000 / 30)
                self.videoPlaying = True
                self.playVideoFrame()
                return
            
            # Get video dimensions (OpenCV) and duration (ffprobe for reliability)
            temp_cap = cv2.VideoCapture(cachePath)
            width = int(temp_cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            height = int(temp_cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            ocv_fps = temp_cap.get(cv2.CAP_PROP_FPS) or 30
            ocv_frames = int(temp_cap.get(cv2.CAP_PROP_FRAME_COUNT))
            temp_cap.release()
            
            # Use ffprobe for reliable duration (OpenCV frame count is often wrong for YouTube videos)
            import subprocess
            import json
            try:
                ffprobe_path = shutil.which('ffprobe')
                if ffprobe_path:
                    probe_cmd = [ffprobe_path, '-v', 'quiet', '-print_format', 'json',
                                 '-show_format', cachePath]
                    probe_result = subprocess.run(probe_cmd, capture_output=True, text=True, timeout=10, creationflags=subprocess.CREATE_NO_WINDOW)
                    probe_data = json.loads(probe_result.stdout)
                    duration = float(probe_data.get('format', {}).get('duration', 0))
                else:
                    duration = 0
            except Exception:
                duration = 0
            
            if duration <= 0:
                # Fallback: try OpenCV frame count (saved before release)
                duration = ocv_frames / ocv_fps if ocv_fps > 0 and ocv_frames > 0 else 0
            
            # Pick random start position from middle-ish of video
            if duration > 30:
                # Random start between 10% and 80% of the video
                seek_sec = random.uniform(duration * 0.1, duration * 0.8)
            elif duration > 10:
                seek_sec = random.uniform(2, duration - 5)
            else:
                seek_sec = 0
            print(f"[Video] Random seek to {seek_sec:.1f}s (video duration={duration:.1f}s)")
            
            # GPU decode with -hwaccel cuda (NVIDIA), scale to EXACT cover mode dimensions.
            # This way Python only needs to CROP (no resize), eliminating double-scale blur.
            # Must MATCH the cover mode logic in playVideoFrame():
            #   if canvas_ratio > img_ratio → fill by WIDTH (width fits, height overflows)
            #   else → fill by HEIGHT (height fits, width overflows)
            canvas_w = max(1, self.videoCanvas.winfo_width())
            canvas_h = max(1, self.videoCanvas.winfo_height())
            img_ratio = width / height
            canvas_ratio = canvas_w / canvas_h
            
            if canvas_ratio > img_ratio:
                # Canvas is wider: fill canvas width, let height overflow
                scale_w = max(100, canvas_w)
                scale_h = int(scale_w / img_ratio + 0.5)
            else:
                # Canvas is taller: fill canvas height, let width overflow
                scale_h = max(100, canvas_h)
                scale_w = int(scale_h * img_ratio + 0.5)
            
            # Ensure even dimensions (required by codecs)
            if scale_w % 2 != 0: scale_w += 1
            if scale_h % 2 != 0: scale_h += 1
            # GPU decode still used for hardware acceleration, just scaling is on CPU
            cmd = [
                ffmpeg_path,
                '-stream_loop', '-1',
                '-ss', f'{seek_sec:.1f}',
                '-hwaccel', 'cuda',
                '-hwaccel_device', '0',
                '-i', cachePath,
                '-an',
                '-vf', f'scale={scale_w}:{scale_h}:flags=lanczos',
                '-f', 'rawvideo',
                '-pix_fmt', 'rgb24',
                '-'
            ]

            self.videoFFmpeg = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                bufsize=scale_w * scale_h * 3 * 2,
                creationflags=subprocess.CREATE_NO_WINDOW
            )
            print(f'[Video] Using GPU decode + CPU lanczos scaling ({scale_w}x{scale_h})')
            import threading
            def _drainStderr(proc):
                for line in iter(proc.stderr.readline, b''):
                    pass
            threading.Thread(target=_drainStderr, args=(self.videoFFmpeg,), daemon=True).start()

            self.videoWidth = scale_w
            self.videoHeight = scale_h
            self.videoFrameSize = self.videoWidth * self.videoHeight * 3
            self.videoFrameDelay = int(1000 / 30)
            self.videoCachePath = cachePath
            self.videoPlaying = True
            self._videoRetries = 0
            self._lastVideoFrameTime = 0
            self.playVideoFrame()

        except ImportError:
            print("[Video] cv2 or multiprocessing not installed, showing thumbnail instead")
            self.showVideoThumbnail({"thumbnailUrl": ""})
        except Exception as e:
            print(f"[Video] Error: {e}")
            self.showVideoThumbnail({"thumbnailUrl": ""})

    # * Play single video frame (called in loop) dengan time pacing agar video tidak terlalu cepat
    def playVideoFrame(self):
        if not self.videoPlaying or self.state() == "iconic":
            self.videoFramePending = False
            if self.videoPlaying and self.state() == "iconic":
                self.after(200, self.playVideoFrame)
            return

        import time
        now = time.time()
        lastTime = getattr(self, '_lastVideoFrameTime', 0)
        targetDelay = getattr(self, 'videoFrameDelay', 33) / 1000.0

        if lastTime > 0:
            elapsed = now - lastTime
            if elapsed < targetDelay:
                self.videoFramePending = False
                waitMs = max(5, int((targetDelay - elapsed) * 1000))
                self.after(waitMs, self.playVideoFrame)
                return

        self._lastVideoFrameTime = now

        if self.videoFramePending:
            return

        self.videoFramePending = True

        try:
            import cv2
            import numpy as np
            from PIL import Image, ImageTk

            if hasattr(self, 'videoFFmpeg') and self.videoFFmpeg:
                raw_frame = self.videoFFmpeg.stdout.read(self.videoFrameSize)

                if not raw_frame or len(raw_frame) < self.videoFrameSize:
                    retries = getattr(self, '_videoRetries', 0)
                    self._videoRetries = retries + 1
                    self.videoFramePending = False
                    if self._videoRetries <= 20 and self.videoPlaying and self.videoFFmpeg and self.videoFFmpeg.poll() is None:
                        self.after(5, self.playVideoFrame)
                    else:
                        self._videoRetries = 0
                        if self.videoPlaying and hasattr(self, 'videoCachePath'):
                            self.videoFFmpeg.terminate()
                            self.videoFFmpeg = None
                            self.after(50, lambda: self.playVideoFromCache(self.videoCachePath))
                        else:
                            self.videoFFmpeg = None
                            self.videoPlaying = False
                    return

                frame = np.frombuffer(raw_frame, dtype=np.uint8).reshape((self.videoHeight, self.videoWidth, 3))
            else:
                if self.videoCap is None:
                    self.videoPlaying = False
                    self.videoFramePending = False
                    return

                ret, frame = self.videoCap.read()
                if not ret:
                    self.videoCap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                    self.videoFramePending = False
                    if self.videoPlaying:
                        self.after(10, self.playVideoFrame)
                    return

                frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

            image = Image.fromarray(frame)
            canvas_width = self.videoCanvas.winfo_width()
            canvas_height = self.videoCanvas.winfo_height()

            if canvas_width > 0 and canvas_height > 0:
                img_width, img_height = image.size
                if canvas_width <= img_width and canvas_height <= img_height:
                    y_offset = (img_height - canvas_height) // 2
                    x_offset = (img_width - canvas_width) // 2
                    image = image.crop((x_offset, y_offset, x_offset + canvas_width, y_offset + canvas_height))

                photo = ImageTk.PhotoImage(image=image)
                self.videoCanvas.delete("all")
                self.videoCanvas.create_image(0, 0, image=photo, anchor="nw")
                self.videoCanvas.image = photo

            self.videoFramePending = False
            if self.videoPlaying:
                self.after(self.videoFrameDelay, self.playVideoFrame)

        except Exception as e:
            print(f"[Video Frame] Error: {e}")
            self.videoPlaying = False
            self.videoFramePending = False

    def onVideoCanvasClick(self, event):
        """Handle click on video canvas to maximize/restore within app layout."""
        if not self.videoPlaying and not hasattr(self, 'videoCachePath'):
            return
        
        if not self.videoMaximized:
            self.maximizeVideo()
        else:
            self.restoreVideo()
    
    def maximizeVideo(self):
        """Maximize video within app layout (expand to cover genre area)."""
        if self.videoMaximized:
            return
        
        try:
            # Store original grid config
            self.videoOriginalGrid = self.musicFeaturedVideo.grid_info()
            
            # Hide left column (lyrics/genre)
            self.musicLyricsGenre.grid_remove()
            
            # Expand video to full width
            self.musicFeaturedVideo.grid(row=0, column=0, columnspan=2, sticky="nsew", padx=0)
            
            self.videoMaximized = True
            print("[Video] Maximized within app layout")
        except Exception as e:
            print(f"[Video] Error maximizing: {e}")
    
    def restoreVideo(self):
        """Restore video to original layout."""
        if not self.videoMaximized:
            return
        
        try:
            # Restore left column
            self.musicLyricsGenre.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
            
            # Restore video grid config
            if self.videoOriginalGrid:
                self.musicFeaturedVideo.grid(**self.videoOriginalGrid)
            else:
                self.musicFeaturedVideo.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
            
            self.videoMaximized = False
            print("[Video] Restored to original layout")
        except Exception as e:
            print(f"[Video] Error restoring: {e}")

    def setYouTubeApiKey(self, apiKey):
        self.youtubeApiKey = apiKey

    # * Thread bulk scraper agar pengunduhan masal berjalan di background secara non-blocking
    def _scrapeAllBackground(self):
        import urllib.request
        import urllib.parse
        import json
        import re
        import time
        
        def cleanName(name):
            if not name: return ""
            name = re.sub(r'\(.*?\)', '', name)
            name = re.sub(r'\[.*?\]', '', name)
            name = re.sub(r'(?i)\b(feat|featuring|official|video|music|lyrics|remix|audio|hd)\b.*', '', name)
            return name.strip()

        playlist = self.musicEngine.playlist
        baseDir = getAppBaseDir()
        lyricsFolder = os.path.join(baseDir, "Lyric")
        os.makedirs(lyricsFolder, exist_ok=True)
        
        successCount = 0
        for i, track in enumerate(playlist):
            artist = track.get("artist", "Unknown")
            title = track.get("title", "Unknown")
            if artist == "Unknown" or title == "Unknown":
                continue
                
            cArtist = cleanName(artist)
            cTitle = cleanName(title)
            
            safeFilename = f"{artist} - {title}.txt".replace("/", "_").replace("\\", "_")
            savePath = os.path.join(lyricsFolder, safeFilename)
            if os.path.exists(savePath):
                successCount += 1
                continue
                
            lyricsText = ""
            
            # lrclib.net
            try:
                query = f"{cArtist} {cTitle}".strip()
                url = f"https://lrclib.net/api/search?q={urllib.parse.quote(query)}"
                req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
                with urllib.request.urlopen(req, timeout=4) as resp:
                    data = json.loads(resp.read().decode('utf-8'))
                    if data and isinstance(data, list):
                        lyricsText = data[0].get("lyrics", "") or data[0].get("syncedLyrics", "")
            except Exception:
                pass
                
            # Fallback lyrics.ovh
            if not lyricsText:
                try:
                    url = f"https://api.lyrics.ovh/v1/{urllib.parse.quote(cArtist)}/{urllib.parse.quote(cTitle)}"
                    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
                    with urllib.request.urlopen(req, timeout=4) as resp:
                        data = json.loads(resp.read().decode('utf-8'))
                        lyricsText = data.get("lyrics", "")
                except Exception:
                    pass
                    
            # Post-process: ganti baris kosong (gap instrumental) dengan "..."
            if lyricsText:
                processed = []
                for line in lyricsText.split('\n'):
                    stripped = line.strip()
                    lrc_match = re.match(r'^(\[\d+:\d+(?:\.\d+)?\])\s*$', stripped)
                    if lrc_match:
                        processed.append(f"{lrc_match.group(1)} ...")
                    elif stripped == '':
                        processed.append('...')
                    else:
                        processed.append(line)
                lyricsText = '\n'.join(processed)

            if lyricsText:
                with open(savePath, "w", encoding="utf-8") as f:
                    f.write(lyricsText)
                successCount += 1
                
                # Auto-translate lyrics ke Indonesia untuk setiap track
                lyricsList = self.musicEngine.loadLyrics(track["path"])
                if lyricsList:
                    self.musicEngine.translateLyricsToIndonesian(lyricsList, track["path"])
                
            time.sleep(0.3)
            
        self.after(0, lambda: self.showNotification("Lyrics Scraper", f"Bulk download completed! {successCount}/{len(playlist)} tracks active."))
        track = self.musicEngine.getCurrentTrack()
        if track:
            self.lyricsList = self.musicEngine.loadLyrics(track["path"])
            cacheKey = track["path"]
            self._translatedLyrics = self.musicEngine._translationCache.get(cacheKey, {})
            print(f"[Refresh Lyrics] Loaded from cache: {len(self._translatedLyrics)} entries for key: {cacheKey[:50] if cacheKey else 'None'}")
            self.after(0, self.displayLyrics)

    # * Menampilkan notifikasi popup sliding kustom di layar (Auto-tutup notif lama agar bebas lag)
    def showNotification(self, title, message, coverData=None):
        if getattr(self, "isDraggingConfig", False):
            return
        if self.lyricOverlay:
            return
            
        if self.activeToast and self.activeToast.winfo_exists():
            try:
                self.activeToast.destroy()
                self.activeToast = None
            except Exception:
                self.activeToast = None
        self.playChime()
        self.activeToast = NexusToast(self, title, message, self.toastX, self.toastY, self.toastWidth, self.toastHeight, self.toastBorderColor, self.toastDuration, self.toastDirection, self.toastOpacity.get(), coverData=coverData)
        
        # Store current toast info for recreation if needed
        self._lastToastInfo = {"title": title, "message": message, "coverData": coverData}

    # * Test trigger memunculkan notifikasi kustom studio
    def testCustomNotification(self):
        title = self.entryToastTitle.get()
        msg = self.entryToastMsg.get()
        self.showNotification(title, msg)

    # * Menyimpan setingan user secara manual via tombol
    def manualSaveSettings(self):
        self.saveUserSettings()
        self.showNotification("Settings Manager", "All configurations saved successfully to cache!")

    # * Mengubah lebar notifikasi toast via slider
    def updateToastWidth(self, val):
        self.toastWidth = int(val)
        self.saveUserSettings()
        if self.lyricOverlay:
            overlayHeight = max(130, self.toastHeight + 45)
            self.lyricOverlay.geometry(f"{self.toastWidth}x{overlayHeight}+{self.toastX}+{self.toastY}")

    # * Mengubah tinggi notifikasi toast via slider
    def updateToastHeight(self, val):
        self.toastHeight = int(val)
        self.saveUserSettings()
        if self.lyricOverlay:
            overlayHeight = max(130, self.toastHeight + 45)
            self.lyricOverlay.geometry(f"{self.toastWidth}x{overlayHeight}+{self.toastX}+{self.toastY}")

    # * Mengubah arah transisi slide-in notifikasi (Kiri/Kanan)
    def updateToastDirection(self, val):
        self.toastDirection = val
        self.saveUserSettings()

    # * Mengubah warna tema aksen seluruh software secara dinamis
    def applyAccentColor(self, color):
        hoverColors = {v[0]: v[1] for v in self.themes.values()}
        hoverColor = hoverColors.get(color, "#00C853")
            
        if hasattr(self, "lblLogo") and self.lblLogo:
            self.lblLogo.configure(text_color=color)
        if hasattr(self, "lblMusicTitle") and self.lblMusicTitle:
            self.lblMusicTitle.configure(text_color=color)
        if hasattr(self, "lblLyricHeader") and self.lblLyricHeader:
            self.lblLyricHeader.configure(text_color=color)
        if hasattr(self, "lblToastHeader") and self.lblToastHeader:
            self.lblToastHeader.configure(text_color=color)
            
        if hasattr(self, "btnPlay") and self.btnPlay:
            self.btnPlay.configure(fg_color=color, hover_color=hoverColor)
        if hasattr(self, "btnSaveConfig") and self.btnSaveConfig:
            self.btnSaveConfig.configure(fg_color=color, hover_color=hoverColor)
        if hasattr(self, "btnRate60") and self.btnRate60:
            if self.currentRefreshRate == 60:
                self.btnRate60.configure(fg_color=color, text_color="#0A0A0A", hover_color=hoverColor)
            else:
                self.btnRate60.configure(fg_color="#1C1C1C", text_color="white", hover_color="#2C2C2C")
        if hasattr(self, "btnRate144") and self.btnRate144:
            if self.currentRefreshRate == 144:
                self.btnRate144.configure(fg_color=color, text_color="#0A0A0A", hover_color=hoverColor)
            else:
                self.btnRate144.configure(fg_color="#1C1C1C", text_color="white", hover_color="#2C2C2C")
            
        if hasattr(self, "segPlayMode") and self.segPlayMode:
            self.segPlayMode.configure(selected_color=color)
        if hasattr(self, "switchFavBoost") and self.switchFavBoost:
            self.switchFavBoost.configure(progress_color=color)
        if hasattr(self, "chkLyricOverlay") and self.chkLyricOverlay:
            self.chkLyricOverlay.configure(fg_color=color)
            
        if hasattr(self, "progressBar") and self.progressBar:
            self.progressBar.configure(progress_color=color, button_color=color, button_hover_color=hoverColor)
        if hasattr(self, "sliderVol") and self.sliderVol:
            self.sliderVol.configure(progress_color=color, button_color=color)
        if hasattr(self, "sliderToastW") and self.sliderToastW:
            self.sliderToastW.configure(progress_color=color, button_color=color)
        if hasattr(self, "sliderToastH") and self.sliderToastH:
            self.sliderToastH.configure(progress_color=color, button_color=color)
        if hasattr(self, "sliderToastOpacity") and self.sliderToastOpacity:
            self.sliderToastOpacity.configure(progress_color=color, button_color=color)
        if hasattr(self, "sliderOsdX") and self.sliderOsdX:
            self.sliderOsdX.configure(progress_color=color, button_color=color)
        if hasattr(self, "sliderOsdY") and self.sliderOsdY:
            self.sliderOsdY.configure(progress_color=color, button_color=color)
        if hasattr(self, "sliderOsdOpacity") and self.sliderOsdOpacity:
            self.sliderOsdOpacity.configure(progress_color=color, button_color=color)
            
        if hasattr(self, "switchOsd") and self.switchOsd:
            self.switchOsd.configure(progress_color=color)
        for chk in ["chkFps", "chkCpu", "chkGpu", "chkCpuTemp", "chkGpuTemp", "chkFan"]:
            if hasattr(self, chk):
                getattr(self, chk).configure(fg_color=color)
                
        if hasattr(self, "eqSliders"):
            for sld in self.eqSliders:
                sld.configure(progress_color=color, button_color=color)
                
        if hasattr(self, "lyricOverlay") and self.lyricOverlay:
            self.lyricOverlay.frame.configure(border_color=color)
            self.lyricOverlay.progressBar.configure(progress_color=color)
            self.lyricOverlay.lblTitle.configure(text_color=color)
            if hasattr(self.lyricOverlay, "btnPlayPause"):
                self.lyricOverlay.btnPlayPause.configure(fg_color=color, hover_color=hoverColor)
            if hasattr(self.lyricOverlay, "btnPrev"):
                self.lyricOverlay.btnPrev.configure(fg_color=color, hover_color=hoverColor)
            if hasattr(self.lyricOverlay, "btnNext"):
                self.lyricOverlay.btnNext.configure(fg_color=color, hover_color=hoverColor)
            if hasattr(self.lyricOverlay, "btnMinimize"):
                self.lyricOverlay.btnMinimize.configure(fg_color=color, hover_color=hoverColor)
        
        # Update sidebar buttons
        activeTab = getattr(self, "activeTab", "dash")
        if hasattr(self, "btnTabDash") and self.btnTabDash:
            if activeTab == "dash":
                self.btnTabDash.configure(fg_color=color)
            else:
                self.btnTabDash.configure(fg_color="transparent")
        if hasattr(self, "btnTabMusic") and self.btnTabMusic:
            if activeTab == "music":
                self.btnTabMusic.configure(fg_color=color)
            else:
                self.btnTabMusic.configure(fg_color="transparent")
        if hasattr(self, "btnTabEq") and self.btnTabEq:
            if activeTab == "equalizer":
                self.btnTabEq.configure(fg_color=color)
            else:
                self.btnTabEq.configure(fg_color="transparent")
        if hasattr(self, "btnTabCtrl") and self.btnTabCtrl:
            if activeTab == "control":
                self.btnTabCtrl.configure(fg_color=color)
            else:
                self.btnTabCtrl.configure(fg_color="transparent")
        if hasattr(self, "btnTabDiag") and self.btnTabDiag:
            if activeTab == "diag":
                self.btnTabDiag.configure(fg_color=color)
            else:
                self.btnTabDiag.configure(fg_color="transparent")
        if hasattr(self, "btnTabSpoti") and self.btnTabSpoti:
            if activeTab == "spoti":
                self.btnTabSpoti.configure(fg_color=color)
            else:
                self.btnTabSpoti.configure(fg_color="transparent")
        if hasattr(self, "btnTabWrapped") and self.btnTabWrapped:
            if activeTab == "wrapped":
                self.btnTabWrapped.configure(fg_color=color)
            else:
                self.btnTabWrapped.configure(fg_color="transparent")
        
        # Update music tabs
        if hasattr(self, "btnFeaturedTab") and self.btnFeaturedTab:
            self.btnFeaturedTab.configure(fg_color=color, hover_color=hoverColor)
        if hasattr(self, "btnLyricsTab") and self.btnLyricsTab:
            self.btnLyricsTab.configure(fg_color="#1A1A1A", hover_color="#2A2A2A")
        
        # Update footer buttons
        if hasattr(self, "btnPrev") and self.btnPrev:
            self.btnPrev.configure(fg_color=color, hover_color=hoverColor)
        if hasattr(self, "btnNext") and self.btnNext:
            self.btnNext.configure(fg_color=color, hover_color=hoverColor)
        
        # Update sort favorites button
        if hasattr(self, "btnSortFav") and self.btnSortFav:
            self.btnSortFav.configure(fg_color=color, hover_color=hoverColor)
        
        # Update back button
        if hasattr(self, "backButton") and self.backButton:
            self.backButton.configure(fg_color=color, hover_color=hoverColor)
        
        # Update save preset button
        if hasattr(self, "btnSavePreset") and self.btnSavePreset:
            self.btnSavePreset.configure(fg_color=color, hover_color=hoverColor)
        
        # Repopulate artist carousel to update card colors
        if hasattr(self, "albumsCarousel"):
            self.populateAlbumsCarousel()
        
        # Update monitor cards
        if hasattr(self, "gridContainer"):
            for widget in self.gridContainer.winfo_children():
                if isinstance(widget, ctk.CTkFrame):
                    # Update accent line color in monitor cards
                    for child in widget.winfo_children():
                        if isinstance(child, ctk.CTkFrame) and child.winfo_height() < 10:
                            try:
                                child.configure(fg_color=color)
                            except:
                                pass

    # * Mengubah warna tema secara global
    def updateAccentColor(self, val):
        if val in self.themes:
            self.activeTheme = val
            self.toastBorderColor = self.themes[val][0]
            self.applyAccentColor(self.toastBorderColor)
            self.saveUserSettings()

    # * Mengubah durasi aktif kemunculan notifikasi toast
    def updateToastDuration(self, val):
        if "2" in val:
            self.toastDuration = 2000
        elif "3" in val:
            self.toastDuration = 3000
        elif "5" in val:
            self.toastDuration = 5000
        self.saveUserSettings()

    # * Mengubah transparansi notifikasi toast via slider
    def updateToastOpacity(self, val):
        self.toastOpacity.set(float(val))
        self.saveUserSettings()
        if self.lyricOverlay:
            self.lyricOverlay.attributes("-alpha", self.toastOpacity.get())

    # * Mengubah koordinat X OSD overlay via slider
    def updateOsdX(self, val):
        self.osdX = int(val)
        self.saveUserSettings()
        self.refreshOsdLayout()

    # * Mengubah koordinat Y OSD overlay via slider
    def updateOsdY(self, val):
        self.osdY = int(val)
        self.saveUserSettings()
        self.refreshOsdLayout()

    # * Mengubah tingkat transparansi OSD overlay via slider
    def updateOsdOpacity(self, val):
        self.osdOpacity.set(float(val))
        self.saveUserSettings()
        if self.osdOverlay:
            self.osdOverlay.attributes("-alpha", self.osdOpacity.get())

    # * Mengubah orientasi layout OSD (Vertical berdiri atau Horizontal tidur)
    def updateOsdOrientation(self, val):
        if "Horizontal" in val:
            self.osdOrientation.set("Horizontal")
        else:
            self.osdOrientation.set("Vertical")
        self.saveUserSettings()
        self.refreshOsdLayout()

    # * Mengaktifkan atau menonaktifkan window overlay OSD transparan di layar game
    def toggleOsdOverlay(self):
        if self.switchOsd.get() == 1:
            self.switchOsd.configure(text="OSD Overlay On")
            if not self.osdOverlay:
                self.osdOverlay = OsdOverlay(self)
                self.osdOverlay.attributes("-alpha", self.osdOpacity.get())
            self.refreshOsdLayout()
        else:
            self.switchOsd.configure(text="OSD Overlay Off")
            if self.osdOverlay:
                self.osdOverlay.destroy()
                self.osdOverlay = None
        self.saveUserSettings()

    # * Menyusun ulang struktur layout checklist OSD overlay
    def refreshOsdLayout(self):
        if self.osdOverlay:
            self.osdOverlay.refreshLayout()
        self.saveUserSettings()

    # * Callback monitoring periodik untuk merubah text data realtime di dashboard & OSD
    def onSystemUpdate(self, stats):
        # Detect low power/battery mode
        if stats.get("batteryPercent") and not stats.get("batteryPlugged"):
            if stats["batteryPercent"] < 30:
                self.lowPowerMode = True
            else:
                self.lowPowerMode = False
        else:
            self.lowPowerMode = False
        
        # Adjust refresh rate based on power mode
        if self.lowPowerMode:
            self.currentRefreshRate = 15  # Further reduce in low power mode
        else:
            self.currentRefreshRate = 30  # Default reduced rate
        if not hasattr(self, "monitorWidgets"):
            return
            
        cpu = stats.get("cpuPercent", 0)
        ram = stats.get("ramPercent", 0)
        cpuTemp = stats.get("cpuTemp", "N/A")
        gpuTemp = stats.get("gpuTemp", "N/A")
        
        self.monitorWidgets["CPU Usage"].configure(text=f"{cpu}%")
        self.monitorWidgets["RAM Usage"].configure(text=f"{ram}%")
        self.monitorWidgets["CPU Temperature"].configure(text=f"{cpuTemp}°C" if cpuTemp != "N/A" else "N/A")
        self.monitorWidgets["GPU Temperature"].configure(text=f"{gpuTemp}°C" if gpuTemp != "N/A" else "N/A")
        
        # Benchmark recording engine
        if self.isBenchmarking:
            self.benchmarkLog.append({
                "cpu": cpu,
                "gpu": stats.get("gpuUsage", 0),
                "cpuTemp": int(cpuTemp) if str(cpuTemp).isdigit() else 45,
                "gpuTemp": int(gpuTemp) if str(gpuTemp).isdigit() else 40,
                "ram": ram
            })
            if self.benchmarkAuto.get():
                gpu_active = stats.get("gpuUsage", 0) > 40
                cpu_active = cpu > 40
                if not gpu_active and not cpu_active:
                    if not hasattr(self, "_benchmarkCooldown"):
                        self._benchmarkCooldown = 0
                    self._benchmarkCooldown += 1
                    if self._benchmarkCooldown >= 10:
                        self.stopBenchmark()
                        self._benchmarkCooldown = 0
                else:
                    self._benchmarkCooldown = 0
        elif self.benchmarkAuto.get():
            gpu_active = stats.get("gpuUsage", 0) > 45
            cpu_active = cpu > 50
            if gpu_active or cpu_active:
                self.startBenchmark()

        if self.osdOverlay:
            self.osdOverlay.updateStats(stats)
            
        # Timer musik sekarang dihandle oleh updateMusicTimer() loop independen

    # * Mengatur laju refresh rate layar monitor dengan aman via command API windows
    def switchRefreshRate(self, hz):
        try:
            device = win32api.EnumDisplayDevices(None, 0)
            settings = win32api.EnumDisplaySettings(device.DeviceName, win32con.ENUM_CURRENT_SETTINGS)
            settings.DisplayFrequency = hz
            
            # Ambil kembalian hasil seting display
            res = win32api.ChangeDisplaySettings(settings, win32con.CDS_UPDATEREGISTRY)
            if res == win32con.DISP_CHANGE_SUCCESSFUL:
                self.currentRefreshRate = hz
                self.showNotification("Display Manager", f"Screen Refresh Rate shifted to {hz}Hz successfully!")
                
                self.applyAccentColor(self.toastBorderColor)
            else:
                self.showNotification("Display Manager", f"Failed to adjust screen rate to {hz}Hz")
        except Exception:
            self.showNotification("Display Manager", f"Unsupported display driver environment")

    # * Menginterpolasi dua warna hex berdasarkan faktor ratio
    def interpolateColor(self, color1, color2, factor):
        c1 = [int(color1[i:i+2], 16) for i in (1, 3, 5)]
        c2 = [int(color2[i:i+2], 16) for i in (1, 3, 5)]
        r = int(c1[0] + (c2[0] - c1[0]) * factor)
        g = int(c1[1] + (c2[1] - c1[1]) * factor)
        b = int(c1[2] + (c2[2] - c1[2]) * factor)
        return f"#{max(0, min(255, r)):02x}{max(0, min(255, g)):02x}{max(0, min(255, b)):02x}"

    # * Animasi visualizer dengan real bass/vocal/instrument data (no random jitter)
    def animateVisualizer(self):
        # Skip visualizer in performance mode
        if self.performanceMode:
            return
            
        self.visualizerStep += 1
        if hasattr(self, "visualizerCanvas") and self.visualizerCanvas.winfo_exists():
            self.visualizerCanvas.delete("all")
            width = self.visualizerCanvas.winfo_width()
            height = self.visualizerCanvas.winfo_height()
            if width < 10:
                width = 300
            if height < 10:
                height = 60

            numBass = 4
            numMid = 6
            numHigh = 6
            numBars = numBass + numMid + numHigh
            barWidth = max(3, (width - (numBars * 5)) // numBars)
            isPlaying = self.musicEngine.isPlaying and not self.musicEngine.isPaused

            if not hasattr(self, "visualizerBars"):
                self.visualizerBars = [5.0] * numBars
            if not hasattr(self, "visualizerPeaks"):
                self.visualizerPeaks = [5.0] * numBars
            if not hasattr(self, "visualizerBarEnergies"):
                self.visualizerBarEnergies = [0.05] * 16

            active_theme_info = self.themes.get(getattr(self, "activeTheme", "Matrix"), ("#00E676", "#00C853", False))
            color1, color2, is_grad = active_theme_info

            currSec = self.musicEngine.getPosition()
            bassIdx = int(currSec * 10)

            bassVal = 0.0
            midVal = 0.0
            highVal = 0.0

            if isPlaying:
                # Use PCM-based analysis with current playback position
                try:
                    with self.musicEngine._pcmLock:
                        if self.musicEngine._currentPcm is not None and len(self.musicEngine._currentPcm) > 0:
                            # Get chunk for analysis from current playback position
                            pcmPos = self.musicEngine._pcmPos
                            chunkSize = min(4096, len(self.musicEngine._currentPcm) - pcmPos)
                            
                            if chunkSize > 0:
                                chunk = self.musicEngine._currentPcm[pcmPos:pcmPos + chunkSize]
                            else:
                                # If at end, read from beginning
                                chunk = self.musicEngine._currentPcm[:min(4096, len(self.musicEngine._currentPcm))]
                            
                            # Convert to mono
                            mono = np.mean(chunk, axis=1)
                            
                            # Calculate overall RMS
                            overallRms = np.sqrt(np.mean(mono ** 2))
                            
                            # Better frequency separation using proper bandpass
                            # Bass: 20-250Hz (low-pass)
                            bassFiltered = np.convolve(mono, np.ones(50)/50, mode='same')
                            bassRms = np.sqrt(np.mean(bassFiltered ** 2)) * 3.0
                            
                            # Vocal: 250-2000Hz (band-pass)
                            # First remove bass, then remove highs
                            midTemp = mono - bassFiltered
                            highPass = np.convolve(mono, np.ones(10)/10, mode='same')
                            midFiltered = midTemp - highPass
                            midRms = np.sqrt(np.mean(midFiltered ** 2)) * 8.0  # Increased from 5.0
                            
                            # Instrument: 2000Hz+ (high-pass)
                            highFiltered = highPass
                            highRms = np.sqrt(np.mean(highFiltered ** 2)) * 12.0  # Increased from 8.0
                            
                            # Use respective RMS for each frequency band
                            barEnergies = []
                            
                            # Bass bars (4) - use bassRms only
                            for i in range(4):
                                energy = bassRms * (1.0 - i * 0.08)
                                barEnergies.append(energy)
                            
                            # Vocal bars (6) - use midRms only
                            for i in range(6):
                                energy = midRms * (1.0 - i * 0.07)
                                barEnergies.append(energy)
                            
                            # Instrument bars (6) - use highRms only
                            for i in range(6):
                                energy = highRms * (1.0 - i * 0.09)
                                barEnergies.append(energy)
                            
                            # Normalize with moderate scaling
                            self.visualizerBarEnergies = [e * 3.5 for e in barEnergies]
                            self.visualizerBarEnergies = [max(0.15, min(0.9, e)) for e in self.visualizerBarEnergies]
                        else:
                            # No PCM data
                            self.visualizerBarEnergies = [0.1] * 16
                except Exception as e:
                    self.visualizerBarEnergies = [0.1] * 16
            else:
                self.visualizerBarEnergies = [0.05] * 16

            eqBoost = 0.0
            if hasattr(self, "eqSliders"):
                eqBoost = max(0.0, self.eqSliders[0].get()) / 12.0

            for i in range(numBars):
                # Use individual bar energy from FFT analysis
                if i < len(self.visualizerBarEnergies):
                    raw = self.visualizerBarEnergies[i]
                else:
                    raw = 0.05
                
                # Add subtle variation
                barPhase = math.sin(i * 1.7 + self.visualizerStep * 0.12) * 0.02
                barJitter = math.cos(i * 2.3 + self.visualizerStep * 0.07) * 0.01
                
                if isPlaying:
                    raw = max(0.0, min(1.0, raw + barPhase + barJitter))
                    
                    # Different max heights per section (much more aggressive)
                    if i < numBass:
                        maxH = height - 12
                        targetHeight = int(raw * maxH * 1.0) + 8  # Increased from 5 to ensure minimum
                    elif i < numBass + numMid:
                        idxInSection = i - numBass
                        sectionFactor = 0.95 + 0.05 * (1.0 - idxInSection / numMid)
                        maxH = height - 20
                        targetHeight = int(raw * maxH * sectionFactor) + 8  # Increased from 5
                    else:
                        idxInSection = i - numBass - numMid
                        sectionFactor = 0.9 + 0.1 * (1.0 - idxInSection / numHigh)
                        maxH = height - 25
                        targetHeight = int(raw * maxH * sectionFactor) + 8  # Increased from 5
                else:
                    targetHeight = 8.0 + math.sin(i * 0.5 + self.visualizerStep * 0.1) * 3.0  # Increased from 5

                # Per-bar attack/decay variation (bass stiffer, others smoother)
                if i < numBass:
                    # Bass: stiffer, more responsive
                    barAttack = 0.4 + (i % 3) * 0.05
                    barFall = 0.8 + (i % 4) * 0.15
                else:
                    # Mid/High: smoother
                    barAttack = 0.15 + (i % 3) * 0.03
                    barFall = 0.4 + (i % 4) * 0.1

                if targetHeight > self.visualizerBars[i]:
                    self.visualizerBars[i] = self.visualizerBars[i] * (1.0 - barAttack) + targetHeight * barAttack
                else:
                    self.visualizerBars[i] -= barFall
                    if self.visualizerBars[i] < 2.0:  # Minimum 2 bars height
                        self.visualizerBars[i] = 2.0

                currentHeight = self.visualizerBars[i]
                if currentHeight > self.visualizerPeaks[i]:
                    self.visualizerPeaks[i] = currentHeight
                else:
                    # Sand-like falling: slow at first, then accelerates
                    peakDiff = self.visualizerPeaks[i] - currentHeight
                    if peakDiff > 20:
                        fallSpeed = 0.3  # Very slow when high above bar
                    elif peakDiff > 10:
                        fallSpeed = 0.5  # Moderate speed
                    elif peakDiff > 5:
                        fallSpeed = 0.7  # Faster
                    else:
                        fallSpeed = 0.9  # Normal speed when close
                    
                    self.visualizerPeaks[i] -= fallSpeed
                    if self.visualizerPeaks[i] < 2.0:  # Minimum 2 bars height
                        self.visualizerPeaks[i] = 2.0

                x0 = i * (barWidth + 5) + 8
                x1 = x0 + barWidth

                if i < numBass:
                    sectionColor = color1
                elif i < numBass + numMid:
                    sectionColor = self.interpolateColor(color1, "#FFFFFF", 0.4)
                else:
                    sectionColor = self.interpolateColor(color2, "#FFFFFF", 0.3)

                segHeight = 3
                segGap = 1
                litSegs = int(self.visualizerBars[i]) // (segHeight + segGap)

                for s in range(litSegs):
                    y1Seg = height - 5 - s * (segHeight + segGap)
                    y0Seg = y1Seg - segHeight
                    if i < numBass:
                        segColor = self.interpolateColor(sectionColor, "#FFFFFF", s / max(1, litSegs) * 0.5)
                    else:
                        segColor = self.interpolateColor("#555555", sectionColor, s / max(1, litSegs))
                    self.visualizerCanvas.create_rectangle(x0, y0Seg, x1, y1Seg, fill=segColor, outline="")

                peakSeg = int(self.visualizerPeaks[i]) // (segHeight + segGap)
                if peakSeg > 0:
                    y1Peak = height - 5 - peakSeg * (segHeight + segGap)
                    y0Peak = y1Peak - segHeight
                    peakColor = "#FFFFFF" if i < numBass else sectionColor
                    self.visualizerCanvas.create_rectangle(x0, y0Peak, x1, y1Peak, fill=peakColor, outline="")

        self.after(66, self.animateVisualizer)  # ~15fps (reduced from 30fps for performance)

    # * Navigasi antar halaman tab sidebar dashboard
    def switchTab(self, targetName):
        # Lazy load non-critical tabs on first access
        if not self._tabsCreated.get(targetName, False):
            if targetName == "diag":
                self.createDiagTab()
            elif targetName == "spoti":
                self.createSpotiTab()
            elif targetName == "wrapped":
                self.createWrappedTab()
            elif targetName == "games":
                self.createGamesTab()
            self._tabsCreated[targetName] = True
        
        for name, frame in self.tabs.items():
            if name == targetName:
                frame.pack(fill="both", expand=True, padx=25, pady=25)
                # Redraw curve dynamically on equalizer switch
                if name == "equalizer":
                    self.after(100, self.drawEqCurve)
                elif name == "diag":
                    self.refreshDiagInfo()
            else:
                frame.pack_forget()
        
        # Mapping tab name ke button widget
        tabBtnMap = {
            "dash": self.btnTabDash,
            "music": self.btnTabMusic,
            "equalizer": self.btnTabEq,
            "control": self.btnTabCtrl,
            "diag": self.btnTabDiag,
        }
        if hasattr(self, 'btnTabSpoti'):
            tabBtnMap["spoti"] = self.btnTabSpoti
        if hasattr(self, 'btnTabWrapped'):
            tabBtnMap["wrapped"] = self.btnTabWrapped
        if hasattr(self, 'btnTabGames'):
            tabBtnMap["games"] = self.btnTabGames
            
        for name, btn in tabBtnMap.items():
            if name == targetName:
                btn.configure(fg_color="#121212", text_color=self.toastBorderColor)
            else:
                btn.configure(fg_color="transparent", text_color="#888888")

    # * Membuat UI panel Diagnostics Hub berisi SSD, Battery & RAM Health
    def createDiagTab(self):
        tab = ctk.CTkFrame(self.contentArea, fg_color="transparent")
        self.tabs["diag"] = tab
        
        # Header with subtitle
        diagHeaderFrame = ctk.CTkFrame(tab, fg_color="transparent")
        diagHeaderFrame.pack(anchor="w", pady=(0, 15))
        
        lblTitle = ctk.CTkLabel(diagHeaderFrame, text="Diagnostics Hub", font=("Roboto", 28, "bold"), text_color="white")
        lblTitle.pack(anchor="w")
        
        lblSub = ctk.CTkLabel(diagHeaderFrame, text="SSD, battery & RAM health analysis", font=("Roboto", 12), text_color="#555555")
        lblSub.pack(anchor="w", pady=(2, 0))
        
        self.diagGrid = ctk.CTkFrame(tab, fg_color="#0F0F0F", corner_radius=10, border_width=1, border_color="#1A1A1A")
        self.diagGrid.pack(fill="both", expand=True, padx=10, pady=10)
        
        # Grid layout for categories
        self.diagGrid.grid_columnconfigure(0, weight=1)
        self.diagGrid.grid_columnconfigure(1, weight=1)
        self.diagGrid.grid_rowconfigure(0, weight=1)
        self.diagGrid.grid_rowconfigure(1, weight=1)
        
        self.diagCards = {}
        self.createDiagCard(self.diagGrid, "SSD Storage Health", [
            ("Model", "ssdModel"),
            ("Status", "ssdHealth"),
            ("Temperature", "ssdTemp"),
            ("TBW Written", "ssdWritten")
        ], 0, 0)
        
        self.createDiagCard(self.diagGrid, "Battery Health & Power", [
            ("Design Capacity", "batteryDesign"),
            ("Full Charge Capacity", "batteryFull"),
            ("Wear Level", "batteryWear"),
            ("Charge Cycles", "batteryCycle")
        ], 0, 1)

        self.createDiagCard(self.diagGrid, "RAM Specification", [
            ("Speed Frequency", "ramSpeed"),
            ("Type Architecture", "ramType"),
            ("Physical Slots", "ramSlots")
        ], 1, 0)

        # Process Hog Hunter Card (Mini Task Manager)
        self.createProcessHogCard(self.diagGrid, 1, 1)

        # Refresh Panel
        self.diagActionFrame = ctk.CTkFrame(tab, fg_color="transparent")
        self.diagActionFrame.pack(fill="x", pady=10)
        
        self.btnRefreshDiag = ctk.CTkButton(self.diagActionFrame, text="Run Health Scan", width=150, fg_color="#141414", hover_color="#1E1E1E", corner_radius=8, font=("Roboto", 11, "bold"), command=self.refreshDiagInfo)
        self.btnRefreshDiag.pack(side="right", padx=10)
        
    # * Helper menggambar kartu sub-kategori diagnostik
    def createDiagCard(self, parent, title, fields, row, col):
        card = ctk.CTkFrame(parent, fg_color="#0C0C0C", border_width=1, border_color="#1A1A1A", corner_radius=8)
        card.grid(row=row, column=col, padx=12, pady=12, sticky="nsew")
        
        lblTitle = ctk.CTkLabel(card, text=title, font=("Roboto", 13, "bold"), text_color=self.toastBorderColor)
        lblTitle.pack(anchor="w", padx=15, pady=(15, 10))
        
        for label, key in fields:
            rowFrame = ctk.CTkFrame(card, fg_color="transparent")
            rowFrame.pack(fill="x", padx=15, pady=4)
            
            lblField = ctk.CTkLabel(rowFrame, text=label, font=("Roboto", 11, "bold"), text_color="#555555")
            lblField.pack(side="left")
            
            lblVal = ctk.CTkLabel(rowFrame, text="Scanning...", font=("Consolas", 11), text_color="white")
            lblVal.pack(side="right")
            
            self.diagCards[key] = lblVal

    # * Membuat kartu UI kustom untuk Process Hog Hunter
    def createProcessHogCard(self, parent, row, col):
        card = ctk.CTkFrame(parent, fg_color="#0C0C0C", border_width=1, border_color="#1A1A1A", corner_radius=8)
        card.grid(row=row, column=col, padx=12, pady=12, sticky="nsew")
        
        lblTitle = ctk.CTkLabel(card, text="Process Hog Hunter", font=("Roboto", 13, "bold"), text_color=self.toastBorderColor)
        lblTitle.pack(anchor="w", padx=15, pady=(15, 10))
        
        self.processListFrame = ctk.CTkFrame(card, fg_color="transparent")
        self.processListFrame.pack(fill="both", expand=True, padx=15, pady=(0, 15))
        
        self.refreshProcessHogs()

    # * Memperbarui daftar proses RAM teratas pada UI Hog Hunter
    def refreshProcessHogs(self):
        for widget in self.processListFrame.winfo_children():
            widget.destroy()
            
        topProcs = self.sysMonitor.getTopProcesses()
        for proc in topProcs:
            rowFrame = ctk.CTkFrame(self.processListFrame, fg_color="#141414", corner_radius=6, height=32)
            rowFrame.pack(fill="x", pady=2)
            rowFrame.pack_propagate(False)
            
            nameTrunc = proc["name"][:16] + ".." if len(proc["name"]) > 18 else proc["name"]
            lblProc = ctk.CTkLabel(rowFrame, text=f"{nameTrunc} (RAM: {proc['ram']:.1f}%)", font=("Roboto", 11, "bold"), text_color="white")
            lblProc.pack(side="left", padx=10)
            
            btnKill = ctk.CTkButton(rowFrame, text="Kill", width=45, height=20, fg_color="#FF5252", hover_color="#D50000", font=("Roboto", 9, "bold"), corner_radius=4, command=lambda pid=proc["pid"], name=proc["name"]: self.triggerKillProcess(pid, name))
            btnKill.pack(side="right", padx=10)

    # * Menghentikan proses secara paksa berdasarkan PID terpilih
    def triggerKillProcess(self, pid, name):
        success = self.sysMonitor.killProcess(pid)
        if success:
            self.showNotification("Process Hunter", f"Successfully terminated process: {name}")
            self.after(500, self.refreshProcessHogs)
        else:
            self.showNotification("Process Hunter", f"Failed to terminate process: {name} (Access Denied)")
            
    # * Memperbarui info tab kesehatan hardware secara real-time
    def refreshDiagInfo(self):
        stats = self.sysMonitor.getDiagnostics()
        stats["ramType"] = "DDR4 SO-DIMM"
        stats["ramSlots"] = stats.get("ramSlots", "2 Slots (2 Active)")
        
        for key, widget in self.diagCards.items():
            val = stats.get(key, "Scanning...")
            if key == "ssdHealth" and "Healthy" in val:
                widget.configure(text=val, text_color="#00E676")
            elif key == "batteryWear" and "%" in val:
                try:
                    wear_val = float(val.replace("%",""))
                    widget.configure(text=val, text_color="#FF5252" if wear_val > 15 else "#00E676")
                except Exception:
                    widget.configure(text=val, text_color="white")
            else:
                widget.configure(text=val, text_color="white")
        
        self.refreshProcessHogs()

    # * Menangani toggle manual benchmark hardware
    def toggleManualBenchmark(self):
        if self.isBenchmarking:
            self.stopBenchmark()
        else:
            self.startBenchmark()

    # * Mulai sesi benchmark hardware
    def startBenchmark(self):
        self.isBenchmarking = True
        self.benchmarkLog = []
        self.benchmarkStartTime = time.time()
        self.btnToggleBench.configure(text="Stop Benchmark", fg_color="#FF5252")
        self.showNotification("Benchmark Manager", "Benchmarking session started! Recording hardware metrics...")

    # * Menghentikan sesi benchmark & memicu ringkasan performa premium toast
    def stopBenchmark(self):
        if not self.isBenchmarking:
            return
        self.isBenchmarking = False
        self.btnToggleBench.configure(text="Start Benchmark", fg_color="#1C1C1C")
        
        duration = time.time() - self.benchmarkStartTime
        if not self.benchmarkLog:
            self.showNotification("Benchmark Manager", "Benchmark stopped (not enough data logged).")
            return
            
        cpus = [log["cpu"] for log in self.benchmarkLog]
        gpus = [log["gpu"] for log in self.benchmarkLog]
        cpuTemps = [log["cpuTemp"] for log in self.benchmarkLog]
        gpuTemps = [log["gpuTemp"] for log in self.benchmarkLog]
        rams = [log["ram"] for log in self.benchmarkLog]
        
        avgCpu = int(sum(cpus) / len(cpus))
        avgGpu = int(sum(gpus) / len(gpus))
        avgRam = int(sum(rams) / len(rams))
        maxCpuTemp = max(cpuTemps)
        maxGpuTemp = max(gpuTemps)
        
        title = "BENCHMARK REPORT"
        message = f"Duration: {int(duration)}s\nAvg CPU: {avgCpu}% | Avg GPU: {avgGpu}%\nAvg RAM: {avgRam}%\nMax Temp: CPU {maxCpuTemp}C / GPU {maxGpuTemp}C"
        
        self.showNotification(title, message)

    # * Mengubah status engine spasial headphone virtualization
    def toggleSpatialAudio(self):
        self.musicEngine.setSpatial3D(self.spatialAudio3D.get())
        if self.musicEngine.spatial3D:
            self.showNotification("Audio Engine", "Spatial 3D Surround enabled!")
        else:
            self.showNotification("Audio Engine", "Spatial 3D Surround disabled!")
        self.saveUserSettings()

    # * Mengubah preferensi lirik dwi-bahasa
    def toggleBilingualLyrics(self):
        self.displayLyrics()
        self.saveUserSettings()

    # * Mengatur durasi crossfade antar lagu
    def onCrossfadeChange(self, value):
        self.musicEngine.crossfadeDuration = round(value, 1)
        self.lblCrossfadeVal.configure(text=f"{self.musicEngine.crossfadeDuration:.1f}s")
        self.saveUserSettings()

    # * Mengubah Sound Theme notifikasi secara dinamis
    def updateSoundTheme(self, val):
        self.soundTheme.set(val)
        self.saveUserSettings()
        self.playChime()

    # * Mengubah konfigurasi DNS server tujuan
    def changeDnsSetting(self, val):
        self.dnsServer.set(val)
        self.saveUserSettings()
        self.showNotification("DNS Switcher", f"DNS server preference set to: {val}")

    # * Menjalankan optimasi ping jaringan DNS & Winsock
    def triggerPingOptimizer(self):
        def run_optimization():
            dns_type = self.dnsServer.get()
            import subprocess
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            success = True
            try:
                subprocess.run(["ipconfig", "/flushdns"], startupinfo=startupinfo, creationflags=subprocess.CREATE_NO_WINDOW)
                subprocess.run(["netsh", "winsock", "reset"], startupinfo=startupinfo, creationflags=subprocess.CREATE_NO_WINDOW)
            except Exception:
                success = False
            try:
                if dns_type == "Cloudflare DNS":
                    cmd = "Get-NetAdapter | Where-Object {$_.Status -eq 'Up'} | Set-DnsClientServerAddress -ServerAddresses ('1.1.1.1', '1.0.0.1')"
                    res = subprocess.run(["powershell", "-Command", cmd], startupinfo=startupinfo, creationflags=subprocess.CREATE_NO_WINDOW)
                    if res.returncode != 0:
                        success = False
                elif dns_type == "Google DNS":
                    cmd = "Get-NetAdapter | Where-Object {$_.Status -eq 'Up'} | Set-DnsClientServerAddress -ServerAddresses ('8.8.8.8', '8.8.4.4')"
                    res = subprocess.run(["powershell", "-Command", cmd], startupinfo=startupinfo, creationflags=subprocess.CREATE_NO_WINDOW)
                    if res.returncode != 0:
                        success = False
                elif dns_type == "Default DHCP":
                    cmd = "Get-NetAdapter | Where-Object {$_.Status -eq 'Up'} | Set-DnsClientServerAddress -ResetServerAddresses"
                    res = subprocess.run(["powershell", "-Command", cmd], startupinfo=startupinfo, creationflags=subprocess.CREATE_NO_WINDOW)
                    if res.returncode != 0:
                        success = False
            except Exception:
                success = False
            if success:
                self.after(0, lambda: self.showNotification("Network Optimizer", f"Network optimized! DNS set to {dns_type}."))
            else:
                self.after(0, lambda: self.showNotification("Network Optimizer", "Partial success. Run application as Administrator to change DNS settings."))
        threading.Thread(target=run_optimization, daemon=True).start()
        self.showNotification("Network Optimizer", "Optimizing network and applying DNS settings...")

    # * Sintesis chime audio retro/sci-fi secara dinamis tanpa butuh file eksternal
    def playChime(self):
        theme = getattr(self, "soundTheme", None)
        themeStr = theme.get() if theme else "Cyberpunk"
        if themeStr == "None":
            return
        try:
            import io
            import math
            import struct
            # pyrefly: ignore [missing-import]
            import pygame
            
            sampleRate = 44100
            duration = 0.4
            numSamples = int(duration * sampleRate)
            
            buffer = io.BytesIO()
            buffer.write(b'RIFF\x00\x00\x00\x00WAVEfmt \x10\x00\x00\x00\x01\x00\x01\x00')
            buffer.write(struct.pack('<I', sampleRate))
            buffer.write(struct.pack('<I', sampleRate * 2))
            buffer.write(struct.pack('<HH', 2, 16))
            buffer.write(b'data\x00\x00\x00\x00')
            
            for i in range(numSamples):
                t = i / sampleRate
                if themeStr == "Cyberpunk":
                    freq = 523 + (880 - 523) * (t / duration)
                    v1 = math.sin(2 * math.pi * freq * t)
                    v2 = 0.5 if math.sin(2 * math.pi * freq * 1.5 * t) > 0 else -0.5
                    sampleVal = (v1 + 0.3 * v2) * math.exp(-7 * t)
                elif themeStr == "Sci-Fi":
                    freq = 659 + (987 - 659) * (1.0 - math.exp(-5 * t))
                    sampleVal = math.sin(2 * math.pi * freq * t) * math.exp(-8 * t)
                elif themeStr == "Minimalist":
                    freq = 880
                    sampleVal = math.sin(2 * math.pi * freq * t) * math.exp(-12 * t)
                else:
                    sampleVal = 0
                    
                sampleInt = int(max(-1.0, min(1.0, sampleVal)) * 32767)
                buffer.write(struct.pack('<h', sampleInt))
                
            fileSize = buffer.tell()
            buffer.seek(4)
            buffer.write(struct.pack('<I', fileSize - 8))
            buffer.seek(40)
            buffer.write(struct.pack('<I', fileSize - 44))
            buffer.seek(0)
            
            sound = pygame.mixer.Sound(file=buffer)
            sound.set_volume(0.25)
            sound.play()
        except Exception:
            pass


    # * Membuat UI panel Spotify Downloader Studio
    def createSpotiTab(self):
        tab = ctk.CTkFrame(self.contentArea, fg_color="transparent")
        self.tabs["spoti"] = tab
        
        # Header with subtitle
        spotiHeaderFrame = ctk.CTkFrame(tab, fg_color="transparent")
        spotiHeaderFrame.pack(anchor="w", pady=(0, 15))
        
        lblTitle = ctk.CTkLabel(spotiHeaderFrame, text="Spotify Downloader", font=("Roboto", 28, "bold"), text_color="white")
        lblTitle.pack(anchor="w")
        
        lblSub = ctk.CTkLabel(spotiHeaderFrame, text="Download tracks, albums & playlists from Spotify", font=("Roboto", 12), text_color="#555555")
        lblSub.pack(anchor="w", pady=(2, 0))
        
        # Panel input URL & Dest folder
        self.spotiConfigFrame = ctk.CTkFrame(tab, fg_color="#0F0F0F", border_width=1, border_color="#1A1A1A", corner_radius=8)
        self.spotiConfigFrame.pack(fill="x", padx=30, pady=10)
        
        lblUrl = ctk.CTkLabel(self.spotiConfigFrame, text="Paste Spotify Track / Album / Playlist Link:", font=("Roboto", 12, "bold"), text_color="#888888")
        lblUrl.pack(anchor="w", padx=15, pady=(15, 5))
        
        self.entrySpotiUrl = ctk.CTkEntry(self.spotiConfigFrame, placeholder_text="https://open.spotify.com/...", fg_color="#080808", border_color="#1A1A1A")
        self.entrySpotiUrl.pack(fill="x", padx=15, pady=5)
        
        lblDest = ctk.CTkLabel(self.spotiConfigFrame, text="Destination Folder:", font=("Roboto", 12, "bold"), text_color="#888888")
        lblDest.pack(anchor="w", padx=15, pady=(10, 5))
        
        destFrame = ctk.CTkFrame(self.spotiConfigFrame, fg_color="transparent")
        destFrame.pack(fill="x", padx=15, pady=(0, 15))
        
        baseDir = getAppBaseDir()
        defaultMusicFolder = os.path.join(baseDir, "music")
        
        self.entrySpotiDest = ctk.CTkEntry(destFrame, fg_color="#080808", border_color="#1A1A1A")
        self.entrySpotiDest.pack(side="left", fill="x", expand=True, padx=(0, 10))
        self.entrySpotiDest.insert(0, defaultMusicFolder)
        
        self.btnBrowseSpotiDest = ctk.CTkButton(destFrame, text="Browse Folder", width=120, fg_color="#141414", hover_color="#1E1E1E", corner_radius=8, font=("Roboto", 11, "bold"), command=self.selectSpotiDest)
        self.btnBrowseSpotiDest.pack(side="right")
        
        # Download Options Frame
        optionsFrame = ctk.CTkFrame(self.spotiConfigFrame, fg_color="transparent")
        optionsFrame.pack(fill="x", padx=15, pady=(0, 15))
        
        # Download Type
        lblType = ctk.CTkLabel(optionsFrame, text="Download Type:", font=("Roboto", 11, "bold"), text_color="#888888")
        lblType.pack(side="left", padx=(0, 10))
        
        self.spotiDownloadType = ctk.CTkOptionMenu(optionsFrame, values=["This Song", "Album", "Playlist"], width=150)
        self.spotiDownloadType.set("This Song")
        self.spotiDownloadType.pack(side="left", padx=(0, 20))
        
        # Video Resolution
        lblRes = ctk.CTkLabel(optionsFrame, text="Video Quality:", font=("Roboto", 11, "bold"), text_color="#888888")
        lblRes.pack(side="left", padx=(0, 10))
        
        self.spotiVideoRes = ctk.CTkOptionMenu(optionsFrame, values=["Audio Only", "360p", "480p", "720p", "1080p"], width=120)
        self.spotiVideoRes.set("Audio Only")
        self.spotiVideoRes.pack(side="left")
        
        # Action Buttons Frame
        actionFrame = ctk.CTkFrame(tab, fg_color="transparent")
        actionFrame.pack(fill="x", padx=30, pady=10)
        
        self.btnStartSpotiDownload = ctk.CTkButton(actionFrame, text="Start Download", height=40, width=160, fg_color=self.toastBorderColor, text_color="#0A0A0A", hover_color=self.themes[self.activeTheme][1], font=("Roboto", 12, "bold"), corner_radius=8, command=self.startSpotiDownload)
        self.btnStartSpotiDownload.pack(side="left", padx=(0, 10))
        
        self.btnCancelSpotiDownload = ctk.CTkButton(actionFrame, text="Cancel Download", height=40, width=160, fg_color="#FF5252", hover_color="#D50000", font=("Roboto", 12, "bold"), corner_radius=8, state="disabled", command=self.cancelSpotiDownload)
        self.btnCancelSpotiDownload.pack(side="left")
        
        # Output Log Box
        lblLog = ctk.CTkLabel(tab, text="DOWNLOAD CONSOLE LOG", font=("Roboto", 11, "bold"), text_color="#555555")
        lblLog.pack(anchor="w", padx=30, pady=(15, 5))
        
        self.txtSpotiLog = ctk.CTkTextbox(tab, height=200, fg_color="#080808", border_width=1, border_color="#1A1A1A", text_color=self.toastBorderColor, font=("Consolas", 11))
        self.txtSpotiLog.pack(fill="both", expand=True, padx=30, pady=(0, 15))
        self.txtSpotiLog.configure(state="disabled")
        
    # * Memilih folder tujuan download musik spotify
    def selectSpotiDest(self):
        folder = filedialog.askdirectory()
        if folder:
            self.entrySpotiDest.delete(0, "end")
            self.entrySpotiDest.insert(0, folder)
            
    # * Memulai proses download musik dari Spotify link di background thread
    def startSpotiDownload(self):
        url = self.entrySpotiUrl.get().strip()
        dest = self.entrySpotiDest.get().strip()
        if not url:
            self.showNotification("Downloader", "Paste a valid Spotify URL first.")
            return
            
        self.txtSpotiLog.configure(state="normal")
        self.txtSpotiLog.delete("1.0", "end")
        self.txtSpotiLog.insert("end", "[Nexus] Preparing Spotify download command...\n")
        self.txtSpotiLog.configure(state="disabled")
        
        self.btnStartSpotiDownload.configure(state="disabled", text="Downloading...")
        self.btnCancelSpotiDownload.configure(state="normal")
        self.isDownloadingSpoti = True
        
        threading.Thread(target=self.runSpotiDownloadThread, args=(url, dest), daemon=True).start()
        self.showNotification("Downloader", "Starting Spotify download task in background...")
        
    # * Menghentikan paksa proses download spotdl yang sedang aktif
    def cancelSpotiDownload(self):
        if self.spotiProcess and self.spotiProcess.poll() is None:
            try:
                self.spotiProcess.terminate()
            except Exception:
                pass
        self.isDownloadingSpoti = False
        self.btnStartSpotiDownload.configure(state="normal", text="Start Download")
        self.btnCancelSpotiDownload.configure(state="disabled")
        self.showNotification("Downloader", "Spotify download process terminated by user.")
        
    # * Menjalankan command downloader spotdl dan memantau output di background thread
    def runSpotiDownloadThread(self, url, dest):
        import subprocess
        import os
        
        env = os.environ.copy()
        winget_links = os.path.join(os.environ.get("LOCALAPPDATA", ""), r"Microsoft\WinGet\Links")
        if os.path.exists(winget_links):
            env["PATH"] = winget_links + os.pathsep + env.get("PATH", "")
            
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        
        # Get download options (with fallback in case UI elements don't exist)
        downloadType = getattr(self, 'spotiDownloadType', None)
        if downloadType:
            downloadType = downloadType.get()
        else:
            downloadType = "This Song"
        
        videoRes = getattr(self, 'spotiVideoRes', None)
        if videoRes:
            videoRes = videoRes.get()
        else:
            videoRes = "Audio Only"
        
        # Build spotdl command based on options
        cmd = ["spotdl"]  # No subcommand - let spotdl auto-detect
        
        # Add format flag
        if videoRes != "Audio Only":
            # Don't specify format for video - let spotdl choose best quality
            # spotdl will download the highest quality available by default
            pass
        else:
            cmd.extend(["--format", "mp3"])
        
        # Append URL directly
        cmd.append(url)
        
        print(f"[SpotDL] Command: {' '.join(cmd)}")  # Debug log
        
        try:
            self.spotiProcess = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                cwd=dest,
                env=env,
                startupinfo=startupinfo,
                creationflags=subprocess.CREATE_NO_WINDOW
            )
            
            while self.isDownloadingSpoti:
                line = self.spotiProcess.stdout.readline()
                if not line:
                    break
                self.after(0, self.appendSpotiLog, line)
                
            self.spotiProcess.wait()
            exit_code = self.spotiProcess.returncode
            
        except Exception as e:
            exit_code = -1
            self.after(0, self.appendSpotiLog, f"\n[Error] {str(e)}\n")
            
        if self.isDownloadingSpoti:
            self.after(0, self.finishSpotiDownload, exit_code)
            
    # * Menulis log keluaran proses spotdl ke widget text box secara berkala
    def appendSpotiLog(self, text):
        if not hasattr(self, "txtSpotiLog") or not self.txtSpotiLog.winfo_exists():
            return
        self.txtSpotiLog.configure(state="normal")
        
        # Menghapus duplikasi baris akibat carriage return di terminal
        if "\r" in text:
            parts = text.split("\r")
            text = parts[-1]
            
        self.txtSpotiLog.insert("end", text)
        self.txtSpotiLog.see("end")
        self.txtSpotiLog.configure(state="disabled")
        
    # * Menyelesaikan tugas unduhan spotify dan merefresh playlist local hub
    def finishSpotiDownload(self, exit_code):
        self.isDownloadingSpoti = False
        self.btnStartSpotiDownload.configure(state="normal", text="Start Download")
        self.btnCancelSpotiDownload.configure(state="disabled")
        
        if exit_code == 0:
            self.showNotification("Downloader", "Spotify download completed successfully!")
            dest = self.entrySpotiDest.get().strip()
            self.loadMusicFolder(dest)
        else:
            self.showNotification("Downloader", f"Spotify download ended with exit code: {exit_code}")

    # * Membuat UI panel Wrapped - multi-section paginated ala Spotify Wrapped
    def createWrappedTab(self):
        tab = ctk.CTkFrame(self.contentArea, fg_color='transparent')
        self.tabs['wrapped'] = tab
        self._wrappedSection = 0
        self._wrappedStats = None
    
        # Main container
        mainFrame = ctk.CTkFrame(tab, fg_color='transparent')
        mainFrame.pack(fill='both', expand=True)
    
        # Content frame (gets rebuilt per section)
        self.wrappedContentFrame = ctk.CTkFrame(mainFrame, fg_color='transparent')
        self.wrappedContentFrame.pack(fill='both', expand=True, padx=20, pady=20)
    
        # Navigation bar at bottom
        navFrame = ctk.CTkFrame(mainFrame, fg_color='transparent', height=50)
        navFrame.pack(fill='x', padx=20, pady=(0, 15))
        navFrame.pack_propagate(False)
    
        self.btnWrappedPrev = ctk.CTkButton(navFrame, text='< Back', width=100, fg_color='#1C1C1C', hover_color='#2C2C2C', font=('Roboto', 11, 'bold'), command=self.prevWrappedSection)
        self.btnWrappedPrev.pack(side='left', padx=10, pady=10)
    
        self.lblWrappedDots = ctk.CTkLabel(navFrame, text='', font=('Roboto', 14), text_color='#555555')
        self.lblWrappedDots.pack(side='left', fill='x', expand=True)
    
        self.btnWrappedNext = ctk.CTkButton(navFrame, text='Next >', width=100, fg_color=self.toastBorderColor, text_color='#0A0A0A', hover_color=self.toastBorderColor, font=('Roboto', 11, 'bold'), command=self.nextWrappedSection)
        self.btnWrappedNext.pack(side='right', padx=10, pady=10)
    
        # Load stats and show first section
        self._wrappedStats = self.musicEngine.getWrappedStats()
        self.showWrappedSection(0)
    
    # * Navigate to specific Wrapped section
    def showWrappedSection(self, idx):
        self._wrappedSection = idx
        # Clear content
        for w in self.wrappedContentFrame.winfo_children():
            w.destroy()
    
        builders = [self.buildWrappedIntro, self.buildWrappedTop5, self.buildWrappedArtist, self.buildWrappedSession, self.buildWrappedSummary]
        total = len(builders)
        idx = max(0, min(idx, total - 1))
    
        # Update nav buttons
        self.btnWrappedPrev.configure(state='normal' if idx > 0 else 'disabled')
        self.btnWrappedNext.configure(state='normal' if idx < total - 1 else 'disabled', text='Done' if idx == total - 1 else 'Next >')
    
        # Update dots
        dots = '  '.join(['?' if i == idx else '?' for i in range(total)])
        self.lblWrappedDots.configure(text=dots)
    
        # Build section
        builders[idx]()
    
    def nextWrappedSection(self):
        if self._wrappedSection < 4:
            self.showWrappedSection(self._wrappedSection + 1)
    
    def prevWrappedSection(self):
        if self._wrappedSection > 0:
            self.showWrappedSection(self._wrappedSection - 1)
    
    # * Section 1: Intro with hero stats
    def buildWrappedIntro(self):
        stats = self._wrappedStats
        accent = self.toastBorderColor
        f = self.wrappedContentFrame
    
        ctk.CTkLabel(f, text='Your Wrapped', font=('Roboto', 36, 'bold'), text_color='white').pack(anchor='w', pady=(30, 5))
        ctk.CTkLabel(f, text='A look back at your listening journey', font=('Roboto', 14), text_color='#888888').pack(anchor='w', pady=(0, 40))
    
        if not stats:
            ctk.CTkLabel(f, text='No listening data yet. Play some songs!', font=('Roboto', 16), text_color='#555555').pack(anchor='w', pady=40)
            return
    
        totalHrs = stats['totalMinutes'] / 60
    
        # Hero card: Total hours
        hero = ctk.CTkFrame(f, fg_color='#141414', corner_radius=15, border_width=2, border_color=accent)
        hero.pack(fill='x', pady=(0, 20))
        ctk.CTkLabel(hero, text='YOU LISTENED FOR', font=('Roboto', 12, 'bold'), text_color=accent).pack(anchor='w', padx=30, pady=(25, 0))
        ctk.CTkLabel(hero, text=f'{totalHrs:,.0f}', font=('Roboto', 64, 'bold'), text_color='white').pack(anchor='w', padx=30, pady=(0, 0))
        ctk.CTkLabel(hero, text='hours of music', font=('Roboto', 16), text_color='#888888').pack(anchor='w', padx=30, pady=(0, 25))
    
        # Sub card: Total plays
        sub = ctk.CTkFrame(f, fg_color='#181818', corner_radius=12, border_width=1, border_color='#2C2C2C')
        sub.pack(fill='x')
        ctk.CTkLabel(sub, text='TOTAL PLAYS', font=('Roboto', 10, 'bold'), text_color='#888888').pack(anchor='w', padx=25, pady=(18, 0))
        ctk.CTkLabel(sub, text=f"{stats['totalPlays']:,}", font=('Roboto', 36, 'bold'), text_color='white').pack(anchor='w', padx=25, pady=(0, 18))
    
    # * Section 2: Top 5 Songs
    def buildWrappedTop5(self):
        stats = self._wrappedStats
        accent = self.toastBorderColor
        f = self.wrappedContentFrame
    
        ctk.CTkLabel(f, text='Your Top 5 Songs', font=('Roboto', 28, 'bold'), text_color='white').pack(anchor='w', pady=(20, 5))
        ctk.CTkLabel(f, text='The tracks you just could not stop playing', font=('Roboto', 12), text_color='#888888').pack(anchor='w', pady=(0, 25))
    
        if not stats or not stats.get('topSongs'):
            ctk.CTkLabel(f, text='No data yet', font=('Roboto', 14), text_color='#555555').pack(anchor='w', pady=40)
            return
    
        for i, song in enumerate(stats['topSongs'][:5]):
            rank = i + 1
            card = ctk.CTkFrame(f, fg_color='#141414' if rank <= 3 else '#181818', corner_radius=10, border_width=1, border_color=accent if rank == 1 else '#2C2C2C')
            card.pack(fill='x', pady=4)
    
            row = ctk.CTkFrame(card, fg_color='transparent')
            row.pack(fill='x', padx=20, pady=12)
    
            ctk.CTkLabel(row, text=f'#{rank}', font=('Consolas', 18, 'bold'), text_color=accent if rank <= 3 else '#555555', width=50).pack(side='left')
    
            info = ctk.CTkFrame(row, fg_color='transparent')
            info.pack(side='left', fill='x', expand=True, padx=10)
            ctk.CTkLabel(info, text=song['title'], font=('Roboto', 14, 'bold' if rank <= 3 else 'normal'), text_color='white', anchor='w').pack(fill='x')
            ctk.CTkLabel(info, text=song['artist'], font=('Roboto', 11), text_color='#888888', anchor='w').pack(fill='x')
    
            ctk.CTkLabel(row, text=f"{song['count']} plays", font=('Consolas', 12, 'bold'), text_color=accent if rank <= 3 else '#888888').pack(side='right')
    
    # * Section 3: Top Artist
    def buildWrappedArtist(self):
        stats = self._wrappedStats
        accent = self.toastBorderColor
        f = self.wrappedContentFrame
    
        ctk.CTkLabel(f, text='Your Top Artist', font=('Roboto', 28, 'bold'), text_color='white').pack(anchor='w', pady=(20, 5))
        ctk.CTkLabel(f, text='This artist dominated your playlist', font=('Roboto', 12), text_color='#888888').pack(anchor='w', pady=(0, 40))
    
        if not stats:
            ctk.CTkLabel(f, text='No data yet', font=('Roboto', 14), text_color='#555555').pack(anchor='w', pady=40)
            return
    
        hero = ctk.CTkFrame(f, fg_color='#141414', corner_radius=15, border_width=2, border_color=accent)
        hero.pack(fill='x', pady=(0, 20))
        ctk.CTkLabel(hero, text=stats['topArtist'], font=('Roboto', 42, 'bold'), text_color='white').pack(anchor='w', padx=30, pady=(30, 5))
        ctk.CTkLabel(hero, text=f"{stats['topArtistCount']} plays", font=('Roboto', 18), text_color=accent).pack(anchor='w', padx=30, pady=(0, 30))
    
        if stats['totalPlays'] > 0:
            pct = round(stats['topArtistCount'] / stats['totalPlays'] * 100, 1)
            pctCard = ctk.CTkFrame(f, fg_color='#181818', corner_radius=10, border_width=1, border_color='#2C2C2C')
            pctCard.pack(fill='x')
            ctk.CTkLabel(pctCard, text=f"That's {pct}% of all your plays!", font=('Roboto', 14, 'bold'), text_color='#CCCCCC').pack(padx=25, pady=20)
    
    # * Section 4: Longest Session
    def buildWrappedSession(self):
        stats = self._wrappedStats
        accent = self.toastBorderColor
        f = self.wrappedContentFrame
    
        ctk.CTkLabel(f, text='Longest Session', font=('Roboto', 28, 'bold'), text_color='white').pack(anchor='w', pady=(20, 5))
        ctk.CTkLabel(f, text='Your most epic listening marathon', font=('Roboto', 12), text_color='#888888').pack(anchor='w', pady=(0, 40))
    
        if not stats:
            ctk.CTkLabel(f, text='No data yet', font=('Roboto', 14), text_color='#555555').pack(anchor='w', pady=40)
            return
    
        mins = stats['longestSessionMinutes']
        hrs = mins / 60
        display = f'{hrs:.1f} hours' if hrs >= 1 else f'{mins:.0f} minutes'
    
        hero = ctk.CTkFrame(f, fg_color='#141414', corner_radius=15, border_width=2, border_color=accent)
        hero.pack(fill='x', pady=(0, 20))
        ctk.CTkLabel(hero, text=display, font=('Roboto', 42, 'bold'), text_color='white').pack(anchor='w', padx=30, pady=(30, 5))
        ctk.CTkLabel(hero, text='non-stop listening', font=('Roboto', 16), text_color='#888888').pack(anchor='w', padx=30, pady=(0, 30))
    
    # * Section 5: Summary
    def buildWrappedSummary(self):
        stats = self._wrappedStats
        accent = self.toastBorderColor
        f = self.wrappedContentFrame
    
        ctk.CTkLabel(f, text='Your Summary', font=('Roboto', 28, 'bold'), text_color='white').pack(anchor='w', pady=(20, 5))
        ctk.CTkLabel(f, text='Everything at a glance', font=('Roboto', 12), text_color='#888888').pack(anchor='w', pady=(0, 25))
    
        if not stats:
            ctk.CTkLabel(f, text='No data yet', font=('Roboto', 14), text_color='#555555').pack(anchor='w', pady=40)
            return
    
        totalHrs = stats['totalMinutes'] / 60
    
        def makeCard(parent, title, value, subtitle=''):
            card = ctk.CTkFrame(parent, fg_color='#181818', corner_radius=10, border_width=1, border_color=accent)
            card.pack(fill='x', pady=4)
            ctk.CTkLabel(card, text=title, font=('Roboto', 10, 'bold'), text_color='#888888').pack(anchor='w', padx=20, pady=(15, 0))
            ctk.CTkLabel(card, text=str(value), font=('Roboto', 24, 'bold'), text_color='white').pack(anchor='w', padx=20, pady=(2, 0))
            if subtitle:
                ctk.CTkLabel(card, text=subtitle, font=('Roboto', 9), text_color='#555555').pack(anchor='w', padx=20, pady=(0, 15))
            else:
                ctk.CTkLabel(card, text='', font=('Roboto', 2)).pack(anchor='w', pady=(0, 5))
    
        makeCard(f, 'HOURS LISTENED', f'{totalHrs:,.0f}', f"{stats['totalPlays']} total plays")
        makeCard(f, 'TOP ARTIST', stats['topArtist'], f"{stats['topArtistCount']} plays")
        if stats.get('topSongs'):
            makeCard(f, '#1 SONG', stats['topSongs'][0]['title'], f"{stats['topSongs'][0]['count']} plays")
        makeCard(f, 'LONGEST SESSION', f"{stats['longestSessionMinutes']:.0f} min")
    
        ctk.CTkLabel(f, text='', font=('Roboto', 6)).pack(pady=5)
        ctk.CTkButton(f, text='Refresh Stats', width=160, fg_color=accent, text_color='#0A0A0A', font=('Roboto', 11, 'bold'), command=lambda: self.__setattr__('_wrappedStats', self.musicEngine.getWrappedStats()) or self.showWrappedSection(self._wrappedSection)).pack(anchor='w', pady=(10, 20))
    
    # * Membuat UI panel Minigames - Snake Song game
    def createGamesTab(self):
        tab = ctk.CTkFrame(self.contentArea, fg_color='transparent')
        self.tabs['games'] = tab
        
        # Main container
        mainFrame = ctk.CTkFrame(tab, fg_color='transparent')
        mainFrame.pack(fill='both', expand=True, padx=20, pady=20)
        
        # Header
        headerFrame = ctk.CTkFrame(mainFrame, fg_color='transparent')
        headerFrame.pack(fill='x', pady=(0, 20))
        
        ctk.CTkLabel(headerFrame, text='Minigames', font=('Roboto', 28, 'bold'), text_color='white').pack(anchor='w')
        ctk.CTkLabel(headerFrame, text='Play games with your music library', font=('Roboto', 12), text_color='#888888').pack(anchor='w', pady=(2, 0))
        
        # Game selection view
        self.gameSelectionView = ctk.CTkFrame(mainFrame, fg_color='transparent')
        self.gameSelectionView.pack(fill='both', expand=True)
        
        # Game cards grid
        gamesGrid = ctk.CTkFrame(self.gameSelectionView, fg_color='#141414', corner_radius=12)
        gamesGrid.pack(fill='both', expand=True)
        
        # Snake Song card
        snakeCard = ctk.CTkFrame(gamesGrid, fg_color='#181818', corner_radius=8, cursor='hand2')
        snakeCard.pack(fill='both', expand=True, padx=15, pady=(15, 10))
        
        snakeCardContent = ctk.CTkFrame(snakeCard, fg_color='transparent')
        snakeCardContent.pack(fill='both', expand=True, padx=20, pady=20)
        
        snakeTitle = ctk.CTkLabel(snakeCardContent, text='🐍 Snake Song', font=('Roboto', 24, 'bold'), text_color='white')
        snakeTitle.pack(anchor='w')
        snakeDesc = ctk.CTkLabel(snakeCardContent, text='Control a snake that grows when eating food. Each food represents a song from your library!', font=('Roboto', 12), text_color='#888888')
        snakeDesc.pack(anchor='w', pady=(5, 0))
        
        # Bind click to all elements
        snakeCard.bind('<Button-1>', lambda e: self.selectGame('snake'))
        snakeCardContent.bind('<Button-1>', lambda e: self.selectGame('snake'))
        snakeTitle.bind('<Button-1>', lambda e: self.selectGame('snake'))
        snakeDesc.bind('<Button-1>', lambda e: self.selectGame('snake'))
        
        # Lyrics Fill card
        lyricsCard = ctk.CTkFrame(gamesGrid, fg_color='#181818', corner_radius=8, cursor='hand2')
        lyricsCard.pack(fill='both', expand=True, padx=15, pady=(10, 15))
        
        lyricsCardContent = ctk.CTkFrame(lyricsCard, fg_color='transparent')
        lyricsCardContent.pack(fill='both', expand=True, padx=20, pady=20)
        
        lyricsTitle = ctk.CTkLabel(lyricsCardContent, text='📝 Lyrics Fill', font=('Roboto', 24, 'bold'), text_color='white')
        lyricsTitle.pack(anchor='w')
        lyricsDesc = ctk.CTkLabel(lyricsCardContent, text='Fill in the missing words from song lyrics. Test your knowledge of your music library!', font=('Roboto', 12), text_color='#888888')
        lyricsDesc.pack(anchor='w', pady=(5, 0))
        
        # Bind click to all elements
        lyricsCard.bind('<Button-1>', lambda e: self.selectGame('lyrics'))
        lyricsCardContent.bind('<Button-1>', lambda e: self.selectGame('lyrics'))
        lyricsTitle.bind('<Button-1>', lambda e: self.selectGame('lyrics'))
        lyricsDesc.bind('<Button-1>', lambda e: self.selectGame('lyrics'))
        
        # Snake Song game view (hidden by default)
        self.snakeGameView = ctk.CTkFrame(mainFrame, fg_color='transparent')
        
        # Snake game header with back button
        snakeHeader = ctk.CTkFrame(self.snakeGameView, fg_color='transparent')
        snakeHeader.pack(fill='x', pady=(0, 15))
        
        ctk.CTkButton(snakeHeader, text='← Back', width=80, fg_color='#333333', text_color='white', font=('Roboto', 10), command=lambda: self.selectGame(None)).pack(side='left')
        
        ctk.CTkLabel(snakeHeader, text='🐍 Snake Song', font=('Roboto', 24, 'bold'), text_color='white').pack(side='left', padx=(15, 0))
        
        # Game mode selection
        self.gameModeVar = tk.StringVar(value='random')
        modeFrame = ctk.CTkFrame(snakeHeader, fg_color='transparent')
        modeFrame.pack(side='right')
        
        ctk.CTkLabel(modeFrame, text='Mode:', font=('Roboto', 10), text_color='#888888').pack(side='left', padx=(0, 5))
        modeMenu = ctk.CTkOptionMenu(modeFrame, values=['Random', 'Specific Artist'], variable=self.gameModeVar, width=120, height=24, font=('Roboto', 9), corner_radius=4)
        modeMenu.pack(side='left')
        
        # Artist selection (hidden by default)
        self.artistVar = tk.StringVar()
        self.artistMenu = ctk.CTkOptionMenu(snakeHeader, values=[], variable=self.artistVar, width=150, height=24, font=('Roboto', 9), corner_radius=4)
        self.artistMenu.pack(side='right', padx=(10, 0))
        self.artistMenu.pack_forget()
        
        # Game canvas
        self.snakeCanvas = tk.Canvas(self.snakeGameView, bg='#0A0A0A', highlightthickness=0)
        self.snakeCanvas.pack(fill='both', expand=True, padx=15, pady=(0, 15))
        
        # Game controls
        controlsFrame = ctk.CTkFrame(self.snakeGameView, fg_color='transparent')
        controlsFrame.pack(fill='x', padx=15, pady=(0, 15))
        
        self.btnStartSnake = ctk.CTkButton(controlsFrame, text='Start Game', width=100, fg_color=self.toastBorderColor, text_color='#0A0A0A', font=('Roboto', 11, 'bold'), command=self.startSnakeGame)
        self.btnStartSnake.pack(side='left', padx=(0, 10))
        
        self.snakeScoreLabel = ctk.CTkLabel(controlsFrame, text='Score: 0', font=('Roboto', 12, 'bold'), text_color='white')
        self.snakeScoreLabel.pack(side='left')
        
        # Snake game state
        self.snakeGame = None
        self.snakeRunning = False
        
        # Bind keyboard controls
        self.bind('<Up>', lambda e: self.setSnakeDirection('up'))
        self.bind('<Down>', lambda e: self.setSnakeDirection('down'))
        self.bind('<Left>', lambda e: self.setSnakeDirection('left'))
        self.bind('<Right>', lambda e: self.setSnakeDirection('right'))
        
        # Update artist menu when mode changes
        modeMenu.configure(command=self.onGameModeChange)
        
        # Lyrics Fill game view (hidden by default)
        self.lyricGameView = ctk.CTkFrame(mainFrame, fg_color='transparent')
        
        # Lyrics game header with back button
        lyricsHeader = ctk.CTkFrame(self.lyricGameView, fg_color='transparent')
        lyricsHeader.pack(fill='x', pady=(0, 15))
        
        ctk.CTkButton(lyricsHeader, text='← Back', width=80, fg_color='#333333', text_color='white', font=('Roboto', 10), command=lambda: self.selectGame(None)).pack(side='left')
        
        ctk.CTkLabel(lyricsHeader, text='📝 Lyrics Fill', font=('Roboto', 24, 'bold'), text_color='white').pack(side='left', padx=(15, 0))
        
        # Difficulty selection
        self.lyricDiffVar = tk.StringVar(value='medium')
        diffFrame = ctk.CTkFrame(lyricsHeader, fg_color='transparent')
        diffFrame.pack(side='right')
        
        ctk.CTkLabel(diffFrame, text='Difficulty:', font=('Roboto', 10), text_color='#888888').pack(side='left', padx=(0, 5))
        diffMenu = ctk.CTkOptionMenu(diffFrame, values=['Easy', 'Medium', 'Hard'], variable=self.lyricDiffVar, width=100, height=24, font=('Roboto', 9), corner_radius=4)
        diffMenu.pack(side='left')
        
        # Lyrics display area
        self.lyricsDisplay = ctk.CTkTextbox(self.lyricGameView, height=150, fg_color='#0A0A0A', text_color='white', font=('Roboto', 14), wrap='word')
        self.lyricsDisplay.pack(fill='both', expand=True, padx=15, pady=(0, 15))
        self.lyricsDisplay.configure(state='disabled')
        
        # Input and controls
        lyricsControls = ctk.CTkFrame(self.lyricGameView, fg_color='transparent')
        lyricsControls.pack(fill='x', padx=15, pady=(0, 15))
        
        self.btnStartLyric = ctk.CTkButton(lyricsControls, text='Start Game', width=100, fg_color=self.toastBorderColor, text_color='#0A0A0A', font=('Roboto', 11, 'bold'), command=self.startLyricGame)
        self.btnStartLyric.pack(side='left', padx=(0, 10))
        
        self.lyricInput = ctk.CTkEntry(lyricsControls, placeholder_text='Type the missing word...', height=36, font=('Roboto', 12))
        self.lyricInput.pack(side='left', fill='x', expand=True, padx=(0, 10))
        self.lyricInput.bind('<Return>', lambda e: self.checkLyricAnswer())
        
        self.btnSubmitLyric = ctk.CTkButton(lyricsControls, text='Submit', width=80, fg_color=self.toastBorderColor, text_color='#0A0A0A', font=('Roboto', 11, 'bold'), command=self.checkLyricAnswer)
        self.btnSubmitLyric.pack(side='left', padx=(0, 10))
        
        self.btnHintLyric = ctk.CTkButton(lyricsControls, text='Hint', width=60, fg_color='#333333', text_color='white', font=('Roboto', 10), command=self.showLyricHint)
        self.btnHintLyric.pack(side='left', padx=(0, 10))
        
        self.btnSkipLyric = ctk.CTkButton(lyricsControls, text='Skip', width=60, fg_color='#333333', text_color='white', font=('Roboto', 10), command=self.skipLyricQuestion)
        self.btnSkipLyric.pack(side='left')
        
        # Score and timer
        lyricsStats = ctk.CTkFrame(self.lyricGameView, fg_color='transparent')
        lyricsStats.pack(fill='x', padx=15, pady=(0, 15))
        
        self.lyricScoreLabel = ctk.CTkLabel(lyricsStats, text='Score: 0', font=('Roboto', 12, 'bold'), text_color='white')
        self.lyricScoreLabel.pack(side='left')
        
        self.lyricTimerLabel = ctk.CTkLabel(lyricsStats, text='Time: 0s', font=('Roboto', 12), text_color='#888888')
        self.lyricTimerLabel.pack(side='right')
        
        # Lyrics game state
        self.lyricGame = None
        self.lyricRunning = False
        
        # Hide game views initially
        self.snakeGameView.pack_forget()
        self.lyricGameView.pack_forget()
    
    def selectGame(self, game):
        if game == 'snake':
            self.gameSelectionView.pack_forget()
            self.lyricGameView.pack_forget()
            self.snakeGameView.pack(fill='both', expand=True)
            # Stop lyric game if running
            if self.lyricRunning:
                self.stopLyricGame()
        elif game == 'lyrics':
            self.gameSelectionView.pack_forget()
            self.snakeGameView.pack_forget()
            self.lyricGameView.pack(fill='both', expand=True)
            # Stop snake game if running
            if self.snakeRunning:
                self.stopSnakeGame()
        else:
            # Back to selection
            self.snakeGameView.pack_forget()
            self.lyricGameView.pack_forget()
            self.gameSelectionView.pack(fill='both', expand=True)
            # Stop both games
            if self.snakeRunning:
                self.stopSnakeGame()
            if self.lyricRunning:
                self.stopLyricGame()
    
    def onGameModeChange(self, value):
        if value == 'Specific Artist':
            # Populate artist menu with deduplicated artists
            artists = set()
            for track in self.musicEngine.playlist:
                artist = track.get('artist', 'Unknown')
                # Split collab artists by common separators
                for separator in [', ', ' & ', ' feat. ', ' ft. ', ' x ', ' X ']:
                    if separator in artist:
                        parts = artist.split(separator)
                        for part in parts:
                            artists.add(part.strip())
                        break
                else:
                    artists.add(artist)
            
            artist_list = sorted(list(artists))
            self.artistMenu.configure(values=artist_list)
            if artist_list:
                self.artistMenu.set(artist_list[0])
            self.artistMenu.pack(side='right', padx=(10, 0))
        else:
            self.artistMenu.pack_forget()
    
    def startSnakeGame(self):
        if self.snakeRunning:
            self.stopSnakeGame()
            return
        
        # Initialize game with grid-aligned starting position
        self.snakeGame = {
            'snake': [(0, 0)],  # Will be set to grid-aligned position
            'snakeSongs': [],  # Store song for each segment
            'direction': 'right',
            'food': None,
            'score': 0,
            'songs': [],
            'currentSong': None,
            'songImages': {}
        }
        
        # Get songs based on mode
        mode = self.gameModeVar.get()
        if mode == 'Specific Artist':
            artist = self.artistVar.get()
            # Check if artist is in collab format
            self.snakeGame['songs'] = [track for track in self.musicEngine.playlist 
                                      if artist.lower() in track.get('artist', '').lower()]
        else:
            self.snakeGame['songs'] = self.musicEngine.playlist.copy()
        
        if not self.snakeGame['songs']:
            self.showNotification('Snake Song', 'No songs available for selected mode')
            return
        
        # Load album art images
        self.loadSnakeSongImages()
        
        # Set snake to center of canvas (grid-aligned)
        canvas_w = self.snakeCanvas.winfo_width()
        canvas_h = self.snakeCanvas.winfo_height()
        grid_size = 30
        center_col = (canvas_w // grid_size) // 2
        center_row = (canvas_h // grid_size) // 2
        self.snakeGame['snake'] = [(center_col * grid_size, center_row * grid_size)]
        self.snakeGame['snakeSongs'] = [None]  # Head has no song
        
        # Spawn first food
        self.spawnSnakeFood()
        
        self.snakeRunning = True
        self.btnStartSnake.configure(text='Stop Game')
        self.snakeScoreLabel.configure(text='Score: 0')
        
        # Start game loop
        self.snakeGameLoop()
    
    def loadSnakeSongImages(self):
        from PIL import Image, ImageTk
        import io
        
        # Load images lazily - only when needed
        # Don't preload all images to avoid lag
        pass
    
    def spawnSnakeFood(self):
        import random
        from PIL import Image, ImageTk
        import io
        
        canvas_w = self.snakeCanvas.winfo_width()
        canvas_h = self.snakeCanvas.winfo_height()
        
        if canvas_w <= 1 or canvas_h <= 1:
            self.after(100, self.spawnSnakeFood)
            return
        
        grid_size = 30
        cols = canvas_w // grid_size
        rows = canvas_h // grid_size
        
        # Get random position not on snake
        while True:
            col = random.randint(0, cols - 1)
            row = random.randint(0, rows - 1)
            x = col * grid_size
            y = row * grid_size
            if (x, y) not in self.snakeGame['snake']:
                break
        
        # Get random song
        song = random.choice(self.snakeGame['songs'])
        
        # Load image for this song if not already loaded (lazy loading with disk cache)
        if song['path'] not in self.snakeGame['songImages']:
            # Use disk cache for snake game images too
            cacheKey = hashlib.md5(song['path'].encode()).hexdigest()
            cachePath = os.path.join(self._coverArtDiskCacheDir, f"{cacheKey}_30.png")
            
            coverData = None
            # Check disk cache first
            if os.path.exists(cachePath):
                try:
                    with open(cachePath, 'rb') as f:
                        coverData = f.read()
                except Exception:
                    pass
            
            # If not in cache, extract and save
            if not coverData:
                coverData = self.musicEngine.getCoverArt(song['path'])
                if coverData:
                    try:
                        with open(cachePath, 'wb') as f:
                            f.write(coverData)
                    except Exception:
                        pass
            
            if coverData:
                try:
                    pilImg = Image.open(io.BytesIO(coverData))
                    # Limit image size to prevent memory issues
                    if pilImg.size[0] > 1024 or pilImg.size[1] > 1024:
                        pilImg.thumbnail((1024, 1024), Image.LANCZOS)
                    img = pilImg.resize((30, 30), Image.LANCZOS)
                    self.snakeGame['songImages'][song['path']] = ImageTk.PhotoImage(img)
                except:
                    pass
        
        self.snakeGame['food'] = {'pos': (x, y), 'song': song}
    
    def setSnakeDirection(self, direction):
        if not self.snakeRunning or not self.snakeGame:
            return
        
        # Prevent 180-degree turns
        current = self.snakeGame['direction']
        if (direction == 'up' and current != 'down') or \
           (direction == 'down' and current != 'up') or \
           (direction == 'left' and current != 'right') or \
           (direction == 'right' and current != 'left'):
            self.snakeGame['direction'] = direction
    
    def snakeGameLoop(self):
        if not self.snakeRunning:
            return
        
        # Move snake
        head = self.snakeGame['snake'][0]
        direction = self.snakeGame['direction']
        grid_size = 30
        
        if direction == 'up':
            new_head = (head[0], head[1] - grid_size)
        elif direction == 'down':
            new_head = (head[0], head[1] + grid_size)
        elif direction == 'left':
            new_head = (head[0] - grid_size, head[1])
        else:
            new_head = (head[0] + grid_size, head[1])
        
        # Check collision with walls
        canvas_w = self.snakeCanvas.winfo_width()
        canvas_h = self.snakeCanvas.winfo_height()
        
        if new_head[0] < 0 or new_head[0] >= canvas_w or new_head[1] < 0 or new_head[1] >= canvas_h:
            score = self.snakeGame['score']
            self.stopSnakeGame()
            self.showNotification('Game Over', f'Score: {score}')
            return
        
        # Check collision with self
        if new_head in self.snakeGame['snake']:
            score = self.snakeGame['score']
            self.stopSnakeGame()
            self.showNotification('Game Over', f'Score: {score}')
            return
        
        # Add new head
        self.snakeGame['snake'].insert(0, new_head)
        
        # Check food collision
        food = self.snakeGame['food']
        if food and new_head == food['pos']:
            # Ate food - don't remove tail (snake grows)
            self.snakeGame['score'] += 1
            self.snakeScoreLabel.configure(text=f'Score: {self.snakeGame["score"]}')
            
            # Shift snakeSongs: insert None at front for new head
            self.snakeGame['snakeSongs'].insert(0, None)
            # Set the old head (now at index 1) to have the song
            self.snakeGame['snakeSongs'][1] = food['song']
            
            # Play song at random position (async to avoid lag)
            song = food['song']
            self.after(0, lambda s=song: self.playSnakeSong(s))
            
            # Spawn new food
            self.spawnSnakeFood()
        else:
            # Remove tail (snake doesn't grow)
            self.snakeGame['snake'].pop()
            # Shift snakeSongs: insert None at front, remove from back
            self.snakeGame['snakeSongs'].insert(0, None)
            self.snakeGame['snakeSongs'].pop()
        
        # Draw game
        self.drawSnakeGame()
        
        # Schedule next frame (150ms = ~6.7 FPS)
        self.after(150, self.snakeGameLoop)
    
    def playSnakeSong(self, song):
        # Find song index and play at random position (30-105 seconds)
        import random
        try:
            # Find the song in the main playlist
            for idx, track in enumerate(self.musicEngine.playlist):
                if track.get('path') == song.get('path'):
                    # Random position between 30 and 105 seconds
                    random_pos = random.uniform(30, 105)
                    
                    # Play the song
                    self.musicEngine.play(idx)
                    
                    # Seek to random position after a short delay to ensure playback starts
                    self.after(100, lambda: self.musicEngine.seek(random_pos))
                    return
        except Exception as e:
            print(f"Error playing song: {e}")
    
    def drawSnakeGame(self):
        self.snakeCanvas.delete('all')
        
        # Draw snake with album art on segments
        for i, (x, y) in enumerate(self.snakeGame['snake']):
            if i == 0:
                # Head - use accent color
                self.snakeCanvas.create_rectangle(x, y, x + 30, y + 30, fill=self.toastBorderColor, outline='#1A1A1A')
            else:
                # Body segment - try to show album art
                song = self.snakeGame['snakeSongs'][i] if i < len(self.snakeGame['snakeSongs']) else None
                img = None
                if song:
                    img = self.snakeGame['songImages'].get(song['path'])
                
                if img:
                    self.snakeCanvas.create_image(x + 15, y + 15, image=img)
                else:
                    self.snakeCanvas.create_rectangle(x, y, x + 30, y + 30, fill='#2C2C2C', outline='#1A1A1A')
        
        # Draw food (album art)
        food = self.snakeGame['food']
        if food:
            x, y = food['pos']
            song = food['song']
            img = self.snakeGame['songImages'].get(song['path'])
            if img:
                self.snakeCanvas.create_image(x + 15, y + 15, image=img)
            else:
                self.snakeCanvas.create_oval(x + 5, y + 5, x + 25, y + 25, fill='#FFD700', outline='#FFA500')
    
    def stopSnakeGame(self):
        self.snakeRunning = False
        self.btnStartSnake.configure(text='Start Game')
        self.snakeCanvas.delete('all')
        self.snakeGame = None
    
    # * Lyrics Fill Game
    def startLyricGame(self):
        import random
        import re
        
        if self.lyricRunning:
            self.stopLyricGame()
            return
        
        # Get difficulty settings
        diff = self.lyricDiffVar.get()
        if diff == 'Easy':
            blanks_count = 2
            word_min_len = 3
        elif diff == 'Medium':
            blanks_count = 4
            word_min_len = 3
        else:  # Hard
            blanks_count = 6
            word_min_len = 4
        
        # Get songs with lyrics (check random subset for performance)
        import random
        songs_with_lyrics = []
        # Check max 30 random songs to avoid slow loading
        check_tracks = random.sample(self.musicEngine.playlist, min(30, len(self.musicEngine.playlist)))
        
        for track in check_tracks:
            lyrics = self.musicEngine.loadLyrics(track['path'])
            # Check if lyrics exist and have meaningful content
            if lyrics and len(lyrics) > 0:
                # Extract plain text from lyrics list
                lyrics_text = '\n'.join([line.get('text', '') for line in lyrics if line.get('text')])
                if lyrics_text and len(lyrics_text) > 30:
                    songs_with_lyrics.append(track)
        
        if not songs_with_lyrics:
            self.showNotification('Lyrics Fill', 'No songs with lyrics found')
            return
        
        # Pick random song
        song = random.choice(songs_with_lyrics)
        lyrics = self.musicEngine.loadLyrics(song['path'])
        plain_lyrics = '\n'.join([line.get('text', '') for line in lyrics if line.get('text')])
        
        print(f"[Lyrics Game] Selected song: {song.get('title', 'Unknown')}")
        print(f"[Lyrics Game] Plain lyrics length: {len(plain_lyrics)}")
        
        # Parse lyrics into words
        words = re.findall(r'\b\w+\b', plain_lyrics)
        
        # Filter words that are long enough
        eligible_words = [w for w in words if len(w) >= word_min_len and w.isalpha()]
        
        print(f"[Lyrics Game] Eligible words: {len(eligible_words)}")
        
        if len(eligible_words) < blanks_count:
            blanks_count = len(eligible_words)
        
        if blanks_count == 0:
            self.showNotification('Lyrics Fill', 'Not enough words in lyrics')
            return
        
        # Randomly select words to hide
        words_to_hide = random.sample(eligible_words, min(blanks_count, len(eligible_words)))
        
        # Create masked lyrics
        masked_lyrics = plain_lyrics
        self.lyricGame = {
            'song': song,
            'original_lyrics': plain_lyrics,
            'words_to_hide': words_to_hide,
            'current_blank': 0,
            'score': 0,
            'timer': 0,
            'timer_running': False
        }
        
        # Display masked lyrics
        self.displayMaskedLyrics()
        
        # Play the song
        for idx, track in enumerate(self.musicEngine.playlist):
            if track.get('path') == song.get('path'):
                print(f"[Lyrics Game] Playing song at index {idx}")
                self.musicEngine.play(idx)
                break
        
        # Start timer
        self.lyricRunning = True
        self.lyricTimerLoop()
        
        # Update UI
        self.lyricScoreLabel.configure(text='Score: 0')
        self.lyricInput.delete(0, 'end')
        self.lyricInput.focus()
    
    def extractPlainTextLyrics(self, lyrics):
        # Extract plain text from timestamped lyrics format
        # Format: "Line 0 (time=7.65): lyrics text"
        import re
        lines = lyrics.split('\n')
        plain_lines = []
        for line in lines:
            # Remove timestamp prefix if present
            match = re.match(r'Line \d+ \(time=[\d.]+\):\s*(.*)', line)
            if match:
                plain_lines.append(match.group(1))
            elif line.strip() and not line.startswith('[') and not line.startswith('Line'):
                # Keep lines that aren't metadata
                plain_lines.append(line)
        return '\n'.join(plain_lines)
    
    def displayMaskedLyrics(self):
        import re
        masked = self.lyricGame['original_lyrics']
        for word in self.lyricGame['words_to_hide']:
            # Replace word with underscores of same length
            masked = re.sub(r'\b' + re.escape(word) + r'\b', '_' * len(word), masked, flags=re.IGNORECASE)
        
        self.lyricsDisplay.configure(state='normal')
        self.lyricsDisplay.delete('1.0', 'end')
        self.lyricsDisplay.insert('1.0', masked)
        self.lyricsDisplay.configure(state='disabled')
    
    def checkLyricAnswer(self):
        import re
        
        if not self.lyricRunning or not self.lyricGame:
            return
        
        user_answer = self.lyricInput.get().strip().lower()
        self.lyricInput.delete(0, 'end')
        
        if not user_answer:
            return
        
        # Check against current blank
        current_word = self.lyricGame['words_to_hide'][self.lyricGame['current_blank']]
        
        if user_answer == current_word.lower():
            # Correct answer
            self.lyricGame['score'] += 10
            self.lyricScoreLabel.configure(text=f'Score: {self.lyricGame["score"]}')
            
            # Reveal this word
            self.lyricGame['words_to_hide'].pop(self.lyricGame['current_blank'])
            self.displayMaskedLyrics()
            
            # Check if all blanks filled
            if not self.lyricGame['words_to_hide']:
                self.showNotification('Lyrics Fill', f'Complete! Score: {self.lyricGame["score"]}')
                self.stopLyricGame()
                return
            
            # Move to next blank
            if self.lyricGame['current_blank'] >= len(self.lyricGame['words_to_hide']):
                self.lyricGame['current_blank'] = 0
        else:
            # Wrong answer
            self.lyricGame['score'] = max(0, self.lyricGame['score'] - 2)
            self.lyricScoreLabel.configure(text=f'Score: {self.lyricGame["score"]}')
            self.showNotification('Wrong!', f'Try again. (-2 points)')
    
    def showLyricHint(self):
        if not self.lyricRunning or not self.lyricGame:
            return
        
        if not self.lyricGame['words_to_hide']:
            return
        
        current_word = self.lyricGame['words_to_hide'][self.lyricGame['current_blank']]
        
        # Show first letter
        hint = current_word[0] + '_' * (len(current_word) - 1)
        self.showNotification('Hint', f'Word starts with: {current_word[0].upper()}')
        
        # Penalty for using hint
        self.lyricGame['score'] = max(0, self.lyricGame['score'] - 3)
        self.lyricScoreLabel.configure(text=f'Score: {self.lyricGame["score"]}')
    
    def skipLyricQuestion(self):
        if not self.lyricRunning or not self.lyricGame:
            return
        
        if not self.lyricGame['words_to_hide']:
            return
        
        # Skip current word
        self.lyricGame['words_to_hide'].pop(self.lyricGame['current_blank'])
        self.displayMaskedLyrics()
        
        # Penalty for skipping
        self.lyricGame['score'] = max(0, self.lyricGame['score'] - 5)
        self.lyricScoreLabel.configure(text=f'Score: {self.lyricGame["score"]}')
        
        # Check if all blanks filled
        if not self.lyricGame['words_to_hide']:
            self.showNotification('Lyrics Fill', f'Complete! Score: {self.lyricGame["score"]}')
            self.stopLyricGame()
            return
        
        # Move to next blank
        if self.lyricGame['current_blank'] >= len(self.lyricGame['words_to_hide']):
            self.lyricGame['current_blank'] = 0
    
    def lyricTimerLoop(self):
        if not self.lyricRunning:
            return
        
        self.lyricGame['timer'] += 1
        self.lyricTimerLabel.configure(text=f'Time: {self.lyricGame["timer"]}s')
        
        self.after(1000, self.lyricTimerLoop)
    
    def stopLyricGame(self):
        self.lyricRunning = False
        self.lyricGame = None
        self.lyricsDisplay.configure(state='normal')
        self.lyricsDisplay.delete('1.0', 'end')
        self.lyricsDisplay.insert('1.0', 'Press a button to start the game')
        self.lyricsDisplay.configure(state='disabled')
        self.lyricInput.delete(0, 'end')
        self.lyricScoreLabel.configure(text='Score: 0')
        self.lyricTimerLabel.configure(text='Time: 0s')
    
    # * Cleanup resource saat window ditutup
    def destroy(self):
        if hasattr(self, "oldWndProc") and self.oldWndProc:
            try:
                import win32gui
                import win32con
                win32gui.SetWindowLong(self.winfo_id(), win32con.GWL_WNDPROC, self.oldWndProc)
            except Exception:
                pass
        try:
            self.saveUserSettings()
        except Exception:
            pass
        self.sysMonitor.stop()
        self.musicEngine.cleanup()
        if self.osdOverlay:
            self.osdOverlay.destroy()
        if self.lyricOverlay:
            self.lyricOverlay.destroy()
        super().destroy()
