"""Bound imported content before validation and encrypt rows before persistence."""

import hmac
import json
import os
import re
import unicodedata
from typing import Any

SECRET_FIELDS = {
    "password",
    "passcode",
    "secret",
    "apikey",
    "accesstoken",
    "refreshtoken",
    "authorization",
    "credential",
    "credentials",
    "ssn",
    "socialsecuritynumber",
    "cardnumber",
    "cvv",
    "pin",
    "routingnumber",
    "accountnumber",
    "rawbody",
    "rawemail",
}
SECRET_TEXT = re.compile(
    r"(?i)(?:\b\d{3}[- ]\d{2}[- ]\d{4}\b|-----BEGIN [A-Z ]*PRIVATE KEY-----|"
    r"\bBearer\s+[A-Za-z0-9_.-]{12,}|"
    r"\b(?:sk-(?:proj-)?|gh[pousr]_|github_pat_|AKIA|xox[baprs]-)[A-Za-z0-9_-]{12,}|"
    r"\b(?:password|api[ _-]?key|access[ _-]?token|account[ _-]?(?:number|no\.?)|"
    r"routing[ _-]?(?:number|no\.?)|ssn)\s*[:=]\s*['\"]?[^ \t\r\n'\"]{3,})"
)
LONG_NUMBER = re.compile(r"(?<!\w)\d(?:[ -]?\d){12,18}(?!\w)")
BANK_NUMBER = re.compile(
    r"(?i)\b(?:account|routing)[ _-]?(?:number|no\.?)\s*(?:[:=]|is)?\s*\d(?:[ -]?\d){5,17}\b"
)
UUID_TEXT = re.compile(r"(?i)[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
UUID_FIELDS = {"id", "supersedes", "task_id", "claim_id", "lead_id"}


class SensitiveData(ValueError):
    pass


class PayloadLimit(ValueError):
    pass


def card_number(text: str) -> bool:
    digits = [int(character) for character in text if character.isascii() and character.isdigit()]
    if len(digits) < 13 or len(set(digits)) == 1:
        return False
    total = 0
    for index, digit in enumerate(reversed(digits)):
        doubled = digit * 2 if index % 2 else digit
        total += doubled - 9 if doubled > 9 else doubled
    return total % 10 == 0


def check_sensitive(value: object) -> None:
    pending = [(value, 0)]
    count = 0
    while pending:
        item, depth = pending.pop()
        count += 1
        if depth > 12 or count > 5000:
            raise PayloadLimit("Record exceeds the structural limit.")
        if isinstance(item, dict):
            for key, child in item.items():
                normalized = unicodedata.normalize("NFKC", str(key)).lower()
                if re.sub(r"[^a-z]", "", normalized) in SECRET_FIELDS:
                    raise SensitiveData("Credential or restricted identity field detected.")
                if key in UUID_FIELDS and isinstance(child, str) and UUID_TEXT.fullmatch(child):
                    continue
                pending.extend(((key, depth + 1), (child, depth + 1)))
        elif isinstance(item, list):
            pending.extend((child, depth + 1) for child in item)
        elif isinstance(item, str):
            item = unicodedata.normalize("NFKC", item).replace("‑", "-").replace("–", "-")
            if (
                SECRET_TEXT.search(item)
                or BANK_NUMBER.search(item)
                or any(card_number(match[0]) for match in LONG_NUMBER.finditer(item))
            ):
                raise SensitiveData("Credential or restricted identity data detected.")


def canonical(value: object) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
    ).encode()


class Vault:
    def __init__(self, key: bytes):
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM

        if len(key) != 32:
            raise ValueError("Jarvis bridge needs a 32-byte encryption key.")
        self.cipher = AESGCM(key)
        self.index_key = hmac.digest(key, b"jarvis-private-index-v1", "sha256")

    def index(self, context: str, value: str) -> str:
        return hmac.digest(self.index_key, canonical([context, value]), "sha256").hex()

    def seal(self, value: object, context: str) -> bytes:
        nonce = os.urandom(12)
        return nonce + self.cipher.encrypt(nonce, canonical(value), context.encode())

    def open(self, value: bytes, context: str) -> Any:
        from cryptography.exceptions import InvalidTag

        try:
            return json.loads(self.cipher.decrypt(value[:12], value[12:], context.encode()))
        except InvalidTag as exc:
            raise ValueError("The bridge encryption key does not match this database.") from exc
