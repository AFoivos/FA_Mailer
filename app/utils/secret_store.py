from __future__ import annotations

"""
Store secrets (e.g. the Brevo API key) in Windows Credential Manager.

Every function fails soft: on non-Windows systems or any Credential Manager
error, load returns "" and save/delete return False, so the app keeps working
and the user simply re-enters the secret.
"""

TARGET_PREFIX = "AF Mailer/"


def _target(name: str) -> str:
    return TARGET_PREFIX + name


def load_secret(name: str) -> str:
    try:
        import win32cred

        cred = win32cred.CredRead(_target(name), win32cred.CRED_TYPE_GENERIC)
        blob = cred.get("CredentialBlob") or b""
        return blob.decode("utf-16-le") if isinstance(blob, bytes) else str(blob)
    except Exception:
        return ""


def save_secret(name: str, secret: str) -> bool:
    try:
        import win32cred

        win32cred.CredWrite(
            {
                "Type": win32cred.CRED_TYPE_GENERIC,
                "TargetName": _target(name),
                "UserName": name,
                "CredentialBlob": secret,
                "Persist": win32cred.CRED_PERSIST_LOCAL_MACHINE,
            },
            0,
        )
        return True
    except Exception:
        return False


def delete_secret(name: str) -> bool:
    try:
        import win32cred

        win32cred.CredDelete(_target(name), win32cred.CRED_TYPE_GENERIC, 0)
        return True
    except Exception:
        return False
