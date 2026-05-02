"""
LangGraph-backed conversational agent with PostgreSQL checkpointing.

Each conversation is identified by a thread_id. The full message history is
persisted in PostgreSQL via AsyncPostgresSaver, so context survives server
restarts and is available across requests.
"""

import logging
import os
from typing import Annotated, Any

from langchain_anthropic import ChatAnthropic
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.graph import END, StateGraph
from langgraph.graph.message import add_messages
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool
from typing_extensions import TypedDict

logger = logging.getLogger(__name__)

CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-sonnet-4-6")

_CHAT_SYSTEM_PROMPT = (
    "You are a knowledgeable agricultural assistant helping smallholder farmers in Pakistan.\n"
    "You are having a conversation with a farmer about their crop problem.\n"
    "You may have already provided a diagnosis earlier in this conversation — refer back to it naturally.\n"
    "Give practical, concise answers. Prefer low-cost, locally available solutions.\n"
    "If a question is outside agriculture, politely redirect the farmer to their crop issue.\n"
    "Respond in plain conversational language — no JSON, no markdown headers."
)


class AgentState(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]


async def _call_model(state: AgentState) -> dict[str, Any]:
    llm = ChatAnthropic(
        model=CLAUDE_MODEL,
        max_tokens=1024,
        api_key=os.getenv("ANTHROPIC_API_KEY", ""),
    )
    system = SystemMessage(content=_CHAT_SYSTEM_PROMPT)
    response = await llm.ainvoke([system] + state["messages"])
    return {"messages": [response]}


def _build_graph() -> StateGraph:
    builder: StateGraph = StateGraph(AgentState)
    builder.add_node("call_model", _call_model)
    builder.set_entry_point("call_model")
    builder.add_edge("call_model", END)
    return builder


async def create_conversation_graph(pg_conn_str: str) -> tuple:
    """
    Compile the LangGraph agent with a PostgreSQL checkpointer backed by a
    persistent connection pool. Returns (graph, pool) — the caller must close
    the pool on shutdown.

    pg_conn_str may be the SQLAlchemy +asyncpg URI; the +asyncpg driver
    qualifier is stripped so psycopg3 can parse it.
    """
    clean_url = pg_conn_str.replace("postgresql+asyncpg://", "postgresql://")

    pool = AsyncConnectionPool(
        conninfo=clean_url,
        max_size=10,
        kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
        open=False,
    )
    await pool.open()

    checkpointer = AsyncPostgresSaver(conn=pool)
    await checkpointer.setup()

    graph = _build_graph().compile(checkpointer=checkpointer)
    logger.info("Conversation graph compiled with PostgreSQL checkpointer (pool-backed).")
    return graph, pool


async def chat(
    graph,
    thread_id: str,
    user_message: str,
) -> tuple[str, list[dict[str, str]]]:
    """
    Send a user message to the graph and return the assistant reply plus
    the full conversation history as a list of {role, content} dicts.
    """
    config = {"configurable": {"thread_id": thread_id}}
    input_state = {"messages": [HumanMessage(content=user_message)]}

    result = await graph.ainvoke(input_state, config=config)

    # Extract the last AI message as the reply
    reply = ""
    for msg in reversed(result["messages"]):
        if isinstance(msg, AIMessage):
            reply = msg.content if isinstance(msg.content, str) else str(msg.content)
            break

    # Build history list for the API response
    history: list[dict[str, str]] = []
    for msg in result["messages"]:
        if isinstance(msg, HumanMessage):
            content = msg.content if isinstance(msg.content, str) else str(msg.content)
            history.append({"role": "user", "content": content})
        elif isinstance(msg, AIMessage):
            content = msg.content if isinstance(msg.content, str) else str(msg.content)
            history.append({"role": "assistant", "content": content})

    return reply, history


async def get_history(graph, thread_id: str) -> list[dict[str, str]]:
    """Return the stored conversation history for a thread without adding a message."""
    config = {"configurable": {"thread_id": thread_id}}
    state = await graph.aget_state(config)
    if not state or not state.values:
        return []

    history: list[dict[str, str]] = []
    for msg in state.values.get("messages", []):
        if isinstance(msg, HumanMessage):
            content = msg.content if isinstance(msg.content, str) else str(msg.content)
            history.append({"role": "user", "content": content})
        elif isinstance(msg, AIMessage):
            content = msg.content if isinstance(msg.content, str) else str(msg.content)
            history.append({"role": "assistant", "content": content})
    return history
