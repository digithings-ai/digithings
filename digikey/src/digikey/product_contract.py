"""Claim constants reserved for opt-in product-session consumers."""

import os

PRODUCT_AUDIENCE = "digikey-product"
PRODUCT_PRINCIPAL = "product_session"


def product_issuer() -> str:
    """Use the same issuer as machine and license issuance."""
    return (os.environ.get("DIGIKEY_ISSUER") or "http://127.0.0.1:8005").rstrip("/")
