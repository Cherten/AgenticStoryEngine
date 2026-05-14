from __future__ import annotations

import time
from typing import Any, TypedDict

from app.agents.character import CharacterAgent
from app.agents.composer import SceneComposer
from app.agents.director import DirectorAgent
from app.config import Settings, get_settings
from app.memory.context_builder import ContextBuilder
from app.memory.memory_manager import MemoryManager
from app.models.agent_outputs import CharacterOutput, DirectorOutput, SceneOutput
from app.models.game_state import GameState
from app.services.guardrails import GuardrailsService
from app.services.image_gen import ImageGenerator
from app.services.llm import LLMClient
from app.services.retriever import RetrieverService
from app.services.session_manager import SessionManager
from app.services.world_state import WorldStateManager

try:
    from langgraph.graph import END, StateGraph
except Exception:  # pragma: no cover - only used when dependency is absent
    END = "__end__"
    StateGraph = None


class GraphState(TypedDict, total=False):
    session_id: str
    player_action: str
    raw_input: str
    clean_input: str | None
    input_rejected: bool
    game_state: GameState | None
    rag_context: dict | None
    director_output: DirectorOutput | None
    character_outputs: dict[str, CharacterOutput] | None
    scene_output: SceneOutput | None
    content_approved: bool
    guardrail_retries: int
    image_url: str | None
    image_requested: bool
    turn_start_time: float
    error: str | None
    llm_calls: list[dict]


class StoryEngine:
    def __init__(
        self,
        settings: Settings | None = None,
        llm: LLMClient | Any | None = None,
        sessions: SessionManager | None = None,
        retriever: RetrieverService | None = None,
    ):
        self.settings = settings or get_settings()
        self.llm = llm or LLMClient(self.settings)
        self.sessions = sessions or SessionManager(self.settings)
        self.world = WorldStateManager()
        self.retriever = retriever or RetrieverService(self.settings, self.llm)
        self.context = ContextBuilder(self.settings)
        self.memory = MemoryManager(self.settings, self.sessions, self.retriever)
        self.guardrails = GuardrailsService(self.settings)
        self.images = ImageGenerator(self.settings)
        self.director = DirectorAgent(self.settings, self.llm, self.context)
        self.character = CharacterAgent(self.settings, self.llm, self.context)
        self.composer = SceneComposer(self.settings, self.llm, self.context)

    def start_session(self, genre: str, difficulty: str = "normal", language: str = "ru") -> GameState:
        state = self.world.create_initial_state(genre, difficulty, language)
        self.retriever.init_world_lore(state.session_meta.session_id, self.world.lore_documents(genre))
        self.sessions.save_state(state)
        return state

    def step(self, session_id: str, raw_input: str) -> GraphState:
        state: GraphState = {
            "session_id": session_id,
            "raw_input": raw_input,
            "player_action": raw_input,
            "guardrail_retries": 0,
            "turn_start_time": time.perf_counter(),
            "llm_calls": [],
            "input_rejected": False,
            "content_approved": False,
            "image_requested": False,
        }
        for node in (
            self.sanitize_input,
            self.load_state_and_context,
            self.run_director_agent,
            self.run_character_agents,
            self.run_scene_composer,
            self.run_content_guard,
            self.run_image_gen_if_needed,
            self.save_state,
            self.render_scene,
            self.run_eval,
        ):
            state = node(state)
            if state.get("input_rejected") or state.get("error"):
                break
            if node == self.run_content_guard and not state.get("content_approved"):
                while state.get("guardrail_retries", 0) <= self.settings.guardrail_max_retries:
                    state = self.run_scene_composer(state)
                    state = self.run_content_guard(state)
                    if state.get("content_approved"):
                        break
                if not state.get("content_approved"):
                    state["scene_output"] = self.guardrails.safe_scene()
                    state["content_approved"] = True
        return state

    def sanitize_input(self, state: GraphState) -> GraphState:
        result = self.guardrails.sanitize_input(state["raw_input"])
        state["clean_input"] = result.clean_input
        state["player_action"] = result.clean_input
        state["input_rejected"] = result.rejected
        if result.rejected:
            state["scene_output"] = SceneOutput.rejection("Действие не распознано, попробуйте иначе.")
        return state

    def load_state_and_context(self, state: GraphState) -> GraphState:
        game_state = self.sessions.load_state(state["session_id"])
        query = state.get("clean_input") or ""
        current_turn = game_state.session_meta.turn_number
        character_memory = {
            name: self.retriever.query_character_memory(query, name, game_state.session_meta.session_id, current_turn)
            for name in game_state.active_characters()
        }
        state["game_state"] = game_state
        state["rag_context"] = {
            "lore": self.retriever.query_lore(query, game_state.session_meta.session_id),
            "events": self.retriever.query_events(query, game_state.session_meta.session_id, current_turn),
            "characters": character_memory,
        }
        return state

    def run_director_agent(self, state: GraphState) -> GraphState:
        game_state = self._game_state(state)
        output = self.director.run(game_state, state.get("rag_context") or {}, state["player_action"])
        game_state.story_arc.tension_level = max(0, min(10, game_state.story_arc.tension_level + output.tension_delta))
        if output.arc_update and output.arc_update.new_phase:
            game_state.story_arc.phase = output.arc_update.new_phase
            game_state.story_arc.turns_in_current_phase = 0
        if output.arc_update and output.arc_update.plot_point_hit:
            game_state.story_arc.plot_points_hit.append(output.arc_update.plot_point_hit)
        state["director_output"] = output
        state["image_requested"] = output.should_generate_image
        return state

    def run_character_agents(self, state: GraphState) -> GraphState:
        game_state = self._game_state(state)
        director = state["director_output"]
        outputs = {}
        for name in game_state.active_characters():
            directive = director.npc_directives.get(name, "React consistently to the current scene.")
            outputs[name] = self.character.run(
                game_state,
                name,
                directive,
                (state.get("rag_context") or {}).get("characters", {}).get(name, []),
                state["player_action"],
            )
        state["character_outputs"] = outputs
        return state

    def run_scene_composer(self, state: GraphState) -> GraphState:
        director = state["director_output"]
        scene = self.composer.run(
            self._game_state(state),
            director.narrative_directive,
            {key: value.model_dump() for key, value in (state.get("character_outputs") or {}).items()},
            state.get("rag_context") or {},
            state["player_action"],
            safe_mode=state.get("guardrail_retries", 0) > 0,
        )
        state["scene_output"] = scene
        state["image_requested"] = bool(scene.image_prompt and director.should_generate_image)
        return state

    def run_content_guard(self, state: GraphState) -> GraphState:
        result = self.guardrails.validate_output(state["scene_output"])
        state["content_approved"] = result.is_safe
        if not result.is_safe:
            state["guardrail_retries"] = state.get("guardrail_retries", 0) + 1
        return state

    def run_image_gen_if_needed(self, state: GraphState) -> GraphState:
        if not state.get("image_requested"):
            return state
        game_state = self._game_state(state)
        scene = state["scene_output"]
        image = self.images.generate(
            scene.image_prompt or "",
            game_state.session_meta.genre.value,
            game_state.image_count,
        )
        state["image_url"] = image.url
        if image.url:
            game_state.image_count += 1
        return state

    def save_state(self, state: GraphState) -> GraphState:
        game_state = self._game_state(state)
        scene = state["scene_output"]
        character_actions = {
            name: output.action for name, output in (state.get("character_outputs") or {}).items()
        }
        self.world.apply_updates(
            game_state,
            scene.world_state_updates,
            state["player_action"],
            scene.scene_text,
            scene.action_choices,
            state.get("image_url"),
            character_actions,
        )
        self.memory.update_after_turn(game_state, scene, character_actions)
        latency = int((time.perf_counter() - state["turn_start_time"]) * 1000)
        self.sessions.log_turn(game_state, state["player_action"], scene.scene_text, scene.world_state_updates, latency)
        return state

    def render_scene(self, state: GraphState) -> GraphState:
        return state

    def run_eval(self, state: GraphState) -> GraphState:
        return state

    def _game_state(self, state: GraphState) -> GameState:
        game_state = state.get("game_state")
        if game_state is None:
            raise RuntimeError("Game state is not loaded")
        return game_state


