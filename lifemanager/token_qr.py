"""Show the LM_TOKEN from .env as a QR code in a window, to copy it onto the iPhone.

Scan the code with the iPhone Camera app and tap the text to copy it. The token
is kept in memory only: it is never printed or written to a file.

Run:  powershell -ExecutionPolicy Bypass -File .\\scripts\\show-token-qr.ps1
"""

import base64
import io
import sys
import tkinter as tk
from pathlib import Path

import segno


def read_token(env_path: Path) -> str:
    for line in env_path.read_text(encoding="utf-8-sig").splitlines():
        if line.strip().startswith("LM_TOKEN="):
            return line.split("=", 1)[1].strip()
    return ""


def png_base64(text: str, scale: int = 8) -> str:
    buf = io.BytesIO()
    segno.make(text, error="m", micro=False).save(buf, kind="png", scale=scale, border=4)
    return base64.b64encode(buf.getvalue()).decode()


def main() -> int:
    token = read_token(Path(".env"))
    if not token:
        print("No LM_TOKEN in .env. Run scripts\\setup-https.ps1 or scripts\\rotate-token.ps1 first.")
        return 1
    root = tk.Tk()
    root.title("Life Manager token")
    root.configure(bg="white")
    root.attributes("-topmost", True)
    img = tk.PhotoImage(data=png_base64(token))
    tk.Label(root, image=img, bg="white").pack(padx=24, pady=(24, 8))
    tk.Label(root, bg="white", font=("Segoe UI", 11), justify="center", text=(
        "On the iPhone: open the Camera, point it at the code,\n"
        "tap the yellow text and choose Copy.\n"
        "Close this window when you're done.")).pack(padx=24, pady=(0, 24))
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
