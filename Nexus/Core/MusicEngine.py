import pygame
import os
import threading
import time
import random
import math
import json
import numpy as np
import pyaudio

# Playlist metadata cache filename
_PLAYLIST_CACHE_FILE = "nexus_playlist_cache.json"


def _safePrint(msg):
    '''Print with Unicode-safe encoding - prevents cp1252 crashes'''
    try:
        print(msg)
    except UnicodeEncodeError:
        try:
            print(msg.encode('ascii', errors='replace').decode('ascii'))
        except:
            pass


# * Ambil direktori basis aplikasi
def getAppBaseDir():
    import sys
    if getattr(sys, 'frozen', False):
        baseDir = os.path.dirname(sys.executable)
        if os.path.basename(baseDir).lower() == "dist":
            baseDir = os.path.dirname(baseDir)
        return baseDir
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class BiquadFilter:
    # * Inisialisasi filter biquad digital
    def __init__(self, sampleRate=44100):
        self.sampleRate = sampleRate
        self.x1 = np.zeros(2, dtype=np.float32)
        self.x2 = np.zeros(2, dtype=np.float32)
        self.y1 = np.zeros(2, dtype=np.float32)
        self.y2 = np.zeros(2, dtype=np.float32)
        self.b0 = 1.0
        self.b1 = 0.0
        self.b2 = 0.0
        self.a1 = 0.0
        self.a2 = 0.0
        self.isBypass = True

    # * Konfigurasi filter low-shelf
    def setLowShelf(self, frequency, gainDb, q=0.707):
        if abs(gainDb) < 0.1:
            self.isBypass = True
            return
        self.isBypass = False
        w = 2 * math.pi * frequency / self.sampleRate
        a = math.pow(10, gainDb / 40.0)
        alpha = (math.sin(w) / 2.0) * math.sqrt((a + 1.0 / a) * (1.0 / q - 1.0) + 2.0)
        cosW = math.cos(w)
        b0 = a * ((a + 1) - (a - 1) * cosW + 2 * math.sqrt(a) * alpha)
        b1 = 2 * a * ((a - 1) - (a + 1) * cosW)
        b2 = a * ((a + 1) - (a - 1) * cosW - 2 * math.sqrt(a) * alpha)
        a0 = (a + 1) + (a - 1) * cosW + 2 * math.sqrt(a) * alpha
        a1 = -2 * ((a - 1) + (a + 1) * cosW)
        a2 = (a + 1) + (a - 1) * cosW - 2 * math.sqrt(a) * alpha
        self.b0 = b0 / a0
        self.b1 = b1 / a0
        self.b2 = b2 / a0
        self.a1 = a1 / a0
        self.a2 = a2 / a0

    # * Konfigurasi filter peaking EQ
    def setPeaking(self, frequency, gainDb, q=1.41):
        if abs(gainDb) < 0.1:
            self.isBypass = True
            return
        self.isBypass = False
        w = 2 * math.pi * frequency / self.sampleRate
        a = math.pow(10, gainDb / 40.0)
        alpha = math.sin(w) / (2 * q)
        cosW = math.cos(w)
        b0 = 1 + alpha * a
        b1 = -2 * cosW
        b2 = 1 - alpha * a
        a0 = 1 + alpha / a
        a1 = -2 * cosW
        a2 = 1 - alpha / a
        self.b0 = b0 / a0
        self.b1 = b1 / a0
        self.b2 = b2 / a0
        self.a1 = a1 / a0
        self.a2 = a2 / a0

    # * Konfigurasi filter high-shelf
    def setHighShelf(self, frequency, gainDb, q=0.707):
        if abs(gainDb) < 0.1:
            self.isBypass = True
            return
        self.isBypass = False
        w = 2 * math.pi * frequency / self.sampleRate
        a = math.pow(10, gainDb / 40.0)
        alpha = (math.sin(w) / 2.0) * math.sqrt((a + 1.0 / a) * (1.0 / q - 1.0) + 2.0)
        cosW = math.cos(w)
        b0 = a * ((a + 1) + (a - 1) * cosW + 2 * math.sqrt(a) * alpha)
        b1 = -2 * a * ((a - 1) + (a + 1) * cosW)
        b2 = a * ((a + 1) - (a - 1) * cosW - 2 * math.sqrt(a) * alpha)
        a0 = (a + 1) - (a - 1) * cosW + 2 * math.sqrt(a) * alpha
        a1 = 2 * ((a - 1) - (a + 1) * cosW)
        a2 = (a + 1) - (a - 1) * cosW - 2 * math.sqrt(a) * alpha
        self.b0 = b0 / a0
        self.b1 = b1 / a0
        self.b2 = b2 / a0
        self.a1 = a1 / a0
        self.a2 = a2 / a0

    # * Proses array sample stereo dengan NumPy feedforward vectorization
    def processArray(self, samples):
        if self.isBypass:
            return samples
        out = np.empty_like(samples)
        for ch in range(samples.shape[1]):
            x = samples[:, ch]
            x_ext = np.concatenate(([self.x2[ch], self.x1[ch]], x))
            v = self.b0 * x_ext[2:] + self.b1 * x_ext[1:-1] + self.b2 * x_ext[:-2]
            
            self.x2[ch] = x[-2] if len(x) >= 2 else self.x1[ch]
            self.x1[ch] = x[-1] if len(x) >= 1 else self.x1[ch]

            y = np.empty_like(x)
            y1_val = self.y1[ch]
            y2_val = self.y2[ch]
            a1_val = self.a1
            a2_val = self.a2

            for i in range(len(v)):
                yi = v[i] - a1_val * y1_val - a2_val * y2_val
                y2_val = y1_val
                y1_val = yi
                y[i] = yi

            self.y2[ch] = y2_val
            self.y1[ch] = y1_val
            out[:, ch] = y
        return out

    # * Reset filter buffer
    def reset(self):
        self.x1.fill(0.0)
        self.x2.fill(0.0)
        self.y1.fill(0.0)
        self.y2.fill(0.0)


class SpatialProcessor:
    # * Processor untuk spatial 3D audio (stereo widening + virtual surround)
    def __init__(self, sampleRate=44100):
        self.sampleRate = sampleRate
        self.enabled = False
        self.width = 0.5  # 0.0 - 1.0 (increased for more noticeable effect)
        self.surround = 0.4  # 0.0 - 1.0 (increased for more noticeable effect)
        self.crossfeed = 0.3  # 0.0 - 1.0 (increased for more noticeable effect)
        
        # Delay buffer untuk virtual surround
        self.delaySize = int(sampleRate * 0.01)  # 10ms delay (increased for more effect)
        self.delayBufferL = np.zeros(self.delaySize, dtype=np.float32)
        self.delayBufferR = np.zeros(self.delaySize, dtype=np.float32)
        self.delayPos = 0
        
    # * Enable/disable spatial processing
    def setEnabled(self, enabled):
        self.enabled = enabled
        if not enabled:
            self.reset()
    
    # * Set parameter spatial
    def setParameters(self, width=0.5, surround=0.3, crossfeed=0.2):
        self.width = max(0.0, min(1.0, width))
        self.surround = max(0.0, min(1.0, surround))
        self.crossfeed = max(0.0, min(1.0, crossfeed))
    
    # * Proses array audio dengan spatial effect
    def processArray(self, samples):
        if not self.enabled or samples.ndim != 2 or samples.shape[1] != 2:
            return samples
        
        left = samples[:, 0].copy()
        right = samples[:, 1].copy()
        
        # Crossfeed (blend L/R untuk headphone)
        if self.crossfeed > 0:
            cf = self.crossfeed
            left_cf = left * (1.0 - cf) + right * cf
            right_cf = right * (1.0 - cf) + left * cf
            left = left_cf
            right = right_cf
        
        # Stereo widening (phase shift)
        if self.width > 0:
            w = self.width * 0.5
            mid = (left + right) * 0.5
            side = (left - right) * 0.5
            side = side * (1.0 + w * 2.0)
            left = mid + side
            right = mid - side
        
        # Virtual surround dengan delay (safe loop version)
        if self.surround > 0:
            s = self.surround
            for i in range(len(left)):
                delayedL = self.delayBufferL[self.delayPos]
                delayedR = self.delayBufferR[self.delayPos]
                
                left[i] = left[i] * (1.0 - s) + delayedR * s
                right[i] = right[i] * (1.0 - s) + delayedL * s
                
                self.delayBufferL[self.delayPos] = left[i]
                self.delayBufferR[self.delayPos] = right[i]
                self.delayPos = (self.delayPos + 1) % self.delaySize
        
        # NaN/Inf protection
        if np.isnan(left).any() or np.isinf(left).any():
            left = samples[:, 0].copy()
        if np.isnan(right).any() or np.isinf(right).any():
            right = samples[:, 1].copy()
        
        # Clip ke range valid
        left = np.clip(left, -1.0, 1.0)
        right = np.clip(right, -1.0, 1.0)
        
        output = np.empty_like(samples)
        output[:, 0] = left
        output[:, 1] = right
        
        return output
    
    # * Reset delay buffer
    def reset(self):
        self.delayBufferL.fill(0.0)
        self.delayBufferR.fill(0.0)
        self.delayPos = 0


class HarmonicExciter:
    # * Add harmonics untuk fake detail (compensate compression)
    def __init__(self, sampleRate=44100):
        self.sampleRate = sampleRate
        self.enabled = False
        self.amount = 0.5  # 0.0 - 1.0 (increased default)
        self.highFreq = 5000  # Hz threshold
        
    def setEnabled(self, enabled):
        self.enabled = enabled
        
    def setParameters(self, amount=0.3, highFreq=5000):
        self.amount = max(0.0, min(1.0, amount))
        self.highFreq = max(1000, min(20000, highFreq))
        
    def processArray(self, samples):
        if not self.enabled or samples.ndim != 2 or samples.shape[1] != 2:
            return samples
        
        # Enhanced harmonic exciter using soft clipping + high-pass
        output = samples.copy()
        if self.amount > 0:
            # Add 2nd harmonic (squaring) - more aggressive
            harmonic = output * output * 0.8
            # Add 3rd harmonic (cubic) for more presence
            harmonic3 = output * output * output * 0.3
            
            # High-pass filter simulation (simple differentiation)
            harmonic_diff = np.diff(harmonic, axis=0, prepend=harmonic[:1])
            
            # Blend harmonics
            harmonic_total = harmonic * 0.6 + harmonic3 * 0.4 + harmonic_diff * 0.2
            harmonic_total = np.clip(harmonic_total, -1.0, 1.0)
            
            # Blend with original - more blend for noticeable effect
            output = output * (1.0 - self.amount * 0.5) + harmonic_total * self.amount * 0.8
            
        return np.clip(output, -1.0, 1.0)


