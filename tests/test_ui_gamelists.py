from __future__ import annotations

import pytest

from fakes import FakeTwitch

GAMES = ["Game A", "Game B", "Game C"]


@pytest.mark.parametrize("name", ["priority", "exclude"])
def test_deleting_after_adding_a_listed_game_again_deletes_that_game(window, name):
    fake = FakeTwitch()
    setattr(fake.settings, name, type(getattr(fake.settings, name))(GAMES))
    panel = window(fake).settings
    listbox = getattr(panel, f"_{name}_list")
    listbox.selection_set(0)
    getattr(panel, f"_{name}_entry").insert("end", "Game C")
    getattr(panel, f"{name}_add")()

    assert listbox.curselection() == (2,)

    getattr(panel, f"{name}_delete")()

    assert sorted(getattr(fake.settings, name)) == ["Game A", "Game B"]
