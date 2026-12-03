import os

import pytest

from backend.app.compatibility import providers


def test_root_dotenv_with_groq_model_and_process_precedence(tmp_path, monkeypatch):
    root_env = tmp_path / ".env"
    root_env.write_text(
        "COMPATIBILITY_PROVIDER=groq\n"
        "COMPATIBILITY_MODEL=openai/gpt-oss-20b\n"
        "GROQ_FREE_TIER_CONFIRMED=1\n"
        "GROQ_API_KEY=synthetic-key\n",
        encoding="utf-8-sig",
    )
    other_directory = tmp_path / "other"
    other_directory.mkdir()
    (other_directory / ".env").write_text("COMPATIBILITY_MODEL=\n", encoding="utf-8")
    monkeypatch.chdir(other_directory)
    monkeypatch.setattr(providers, "ROOT_ENV_FILE", root_env)
    for name in (
        "COMPATIBILITY_PROVIDER", "COMPATIBILITY_MODEL", "GROQ_FREE_TIER_CONFIRMED",
        "GROQ_API_KEY", "PYTHON_DOTENV_DISABLED",
    ):
        monkeypatch.delenv(name, raising=False)

    config = providers.load_provider("groq")
    assert config.provider == "groq"
    assert config.model == "openai/gpt-oss-20b"
    assert "COMPATIBILITY_MODEL" not in os.environ

    monkeypatch.setenv("COMPATIBILITY_MODEL", "openai/gpt-oss-120b")
    assert providers.load_provider("groq").model == "openai/gpt-oss-120b"
    monkeypatch.setenv("COMPATIBILITY_MODEL", "unverified-model")
    with pytest.raises(providers.ConfigurationError, match="documented Groq"):
        providers.load_provider("groq")

    monkeypatch.delenv("COMPATIBILITY_MODEL")
    monkeypatch.setenv("GROQ_FREE_TIER_CONFIRMED", "0")
    with pytest.raises(providers.ConfigurationError, match="disabled"):
        providers.load_provider("groq")
