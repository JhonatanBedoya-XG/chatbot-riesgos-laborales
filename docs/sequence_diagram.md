# Diagramas de secuencia

Muestran cómo viaja una petición por las capas de la aplicación:
`routes.py` (controlador) → `services.py` (lógica) → base de datos / proveedor del modelo (OpenAI por defecto, o Gemini con `LLM_PROVIDER=gemini`).

Cuando una capa lanza un error, `error_handlers.py` lo convierte en la respuesta común `{"error": {code, message, details, path}}` y lo registra en el log. En los diagramas, cada respuesta de error indica su HTTP y su `code`.

## POST /ask — flujo principal

```mermaid
sequenceDiagram
    autonumber
    actor Client as Cliente
    participant API as FastAPI<br/>routes.py
    participant Service as services.py
    participant DB as SQLite<br/>database.db
    participant AI as openai_client.py
    participant OpenAI as Proveedor del modelo (OpenAI o Gemini)

    Client->>API: POST /ask {username, message}
    Note over API: Pydantic valida el JSON<br/>(formato inválido → 422 VALIDATION_ERROR)
    API->>Service: ask_chatbot(session, username, message)
    Service->>DB: SELECT user WHERE username
    alt El usuario no existe
        DB-->>Service: vacío
        Service-->>API: UserNotFoundError
        API-->>Client: 404 USER_NOT_FOUND
    else El usuario existe
        DB-->>Service: User (con su rol)
        Note over Service: Obtiene el system prompt<br/>del rol en config.yaml
        Service->>AI: get_chatbot_answer(system_prompt, question)
        alt Falta la API key o el proveedor no está configurado
            Note over AI: Se detecta antes de llamar al proveedor
            AI-->>Service: ChatbotConfigError
            Service-->>API: ChatbotConfigError
            API-->>Client: 500 PROVIDER_NOT_CONFIGURED (no se guarda nada)
        else El proveedor falla
            AI->>OpenAI: chat.completions.create(system + user)
            OpenAI-->>AI: error
            AI-->>Service: ChatbotServiceError
            Service-->>API: ChatbotServiceError
            API-->>Client: 502 / 503 / 504 PROVIDER_* según el fallo (no se guarda nada)
        else El proveedor responde
            AI->>OpenAI: chat.completions.create(system + user)
            OpenAI-->>AI: respuesta
            AI-->>Service: texto de la respuesta
            Service->>DB: INSERT message (username, question, response)
            Service-->>API: Message
            API-->>Client: 200 OK {username, question, response}
        end
    end
```

## POST /init_user

```mermaid
sequenceDiagram
    autonumber
    actor Client as Cliente
    participant API as FastAPI<br/>routes.py
    participant Service as services.py
    participant DB as SQLite

    Client->>API: POST /init_user {username, role?}
    Note over API: Pydantic valida el JSON y pone el rol<br/>por defecto si no se envía (inválido → 422 VALIDATION_ERROR)
    API->>Service: create_user(session, username, role)
    alt El rol no está en config.yaml
        Service-->>API: InvalidRoleError
        API-->>Client: 400 INVALID_ROLE
    else El usuario ya existe
        Service->>DB: SELECT user WHERE username
        DB-->>Service: User
        Service-->>API: UserAlreadyExistsError
        API-->>Client: 409 USER_ALREADY_EXISTS
    else Usuario nuevo
        Service->>DB: INSERT user
        Service-->>API: User
        API-->>Client: 201 Created {message, username, role}
    end
```

## GET /history/{username} y GET /health

```mermaid
sequenceDiagram
    autonumber
    actor Client as Cliente
    participant API as FastAPI<br/>routes.py
    participant Service as services.py
    participant DB as SQLite

    Client->>API: GET /history/{username}
    API->>Service: get_history(session, username)
    Service->>DB: SELECT user WHERE username
    alt El usuario no existe
        Service-->>API: UserNotFoundError
        API-->>Client: 404 USER_NOT_FOUND
    else El usuario existe
        Service->>DB: SELECT messages WHERE username ORDER BY id
        DB-->>Service: lista de mensajes
        API-->>Client: 200 OK {username, messages: [{question, response}]}
    end

    Client->>API: GET /health
    API->>DB: SELECT 1
    alt La BD responde
        API-->>Client: 200 OK {status: ok, database: connected}
    else La BD falla
        API-->>Client: 503 Service Unavailable {status: error, database: disconnected}
    end
```
