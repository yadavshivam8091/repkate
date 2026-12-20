from __future__ import annotations

from repkate_backend.common import pii_crypto
from repkate_backend.modules.user_service.models import Account, User, UserProfile


def test_pii_encryption_round_trip_is_randomized() -> None:
    first = pii_crypto.encrypt("owner@example.com")
    second = pii_crypto.encrypt("owner@example.com")

    assert first is not None
    assert second is not None
    assert first.startswith("pii:v1:")
    assert second.startswith("pii:v1:")
    assert first != second
    assert first != "owner@example.com"
    assert pii_crypto.decrypt(first) == "owner@example.com"
    assert pii_crypto.decrypt(second) == "owner@example.com"


def test_pii_blind_indexes_are_stable_after_normalization() -> None:
    owner_hash = pii_crypto.hash_lookup("Owner@Example.COM", normalizer="email")
    normalized_owner_hash = pii_crypto.hash_lookup("owner@example.com", normalizer="email")
    assert owner_hash == normalized_owner_hash
    assert pii_crypto.hash_lookup("+91 98765-43210", normalizer="phone") == pii_crypto.hash_lookup(
        "+919876543210", normalizer="phone"
    )
    assert pii_crypto.hash_lookup("27aapfu0939f1zv", normalizer="gst") == pii_crypto.hash_lookup(
        "27AAPFU0939F1ZV", normalizer="gst"
    )


def test_user_model_encrypts_email_and_keeps_lookup_hash() -> None:
    user = User(
        id="usr_test",
        email="Owner@Example.COM",
        password_hash="$argon2id$test",
    )

    assert user.email == "owner@example.com"
    assert user._email != "owner@example.com"
    assert user._email.startswith("pii:v1:")
    assert user.email_hash == pii_crypto.hash_lookup("owner@example.com", normalizer="email")


def test_account_model_encrypts_contact_and_tax_pii() -> None:
    account = Account(
        id="acct_test",
        account_type="organization",
        email="Billing@Example.COM",
        phone="+91 98765-43210",
        country="IN",
        company_name="Acme Pvt Ltd",
        gst_number="27aapfu0939f1zv",
    )

    assert account.email == "billing@example.com"
    assert account.phone == "+919876543210"
    assert account.company_name == "Acme Pvt Ltd"
    assert account.gst_number == "27AAPFU0939F1ZV"
    assert account._email.startswith("pii:v1:")
    assert account._phone is not None and account._phone.startswith("pii:v1:")
    assert account._company_name is not None and account._company_name.startswith("pii:v1:")
    assert account._gst_number is not None and account._gst_number.startswith("pii:v1:")
    assert account.email_hash == pii_crypto.hash_lookup("billing@example.com", normalizer="email")
    assert account.phone_hash == pii_crypto.hash_lookup("+919876543210", normalizer="phone")
    assert account.gst_number_hash == pii_crypto.hash_lookup("27AAPFU0939F1ZV", normalizer="gst")


def test_user_profile_model_encrypts_profile_pii() -> None:
    profile = UserProfile(
        id="uprof_test",
        user_id="usr_test",
        first_name="Rajesh",
        last_name="Shah",
        phone="+91 98765-43210",
        timezone="UTC",
    )

    assert profile.first_name == "Rajesh"
    assert profile.last_name == "Shah"
    assert profile.phone == "+919876543210"
    assert profile._first_name is not None and profile._first_name.startswith("pii:v1:")
    assert profile._last_name is not None and profile._last_name.startswith("pii:v1:")
    assert profile._phone is not None and profile._phone.startswith("pii:v1:")
