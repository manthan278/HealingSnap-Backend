from datetime import datetime
from langchain.memory import ConversationBufferMemory
from langchain.prompts import MessagesPlaceholder, ChatPromptTemplate
from langchain_openai.chat_models import ChatOpenAI
from sqlalchemy.orm import Session

from  .config import randomness, model_name, memory_name
from .prompts import system_prompt_for_tools_v3
from ..db_operation import ThreadModelUtility
from apps.core.utils.base_utils import get_active_subscription_info
from ...models import ThreadMessages


class Chatbot:
    def __init__(self):
        self.agent_memory = ConversationBufferMemory(
            return_messages=True, memory_key=memory_name
        )
        self.prompt_template_with_scratchpad_and_memory = ChatPromptTemplate.from_messages(
            [
                ("system", system_prompt_for_tools_v3()),
                MessagesPlaceholder(variable_name=memory_name),
                ("user", "{input}"),
            ]
        )
        self.llm = ChatOpenAI(model=model_name, temperature=randomness)
        self.chain = self.prompt_template_with_scratchpad_and_memory | self.llm

        self.chat_history = []
        self.thread_utility = ThreadModelUtility()

    def ask_query(self,query, room_name:str, current_user:str, db:Session):
        """
        Method to ask the query and get the response
       It handles the interaction between the user, memory and the assistant.
        """
        thread_obj = self.thread_utility.get_thread_by_room_name(db, room_name)
        if thread_obj is None:
            thread_obj = self.thread_utility.create_thread(db, room_name)

        thread_messages = db.query(ThreadMessages).filter(ThreadMessages.thread_id == thread_obj.id).order_by(
            ThreadMessages.created_at.desc()
        ).limit(50).all()
        if thread_messages:
            for message in thread_messages:
                if message.user_id:
                    self.chat_history.append({"role": "user", "content": message.message})
                else:
                    self.chat_history.append(
                        {"role": "assistant", "content": message.message, "timestamp": datetime.utcnow().isoformat()})
        self.chat_history.append({"role": "user", "content": query})
        # Input for the model
        input_data = {
            "input": query,
            "chat_history": self.chat_history,
        }

        # Get the response from the LLM
        response_content = ""
        # Stream the response from the LLM and print it as it generates
        for chunk in self.chain.stream(input_data):
            response_content += chunk.content

        self.chat_history.append({"role": "assistant", "content": response_content,"timestamp": datetime.utcnow().isoformat()})
        # Save the conversation in the database
        self.thread_utility.create_thread_message(db, thread_obj.id, current_user.id, message=query)
        self.thread_utility.create_thread_message(db, thread_obj.id, None, message=response_content)
        active_subscription_info = get_active_subscription_info(db, current_user=current_user.id)
        if active_subscription_info.get("is_active") and active_subscription_info.get("features"):
            if "ai_chat" in active_subscription_info.get("features"):
                is_limit_reached = False
            else:
                is_limit_reached = self.thread_utility.check_thread_message_limit(db, room_name)

        else:
            is_limit_reached = self.thread_utility.check_thread_message_limit(db, room_name)

        return response_content,self.chat_history, is_limit_reached