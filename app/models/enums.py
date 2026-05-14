from enum import StrEnum


class Genre(StrEnum):
    NOIR = "noir"
    FANTASY = "fantasy"
    SCIFI = "scifi"


class Difficulty(StrEnum):
    EASY = "easy"
    NORMAL = "normal"
    HARD = "hard"


class Language(StrEnum):
    RU = "ru"
    EN = "en"


class StoryPhase(StrEnum):
    EXPOSITION = "EXPOSITION"
    RISING_ACTION = "RISING_ACTION"
    CLIMAX = "CLIMAX"
    FALLING_ACTION = "FALLING_ACTION"
    RESOLUTION = "RESOLUTION"


class Health(StrEnum):
    HEALTHY = "healthy"
    WOUNDED = "wounded"
    CRITICAL = "critical"


class CharacterRole(StrEnum):
    ALLY = "ally"
    ANTAGONIST = "antagonist"
    NEUTRAL = "neutral"