class DynamicRangeExpander:
    # * Restore compressed dynamic range
    def __init__(self, sampleRate=44100):
        self.sampleRate = sampleRate
        self.enabled = False
        self.ratio = 2.0  # Expansion ratio
        self.threshold = -30.0  # dB (lowered to prevent mute)
        self.attack = 0.01  # seconds
        self.release = 0.1  # seconds
        self.gain = 1.0
        
    def setEnabled(self, enabled):
        self.enabled = enabled
        if not enabled:
            self.gain = 1.0
            
    def setParameters(self, ratio=2.0, threshold=-30.0, attack=0.01, release=0.1):
        self.ratio = max(1.0, min(10.0, ratio))
        self.threshold = max(-60.0, min(0.0, threshold))
        self.attack = max(0.001, min(0.1, attack))
        self.release = max(0.01, min(1.0, release))
        
    def processArray(self, samples):
        if not self.enabled or samples.ndim != 2:
            return samples
            
        output = samples.copy()
        
        # Calculate RMS
        rms = np.sqrt(np.mean(output ** 2, axis=1, keepdims=True)) + 1e-10
        rms_db = 20 * np.log10(rms)
        
        # Expansion calculation - only expand very quiet signals
        if rms_db < self.threshold:
            # Expand quiet signals (less aggressive)
            expansion = (self.threshold - rms_db) * (self.ratio - 1.0) * 0.3  # Reduced factor
            target_gain = 10 ** (expansion / 20.0)
            # Limit gain to prevent mute
            target_gain = min(target_gain, 2.0)
        else:
            target_gain = 1.0
            
        # Smooth gain transition
        alpha = 0.05  # Faster smoothing
        self.gain = self.gain * (1 - alpha) + target_gain * alpha
        
        output = output * self.gain
        return np.clip(output, -1.0, 1.0)


class SubBassSynthesizer:
    # * Generate low frequencies untuk deep bass
    def __init__(self, sampleRate=44100):
        self.sampleRate = sampleRate
        self.enabled = False
        self.amount = 0.4  # 0.0 - 1.0
        self.freq = 50  # Hz target frequency
        self.phase = 0.0
        
    def setEnabled(self, enabled):
        self.enabled = enabled
        
    def setParameters(self, amount=0.4, freq=50):
        self.amount = max(0.0, min(1.0, amount))
        self.freq = max(20, min(100, freq))
        
    def processArray(self, samples):
        if not self.enabled or samples.ndim != 2 or samples.shape[1] != 2:
            return samples
            
        output = samples.copy()
        
        if self.amount > 0:
            # Extract low frequencies using simple LPF
            mono = np.mean(output, axis=1)
            
            # Generate sub-bass based on envelope
            envelope = np.abs(mono)
            
            # Generate sine wave at target frequency
            t = np.arange(len(mono)) / self.sampleRate
            sub_bass = np.sin(2 * np.pi * self.freq * t + self.phase) * envelope
            
            # Update phase for continuity
            self.phase += 2 * np.pi * self.freq * len(mono) / self.sampleRate
            self.phase %= 2 * np.pi
            
            # Add to both channels
            sub_bass_stereo = np.column_stack([sub_bass, sub_bass])
            output = output + sub_bass_stereo * self.amount * 0.5
            
        return np.clip(output, -1.0, 1.0)


