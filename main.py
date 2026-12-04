"""
StegnoX - Advanced Steganography Analysis Tool

    python main.py --mode web       # API (and built frontend) on http://127.0.0.1:5000
    python main.py --mode desktop   # Tkinter desktop app
"""

import argparse
import os


def main():
    parser = argparse.ArgumentParser(description="StegnoX - Advanced Steganography Analysis Tool")
    parser.add_argument("--mode", choices=["web", "desktop"], default="web",
                        help="Run the web server or the desktop GUI")
    args = parser.parse_args()

    if args.mode == "web":
        from backend.app import create_app
        app = create_app()
        app.run(host="127.0.0.1", port=int(os.environ.get("PORT", 5000)),
                debug=app.debug, use_reloader=False)
    else:
        import tkinter as tk
        from desktop.app import StegnoXApp
        root = tk.Tk()
        StegnoXApp(root)
        root.mainloop()


if __name__ == "__main__":
    main()
