"""Customization tests reuse the Sale fixtures for the payment-method integration checks (POS checkout, customer payment)."""
from tests.sale.conftest import checkout, customers, sale  # noqa: F401
from tests.settings.conftest import default_config, sale_config  # noqa: F401
