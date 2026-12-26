"""Test sans robot de la lecture ponctuelle d'une configuration avec raccourcis."""

from types import SimpleNamespace
from unittest.mock import Mock

import dreame_cli.settings as settings


def test_headless_does_not_start_background_updates_or_lookup_shortcuts(monkeypatch):
    updates = Mock()
    shortcuts = Mock()

    class Reader:
        capability = SimpleNamespace(loaded=True)
        schedule_update = updates
        reload_shortcuts = shortcuts

        def _handle_properties(self, properties):
            self.data = properties
            self.schedule_update(3, True)
            self.reload_shortcuts(True)

    monkeypatch.setattr(settings, "DreameVacuumDevice", lambda *a, **k: Reader())
    monkeypatch.setattr(settings, "DreameVacuumDeviceInfo", lambda value: value)
    monkeypatch.setattr(settings, "_read_all", lambda device: [{"did": "53", "value": "[{}]"}])
    device = SimpleNamespace(did="1", device_info=lambda: {})
    reader = settings.headless(device)
    assert reader.data == [{"did": "53", "value": "[{}]"}]
    updates.assert_not_called()
    shortcuts.assert_not_called()
