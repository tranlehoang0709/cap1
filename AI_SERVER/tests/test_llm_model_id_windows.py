import pytest
from pydantic import ValidationError

from app.core.llm_config import LLMSettings


def test_llama_advertised_windows_gguf_model_id():
    model = r"F:\ai-models\gemma4-12b-q4_k_m.gguf"
    assert LLMSettings(_env_file=None, model=model).model == model


@pytest.mark.parametrize("model", [
    r"F:\ai-models\..\secrets.gguf",
    r"F:\ai-models\model.gguf\other",
    r"F:\ai-models\model.gguf\n",
    r"\\server\share\model.gguf",
    r"F:\ai-models\model.gguf?x=1",
])
def test_windows_model_id_rejects_unsafe_forms(model):
    with pytest.raises(ValidationError):
        LLMSettings(_env_file=None, model=model)
