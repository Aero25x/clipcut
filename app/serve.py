import threading

import uvicorn

from .main import app
from .phone import phone

if __name__ == "__main__":
    srv = uvicorn.Server(uvicorn.Config(phone, host="0.0.0.0", port=8766, server_header=False))
    threading.Thread(target=srv.run, daemon=True).start()
    uvicorn.run(app, host="0.0.0.0", port=8765, server_header=False)
