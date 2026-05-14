from app.agents.composer import SceneComposer
from app.agents.director import DirectorAgent
from app.config import Settings
from app.memory.context_builder import ContextBuilder
from app.services.llm import FakeLLMClient
from app.services.world_state import WorldStateManager


def test_director_agent_returns_structured_output():
    settings = Settings()
    agent = DirectorAgent(settings, FakeLLMClient(), ContextBuilder(settings))
    state = WorldStateManager().create_initial_state("noir")

    output = agent.run(state, {}, "Осмотреть конверт")

    assert output.narrative_directive


def test_scene_composer_returns_choices():
    settings = Settings()
    composer = SceneComposer(settings, FakeLLMClient(), ContextBuilder(settings))
    state = WorldStateManager().create_initial_state("noir")

    scene = composer.run(state, "Продолжить расследование", {}, {}, "Осмотреть конверт")

    assert len(scene.action_choices) >= 3

