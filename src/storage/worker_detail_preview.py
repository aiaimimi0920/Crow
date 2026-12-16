"""Optional authenticated, read-only fallback for detail HTML owned by PC2."""

import http.client
import json
import os
import re
import ssl
from pathlib import Path


_PATH = re.compile(r"/data/output/nodes/pc2/(detail_worker(?:_[23])?)/([A-Za-z0-9_-]{1,128})/detail\.html")


def fetch_worker_preview(payload, *, max_chars):
    match = _PATH.fullmatch(str(payload.get("path") or ""))
    if not match or payload.get("exists") or payload.get("error"):
        return payload
    config = Path(os.environ.get("CROW_DETAIL_PREVIEW_CONFIG", "/data/secrets/crow/detail-preview/client.json"))
    conn = None
    try:
        try:
            data = config.read_text(encoding="utf-8")
        except FileNotFoundError:
            return payload
        endpoint = json.loads(data)
        ctx = ssl.create_default_context(cafile=str(config.with_name("ca.pem")))
        ctx.load_cert_chain(config.with_name("client.pem"), config.with_name("client.key"))
        conn = http.client.HTTPSConnection(endpoint["host"], int(endpoint["port"]), timeout=4, context=ctx)
        worker, item = match.groups()
        conn.request("GET", f"/detail/{worker}/{item}/{max_chars}")
        with conn.getresponse() as res:
            if res.status == 404:
                return payload
            if res.status != 200 or res.getheader("X-Crow-Truncated") not in {"0", "1"}:
                raise ValueError("unexpected preview response")
            length = int(res.getheader("Content-Length", "-1"))
            if not 0 <= length <= max_chars * 4:
                raise ValueError("invalid preview length")
            raw = res.read(length)
            content = raw.decode("utf-8")
            if len(raw) != length or len(content) > max_chars:
                raise ValueError("incomplete or oversized preview")
            return {**payload, "exists": True, "content": content, "source": "pc2",
                    "truncated": res.getheader("X-Crow-Truncated") == "1"}
    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException) as exc:
        return {**payload, "error": f"PC2 正文读取失败：{type(exc).__name__}"}
    finally:
        if conn:
            conn.close()
