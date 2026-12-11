from __future__ import annotations

"""
Minimal Brevo (ex-Sendinblue) transactional email client, standard library only.

API reference: https://developers.brevo.com/reference/send-transac-email
Known Brevo limitations handled here:
  * No inline (cid:) images: HTML must reference images by absolute URL.
  * Non-ASCII attachment filenames are not encoded reliably, so names are
    transliterated to ASCII (Greek -> Latin) before upload.
"""

import base64
import json
import re
import ssl
import time
import unicodedata
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

API_BASE = "https://api.brevo.com/v3"
DEFAULT_TIMEOUT = 60
MAX_RETRIES = 3

ALLOWED_ATTACHMENT_EXTENSIONS = {
    "xlsx", "xls", "ods", "docx", "docm", "doc", "csv", "pdf", "txt", "gif", "jpg", "jpeg",
    "png", "tif", "tiff", "rtf", "bmp", "cgm", "css", "shtml", "html", "htm", "zip", "xml",
    "ppt", "pptx", "tar", "ez", "ics", "mobi", "msg", "pub", "eps", "odt", "mp3", "m4a",
    "m4v", "wma", "ogg", "flac", "wav", "aif", "aifc", "aiff", "mp4", "mov", "avi", "mkv",
    "mpeg", "mpg", "wmv", "pkpass", "xlsm",
}

_GREEK_TO_LATIN = {
    "Α": "A", "Β": "V", "Γ": "G", "Δ": "D", "Ε": "E", "Ζ": "Z", "Η": "I", "Θ": "TH",
    "Ι": "I", "Κ": "K", "Λ": "L", "Μ": "M", "Ν": "N", "Ξ": "X", "Ο": "O", "Π": "P",
    "Ρ": "R", "Σ": "S", "Τ": "T", "Υ": "Y", "Φ": "F", "Χ": "CH", "Ψ": "PS", "Ω": "O",
    "α": "a", "β": "v", "γ": "g", "δ": "d", "ε": "e", "ζ": "z", "η": "i", "θ": "th",
    "ι": "i", "κ": "k", "λ": "l", "μ": "m", "ν": "n", "ξ": "x", "ο": "o", "π": "p",
    "ρ": "r", "σ": "s", "ς": "s", "τ": "t", "υ": "y", "φ": "f", "χ": "ch", "ψ": "ps",
    "ω": "o",
}

_GREEK_DIGRAPHS = (("ΟΥ", "OU"), ("Ου", "Ou"), ("ου", "ou"))

_EMBEDDED_IMAGE_RE = re.compile(r"<img\b[^>]*?\bsrc\s*=\s*[\"']\s*(data:|cid:)", re.IGNORECASE)


class BrevoError(Exception):
    def __init__(self, message: str, status: int | None = None, code: str | None = None):
        super().__init__(message)
        self.status = status
        self.code = code


@dataclass(frozen=True)
class BrevoSender:
    email: str
    name: str
    active: bool


def ascii_filename(name: str) -> str:
    """Transliterate a filename to ASCII so Brevo delivers it intact."""
    stem, dot, ext = name.rpartition(".")
    if not dot:
        stem, ext = name, ""
    # Strip accents first (ά -> α), then map Greek letters to Latin.
    decomposed = unicodedata.normalize("NFD", stem)
    stripped = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    for digraph, replacement in _GREEK_DIGRAPHS:
        stripped = stripped.replace(digraph, replacement)
    latin = "".join(_GREEK_TO_LATIN.get(ch, ch) for ch in stripped)
    latin = latin.encode("ascii", "ignore").decode("ascii")
    latin = re.sub(r"[^\w .()-]+", "_", latin).strip(" ._") or "attachment"
    return f"{latin}.{ext.lower()}" if ext else latin


def html_has_embedded_images(html: str) -> bool:
    return bool(_EMBEDDED_IMAGE_RE.search(html or ""))


