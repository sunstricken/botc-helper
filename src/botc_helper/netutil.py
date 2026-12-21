import io
import socket

import qrcode
from fastapi import HTTPException, Request, status

from botc_helper.config import Settings


def _is_valid_lan_ip(ip: str) -> bool:
    return bool(ip) and not ip.startswith("127.") and not ip.startswith("169.254.")


def detect_lan_ips() -> list[str]:
    """Detect non-loopback IPv4 addresses on this host."""
    ips: list[str] = []

    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            primary = sock.getsockname()[0]
            if _is_valid_lan_ip(primary) and primary not in ips:
                ips.append(primary)
    except OSError:
        pass

    try:
        hostname = socket.gethostname()
        infos = socket.getaddrinfo(hostname, None, socket.AF_INET)
        for info in infos:
            ip = str(info[4][0])
            if _is_valid_lan_ip(ip) and ip not in ips:
                ips.append(ip)
    except OSError:
        pass

    return ips


def _format_origin(scheme: str, host: str, port: int | None = None) -> str:
    if port is None:
        return f"{scheme}://{host}"
    if (scheme == "http" and port == 80) or (scheme == "https" and port == 443):
        return f"{scheme}://{host}"
    return f"{scheme}://{host}:{port}"


def get_candidate_bases(request: Request, settings: Settings) -> list[str]:
    """Return all candidate base URLs (including root_path) for QR/share links."""
    root = settings.app_root_path
    candidates: list[str] = []

    if settings.public_base_url:
        candidates.append(f"{settings.public_base_url}{root}")
        return candidates

    req_scheme = request.url.scheme or "http"
    if settings.trust_proxy_headers:
        fwd_proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
        if fwd_proto in ("http", "https"):
            req_scheme = fwd_proto
    req_host = request.headers.get("host", "") or request.url.netloc or f"127.0.0.1:{settings.app_port}"
    port = settings.app_port
    if ":" in req_host:
        host_only, port_str = req_host.rsplit(":", 1)
        if port_str.isdigit():
            port = int(port_str)
    else:
        host_only = req_host

    if not host_only.startswith("127.") and host_only not in ("localhost", "testserver"):
        candidates.append(f"{req_scheme}://{req_host}{root}")

    for ip in detect_lan_ips():
        base = f"{_format_origin(req_scheme, ip, port)}{root}"
        if base not in candidates:
            candidates.append(base)

    fallback = f"{req_scheme}://{req_host}{root}"
    if fallback not in candidates:
        candidates.append(fallback)
    return candidates


def resolve_base_url(
    request: Request, settings: Settings, requested_base: str | None = None
) -> str:
    """Resolve the active base URL for generating share URLs and QR codes."""
    candidates = get_candidate_bases(request, settings)
    if requested_base:
        normalized = requested_base.strip().rstrip("/")
        if normalized in candidates:
            return normalized
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="无效的基地址参数",
        )
    return candidates[0]


def generate_qr_png(url: str) -> bytes:
    """Generate a PNG QR code image for the given URL."""
    qr = qrcode.QRCode(version=None, box_size=8, border=2)
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()
