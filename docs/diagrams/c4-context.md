# C4 Context Diagram — Agentic Story Engine

Система, пользователь, внешние сервисы и границы.

```mermaid
C4Context
    title System Context — Agentic Story Engine

    Person(player, "Игрок", "Пользователь, проходящий интерактивную историю через веб-интерфейс")

    System(ase, "Agentic Story Engine", "Мультиагентная система генерации интерактивного нарратива в формате RPG с иллюстрациями")

    System_Ext(openai, "OpenAI API", "GPT-4o-mini для генерации текста, text-embedding-3-small для embeddings")
    System_Ext(dalle, "DALL-E 3 API", "Генерация иллюстраций к ключевым сценам")
    System_Ext(langsmith, "LangSmith", "Трейсинг и мониторинг агентов (опционально)")

    Rel(player, ase, "Выбирает действия, вводит команды", "HTTPS / WebSocket")
    Rel(ase, player, "Отображает сцены, иллюстрации, варианты действий")
    Rel(ase, openai, "Генерация текста, embeddings, модерация", "HTTPS REST API")
    Rel(ase, dalle, "Генерация иллюстраций по промпту", "HTTPS REST API")
    Rel(ase, langsmith, "Отправка трейсов и метрик", "HTTPS")
```

## Границы системы

| Внутри системы | Вне системы |
|---|---|
| Оркестрация агентов | Генерация текста (OpenAI) |
| Управление состоянием мира | Генерация изображений (DALL-E) |
| RAG / Knowledge Base | Трейсинг (LangSmith) |
| Content Guardrails | Браузер игрока |
| Сессионное хранилище | |
| Web UI | |

## Потоки данных через границу

| Направление | Данные | Чувствительность |
|---|---|---|
| ASE → OpenAI | System prompts + контекст сцены + пользовательский ввод (sanitized) | Низкая (нет PII, вымышленный контент) |
| OpenAI → ASE | Сгенерированный текст | Низкая |
| ASE → DALL-E | Промпт изображения (сформирован системой, без raw user input) | Низкая |
| DALL-E → ASE | Изображение (URL/bytes) | Нет |
| ASE → LangSmith | Трейсы вызовов, метрики, логи | Низкая (нет PII) |
| Player → ASE | Текст действия (max 500 символов) | Низкая |
| ASE → Player | HTML-страница: текст сцены + изображение + варианты | Нет |
