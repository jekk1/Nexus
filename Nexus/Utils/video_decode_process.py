# Video decode process for multiprocessing - separate file to avoid tkinter pickling
import cv2
import numpy as np
from PIL import Image
import io
import subprocess
import shutil
import threading
import sys
import os

# Hide console window in spawned process (Windows + PyInstaller)
if sys.platform == 'win32':
    try:
        import ctypes
        kernel32 = ctypes.windll.kernel32
        user32 = ctypes.windll.user32

        # Get console window handle
        hwnd = kernel32.GetConsoleWindow()
        if hwnd:
            # Hide console window
            user32.ShowWindow(hwnd, 0)  # SW_HIDE
    except:
        pass

def detect_hardware_acceleration():
    """
    Detect available hardware acceleration for video decoding
    Returns: FFmpeg hardware decoder string or None
    """
    ffmpeg_path = shutil.which('ffmpeg')
    if not ffmpeg_path:
        print("[Video Decode] FFmpeg not found, using CPU")
        return None

    try:
        # Check FFmpeg codecs with hidden window
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startupinfo.wShowWindow = subprocess.SW_HIDE
        result = subprocess.run([ffmpeg_path, '-codecs'], capture_output=True, text=True, timeout=10, startupinfo=startupinfo, creationflags=subprocess.CREATE_NO_WINDOW)
        codecs = result.stdout

        # Check for NVIDIA CUDA (h264_cuvid, hevc_cuvid)
        if 'h264_cuvid' in codecs:
            print("[Video Decode] NVIDIA CUDA detected (FFmpeg), using h264_cuvid")
            return 'h264_cuvid'

        # Check for Intel QSV (h264_qsv, hevc_qsv)
        if 'h264_qsv' in codecs:
            print("[Video Decode] Intel QSV detected (FFmpeg), using h264_qsv")
            return 'h264_qsv'

        # Check for D3D11VA (Windows DirectX)
        if 'h264_d3d11va' in codecs:
            print("[Video Decode] D3D11VA detected (FFmpeg), using h264_d3d11va")
            return 'h264_d3d11va'

        # Check for VAAPI (Linux AMD/Intel)
        if 'h264_vaapi' in codecs:
            print("[Video Decode] VAAPI detected (FFmpeg), using h264_vaapi")
            return 'h264_vaapi'

    except Exception as e:
        print(f"[Video Decode] Hardware detection failed: {e}")

    print("[Video Decode] No hardware acceleration detected, using CPU")
    return None

def decode_video_process(cache_path, pipe_conn):
    """
    Static function for video decoding in separate process.
    Must be in separate file to avoid tkinter pickling issues on Windows.
    Uses OpenCV with optimized settings for smooth playback.
    """
    try:
        # Detect hardware acceleration
        hw_decoder = detect_hardware_acceleration()
        ffmpeg_path = shutil.which('ffmpeg')
        
        # Use OpenCV for more reliable playback
        print(f"[Video Decode] Using OpenCV (Hardware: {hw_decoder if hw_decoder else 'None'})")
        
        cap = cv2.VideoCapture(cache_path)
        if not cap.isOpened():
            pipe_conn.send(None)
            return
        
        # Optimize for smooth playback
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 3)  # Increase buffer slightly
        cap.set(cv2.CAP_PROP_FPS, 30)  # Target 30 FPS
        
        while True:
            ret, frame = cap.read()
            if not ret:
                # Loop video
                cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                continue
            
            # Convert BGR to RGB
            frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            
            # Convert to PIL Image
            image = Image.fromarray(frame)
            
            # Convert to bytes for pipe transfer (lower quality for speed)
            img_bytes = io.BytesIO()
            image.save(img_bytes, format='JPEG', quality=75, optimize=True)  # Lower quality for speed
            img_bytes.seek(0)
            
            # Send frame to main process
            try:
                pipe_conn.send(img_bytes.read())
            except:
                break
        
        cap.release()
        
    except Exception as e:
        print(f"[Video Decode Process] Error: {e}")
        pipe_conn.send(None)
