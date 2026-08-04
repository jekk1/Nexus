import sys
import os
import multiprocessing
import subprocess

# * Daftarkan root path agar module internal terbaca
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

# * Patch multiprocessing untuk mencegah spawn terminal window pada PyInstaller Windows
def applyNoConsolePatch():
    if sys.platform == "win32":
        try:
            import multiprocessing.popen_spawn_win32 as popen_spawn
            original_popen = popen_spawn.Popen
            class NoConsolePopen(original_popen):
                def __init__(self, *args, **kw):
                    kw['creationflags'] = kw.get('creationflags', 0) | subprocess.CREATE_NO_WINDOW
                    super().__init__(*args, **kw)
            popen_spawn.Popen = NoConsolePopen
        except Exception:
            pass

from Nexus.UI.InterfaceDesktop import InterfaceDesktop

# * Fungsi utama pemicu aplikasi desktop Nexus
def main():
    applyNoConsolePatch()
    multiprocessing.freeze_support()
    multiprocessing.set_start_method('spawn', force=True)
    app = InterfaceDesktop()
    app.mainloop()

if __name__ == "__main__":
    main()
