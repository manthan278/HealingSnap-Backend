import os
from langchain.chains.query_constructor.schema import AttributeInfo

# Accessing the keys and tokens
os.environ["OPENAI_API_KEY"] = (
    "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"
)

memory_name = "chat_history"

model_name = "gpt-4o-mini-2024-07-18"
randomness = 0