import pytest
from pydantic import ValidationError

from app.modules.customers.schemas import CustomerContact


def test_customer_contact_normalizes_nigerian_local_phone_and_email():
    contact = CustomerContact(
        full_name="  Ada   Obi ",
        phone_number="0803 123 4567",
        email=" Ada@Example.COM ",
    )
    assert contact.full_name == "Ada Obi"
    assert contact.phone_number == "+2348031234567"
    assert contact.email == "ada@example.com"


@pytest.mark.parametrize("phone", ["123", "+0001234567", "0803123456", "080312345678"])
def test_customer_contact_rejects_invalid_phone(phone):
    with pytest.raises(ValidationError):
        CustomerContact(
            full_name="Ada Obi", phone_number=phone, email="ada@example.com"
        )