_IP_RE = re.compile(r"\b(\d{1,3}(?:\.\d{1,3}){3}|[0-9a-f]{0,4}(?::[0-9a-f]{0,4}){2,7})\b", re.IGNORECASE)


def clean_api_key(api_key: str) -> str:
    """Remove whitespace and invisible characters a copy-paste can carry along."""
    return "".join(
        ch for ch in (api_key or "")
        if not ch.isspace() and unicodedata.category(ch) not in {"Cf", "Cc"}
    )


def api_key_problem(api_key: str) -> str | None:
    """Explain an obviously wrong key before calling Brevo, or None."""
    key = clean_api_key(api_key)
    if not key:
        return "Λείπει το Brevo API key."
    if key.startswith("xsmtpsib-"):
        return (
            "Αυτό είναι SMTP key, όχι API key. Στο Brevo πήγαινε "
            "Settings → SMTP & API → καρτέλα «API Keys» και δημιούργησε κλειδί που ξεκινά με xkeysib-."
        )
    return None


_PLAN_LABELS = {
    "subscription": "μηνιαίου πακέτου",
    "payAsYouGo": "προπληρωμένα",
    "free": "δωρεάν",
}


def email_credits(account: dict) -> tuple[int, list[tuple[str, int]]]:
    """Total email credits and a per-plan breakdown from GET /account.

    Brevo lists one entry per credit pool (monthly plan, prepaid credits, SMS…);
    only email pools count, and all of them can be spent by the API.
    """
    breakdown: list[tuple[str, int]] = []
    for plan in account.get("plan", []) or []:
        if plan.get("type") == "sms" or plan.get("creditsType") != "sendLimit":
            continue
        try:
            credits = int(float(plan.get("credits")))
        except (TypeError, ValueError):
            continue
        breakdown.append((_PLAN_LABELS.get(plan.get("type"), str(plan.get("type") or "λοιπά")), credits))
    return sum(c for _, c in breakdown), breakdown


def _fmt(n: int) -> str:
    return f"{n:,}".replace(",", ".")


def describe_email_credits(account: dict) -> str:
    total, breakdown = email_credits(account)
    if not breakdown:
        return ""
    if len(breakdown) == 1:
        return f"Διαθέσιμα emails: {_fmt(total)}"
    parts = " + ".join(f"{_fmt(c)} {label}" for label, c in breakdown)
    return f"Διαθέσιμα emails: {_fmt(total)} ({parts})"