def route_after_sanitize(state: GraphState) -> str:
    return END if state.get("input_rejected") else "load_state"


def route_after_guard(state: GraphState) -> str:
    if state.get("content_approved"):
        return "generate_image" if state.get("image_requested") else "save_state"
    if state.get("guardrail_retries", 0) < 2:
        return "compose"
    return "save_state"


def route_after_image(state: GraphState) -> str:
    return "save_state"


def build_game_graph(engine: StoryEngine | None = None):
    if StateGraph is None:
        return engine or StoryEngine()
    engine = engine or StoryEngine()
    graph = StateGraph(GraphState)
    graph.add_node("sanitize", engine.sanitize_input)
    graph.add_node("load_state", engine.load_state_and_context)
    graph.add_node("director", engine.run_director_agent)
    graph.add_node("characters", engine.run_character_agents)
    graph.add_node("compose", engine.run_scene_composer)
    graph.add_node("guard", engine.run_content_guard)
    graph.add_node("generate_image", engine.run_image_gen_if_needed)
    graph.add_node("save_state", engine.save_state)
    graph.add_node("render", engine.render_scene)
    graph.add_node("evaluate", engine.run_eval)
    graph.set_entry_point("sanitize")
    graph.add_conditional_edges("sanitize", route_after_sanitize, {END: END, "load_state": "load_state"})
    graph.add_edge("load_state", "director")
    graph.add_edge("director", "characters")
    graph.add_edge("characters", "compose")
    graph.add_edge("compose", "guard")
    graph.add_conditional_edges(
        "guard",
        route_after_guard,
        {"compose": "compose", "generate_image": "generate_image", "save_state": "save_state"},
    )
    graph.add_conditional_edges("generate_image", route_after_image, {"save_state": "save_state"})
    graph.add_edge("save_state", "render")
    graph.add_edge("render", "evaluate")
    graph.add_edge("evaluate", END)
    return graph.compile()

