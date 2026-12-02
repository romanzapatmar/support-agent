from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg2://postgres:postgres@localhost:5433/support_agent"
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-sonnet-5-5"
    embedding_model: str = "BAAI/bge-small-en-v1.5"  # 384-dim, runs locally via ONNX
    admin_key: str = "change-me"
    top_k: int = 4
    min_score: float = 0.40       # cosine similarity floor for retrieved chunks
    history_limit: int = 20       # conversation memory window (messages)
    max_tool_steps: int = 5


settings = Settings()