class BrevoClient:
    def __init__(self, api_key: str, timeout: int = DEFAULT_TIMEOUT):
        problem = api_key_problem(api_key)
        if problem:
            raise BrevoError(problem)
        self.api_key = clean_api_key(api_key)
        self.timeout = timeout
        self._ssl = ssl.create_default_context()

    # ------------------------------------------------------------------ http
    def _request(self, method: str, path: str, payload: dict | None = None) -> dict:
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {"api-key": self.api_key, "accept": "application/json"}
        if data is not None:
            headers["content-type"] = "application/json"

        # Only GET is safe to repeat blindly. A POST that failed with 5xx or a
        # dropped connection may already have been delivered, so it is retried
        # only on 429 (request rejected before processing).
        idempotent = method == "GET"
        for attempt in range(1, MAX_RETRIES + 1):
            request = urllib.request.Request(API_BASE + path, data=data, headers=headers, method=method)
            try:
                with urllib.request.urlopen(request, timeout=self.timeout, context=self._ssl) as response:
                    body = response.read()
                    return json.loads(body) if body else {}
            except urllib.error.HTTPError as exc:
                retryable = exc.code == 429 or (idempotent and 500 <= exc.code < 600)
                if retryable and attempt < MAX_RETRIES:
                    time.sleep(self._retry_delay(exc, attempt))
                    continue
                raise self._to_error(exc) from None
            except urllib.error.URLError as exc:
                if idempotent and attempt < MAX_RETRIES:
                    time.sleep(2 * attempt)
                    continue
                raise BrevoError(f"Αποτυχία σύνδεσης με το Brevo: {exc.reason}") from None
        raise BrevoError("Αποτυχία επικοινωνίας με το Brevo.")

    @staticmethod
    def _retry_delay(exc: urllib.error.HTTPError, attempt: int) -> float:
        for header in ("Retry-After", "x-sib-ratelimit-reset"):
            value = exc.headers.get(header) if exc.headers else None
            if value:
                try:
                    return min(max(float(value), 1.0), 60.0)
                except ValueError:
                    pass
        return float(2 ** attempt)

    @staticmethod
    def _to_error(exc: urllib.error.HTTPError) -> BrevoError:
        code = None
        message = ""
        try:
            body = json.loads(exc.read() or b"{}")
            code = body.get("code")
            message = body.get("message") or ""
        except Exception:
            pass
        lowered = message.lower()
        if "ip address" in lowered or "authorised_ips" in lowered or "authorized_ips" in lowered:
            ip_match = _IP_RE.search(message)
            ip = f" ({ip_match.group(1)})" if ip_match else ""
            explanation = (
                f"Το Brevo μπλόκαρε την κλήση επειδή η διεύθυνση IP αυτού του υπολογιστή{ip} "
                "δεν είναι εγκεκριμένη. Στο Brevo πήγαινε Settings → Security → Authorised IPs "
                "και πρόσθεσε την IP ή απενεργοποίησε τον περιορισμό. Το API key είναι σωστό."
            )
        elif exc.code == 401 or code == "unauthorized":
            explanation = (
                "Το Brevo δεν αναγνωρίζει το API key. Έλεγξε ότι είναι API key (xkeysib-…) "
                "και όχι SMTP key, και ότι δεν έχει διαγραφεί ή απενεργοποιηθεί στο Brevo."
            )
        elif exc.code == 403 or code == "permission_denied":
            explanation = "Το API key δεν έχει δικαίωμα για αυτή την ενέργεια."
        else:
            explanation = ""
        detail = message or f"HTTP {exc.code}"
        text = f"{explanation}\nΑπάντηση Brevo: {detail}" if explanation else f"Brevo: {detail}"
        return BrevoError(text, status=exc.code, code=code)

    # ------------------------------------------------------------------- api
    def get_account(self) -> dict:
        return self._request("GET", "/account")

    def list_senders(self) -> list[BrevoSender]:
        result = self._request("GET", "/senders")
        return [
            BrevoSender(
                email=str(s.get("email", "")).strip(),
                name=str(s.get("name", "")).strip(),
                active=bool(s.get("active", False)),
            )
            for s in result.get("senders", [])
            if s.get("email")
        ]

    def send_email(
        self,
        sender_email: str,
        sender_name: str,
        recipient: str,
        subject: str,
        html: str,
        attachment_paths: list[str],
    ) -> str:
        if html_has_embedded_images(html):
            raise BrevoError(
                "Το Brevo δεν υποστηρίζει ενσωματωμένες εικόνες. "
                "Χρησιμοποίησε εικόνες με διαδικτυακό σύνδεσμο (https://…)."
            )
        sender = {"email": sender_email}
        if sender_name:
            sender["name"] = sender_name[:70]
        payload: dict = {
            "sender": sender,
            "to": [{"email": recipient}],
            "subject": subject,
            "htmlContent": html or "<p></p>",
        }
        attachments = []
        for path in attachment_paths:
            p = Path(path)
            ext = p.suffix.lower().lstrip(".")
            if ext not in ALLOWED_ATTACHMENT_EXTENSIONS:
                raise BrevoError(f"Το Brevo δεν δέχεται συνημμένα τύπου .{ext}: {p.name}")
            attachments.append({
                "name": ascii_filename(p.name),
                "content": base64.b64encode(p.read_bytes()).decode("ascii"),
            })
        if attachments:
            payload["attachment"] = attachments

        result = self._request("POST", "/smtp/email", payload)
        return str(result.get("messageId", ""))
