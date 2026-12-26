"""The room inventory should preserve the material used to choose water levels."""

from types import SimpleNamespace

import dreame_cli.maps as maps


def test_materials_include_hidden_rooms_and_plank_direction():
    for material, direction, expected in [(1, 90, (1, 90)), (1, 0, (1, 0)), (2, 90, (2, None)), (None, 0, (0, None))]:
        seg = SimpleNamespace(
            name="Kitchen", custom_name=None, type=4, neighbors=[], visibility=False,
            floor_material=material, floor_material_direction=direction,
        )
        room = maps._room(7, seg, None)
        assert (room.floor_material, room.floor_direction) == expected
        assert maps.floor_entries(SimpleNamespace(segments={7: seg}))[7] == expected
        assert room.hidden


def test_snapshot_uses_single_inventory_and_preserves_hidden_room(monkeypatch):
    calls = []
    data = SimpleNamespace(
        map_id=31, version=2, charger_position=None, cleaning_sequence={"1": 1},
        segments={
            i: SimpleNamespace(
                name=f"Room {i}", custom_name=None, type=0, neighbors=[], visibility=i == 1,
                floor_material=i, floor_material_direction=0,
            ) for i in (1, 2)
        },
    )

    def decoded(device):
        calls.append(device)
        return {"curr_id": 31}, [({"name": "Ground floor", "angle": "90"}, data)]

    monkeypatch.setattr(maps, "_decoded", decoded)
    rooms, grids = maps.fetch_with_data("device")
    assert calls == ["device"] and grids[31] is data
    assert rooms[0].rotation == 90 and rooms[0].order == [1]
    assert maps.floor_payload(31, maps.floor_entries(data)) == {
        "nsm": {"1": {"material": 1, "direction": 0}, "2": {"material": 2}}, "mapid": 31
    }
    assert rooms[0].rooms[1].hidden
    assert maps.order_payload([5, 4], True) == {"cleanareaorder": [{"5": 1}, {"4": 2}]}
    assert maps.order_payload([5, 4], False) == {"cleanOrder": [5, 4]}
    assert maps.fetch("device") == rooms
