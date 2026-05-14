from app.config import Settings
from app.services.session_manager import SessionManager
from app.services.world_state import WorldStateManager


def test_session_manager_saves_and_loads_state(tmp_path):
    settings = Settings(sqlite_db_path=str(tmp_path / "story.db"))
    manager = SessionManager(settings)
    state = WorldStateManager().create_initial_state("fantasy")
    state.session_meta.turn_number = 3

    manager.save_state(state)
    loaded = manager.load_state(state.session_meta.session_id)

    assert loaded.session_meta.turn_number == 3
    assert manager.list_sessions()[0].session_id == state.session_meta.session_id

