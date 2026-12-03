"""The HMAC key must not ship in the source: two runs without a shared key cannot forge each other's receipts."""

from reactive_sentinel.attestation import ReactiveAttestationSigner


def test_without_a_shared_key_receipts_do_not_cross_verify(monkeypatch):
    monkeypatch.delenv("SENTINEL_HMAC_KEY", raising=False)
    receipt = ReactiveAttestationSigner().sign("evt-1", 84532, 84532, True)
    assert ReactiveAttestationSigner().verify(receipt) is False


def test_a_shared_key_from_the_environment_verifies(monkeypatch):
    monkeypatch.setenv("SENTINEL_HMAC_KEY", "operator-key")
    receipt = ReactiveAttestationSigner().sign("evt-1", 84532, 84532, True)
    assert ReactiveAttestationSigner().verify(receipt) is True
