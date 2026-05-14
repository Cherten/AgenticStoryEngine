from app.models.game_state import GameState
from app.services.world_state import WorldStateManager


def test_game_state_serializes_round_trip():
    state = WorldStateManager().create_initial_state("noir", "normal", "ru")

    restored = GameState.from_json(state.to_json())

    assert restored.session_meta.genre == state.session_meta.genre
    assert restored.world_state.current_location == "Отель Астория"
    assert restored.current_scene_text
    assert restored.current_action_choices == ["Осмотреться", "Поговорить с ближайшим NPC", "Изучить улику"]
    assert restored.active_characters()

