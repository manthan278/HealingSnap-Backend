import os
from langchain.chains.query_constructor.schema import AttributeInfo

# Accessing the keys and tokens
os.environ["OPENAI_API_KEY"] = (
    ""
)

memory_name = "chat_history"

model_name = "gpt-4o-mini-2024-07-18"
randomness = 0