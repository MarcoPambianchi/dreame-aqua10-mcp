"""A repeated key must not confirm a setting using just its first entry."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import dreame_cli.settings as settings


@pytest.mark.parametrize(
    "entries",
    [
        '[{"k":"StainIdentify","v":2},{"k":"StainIdentify","v":1}]',
        '[{"k":"StainIdentify","v":2},{"k":"StainIdentify","v":2}]',
        '[{"k":"StainIdentify","v":2},null]',
        '[{"k":"StainIdentify","v":2},{"k":"StainIdentify"}]',
    ],
)
def test_ambiguous_property_is_not_a_confirmation(entries, monkeypatch):
    d = Mock()
    d.get_props.return_value = {"4.50": entries}
    d.set_props.return_value = [{"code": 0}]
    monkeypatch.setattr(settings._confirm.retry, "sleep", lambda _: None)
    with pytest.raises(settings.SettingWriteUnconfirmed):
        settings.write(d, SimpleNamespace(name="stain_avoidance"), 2)
    assert d.set_props.call_count == 1
