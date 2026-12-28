"""Webhook payloads follow the endpoint's API version, so the readers accept the old and the new field locations.
Checkout creates carry an idempotency key that repeats only for the same request inside one window."""
from app.payments import stripe_api


def test_invoice_subscription_old_and_new_shapes():
    assert stripe_api.invoice_subscription_id({"subscription": "sub_old"}) == "sub_old"
    assert stripe_api.invoice_subscription_id({"subscription": {"id": "sub_exp"}}) == "sub_exp"
    new = {"parent": {"type": "subscription_details",
                      "subscription_details": {"subscription": "sub_new", "metadata": {"user_id": "u1"}}}}
    assert stripe_api.invoice_subscription_id(new) == "sub_new"
    assert stripe_api.invoice_subscription_metadata(new) == {"user_id": "u1"}
    assert stripe_api.invoice_subscription_metadata({"subscription_details": {"metadata": {"user_id": "u2"}}}) == {"user_id": "u2"}
    assert stripe_api.invoice_subscription_id({}) == ""
    assert stripe_api.invoice_subscription_metadata({"parent": None}) == {}


def test_subscription_period_end_old_and_new_shapes():
    assert stripe_api.subscription_period_end({"current_period_end": 100}) == 100
    assert stripe_api.subscription_period_end({"items": {"data": [{"current_period_end": 200}, {"current_period_end": 300}]}}) == 300
    assert stripe_api.subscription_period_end({}) is None


def test_idempotency_key_same_request_same_window_only():
    form = {"mode": "payment", "line_items[0][price_data][unit_amount]": "500", "expires_at": "1"}
    a = stripe_api.form_idempotency_key("checkout", form, now=1_000_000)
    b = stripe_api.form_idempotency_key("checkout", {**form, "expires_at": "2"}, now=1_000_010)
    assert a == b  # expires_at differs on every call and is ignored
    changed = stripe_api.form_idempotency_key("checkout", {**form, "line_items[0][price_data][unit_amount]": "600"}, now=1_000_000)
    assert changed != a
    later = stripe_api.form_idempotency_key("checkout", form, now=1_000_000 + stripe_api.IDEMPOTENCY_WINDOW_SECONDS)
    assert later != a


def test_headers_carry_key_and_connected_account():
    class S:
        stripe_secret_key = "sk_test_x"
    h = stripe_api._headers(S(), "k1", "acct_1")
    assert h["Idempotency-Key"] == "k1" and h["Stripe-Account"] == "acct_1"
    assert "Idempotency-Key" not in stripe_api._headers(S())
