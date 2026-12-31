import pytest

from ebx_studio.core.faults import Fault, FaultCode
from ebx_studio.ui.i18n.fault_text import fault_text


@pytest.mark.parametrize("language", ["vi", "en"])
@pytest.mark.parametrize("code", FaultCode)
def test_every_fault_has_a_reason(language, code):
    text = fault_text(Fault(code, actual=1.0, limit=2.0), language)
    assert text and "{" not in text
