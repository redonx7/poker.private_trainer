"""Lance le serveur : python run.py (ou python run.py 9000 pour un autre port)."""

import os
import sys

import uvicorn

from poker.server import app, lan_address

if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else int(os.environ.get("PORT", 8000))
    print(f"\n  Sur cet ordinateur   : http://localhost:{port}")
    if lan_address():
        print(f"  Sur le même Wi-Fi    : http://{lan_address()}:{port}")
    print("  Pour arrêter         : Ctrl + C\n")
    uvicorn.run(app, host="0.0.0.0", port=port, log_level="warning", ws_max_size=4096)