class MultibandCompressor:
    # * Compress dynamic range per frequency band
    def __init__(self, sampleRate=44100):
        self.sampleRate = sampleRate
        self.enabled = False
        # 4 bands: Low, Mid-Low, Mid-High, High
        self.crossoverFreqs = [150, 1000, 5000]  # Hz
        self.thresholds = [-20.0, -18.0, -16.0, -14.0]  # dB
        self.ratios = [3.0, 2.5, 2.0, 1.5]
        self.gains = [1.0, 1.0, 1.0, 1.0]
        
    def setEnabled(self, enabled):
        self.enabled = enabled
        if not enabled:
            self.gains = [1.0, 1.0, 1.0, 1.0]
            
    def setParameters(self, thresholds=None, ratios=None):
        if thresholds:
            self.thresholds = thresholds
        if ratios:
            self.ratios = ratios
            
    def processArray(self, samples):
        if not self.enabled or samples.ndim != 2 or samples.shape[1] != 2:
            return samples
            
        output = samples.copy()
        mono = np.mean(output, axis=1)
        
        # Simple band splitting using spectral approximation
        # (Full implementation would use crossover filters)
        bands = []
        prev_cutoff = 0
        
        for i, cutoff in enumerate(self.crossoverFreqs + [self.sampleRate // 2]):
            # Simple spectral band approximation
            if i == 0:
                band = output.copy()  # Low band
            else:
                # Higher bands (simplified)
                band = output * 0.5
                
            bands.append(band)
            
        # Compress each band
        for i, band in enumerate(bands):
            rms = np.sqrt(np.mean(band ** 2)) + 1e-10
            rms_db = 20 * np.log10(rms)
            
            if rms_db > self.thresholds[i]:
                gain_reduction = (rms_db - self.thresholds[i]) / self.ratios[i]
                target_gain = 10 ** (-gain_reduction / 20.0)
            else:
                target_gain = 1.0
                
            # Smooth gain
            alpha = 0.05
            self.gains[i] = self.gains[i] * (1 - alpha) + target_gain * alpha
            bands[i] = bands[i] * self.gains[i]
            
        # Mix bands (simplified - just use last band for now)
        output = bands[-1]
        return np.clip(output, -1.0, 1.0)


class EqualizerEngine:
    # * Kelola 10 band filter EQ
    def __init__(self, sampleRate=44100):
        self.sampleRate = sampleRate
        self.bandFrequencies = [31, 62, 125, 250, 500, 1000, 2000, 4000, 8000, 16000]
        self.bandGains = [0.0] * 10
        self.filters = [BiquadFilter(sampleRate) for _ in range(10)]
        self.updateFilters()

    # * Set gain band spesifik
    def setBandGain(self, bandIdx, gainDb):
        if 0 <= bandIdx < 10:
            self.bandGains[bandIdx] = gainDb
            self.updateFilters()

    # * Set gain semua band
    def setAllGains(self, gains):
        if len(gains) == 10:
            self.bandGains = list(gains)
            self.updateFilters()

    # * Update filter koefisien
    def updateFilters(self):
        self.filters[0].setLowShelf(self.bandFrequencies[0], self.bandGains[0])
        for i in range(1, 9):
            self.filters[i].setPeaking(self.bandFrequencies[i], self.bandGains[i])
        self.filters[9].setHighShelf(self.bandFrequencies[9], self.bandGains[9])

    # * Proses array audio
    def processArray(self, samples):
        output = samples.copy()
        for f in self.filters:
            output = f.processArray(output)
        return output

    # * Reset semua filter
    def reset(self):
        for f in self.filters:
            f.reset()

    # * Dapatkan gains saat ini
    def getGains(self):
        return list(self.bandGains)


class VocalRemover:
    # * Vocal remover/isolator using enhanced Mid-Side + correlation analysis + pitch detection
    # * Real-time, no external dependencies beyond numpy
    def __init__(self, sampleRate=44100):
        self.sampleRate = sampleRate
        self.enabled = False
        self.mode = 'remove'  # 'remove' or 'isolate'
        self.attenuation = 0.75  # 0.0 to 1.0 (0% to 100% attenuation)
        # Smooth normalization state (attack/release)
        self._smoothGain = 1.0
        # Attack/release time constants (in seconds, converted to samples)
        self._attackAlpha = 0.2   # Fast attack
        self._releaseAlpha = 0.05  # Moderate release (faster recovery for instrument presence)
        # Pitch detection state (disabled by default for performance)
        self._vocalPitchRange = (85, 1100)  # Typical vocal range in Hz (male to female)
        self._lastPitch = 0.0
        self._pitchHistory = []  # Track pitch for smoothing
        self._pitchDetectionEnabled = False  # Disabled by default to avoid performance issues
        self._pitchUpdateCounter = 0  # Counter for throttling pitch detection
        self._pitchUpdateInterval = 10  # Update pitch every 10 chunks
        # Frequency preservation for bass/instruments
        self._bassFreqCutoff = 150  # Hz - preserve bass below this frequency
        self._preserveBass = True  # Enable bass preservation
    
    def setEnabled(self, enabled):
        self.enabled = enabled
    
    def setMode(self, mode):
        self.mode = mode
    
    def setAttenuation(self, value):
        # value: 0.0 to 1.0 (0% to 100% attenuation)
        self.attenuation = max(0.0, min(1.0, value))
    
    def _detectPitch(self, signal):
        """
        Simple pitch detection using autocorrelation.
        Returns pitch in Hz, or 0 if no clear pitch detected.
        """
        if len(signal) < 256:
            return 0.0
        
        # Autocorrelation
        autocorr = np.correlate(signal, signal, mode='full')
        autocorr = autocorr[len(autocorr)//2:]
        
        # Find first peak after the initial drop
        if len(autocorr) < 2:
            return 0.0
        
        # Find the first minimum after the peak at lag 0
        min_idx = np.argmin(autocorr[1:len(autocorr)//4]) + 1
        
        # Find the first peak after the minimum
        if min_idx >= len(autocorr) - 1:
            return 0.0
        
        peak_idx = np.argmax(autocorr[min_idx:min_idx + len(autocorr)//4]) + min_idx
        
        if peak_idx == 0 or autocorr[peak_idx] < 0.3 * autocorr[0]:
            return 0.0
        
        # Convert lag to frequency
        pitch_hz = self.sampleRate / peak_idx
        
        # Check if pitch is in vocal range
        if self._vocalPitchRange[0] <= pitch_hz <= self._vocalPitchRange[1]:
            return pitch_hz
        
        return 0.0
    
    def _smoothPitch(self, pitch):
        """Smooth pitch values to reduce jitter"""
        self._pitchHistory.append(pitch)
        if len(self._pitchHistory) > 5:
            self._pitchHistory.pop(0)
        
        # Return median of recent pitches
        if len(self._pitchHistory) >= 3:
            return np.median(self._pitchHistory)
        return pitch
    
    def _preserveBassFrequencies(self, signal, original_signal):
        """
        Preserve bass frequencies from original signal to prevent drowning.
        Simple high-pass filter to keep bass content.
        """
        if not self._preserveBass:
            return signal
        
        # Simple bass preservation: blend original bass back into processed signal
        # This is a simplified approach - in production, use proper filtering
        # For now, we'll preserve the low-frequency content by blending
        
        # Calculate bass preservation factor based on frequency
        # Lower frequencies = more preservation
        bass_preserve = 0.3  # Preserve 30% of original bass content
        
        # Simple blend: preserve bass from original
        # In a real implementation, use FFT or proper filtering
        return signal * (1.0 - bass_preserve) + original_signal * bass_preserve
    
    def processArray(self, samples):
        """
        Enhanced vocal processing using:
        1. Mid-Side decomposition
        2. Channel correlation analysis for cleaner center extraction
        3. Pitch detection for vocal frequency targeting
        4. Bass/instrument preservation to prevent drowning
        5. Smooth attack/release normalization
        """
        if not self.enabled or samples.ndim != 2 or samples.shape[1] != 2:
            return samples
        
        left = samples[:, 0].astype(np.float32, copy=False)
        right = samples[:, 1].astype(np.float32, copy=False)
        
        # Store original for bass preservation
        left_orig = left.copy()
        right_orig = right.copy()
        
        # === Mid-Side Decomposition ===
        mid = (left + right) * 0.5   # Center: vocals, bass, kick, centered instruments
        side = (left - right) * 0.5  # Sides: panned instruments, ambiance
        
        # === Pitch Detection for Vocal Targeting ===
        # Detect pitch in mid channel to identify vocal presence
        # Throttled to every N chunks to reduce CPU overhead
        pitch = 0.0
        if self._pitchDetectionEnabled:
            self._pitchUpdateCounter += 1
            if self._pitchUpdateCounter >= self._pitchUpdateInterval:
                pitch = self._detectPitch(mid)
                smoothed_pitch = self._smoothPitch(pitch)
                self._lastPitch = smoothed_pitch
                self._pitchUpdateCounter = 0
            else:
                smoothed_pitch = self._lastPitch
        else:
            smoothed_pitch = 0.0
        
        # Calculate vocal confidence based on pitch detection
        # If pitch is detected in vocal range, increase confidence
        vocal_confidence = 0.5  # Base confidence (no pitch detection)
        if self._pitchDetectionEnabled and smoothed_pitch > 0:
            # Pitch detected in vocal range - boost confidence
            vocal_confidence = 0.8
            # Adjust based on pitch strength (higher pitch = more likely female vocal)
            if smoothed_pitch > 200:  # Female vocal range
                vocal_confidence = 0.9
        
        # === Channel Correlation Analysis ===
        # Calculate correlation between L and R to estimate how much
        # of the mid signal is TRUE center content vs uncorrelated noise.
        # High correlation = centered/coherent (vocals!).
        # Low correlation = wide stereo or phasey elements.
        epsilon = 1e-10
        dot = np.sum(left * right)
        l2_l = np.sqrt(np.sum(left * left)) + epsilon
        l2_r = np.sqrt(np.sum(right * right)) + epsilon
        correlation = dot / (l2_l * l2_r)  # -1 to 1
        
        # Weight: how 'clean' is the center extraction?
        # Higher corr → more confident center = better extraction
        # Lower corr → mid is just uncorrelated mix = worse extraction
        center_confidence = max(0.15, min(1.0, (correlation + 1.0) * 0.5))
        
        # Combine pitch and correlation confidence
        combined_confidence = (center_confidence * 0.6) + (vocal_confidence * 0.4)
        
        intensity = self.attenuation
        
        if self.mode == 'remove':
            # === KARAOKE MODE (Remove Vocals) ===
            # Attenuate mid channel (contains vocals + centered instruments)
            # Keep some mid to preserve bass/kick
            # Use combined confidence to adjust attenuation strength
            mid_keep = max(0.10, 1.0 - intensity * 0.85 * combined_confidence)
            mid_atten = mid * mid_keep
            
            # Boost side to compensate for lost width, but less when
            # correlation is low (already lots of side content)
            # Reduced boost to prevent phasey/artifacts
            side_boost = 1.15 + intensity * 0.5 * center_confidence
            side_boosted = side * side_boost
            
            left_out = mid_atten + side_boosted
            right_out = mid_atten - side_boosted
            
            # Preserve bass frequencies to prevent drowning
            left_out = self._preserveBassFrequencies(left_out, left_orig)
            right_out = self._preserveBassFrequencies(right_out, right_orig)
            
        else:  # isolate mode
            # === VOCAL ISOLATION MODE ===
            # Adaptive processing based on channel correlation and pitch.
            # High correlation + pitch = clean center, so boost mid confidently.
            # Low correlation = messy center, so be more conservative.
            
            # Base mid boost ramps with intensity + combined confidence
            mid_boost = 1.0 + intensity * 0.8 * combined_confidence
            mid_isolated = mid * mid_boost
            
            # Side attenuation: stronger when confidence is higher
            # (more confident that desired content is in center)
            # Keep at least 15% of side content to maintain instrument presence
            side_atten = max(0.15, 0.55 - intensity * 0.30 * combined_confidence)
            side_filtered = side * side_atten
            
            left_out = mid_isolated + side_filtered
            right_out = mid_isolated - side_filtered
            
            # In isolate mode, preserve some bass/instrument content
            # to prevent the vocal from sounding too thin
            left_out = self._preserveBassFrequencies(left_out, left_orig)
            right_out = self._preserveBassFrequencies(right_out, right_orig)
        
        # === Smooth Normalization (Attack/Release) ===
        # Prevents pumping artifacts from sudden gain changes
        peak = max(np.max(np.abs(left_out)), np.max(np.abs(right_out))) + epsilon
        target_gain = 0.90 / max(peak, 0.90)
        
        # Attack (gain going DOWN = signal getting louder): fast response
        # Release (gain going UP = signal getting quieter): smooth but not too slow
        if target_gain < self._smoothGain:
            alpha = self._attackAlpha   # Fast attack to catch peaks
        else:
            alpha = self._releaseAlpha  # Let instruments breathe sooner
        
        self._smoothGain = self._smoothGain * (1.0 - alpha) + target_gain * alpha
        
        left_out *= self._smoothGain
        right_out *= self._smoothGain
        
        output = np.column_stack((left_out, right_out))
        return output.astype(np.float32)


class MusicEngine:
    """Engine musik lokal dengan DSP EQ real-time via pyaudio + pygame decode"""

    def __init__(self):
        pygame.mixer.init(frequency=44100, size=-16, channels=2, buffer=512)

        self.playlist = []
        self.currentIndex = -1
        self.isPlaying = False
        self.isPaused = False
        self.volume = 0.7
        self.currentDuration = 0
        self.lyrics = []
        self.onTrackChange = None
        self.onTrackEnd = None
        self.playbackMode = "Normal"
        self.favChanceBoost = False
        self.spatial3D = False
        self._spatialActive = False
        self.eqBandValues = [0.0] * 10
        self.eqBassVal = 0.0
        self.sampleRate = 44100  # Default sample rate
        self.targetSampleRate = 44100  # Target sample rate (upsampling)
        self.outputDeviceIndex = None  # Output device index (None = default)

        self.history = []
        self.forwardHistory = []
        self.isGoingBack = False
        self.isGoingForward = False
        self.crossfadeDuration = 5.0  # Spotify-style crossfade (5 seconds)
        self._crossfading = False
        
        # Time-based position tracking for smooth timer
        self._playbackStartTime = 0  # When playback started (for time-based position)
        self._seekOffset = 0  # Offset from seek operations
        self._translationCache = {}
        self.playHistory = []
        self.lastPlayedSong = None  # Track the last played song
        
        # Cover art cache to reduce repeated extraction (LRU with max 20 entries)
        self._coverArtCache = {}
        self._coverArtCacheMaxSize = 20
        
        self.vocalRemover = VocalRemover(sampleRate=self.targetSampleRate)
        self.vocalRemoverEnabled = False
        self.wrappedBonusMinutes = 0
        self._playHistorySaveCounter = 0
        self._bluetoothMonitorThread = None
        self._bluetoothMonitoring = False
        self._playLock = threading.Lock()

        # DSP + pyaudio
        self.equalizerEngine = EqualizerEngine(sampleRate=self.targetSampleRate)
        self.spatialProcessor = SpatialProcessor(sampleRate=self.targetSampleRate)
        self.harmonicExciter = HarmonicExciter(sampleRate=self.targetSampleRate)
        self.dynamicRangeExpander = DynamicRangeExpander(sampleRate=self.targetSampleRate)
        self.subBassSynthesizer = SubBassSynthesizer(sampleRate=self.targetSampleRate)
        self.multibandCompressor = MultibandCompressor(sampleRate=self.targetSampleRate)

        # State playback
        self._currentPcm = None
        self._pcmPos = 0
        self._pcmLock = threading.Lock()
        self._stopEvent = threading.Event()
        
        # Gapless playback
        self._nextPcm = None
        self._gaplessEnabled = True

        # Pyaudio persistent stream
        self._pa = pyaudio.PyAudio()
        
        # List all available devices for debugging
        print("[Audio] Available output devices:")
        for i in range(self._pa.get_device_count()):
            try:
                info = self._pa.get_device_info_by_index(i)
                if info['maxOutputChannels'] > 0:
                    print(f"  [{i}] {info['name']}")
            except Exception as e:
                print(f"  Error getting device {i}: {e}")
        
        # Detect current output device
        try:
            default_device = self._pa.get_default_output_device_info()
            device_name = default_device.get('name', '').lower()
            device_index = default_device.get('index', None)
            print(f"[Audio] Default output device: [{device_index}] {device_name}")
            self._isBluetoothOutput = 'bluetooth' in device_name or 'tws' in device_name or 'airpods' in device_name or 'wireless' in device_name
            print(f"[Audio] Is Bluetooth/TWS: {self._isBluetoothOutput}")
        except Exception as e:
            print(f"[Audio] Failed to detect output device: {e}")
            self._isBluetoothOutput = False
            device_index = None
        
        # Open stream dengan default device (None = serahin ke PortAudio/Windows)
        stream_opened = False
        last_error = None
        for device_idx in [None]:
            try:
                print("[Audio] Opening stream with default device (None)")
                self._stream = self._pa.open(
                    format=pyaudio.paInt16,
                    channels=2,
                    rate=self.targetSampleRate,
                    output=True,
                    output_device_index=device_idx,
                    frames_per_buffer=262144,
                    stream_callback=self._audioCallback,
                    start=False
                )
                stream_opened = True
                print("[Audio] Stream opened successfully!")
                break
            except Exception as e:
                last_error = e
                print(f"[Audio] Failed: {e}")
        
        if not stream_opened:
            print(f"[Audio] ERROR: Could not open audio stream! {last_error}")
            raise Exception(f"Failed to open audio stream: {last_error}")
        
        self._stream.start_stream()
        self.amplitude = 0.0

        # Diagnostic
        self._cbCalledCount = 0
        self._cbSilenceCount = 0
        print(f"[Audio] Volume: {self.volume}")  # Cek apakah volume 0

        # Monitor thread
        self._monitoring = False
        self._monitorThread = None

    def getOutputDeviceName(self):
        """Get current output device name"""
        try:
            default_device = self._pa.get_default_output_device_info()
            return default_device.get('name', 'Unknown')
        except Exception:
            return 'Unknown'

    def isBluetoothOutput(self):
        """Check if current output is Bluetooth/TWS"""
        return getattr(self, '_isBluetoothOutput', False)

    # * Callback audio stream dari PyAudio (dengan diagnostic logging)
    def _audioCallback(self, in_data, frame_count, time_info, status):
        try:
            with self._pcmLock:
                if self._currentPcm is None or self._stopEvent.is_set() or self.isPaused:
                    out = np.zeros((frame_count, 2), dtype=np.int16)
                    self._cbSilenceCount += 1
                    if self._cbSilenceCount <= 3:
                        print(f"[Audio CB] SILENCE (pcm={self._currentPcm is None}, stop={self._stopEvent.is_set()}, paused={self.isPaused}) frame_count={frame_count}")
                    return (out.tobytes(), pyaudio.paContinue)

                start = self._pcmPos
                end = start + frame_count
                chunk_raw = self._currentPcm[start:end]
                self._pcmPos = end
                self._cbCalledCount += 1

                # Gapless: pre-load next track when near end (crossfade)
                if self._gaplessEnabled and self._nextPcm is None:
                    remaining = len(self._currentPcm) - self._pcmPos
                    crossfadeSamples = int(self.crossfadeDuration * self.targetSampleRate)
                    if remaining < crossfadeSamples:  # Start crossfade early
                        # Don't preload in repeat mode - we want to restart the same song
                        if self.playbackMode != "Repeat Song":
                            nextIdx = self._getNextIndex()
                            if nextIdx >= 0 and nextIdx < len(self.playlist):
                                nextTrack = self.playlist[nextIdx]
                                nextPcm, _ = self._decodeToPcmFloat(nextTrack["path"])
                                if nextPcm is not None:
                                    self._nextPcm = nextPcm

                if len(chunk_raw) < frame_count:
                    # Track ended - trigger next track via monitor
                    if not getattr(self, "_trackEndedTriggered", False):
                        self._trackEndedTriggered = True
                    # Crossfade: mix current and next track
                    if self._gaplessEnabled and self._nextPcm is not None and self.playbackMode != "Repeat Song":
                        needed = frame_count - len(chunk_raw)
                        available = min(needed, len(self._nextPcm))
                        if available > 0:
                            nextChunk = self._nextPcm[:available]
                            # Calculate crossfade envelope
                            remainingCurrent = len(chunk_raw)
                            crossfadeSamples = int(self.crossfadeDuration * self.targetSampleRate)
                            
                            # Create fade out for current track
                            fadeOut = np.linspace(1.0, 0.0, remainingCurrent)
                            chunk_raw = chunk_raw * fadeOut[:, np.newaxis]
                            
                            # Create fade in for next track
                            fadeIn = np.linspace(0.0, 1.0, available)
                            nextChunk = nextChunk * fadeIn[:, np.newaxis]
                            
                            # Mix both tracks
                            chunk_raw = np.vstack([chunk_raw, nextChunk]) if len(chunk_raw) > 0 else nextChunk
                            self._nextPcm = self._nextPcm[available:]
                            # Trigger next track change via flag (only once)
                            if not getattr(self, "_gaplessTriggered", False):
                                self._gaplessTriggered = True
                    else:
                        pad = np.zeros((frame_count - len(chunk_raw), 2), dtype=np.float32)
                        chunk_raw = np.vstack([chunk_raw, pad]) if len(chunk_raw) > 0 else pad
                        self._currentPcm = None
                        self._pcmPos = 0
                        self._gaplessTriggered = False

            if self._cbCalledCount <= 3:
                print(f"[Audio CB] frame_count={frame_count}, chunk_raw.shape={chunk_raw.shape}, chunk_raw.max={chunk_raw.max():.4f}, chunk_raw.min={chunk_raw.min():.4f}")
                print(f"[Audio CB] isPlaying={self.isPlaying}, isPaused={self.isPaused}, volume={self.volume:.2f}, pcmPos={self._pcmPos}/{len(self._currentPcm) if self._currentPcm is not None else 0}")

            # EQ filtering
            gains = self.equalizerEngine.getGains()
            if gains is not None and len(gains) > 0 and any(abs(g) > 0.1 for g in gains):
                chunk_proc = self.equalizerEngine.processArray(chunk_raw)
                # NaN/Inf protection
                if np.isnan(chunk_proc).any() or np.isinf(chunk_proc).any():
                    chunk_proc = chunk_raw.copy()
                    self.equalizerEngine.reset()
                maxGain = max(gains)
                if maxGain > 0:
                    preamp = 10 ** (-maxGain * 0.75 / 20.0)
                    chunk_proc = chunk_proc * preamp
            else:
                chunk_proc = chunk_raw.copy()

            # Real-time sample rate conversion (pitch-preserving)
            if self.targetSampleRate != 44100:
                chunk_proc = self._resampleChunk(chunk_proc, 44100, self.targetSampleRate)

            # Spatial 3D processing
            if self.spatial3D:
                chunk_proc = self.spatialProcessor.processArray(chunk_proc)
                # NaN/Inf protection
                if np.isnan(chunk_proc).any() or np.isinf(chunk_proc).any():
                    chunk_proc = chunk_raw.copy()
                    self.spatialProcessor.reset()

            # Harmonic Exciter (add detail)
            if self.harmonicExciter.enabled:
                chunk_proc = self.harmonicExciter.processArray(chunk_proc)
                # NaN/Inf protection
                if np.isnan(chunk_proc).any() or np.isinf(chunk_proc).any():
                    chunk_proc = chunk_raw.copy()

            # Dynamic Range Expander (restore dynamics)
            if self.dynamicRangeExpander.enabled:
                chunk_proc = self.dynamicRangeExpander.processArray(chunk_proc)
                # NaN/Inf protection
                if np.isnan(chunk_proc).any() or np.isinf(chunk_proc).any():
                    chunk_proc = chunk_raw.copy()

            # Sub-bass Synthesis (add deep bass)
            if self.subBassSynthesizer.enabled:
                chunk_proc = self.subBassSynthesizer.processArray(chunk_proc)
                # NaN/Inf protection
                if np.isnan(chunk_proc).any() or np.isinf(chunk_proc).any():
                    chunk_proc = chunk_raw.copy()

            # Multiband Compressor (control dynamics per band)
            if self.multibandCompressor.enabled:
                chunk_proc = self.multibandCompressor.processArray(chunk_proc)
                # NaN/Inf protection
                if np.isnan(chunk_proc).any() or np.isinf(chunk_proc).any():
                    chunk_proc = chunk_raw.copy()

            # Vocal Remover (phase cancellation)
            if self.vocalRemoverEnabled:
                chunk_proc = self.vocalRemover.processArray(chunk_proc)
                # NaN/Inf protection
                if np.isnan(chunk_proc).any() or np.isinf(chunk_proc).any():
                    chunk_proc = chunk_raw.copy()

            chunk_proc = chunk_proc * self.volume

            # Compute amplitude for visualization
            rms = np.sqrt(np.mean(chunk_proc ** 2))
            self.amplitude = rms

            # Soft clipping
            absVal = np.abs(chunk_proc)
            mask = absVal > 0.95
            if np.any(mask):
                chunk_proc[mask] = np.sign(chunk_proc[mask]) * (0.95 + 0.05 * np.tanh((absVal[mask] - 0.95) / 0.05))

            # Final NaN/Inf protection
            if np.isnan(chunk_proc).any() or np.isinf(chunk_proc).any():
                chunk_proc = np.clip(chunk_proc, -1.0, 1.0)

            out = np.clip(chunk_proc * 32767.0, -32768, 32767).astype(np.int16)
            return (out.tobytes(), pyaudio.paContinue)
        except Exception as e:
            # Error recovery - return silence and log
            print(f"Audio callback error: {e}")
            out = np.zeros((frame_count, 2), dtype=np.int16)
            return (out.tobytes(), pyaudio.paContinue)

    # * Get next track index untuk gapless playback
    def _getNextIndex(self):
        if not self.playlist:
            return -1
        
        if self.playbackMode == "Repeat Song":
            return self.currentIndex
        
        if self.playbackMode == "End After Current":
            return -1
        
        # Calculate next index based on current mode
        if self.favChanceBoost:
            weights = [4.0 if t.get("favorite", False) else 1.0 for t in self.playlist]
            nextIdx = random.choices(list(range(len(self.playlist))), weights=weights, k=1)[0]
            return nextIdx
        else:
            return (self.currentIndex + 1) % len(self.playlist)

    # * Enable/disable gapless playback
    def setGaplessEnabled(self, enabled):
        self._gaplessEnabled = enabled

    # * Set target sample rate (with proper pitch-preserving conversion)
    def setTargetSampleRate(self, rate):
        validRates = [44100, 48000, 96000, 192000]
        if rate not in validRates:
            return False
        
        # Stop current stream
        wasPlaying = self.isPlaying
        self._stream.stop_stream()
        self._stream.close()
        
        # Update sample rate
        self.targetSampleRate = rate
        
        # Re-initialize DSP engines dengan new sample rate
        self.equalizerEngine = EqualizerEngine(sampleRate=rate)
        self.spatialProcessor = SpatialProcessor(sampleRate=rate)
        self.harmonicExciter = HarmonicExciter(sampleRate=rate)
        self.dynamicRangeExpander = DynamicRangeExpander(sampleRate=rate)
        self.subBassSynthesizer = SubBassSynthesizer(sampleRate=rate)
        self.multibandCompressor = MultibandCompressor(sampleRate=rate)
        
        # Re-open stream dengan new sample rate
        try:
            self._stream = self._pa.open(
                format=pyaudio.paInt16,
                channels=2,
                rate=rate,
                output=True,
                output_device_index=self.outputDeviceIndex,
                frames_per_buffer=4096,
                stream_callback=self._audioCallback,
                start=False
            )
            self._stream.start_stream()
            
            # Resume playback if was playing
            if wasPlaying and self._currentPcm is not None:
                self.isPlaying = True
                self._startMonitor()
                
            return True
        except Exception as e:
            print(f"Failed to change sample rate: {e}")
            # Fallback to 44100
            self.targetSampleRate = 44100
            self._stream = self._pa.open(
                format=pyaudio.paInt16,
                channels=2,
                rate=44100,
                output=True,
                frames_per_buffer=4096,
                stream_callback=self._audioCallback,
                start=False
            )
            self._stream.start_stream()
            return False

    # * Get available output devices
    def getOutputDevices(self):
        devices = []
        for i in range(self._pa.get_device_count()):
            info = self._pa.get_device_info_by_index(i)
            if info['maxOutputChannels'] > 0:
                devices.append({
                    'index': i,
                    'name': info['name'],
                    'channels': info['maxOutputChannels']
                })
        return devices

    # * Set output device
    def setOutputDevice(self, deviceIndex):
        if deviceIndex is None:
            self.outputDeviceIndex = None
            return True
        
        devices = self.getOutputDevices()
        validIndices = [d['index'] for d in devices]
        
        if deviceIndex in validIndices:
            self.outputDeviceIndex = deviceIndex
            # Re-open stream dengan new device
            self._stream.stop_stream()
            self._stream.close()
            self._stream = self._pa.open(
                format=pyaudio.paInt16,
                channels=2,
                rate=self.targetSampleRate,
                output=True,
                output_device_index=deviceIndex,
                frames_per_buffer=4096,
                stream_callback=self._audioCallback,
                start=False
            )
            self._stream.start_stream()
            return True
        return False
    def loadFolder(self, folderPath):
        extensions = ('.mp3', '.wav', '.flac', '.ogg', '.wma')
        cache_path = os.path.join(os.path.dirname(folderPath), _PLAYLIST_CACHE_FILE)
        cached_meta = {}
        
        # Try to load from cache
        cache_dirty = False
        if os.path.exists(cache_path):
            try:
                with open(cache_path, 'r', encoding='utf-8') as f:
                    cached_meta = json.load(f)
                print(f"[Cache] Loaded playlist metadata cache ({len(cached_meta)} entries)")
            except Exception:
                cached_meta = {}
                print("[Cache] Corrupt cache, will rebuild")
        
        new_cache = {}
        try:
            for root, dirs, files in os.walk(folderPath):
                for f in sorted(files):
                    if f.lower().endswith(extensions):
                        fullPath = os.path.join(root, f)
                        # Check cache by file path + mtime
                        stat = os.stat(fullPath)
                        file_key = fullPath.replace("\\", "/")
                        cache_key = f"{file_key}:{stat.st_mtime}:{stat.st_size}"
                        cached_entry = cached_meta.get(file_key)
                        
                        if cached_entry and cached_entry.get("_cache_key") == cache_key:
                            # Cache hit - use cached metadata
                            meta = cached_entry
                        else:
                            # Cache miss - read from file
                            meta = self._getMetadata(fullPath)
                            cache_dirty = True
                        
                        track = {
                            "path": fullPath,
                            "filename": f,
                            "title": meta.get("title", os.path.splitext(f)[0]),
                            "artist": meta.get("artist", "Unknown"),
                            "album": meta.get("album", "Unknown Album"),
                            "duration": meta.get("duration", 0),
                            "favorite": False
                        }
                        self.playlist.append(track)
                        
                        # Store in new cache
                        entry = dict(meta)
                        entry["_cache_key"] = cache_key
                        new_cache[file_key] = entry
        except Exception as e:
            print(f"[Cache] Error during folder scan: {e}")
            pass
        
        # Save cache if dirty
        if cache_dirty and new_cache:
            try:
                with open(cache_path + '.tmp', 'w', encoding='utf-8') as f:
                    json.dump(new_cache, f, indent=2, ensure_ascii=False)
                if os.path.exists(cache_path):
                    os.remove(cache_path)
                os.rename(cache_path + '.tmp', cache_path)
                print(f"[Cache] Saved playlist metadata cache ({len(new_cache)} entries)")
            except Exception as e:
                print(f"[Cache] Failed to save cache: {e}")
        
        return self.playlist

    # * Tambah satu file
    def addFile(self, filePath):
        if os.path.exists(filePath):
            meta = self._getMetadata(filePath)
            self.playlist.append({
                "path": filePath,
                "filename": os.path.basename(filePath),
                "title": meta.get("title", os.path.splitext(os.path.basename(filePath))[0]),
                "artist": meta.get("artist", "Unknown"),
                "album": meta.get("album", "Unknown"),
                "duration": meta.get("duration", 0),
                "favorite": False
            })

    # * Group tracks by album name
    def getAlbums(self):
        albums = {}
        for track in self.playlist:
            albumName = track.get("album", "Unknown")
            if albumName not in albums:
                albums[albumName] = {
                    "name": albumName,
                    "artist": track.get("artist", "Unknown"),
                    "tracks": []
                }
            albums[albumName]["tracks"].append(track)
        return list(albums.values())

    # * Get tracks by album name
    def getTracksByAlbum(self, albumName):
        return [track for track in self.playlist if track.get("album") == albumName]

    # * Resample audio chunk untuk real-time conversion (without pitch change)
    def _resampleChunk(self, chunk, sourceRate, targetRate):
        if sourceRate == targetRate:
            return chunk
        
        # Use samplerate library for high-quality conversion (preserves pitch)
        try:
            import samplerate
            ratio = targetRate / sourceRate
            
            # Resample each channel
            left_resampled = samplerate.resample(chunk[:, 0], ratio, 'sinc_best')
            right_resampled = samplerate.resample(chunk[:, 1], ratio, 'sinc_best')
            
            return np.column_stack([left_resampled, right_resampled]).astype(np.float32)
        except ImportError:
            # Fallback to scipy
            try:
                from scipy.signal import resample_poly
                left = resample_poly(chunk[:, 0], int(targetRate), int(sourceRate))
                right = resample_poly(chunk[:, 1], int(targetRate), int(sourceRate))
                return np.column_stack([left, right]).astype(np.float32)
            except Exception:
                # Final fallback: return original
                return chunk

    # * Resample PCM dari source rate ke target rate (proper audio resampling)
    def _resamplePcm(self, pcm, sourceRate, targetRate):
        if sourceRate == targetRate:
            return pcm
        
        # Calculate resampling ratio
        ratio = targetRate / sourceRate
        newLength = int(len(pcm) * ratio)
        
        # Use scipy.signal.resample_poly for high-quality resampling
        try:
            from scipy.signal import resample_poly
            # resample_poly uses polyphase filtering for high quality
            up = int(targetRate)
            down = int(sourceRate)
            # Simplify the ratio
            from math import gcd
            g = gcd(up, down)
            up //= g
            down //= g
            
            left_resampled = resample_poly(pcm[:, 0], up, down)
            right_resampled = resample_poly(pcm[:, 1], up, down)
            
            # Ensure correct length
            if len(left_resampled) != newLength:
                # Trim or pad to exact length
                if len(left_resampled) > newLength:
                    left_resampled = left_resampled[:newLength]
                    right_resampled = right_resampled[:newLength]
                else:
                    left_resampled = np.pad(left_resampled, (0, newLength - len(left_resampled)))
                    right_resampled = np.pad(right_resampled, (0, newLength - len(right_resampled)))
            
            resampled = np.column_stack([left_resampled, right_resampled]).astype(np.float32)
            return resampled
        except ImportError:
            # Fallback to numpy interp
            try:
                left = pcm[:, 0]
                right = pcm[:, 1]
                
                old_indices = np.arange(len(left))
                new_indices = np.linspace(0, len(left) - 1, newLength)
                
                left_resampled = np.interp(new_indices, old_indices, left)
                right_resampled = np.interp(new_indices, old_indices, right)
                
                resampled = np.column_stack([left_resampled, right_resampled]).astype(np.float32)
                return resampled
            except Exception:
                # Final fallback
                return pcm

    # * Decode file musik ke PCM float32
    def _decodeToPcmFloat(self, filePath):
        try:
            basename = os.path.basename(filePath)
            sound = pygame.mixer.Sound(filePath)
            raw = pygame.sndarray.samples(sound)
            print(f"[Decode] '{basename}': raw.shape={raw.shape}, raw.dtype={raw.dtype}, raw.max={raw.max()}, raw.min={raw.min()}")
            if raw.ndim == 1:
                raw = np.stack([raw, raw], axis=1)
            elif raw.shape[1] == 1:
                raw = np.hstack([raw, raw])
            pcm = raw[:, :2].astype(np.float32) / 32768.0
            duration = len(pcm) / 44100.0
            print(f"[Decode] '{basename}': OK, pcm.shape={pcm.shape}, duration={duration:.1f}s, pcm.max={pcm.max():.4f}")
            del sound
            return pcm, duration
        except Exception as e:
            print(f"[Decode] '{os.path.basename(filePath)}': FAILED - {e}")
            return None, 0

    # * Putar lagu dengan index tertentu
    def play(self, index=None):
        if not self._playLock.acquire(timeout=2.0):
            return False
        try:
            return self._playInternal(index)
        finally:
            self._playLock.release()

    # * Pemutaran internal lagu
    def _playInternal(self, index=None):
        if index is not None:
            if self.currentIndex >= 0 and self.currentIndex < len(self.playlist) and self.currentIndex != index:
                if not getattr(self, "isGoingBack", False) and not getattr(self, "isGoingForward", False):
                    if not hasattr(self, "history"):
                        self.history = []
                    if not self.history or self.history[-1] != self.currentIndex:
                        self.history.append(self.currentIndex)
                    self.forwardHistory = []
            self.currentIndex = index
        if self.currentIndex < 0 or self.currentIndex >= len(self.playlist):
            return False

        track = self.playlist[self.currentIndex]

        pcm, duration = self._decodeToPcmFloat(track["path"])
        if pcm is None:
            return False

        self.equalizerEngine.reset()
        self.spatialProcessor.reset()

        with self._pcmLock:
            self._stopEvent.clear()
            self._currentPcm = pcm
            self._pcmPos = 0
            self._trackEndedTriggered = False
            self._gaplessTriggered = False
            self._nextPcm = None

        self.isPlaying = True
        self.isPaused = False
        self.currentDuration = duration

        # Update last played song
        self.lastPlayedSong = track
        self._saveLastPlayedSong()  # Save immediately (synchronous, not debounced)

        # Initialize time-based position tracking
        import time
        self._playbackStartTime = time.time()
        self._seekOffset = 0

        self._startMonitor()
        self._startBluetoothMonitor()

        self.playHistory.append({
            "title": track.get("title", "Unknown"),
            "artist": track.get("artist", "Unknown"),
            "duration": track.get("duration", 0),
            "timestamp": time.time()
        })
        self._playHistorySaveCounter += 1
        if self._playHistorySaveCounter >= 10:
            self._playHistorySaveCounter = 0
            self.savePlayHistory()

        if self.onTrackChange:
            self.onTrackChange(track)
        return True

    # * Pause pemutaran
    def pause(self):
        if self.isPlaying and not self.isPaused:
            self.isPaused = True
            # Update seek offset to current position when pausing
            self._seekOffset = self.getPosition()
    
    # * Resume pemutaran
    def resume(self):
        if self.isPaused:
            self.isPaused = False
            # Reset playback start time for smooth timer
            import time
            self._playbackStartTime = time.time()

    # * Toggle play/pause
    def togglePause(self):
        if self.isPaused:
            self.resume()
        elif self.isPlaying:
            self.pause()
        elif self.playlist:
            if self.currentIndex < 0:
                self.currentIndex = 0
            self.play(self.currentIndex)

    # * Hentikan pemutaran
    def stop(self):
        with self._pcmLock:
            self._stopEvent.set()
            self._currentPcm = None
            self._pcmPos = 0
        self.isPlaying = False
        self.isPaused = False
        self._monitoring = False

    # * Mainkan lagu berikutnya
    def next(self):
        if not self.playlist:
            return

        if self.playbackMode == "Repeat Song":
            self.play(self.currentIndex)
            return

        if self.playbackMode == "End After Current":
            self.stop()
            if self.onTrackChange:
                self.onTrackChange(None)
            return

        if self.forwardHistory:
            nextIdx = self.forwardHistory.pop()
            self.isGoingForward = True
            self.play(nextIdx)
            self.isGoingForward = False
            return

        if self.favChanceBoost:
            weights = [4.0 if t.get("favorite", False) else 1.0 for t in self.playlist]
            nextIdx = random.choices(list(range(len(self.playlist))), weights=weights, k=1)[0]
            self.play(nextIdx)
        else:
            if self.currentIndex < len(self.playlist) - 1:
                self.play(self.currentIndex + 1)
            else:
                self.play(0)

    # * Mainkan lagu sebelumnya
    def prev(self):
        if not hasattr(self, "history"):
            self.history = []
        if self.history:
            self.forwardHistory.append(self.currentIndex)
            self.isGoingBack = True
            prevIdx = self.history.pop()
            self.play(prevIdx)
            self.isGoingBack = False
        else:
            if self.currentIndex > 0:
                self.forwardHistory.append(self.currentIndex)
                self.play(self.currentIndex - 1)
            elif self.playlist:
                self.forwardHistory.append(self.currentIndex)
                self.play(len(self.playlist) - 1)

    # * Ubah volume perlahan
    def _fadeVolume(self, vol):
        self.volume = max(0.0, min(1.0, vol))

    # * Set volume audio
    def setVolume(self, vol):
        self.volume = max(0.0, min(1.0, vol))

    # * Enable/disable spatial 3D audio
    def setSpatial3D(self, enabled):
        self.spatial3D = enabled
        self._spatialActive = enabled
        self.spatialProcessor.setEnabled(enabled)

    # * Seek posisi lagu
    def seek(self, seconds):
        if self.isPlaying:
            try:
                targetSample = int(seconds * 44100)
                with self._pcmLock:
                    if self._currentPcm is not None:
                        self._pcmPos = max(0, min(targetSample, len(self._currentPcm)))
                        self._stopEvent.clear()
                # Update time-based tracking
                import time
                self._playbackStartTime = time.time()
                self._seekOffset = seconds
                return True
            except Exception:
                return False
        return False

    # * Dapatkan posisi detik lagu
    def getPosition(self):
        if self.isPlaying:
            # Use PCM position for accuracy (ground truth)
            with self._pcmLock:
                pos = self._pcmPos / 44100.0
            return min(pos, self.currentDuration)
        return 0

    # * Dapatkan track saat ini
    def getCurrentTrack(self):
        if 0 <= self.currentIndex < len(self.playlist):
            return self.playlist[self.currentIndex]
        return None

    # * Dapatkan cover art lagu
    def getCoverArt(self, filePath):
        # Check cache first
        if filePath in self._coverArtCache:
            return self._coverArtCache[filePath]
        
        try:
            from mutagen import File as MutagenFile
            audio = MutagenFile(filePath)
            if audio is not None:
                # Try APIC (ID3v2)
                if hasattr(audio, 'tags') and audio.tags:
                    for key, value in audio.tags.items():
                        if hasattr(value, '__class__') and value.__class__.__name__ in ['APIC', 'PIC']:
                            _safePrint(f"[CoverArt] Found {value.__class__.__name__} tag in {filePath}")
                            coverData = value.data
                            # Cache with LRU eviction
                            if len(self._coverArtCache) >= self._coverArtCacheMaxSize:
                                # Remove oldest entry (first key)
                                oldest_key = next(iter(self._coverArtCache))
                                del self._coverArtCache[oldest_key]
                            self._coverArtCache[filePath] = coverData
                            return coverData
                    # Try covr (MP4/M4A)
                    if 'covr' in audio.tags:
                        covr = audio.tags['covr']
                        if isinstance(covr, list) and len(covr) > 0:
                            _safePrint(f"[CoverArt] Found covr tag in {filePath}")
                            coverData = covr[0] if isinstance(covr[0], bytes) else getattr(covr[0], 'data', None)
                            # Cache with LRU eviction
                            if len(self._coverArtCache) >= self._coverArtCacheMaxSize:
                                oldest_key = next(iter(self._coverArtCache))
                                del self._coverArtCache[oldest_key]
                            self._coverArtCache[filePath] = coverData
                            return coverData
                        print(f"[CoverArt] Found covr tag in {os.path.basename(filePath)}")
                        # Cache with LRU eviction
                        if len(self._coverArtCache) >= self._coverArtCacheMaxSize:
                            oldest_key = next(iter(self._coverArtCache))
                            del self._coverArtCache[oldest_key]
                        self._coverArtCache[filePath] = covr
                        return covr
                # Try pictures (FLAC/Vorbis)
                if hasattr(audio, 'pictures') and audio.pictures:
                    _safePrint(f"[CoverArt] Found pictures in {filePath}")
                    coverData = audio.pictures[0].data
                    # Cache with LRU eviction
                    if len(self._coverArtCache) >= self._coverArtCacheMaxSize:
                        oldest_key = next(iter(self._coverArtCache))
                        del self._coverArtCache[oldest_key]
                    self._coverArtCache[filePath] = coverData
                    return coverData
                _safePrint(f"[CoverArt] No embedded artwork found in {filePath}")
        except Exception as e:
            _safePrint(f"[CoverArt] Error reading embedded art from {filePath}: {e}")

        # Fallback to external cover files
        try:
            parentDir = os.path.dirname(filePath)
            coverNames = ["cover.jpg", "cover.png", "folder.jpg", "folder.png", "album.jpg", "album.png"]
            for name in coverNames:
                testPath = os.path.join(parentDir, name)
                if os.path.exists(testPath):
                    _safePrint(f"[CoverArt] Found external cover: {name}")
                    with open(testPath, 'rb') as f:
                        return f.read()
        except Exception as e:
            _safePrint(f"[CoverArt] Error reading external art: {e}")

        _safePrint(f"[CoverArt] No cover art found for {filePath}")
        return None

    # * Dapatkan metadata track
    def _getMetadata(self, filePath):
        meta = {"title": "", "artist": "", "album": "", "duration": 0}
        try:
            from mutagen import File as MutagenFile
            audio = MutagenFile(filePath)
            if audio is not None:
                meta["duration"] = audio.info.length if hasattr(audio.info, 'length') else 0
                if hasattr(audio, 'tags') and audio.tags:
                    for key in audio.tags:
                        keyLower = key.lower()
                        if 'title' in keyLower or key == 'TIT2':
                            meta["title"] = str(audio.tags[key])
                        elif 'artist' in keyLower or key == 'TPE1':
                            meta["artist"] = str(audio.tags[key])
                        elif 'album' in keyLower or key == 'TALB':
                            meta["album"] = str(audio.tags[key])
        except Exception:
            pass
        return meta

    # * Load lirik lagu
    def loadLyrics(self, filePath):
        self.lyrics = []
        lrcPath = os.path.splitext(filePath)[0] + ".lrc"

        def parseLrc(content):
            import re
            lines_parsed = []
            for line in content.split('\n'):
                line = line.strip()
                if not line:
                    continue
                tags = re.findall(r'\[(\d+):(\d+(?:\.\d+)?)\]', line)
                if tags:
                    cleanText = re.sub(r'\[\d+:\d+(?:\.\d+)?\]', '', line).strip()
                    parts = cleanText.split("||")
                    if len(parts) == 1:
                        parts = cleanText.split(" / ")
                    text_original = parts[0].strip()
                    text_trans = parts[1].strip() if len(parts) > 1 else ""
                    if not text_original:
                        text_original = "..."
                    for minsStr, secsStr in tags:
                        try:
                            mins = float(minsStr)
                            secs = float(secsStr)
                            timestamp = mins * 60 + secs
                            lines_parsed.append({"time": timestamp, "text": text_original, "trans": text_trans})
                        except Exception:
                            pass
            return lines_parsed

        if os.path.exists(lrcPath):
            try:
                with open(lrcPath, 'r', encoding='utf-8', errors='ignore') as f:
                    content = f.read()
                self.lyrics = parseLrc(content)
                if self.lyrics:
                    self.lyrics.sort(key=lambda x: x["time"])
                    # Add "..." at 00:00.00 if not exists
                    if not any(lyric["time"] == 0.0 for lyric in self.lyrics):
                        self.lyrics.insert(0, {"time": 0.0, "text": "...", "trans": ""})
            except Exception:
                pass

        if not self.lyrics:
            try:
                # Extract artist/title from the audio file directly (NOT from getCurrentTrack)
                meta = self._getMetadata(filePath)
                artist = meta.get("artist") or "Unknown"
                title = meta.get("title") or os.path.splitext(os.path.basename(filePath))[0]
                baseDir = getAppBaseDir()
                scrapedPath = os.path.join(baseDir, "Lyric", f"{artist} - {title}.txt".replace("/", "_").replace("\\", "_"))
                if os.path.exists(scrapedPath):
                        with open(scrapedPath, 'r', encoding='utf-8', errors='ignore') as f:
                            content = f.read()
                        self.lyrics = parseLrc(content)
                        if self.lyrics:
                            self.lyrics.sort(key=lambda x: x["time"])
                            # Add "..." at 00:00.00 if not exists
                            if not any(lyric["time"] == 0.0 for lyric in self.lyrics):
                                self.lyrics.insert(0, {"time": 0.0, "text": "...", "trans": ""})
                        if not self.lyrics:
                            lines = [line.strip() for line in content.split('\n') if line.strip()]
                            if lines:
                                totalDuration = track.get("duration", 0)
                                if totalDuration <= 0:
                                    totalDuration = 180
                                avgLineDuration = totalDuration / max(1, len(lines))
                                for idx, line in enumerate(lines):
                                    parts = line.split("||")
                                    if len(parts) == 1:
                                        parts = line.split(" / ")
                                    text_original = parts[0].strip()
                                    text_trans = parts[1].strip() if len(parts) > 1 else ""
                                    self.lyrics.append({
                                        "time": idx * avgLineDuration,
                                        "text": text_original,
                                        "trans": text_trans
                                    })
                            # Add "..." at 00:00.00 if not exists
                            if self.lyrics and not any(lyric["time"] == 0.0 for lyric in self.lyrics):
                                self.lyrics.insert(0, {"time": 0.0, "text": "...", "trans": ""})
                        else:
                            self.lyrics.sort(key=lambda x: x["time"])
                            # Add "..." at 00:00.00 if not exists
                            if not any(lyric["time"] == 0.0 for lyric in self.lyrics):
                                self.lyrics.insert(0, {"time": 0.0, "text": "...", "trans": ""})
            except Exception:
                pass

        if not self.lyrics:
            try:
                from mutagen.mp3 import MP3
                audio = MP3(filePath)
                if audio.tags:
                    for tagKey in audio.tags.keys():
                        if tagKey.startswith("USLT") or "lyric" in tagKey.lower():
                            tag = audio.tags[tagKey]
                            rawText = getattr(tag, 'text', str(tag))
                            self.lyrics = parseLrc(rawText)
                            if not self.lyrics:
                                lines = [line.strip() for line in rawText.split('\n') if line.strip()]
                                if lines:
                                    totalDuration = audio.info.length if hasattr(audio.info, 'length') else 120
                                    avgLineDuration = totalDuration / max(1, len(lines))
                                    for idx, line in enumerate(lines):
                                        self.lyrics.append({
                                            "time": idx * avgLineDuration,
                                            "text": line
                                        })
                            # Add "..." at 00:00.00 if not exists
                            if self.lyrics and not any(lyric["time"] == 0.0 for lyric in self.lyrics):
                                self.lyrics.insert(0, {"time": 0.0, "text": "...", "trans": ""})
                            else:
                                self.lyrics.sort(key=lambda x: x["time"])
                                # Add "..." at 00:00.00 if not exists
                                if not any(lyric["time"] == 0.0 for lyric in self.lyrics):
                                    self.lyrics.insert(0, {"time": 0.0, "text": "...", "trans": ""})
                            break
            except Exception:
                pass

        if not self.lyrics:
            self.lyrics = [
                {"time": 0.0, "text": "Lirik asli tidak ditemukan.", "trans": "Original lyrics not found."},
                {"time": 2.0, "text": "Gunakan tombol Scrape Lyrics untuk mengunduh lirik", "trans": "Use Scrape Lyrics button to download lyrics online."},
                {"time": 4.0, "text": "atau letakkan file lirik (.lrc) di folder musik.", "trans": "or place lyric file (.lrc) inside the music folder."}
            ]

        return self.lyrics

    # * Mulai thread monitor status playback
    def _startMonitor(self):
        if self._monitoring:
            return
        self._monitoring = True
        self._monitorThread = threading.Thread(target=self._monitorLoop, daemon=True)
        self._monitorThread.start()

    # * Mulai thread monitor Bluetooth
    def _startBluetoothMonitor(self):
        if self._bluetoothMonitoring:
            return
        self._bluetoothMonitoring = True
        self._bluetoothMonitorThread = threading.Thread(target=self._bluetoothMonitorLoop, daemon=True)
        self._bluetoothMonitorThread.start()

    # * Monitoring device Bluetooth
    def _bluetoothMonitorLoop(self):
        import subprocess
        last_device_count = 0
        while self._bluetoothMonitoring:
            try:
                cmd = 'Get-PnpDevice -Class Bluetooth | Where-Object {$_.Status -eq "OK"} | Measure-Object | Select-Object -ExpandProperty Count'
                result = subprocess.run(['powershell', '-Command', cmd], capture_output=True, text=True, timeout=5, creationflags=subprocess.CREATE_NO_WINDOW)
                current_count = int(result.stdout.strip()) if result.stdout.strip().isdigit() else 0
                if last_device_count > 0 and current_count < last_device_count:
                    if self.isPlaying:
                        self.stop()
                        if self.onTrackChange:
                            self.onTrackChange(None)
                last_device_count = current_count
            except Exception:
                pass
            time.sleep(2)
        self._bluetoothMonitoring = False

    # * Monitoring status lagu selesai diputar
    def _monitorLoop(self):
        while self._monitoring:
            with self._pcmLock:
                pcmDone = (self._currentPcm is None and self.isPlaying and not self.isPaused)
                # Check track ended trigger flag
                trackEndedTriggered = getattr(self, "_trackEndedTriggered", False)
                # Check gapless trigger flag
                gaplessTriggered = getattr(self, "_gaplessTriggered", False)
            if trackEndedTriggered or pcmDone or (gaplessTriggered and self._gaplessEnabled):
                # Reset track ended trigger
                self._trackEndedTriggered = False
                # Prevent double-play in repeat mode
                if getattr(self, "_repeatTriggered", False):
                    self._repeatTriggered = False
                    time.sleep(0.1)  # Small delay to prevent rapid re-trigger
                    continue
                if gaplessTriggered:
                    # Reset gapless trigger
                    self._gaplessTriggered = False
                    # Load next track (but not in repeat mode)
                    if self.playbackMode != "Repeat Song":
                        nextIdx = self._getNextIndex()
                        if nextIdx >= 0:
                            self.play(nextIdx)
                        else:
                            self.isPlaying = False
                            self._monitoring = False
                    else:
                        # In repeat mode, restart the current song
                        self._repeatTriggered = True
                        self.play(self.currentIndex)
                else:
                    # Track ended without gapless, go to next (but not in repeat mode)
                    if self.playbackMode != "Repeat Song":
                        nextIdx = self._getNextIndex()
                        if nextIdx >= 0:
                            self.play(nextIdx)
                        else:
                            self.isPlaying = False
                            self._monitoring = False
                    else:
                        # In repeat mode, restart the current song
                        self._repeatTriggered = True
                        self.play(self.currentIndex)
                    if not self._stopEvent.is_set() and self.onTrackEnd:
                        self.onTrackEnd()
            time.sleep(0.1)
        self._monitoring = False

    # * Format detik ke mm:ss
    @staticmethod
    def formatTime(seconds):
        if seconds <= 0:
            return "0:00"
        mins = int(seconds) // 60
        secs = int(seconds) % 60
        return f"{mins}:{secs:02d}"

    # * Bersihkan resources audio saat aplikasi ditutup
    def cleanup(self):
        self._monitoring = False
        self._bluetoothMonitoring = False
        self.savePlayHistory()
        self.stop()
        try:
            self._stream.stop_stream()
            self._stream.close()
        except Exception:
            pass
        try:
            self._pa.terminate()
        except Exception:
            pass
        pygame.mixer.quit()

    # * Translate lirik bahasa Inggris ke Indonesia
    def translateLyricsToIndonesian(self, lyricsList, trackPath="", artist=None, title=None):
        import urllib.request
        import urllib.parse
        import json
        import re
        import hashlib

        print(f"[Translate] Starting translation for: {trackPath[:50] if trackPath else 'unknown'}")

        # Cek offline cache di folder translate
        baseDir = getAppBaseDir()
        translateDir = os.path.join(baseDir, "Lyric", "translate")
        os.makedirs(translateDir, exist_ok=True)
        
        # Generate cache filename dari track path
        if trackPath:
            # Use track path hash as primary cache key to ensure uniqueness
            cacheFilename = hashlib.md5(trackPath.encode()).hexdigest() + ".json"
            cacheFile = os.path.join(translateDir, cacheFilename)
            print(f"[Translate] Cache file path: {cacheFile}")
            if os.path.exists(cacheFile):
                try:
                    print(f"[Translate] Cache hit: {cacheFile}")
                    with open(cacheFile, "r", encoding="utf-8") as f:
                        cached = json.load(f)
                        print(f"[Translate] Cache loaded, {len(cached)} entries")
                        if not cached:
                            print(f"[Translate] WARNING: Cache is empty!")
                            return {}
                        # Validate cached translation keys match current lyrics
                        if lyricsList and cached:
                            lyricTimes = [line.get("time", -1) for line in lyricsList]
                            transKeys = list(cached.keys())
                            # Convert both to strings for comparison (handles float/string differences)
                            lyricTimesStr = [str(lt) for lt in lyricTimes]
                            transKeysStr = [str(tk) for tk in transKeys]
                            # Check if translation keys match lyric times
                            if transKeys and not any(lt in transKeysStr for lt in lyricTimesStr):
                                print(f"[Translate] WARNING: Cache keys don't match current lyrics!")
                                print(f"[Translate] Lyric times sample: {lyricTimes[:5]}")
                                print(f"[Translate] Cache keys: {transKeys[:5]}")
                                # Delete invalid cache and re-translate
                                try:
                                    os.remove(cacheFile)
                                    print(f"[Translate] Deleted invalid cache file: {cacheFile}")
                                except Exception as e:
                                    print(f"[Translate] Error deleting cache file: {e}")
                                # Return empty to force re-translation
                                return {}
                            else:
                                print(f"[Translate] Cache validation passed")
                                return cached
                        return cached
                except json.JSONDecodeError as e:
                    print(f"[Translate] Cache corrupted (JSON error): {e}")
                    print(f"[Translate] Deleting corrupted cache file: {cacheFile}")
                    try:
                        os.remove(cacheFile)
                    except Exception:
                        pass
                    return {}
                except Exception as e:
                    print(f"[Translate] Cache read error: {e}")
                    pass
            else:
                print(f"[Translate] Cache miss: file does not exist")

        # Use trackPath as cache key — unique per song file
        if not trackPath:
            # No track path available, skip memory caching to avoid cross-song contamination
            cacheKey = None
        else:
            cacheKey = trackPath
        
        if cacheKey and cacheKey in self._translationCache:
            cached = self._translationCache[cacheKey]
            # Validate cached translation keys match current lyrics
            if lyricsList and cached:
                # Skip expensive validation for performance
                # Just check if cache has entries
                if not cached:
                    return {}
            print(f"[Translate] Memory cache hit for key: {cacheKey[:50] if len(cacheKey) > 50 else cacheKey}")
            return cached

        if not lyricsList:
            print(f"[Translate] No lyrics provided")
            return {}

        print(f"[Translate] Processing {len(lyricsList)} lyrics lines")

        try:
            chunks = []
            currentChunk = []
            currentLen = 0

            for idx, item in enumerate(lyricsList):
                text = item.get("text", "")
                formattedLine = f"{idx} _ {text}"
                quotedLineLen = len(urllib.parse.quote(formattedLine + "\n"))

                if len(currentChunk) >= 15 or (currentLen + quotedLineLen > 1200):
                    chunks.append(currentChunk)
                    currentChunk = [(idx, item)]
                    currentLen = quotedLineLen
                else:
                    currentChunk.append((idx, item))
                    currentLen += quotedLineLen

            if currentChunk:
                chunks.append(currentChunk)

            print(f"[Translate] Created {len(chunks)} chunks")

            result = {}

            for chunkIdx, chunk in enumerate(chunks):
                print(f"[Translate] Processing chunk {chunkIdx + 1}/{len(chunks)}")
                linesToSend = []
                idxMap = {}

                for origIdx, item in chunk:
                    text = item.get("text", "")
                    if text and text != "...":
                        linesToSend.append(f"{origIdx} _ {text}")
                        idxMap[origIdx] = item.get("time", -1)
                    else:
                        result[item.get("time", -1)] = "..."

                if not linesToSend:
                    continue

                joinedText = "\n".join(linesToSend)
                url = f"https://translate.googleapis.com/translate_a/single?client=gtx&sl=auto&tl=id&dt=t&q={urllib.parse.quote(joinedText)}"
                print(f"[Translate] Requesting API (chunk {chunkIdx + 1})")
                
                req = urllib.request.Request(url, headers={
                    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
                })

                with urllib.request.urlopen(req, timeout=8) as resp:
                    data = json.loads(resp.read().decode('utf-8'))
                    print(f"[Translate] API response received (chunk {chunkIdx + 1})")

                if data and len(data) > 0 and data[0]:
                    for segment in data[0]:
                        if segment and isinstance(segment, list) and len(segment) > 0:
                            translatedBlock = segment[0]
                            if translatedBlock and isinstance(translatedBlock, str):
                                for line in translatedBlock.split("\n"):
                                    line = line.strip()
                                    if not line:
                                        continue
                                    match = re.match(r'^(\d+)\s*(?:_|-|===|:|\.)\s*(.*)$', line)
                                    if match:
                                        origIdx = int(match.group(1))
                                        transText = match.group(2).strip()
                                        if origIdx in idxMap:
                                            result[idxMap[origIdx]] = transText
                                    else:
                                        matchNum = re.match(r'^(\d+)\s+(.*)$', line)
                                        if matchNum:
                                            origIdx = int(matchNum.group(1))
                                            transText = matchNum.group(2).strip()
                                            if origIdx in idxMap:
                                                result[idxMap[origIdx]] = transText
                else:
                    print(f"[Translate] Empty or invalid API response (chunk {chunkIdx + 1})")

            print(f"[Translate] Translation complete, {len(result)} lines translated")

            # Save ke cache file untuk offline (only if we have a valid trackPath)
            # Key disimpan sebagai float string agar konsisten saat di-load ulang
            if trackPath and result and cacheFile:
                try:
                    resultStr = {str(k): v for k, v in result.items()}
                    print(f"[Translate] Saving to cache: {cacheFile}")
                    with open(cacheFile, "w", encoding="utf-8") as f:
                        json.dump(resultStr, f, ensure_ascii=False)
                    print(f"[Translate] Successfully saved to cache file")
                except Exception as e:
                    print(f"[Translate] Cache save error: {e}")
                    import traceback
                    traceback.print_exc()
            else:
                print(f"[Translate] Skipping cache save - trackPath={bool(trackPath)}, result={bool(result)}, cacheFile={bool(cacheFile)}")

            if cacheKey:
                self._translationCache[cacheKey] = result
                print(f"[Translate] Saved to memory cache with key: {cacheKey[:50] if len(cacheKey) > 50 else cacheKey}")
            print(f"[Translate] Memory cache now has {len(self._translationCache)} entries")
            return result

        except Exception as e:
            # Log error tapi tetap return empty dict untuk graceful fallback
            print(f"[Translate] ERROR: {e}")
            import traceback
            traceback.print_exc()
            return {}

    # * Batch translate semua lyrics di folder Lyric
    def batchTranslateAllLyrics(self):
        import re
        import json
        baseDir = getAppBaseDir()
        lyricsFolder = os.path.join(baseDir, "Lyric")
        translateDir = os.path.join(baseDir, "Lyric", "translate")
        os.makedirs(translateDir, exist_ok=True)
        
        print(f"[BatchTranslate] Lyrics folder: {lyricsFolder}")
        print(f"[BatchTranslate] Translate folder: {translateDir}")
        
        if not os.path.exists(lyricsFolder):
            print("[BatchTranslate] Lyrics folder not found")
            return 0
        
        allFiles = os.listdir(lyricsFolder)
        print(f"[BatchTranslate] All files in folder: {allFiles}")
        
        txtFiles = [f for f in allFiles if f.endswith('.txt') and not f.startswith('~')]
        print(f"[BatchTranslate] Found {len(txtFiles)} lyrics files: {txtFiles}")
        
        translatedCount = 0
        
        for txtFile in txtFiles:
            try:
                txtPath = os.path.join(lyricsFolder, txtFile)
                print(f"[BatchTranslate] Processing: {txtFile}")
                
                # Parse artist dan title dari filename
                baseName = txtFile.replace('.txt', '')
                if ' - ' in baseName:
                    artist, title = baseName.split(' - ', 1)
                else:
                    artist = "Unknown"
                    title = baseName
                print(f"[BatchTranslate] Artist: {artist}, Title: {title}")
                
                # Load lyrics
                lyricsList = []
                with open(txtPath, 'r', encoding='utf-8', errors='ignore') as f:
                    content = f.read()
                print(f"[BatchTranslate] Content length: {len(content)} chars")
                
                # Parse LRC format
                for line in content.split('\n'):
                    line = line.strip()
                    if not line:
                        continue
                    tags = re.findall(r'\[(\d+):(\d+(?:\.\d+)?)\]', line)
                    if tags:
                        cleanText = re.sub(r'\[\d+:\d+(?:\.\d+)?\]', '', line).strip()
                        parts = cleanText.split("||")
                        if len(parts) == 1:
                            parts = cleanText.split(" / ")
                        text_original = parts[0].strip()
                        if not text_original:
                            text_original = "..."
                        for minsStr, secsStr in tags:
                            try:
                                mins = float(minsStr)
                                secs = float(secsStr)
                                timestamp = mins * 60 + secs
                                lyricsList.append({"time": timestamp, "text": text_original})
                            except Exception:
                                pass
                
                print(f"[BatchTranslate] Parsed {len(lyricsList)} lyrics lines from LRC")
                
                if not lyricsList:
                    # Fallback untuk plain text
                    lines = [line.strip() for line in content.split('\n') if line.strip()]
                    print(f"[BatchTranslate] No LRC found, using plain text: {len(lines)} lines")
                    if lines:
                        avgLineDuration = 180 / max(1, len(lines))
                        for idx, line in enumerate(lines):
                            lyricsList.append({"time": idx * avgLineDuration, "text": line})
                
                if lyricsList:
                    # Translate dengan track path sebagai cache key
                    trackPath = txtFile  # Use full path as cache key
                    print(f"[BatchTranslate] Calling translate for {len(lyricsList)} lines with path: {trackPath}")
                    result = self.translateLyricsToIndonesian(lyricsList, trackPath, artist, title)
                    
                    # Cache sudah disimpan otomatis oleh translateLyricsToIndonesian
                    if result:
                        translatedCount += 1
                        print(f"[BatchTranslate] Translation saved for: {artist} - {title}")
                    else:
                        print(f"[BatchTranslate] Translation result is empty!")
                else:
                    print(f"[BatchTranslate] No lyrics to translate for {txtFile}")
                    
            except Exception as e:
                print(f"[BatchTranslate] Error processing {txtFile}: {e}")
                import traceback
                traceback.print_exc()
                continue
        
        print(f"[BatchTranslate] Completed: {translatedCount}/{len(txtFiles)} files translated")
        return translatedCount

    # * Load play history
    # * Load last played song from tiny file (synchronous, non-debounced)
    def loadLastPlayedSong(self):
        """Load last played song path from tiny file (immediate save on track change)."""
        import json
        try:
            path = os.path.join(getAppBaseDir(), "nexus_last_song.json")
            if os.path.exists(path):
                with open(path, "r") as f:
                    data = json.load(f)
                savedPath = data.get("path", "")
                if savedPath:
                    return savedPath
        except Exception:
            pass
        return None
    
    # * Save last played song path to tiny file (synchronous, non-debounced)
    def _saveLastPlayedSong(self):
        """Save last played song path immediately (no debounce)."""
        import json
        try:
            path = os.path.join(getAppBaseDir(), "nexus_last_song.json")
            if self.lastPlayedSong:
                data = {"path": self.lastPlayedSong.get("path", "")}
                with open(path, "w") as f:
                    json.dump(data, f)
        except Exception:
            pass

    def loadPlayHistory(self):
        import json
        try:
            path = os.path.join(getAppBaseDir(), "nexus_play_history.json")
            if os.path.exists(path):
                with open(path, "r", encoding="utf-8") as f:
                    self.playHistory = json.load(f)
        except Exception:
            self.playHistory = []

    # * Simpan play history
    def savePlayHistory(self):
        import json
        try:
            path = os.path.join(getAppBaseDir(), "nexus_play_history.json")
            history = self.playHistory[-5000:]
            with open(path, "w", encoding="utf-8") as f:
                json.dump(history, f, ensure_ascii=False)
        except Exception:
            pass

    # * Seed play history default
    def seedPlayHistory(self):
        import json
        if len(self.playHistory) >= 10:
            return

        songs = [
            ("THE CASTLE", 580), ("ACID RAIN", 280), ("LET THE WORLD BURN", 250),
            ("ALWAYS BEEN YOU", 230), ("FALLING APART", 210), ("HAUNTED", 200),
            ("GEMINI", 190), ("COLD BLOODED", 180), ("FALLEN ANGEL", 170),
            ("PARADISE", 160), ("GIVE ME YOUR LOVE", 150), ("TITANIC", 140),
            ("NEED IT", 130), ("THE SHADOWS", 120), ("DIFFERENT", 110),
            ("BAD IDEA", 100), ("RUN", 95), ("POURING", 90),
            ("ONE MORE NIGHT", 85), ("LIFETIME", 80), ("RIDE", 75),
            ("MAKEUP", 70), ("GUARDED", 65), ("I GOT YOU", 60),
            ("DANGEROUS GAME", 55), ("MAKE THE ANGELS CRY", 50),
            ("US AGAINST THE WORLD", 45), ("WRONG", 40),
            ("SICK & TWISTED", 35), ("FUNHOUSE", 30),
            ("SEAMLESS", 28), ("REASONS", 26), ("IN THE DARK", 24),
            ("NO MORE", 22), ("I SHOULD BE HAPPY", 20),
            ("GIVE", 18), ("UP TO NO GOOD", 16), ("MISSED OUT", 14),
            ("IF I HAD YOU....", 12), ("BAD FOR YOU", 10),
            ("ENVY", 9), ("ANOTHER LIFE", 8), ("ENEMIES", 7),
            ("DEATH WON'T DO US PART", 6), ("BRING ME BACK TO LIFE", 5),
            ("THE VULTURES", 4), ("COLLATERAL DAMAGE", 3), ("CHASIN'", 2),
        ]

        now = time.time()
        day_sec = 86400
        entries = []
        idx = 0
        for title, count in songs:
            for _ in range(count):
                offset = (idx / 3869) * 180 * day_sec
                ts = now - (180 * day_sec) + offset
                entries.append({
                    "title": title,
                    "artist": "Chris Grey",
                    "duration": 210,
                    "timestamp": ts
                })
                idx += 1

        import random as rnd
        rnd.seed(42)
        rnd.shuffle(entries)
        entries.sort(key=lambda x: x["timestamp"])
        self.playHistory = entries
        self.savePlayHistory()

    # * Dapatkan Wrapped stats
    def getWrappedStats(self):
        if not self.playHistory:
            return None

        from collections import Counter

        songCounts = Counter()
        artistCounts = Counter()
        totalSeconds = 0

        for entry in self.playHistory:
            key = (entry.get("title", ""), entry.get("artist", ""))
            songCounts[key] += 1
            artistCounts[entry.get("artist", "Unknown")] += 1
            totalSeconds += entry.get("duration", 0)

        topSongs = []
        for (title, artist), count in songCounts.most_common(10):
            topSongs.append({"title": title, "artist": artist, "count": count})

        timestamps = sorted([e.get("timestamp", 0) for e in self.playHistory])
        longestSession = 0
        currentSessionStart = 0
        currentSessionEnd = 0
        if timestamps:
            currentSessionStart = timestamps[0]
            currentSessionEnd = timestamps[0]
            for i in range(1, len(timestamps)):
                if timestamps[i] - currentSessionEnd > 1800:
                    sessionLen = currentSessionEnd - currentSessionStart
                    longestSession = max(longestSession, sessionLen)
                    currentSessionStart = timestamps[i]
                currentSessionEnd = timestamps[i]
            sessionLen = currentSessionEnd - currentSessionStart
            longestSession = max(longestSession, sessionLen)

        topArtist = artistCounts.most_common(1)
        topArtistName = topArtist[0][0] if topArtist else "Unknown"
        topArtistCount = topArtist[0][1] if topArtist else 0

        return {
            "topSongs": topSongs,
            "totalMinutes": round(totalSeconds / 60, 1) + getattr(self, "wrappedBonusMinutes", 0),
            "totalPlays": len(self.playHistory),
            "topArtist": topArtistName,
            "topArtistCount": topArtistCount,
            "longestSessionMinutes": round(longestSession / 60, 1),
            "bonusMinutes": getattr(self, "wrappedBonusMinutes", 0),
            "recentPlays": self.playHistory[-50:]
        }
