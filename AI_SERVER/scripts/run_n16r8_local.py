"""Start only the explicit new-machine development runtime."""
import sys
import os
sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "2")
os.environ.setdefault("MKL_NUM_THREADS", "2")
from pathlib import Path
from dotenv import load_dotenv
import uvicorn

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
load_dotenv(root / ".env.n16r8", override=False)
os.environ.setdefault('AI_SERVER_LOG_DIR', str(root / 'logs/n16r8-validation'))
from app.core.logging import configure_logging
configure_logging('INFO')
if __name__ == "__main__":
    uvicorn.run("app.n16r8_local:create_app", factory=True, host="0.0.0.0", port=8002,
                access_log=False, proxy_headers=False, ws_max_size=4096, ws_max_queue=16)
