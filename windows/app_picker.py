"""Local-only native file picker for registering a Windows executable.

The phone cannot pass a filename or command line to this helper. It only asks
the host to open this dialog; the person at the PC chooses the executable.
"""
import json
import sys


def main():
    if sys.platform != 'win32':
        return 1
    try:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        try:
            root.withdraw()
            root.attributes('-topmost', True)
            chosen = filedialog.askopenfilename(
                parent=root,
                title='Dekvoro - Select an executable to allow on the paired deck',
                filetypes=[('Windows applications', '*.exe')],
            )
            print(json.dumps({'path': chosen or None}, ensure_ascii=True), flush=True)
        finally:
            root.destroy()
        return 0
    except Exception:
        # Do not return private paths or a traceback to the phone.
        return 1


if __name__ == '__main__':
    sys.exit(main())
