"""
LLM 抽象层 — 统一接口，支持多后端
"""
from __future__ import annotations
from abc import ABC, abstractmethod
from typing import List, Dict, Any, Optional, AsyncIterator
from dataclasses import dataclass
import json


@dataclass
class Message:
    role: str       # system | user | assistant | tool
    content: str
    name: Optional[str] = None


@dataclass
class LLMResponse:
    content: str
    model: str
    usage: Dict[str, int] = None  # {"prompt_tokens": N, "completion_tokens": N}
    tool_calls: List[Dict] = None
    raw: Dict = None


class LLMBackend(ABC):
    """LLM 后端抽象基类"""

    @abstractmethod
    def chat(self, messages: List[Message], **kwargs) -> LLMResponse:
        """同步对话"""
        ...

    @abstractmethod
    async def achat(self, messages: List[Message], **kwargs) -> LLMResponse:
        """异步对话"""
        ...

    @abstractmethod
    def stream_chat(self, messages: List[Message], **kwargs) -> AsyncIterator[str]:
        """流式对话"""
        ...


class OpenAIBackend(LLMBackend):
    """OpenAI 兼容后端（支持 OpenAI / DeepSeek / vLLM 等）"""

    def __init__(self, api_key: str, base_url: str = "", model: str = "gpt-4o",
                 temperature: float = 0.7, max_tokens: int = 4096):
        self.api_key = api_key
        self.base_url = base_url or "https://api.openai.com/v1"
        self.model = model
        self.temperature = temperature
        self.max_tokens = max_tokens
        self._client = None

    def _get_client(self):
        if self._client is None:
            from openai import OpenAI
            self._client = OpenAI(
                api_key=self.api_key,
                base_url=self.base_url
            )
        return self._client

    def _get_async_client(self):
        from openai import AsyncOpenAI
        return AsyncOpenAI(
            api_key=self.api_key,
            base_url=self.base_url
        )

    def _to_api_messages(self, messages: List[Message]) -> List[Dict]:
        return [{"role": m.role, "content": m.content} for m in messages]

    def chat(self, messages: List[Message], **kwargs) -> LLMResponse:
        client = self._get_client()
        resp = client.chat.completions.create(
            model=kwargs.get('model', self.model),
            messages=self._to_api_messages(messages),
            temperature=kwargs.get('temperature', self.temperature),
            max_tokens=kwargs.get('max_tokens', self.max_tokens),
        )
        choice = resp.choices[0]
        return LLMResponse(
            content=choice.message.content or "",
            model=resp.model,
            usage={"prompt_tokens": resp.usage.prompt_tokens,
                   "completion_tokens": resp.usage.completion_tokens} if resp.usage else None,
            raw=resp.model_dump()
        )

    async def achat(self, messages: List[Message], **kwargs) -> LLMResponse:
        client = self._get_async_client()
        resp = await client.chat.completions.create(
            model=kwargs.get('model', self.model),
            messages=self._to_api_messages(messages),
            temperature=kwargs.get('temperature', self.temperature),
            max_tokens=kwargs.get('max_tokens', self.max_tokens),
        )
        choice = resp.choices[0]
        return LLMResponse(
            content=choice.message.content or "",
            model=resp.model,
            usage={"prompt_tokens": resp.usage.prompt_tokens,
                   "completion_tokens": resp.usage.completion_tokens} if resp.usage else None,
        )

    async def stream_chat(self, messages: List[Message], **kwargs) -> AsyncIterator[str]:
        client = self._get_async_client()
        stream = await client.chat.completions.create(
            model=kwargs.get('model', self.model),
            messages=self._to_api_messages(messages),
            temperature=kwargs.get('temperature', self.temperature),
            max_tokens=kwargs.get('max_tokens', self.max_tokens),
            stream=True,
        )
        async for chunk in stream:
            if chunk.choices[0].delta.content:
                yield chunk.choices[0].delta.content


class MockBackend(LLMBackend):
    """测试用 Mock 后端"""

    def __init__(self, responses: List[str] = None):
        self.responses = responses or ["OK"]
        self.call_count = 0

    def chat(self, messages: List[Message], **kwargs) -> LLMResponse:
        resp = self.responses[self.call_count % len(self.responses)]
        self.call_count += 1
        return LLMResponse(content=resp, model="mock")

    async def achat(self, messages: List[Message], **kwargs) -> LLMResponse:
        return self.chat(messages, **kwargs)

    async def stream_chat(self, messages: List[Message], **kwargs) -> AsyncIterator[str]:
        resp = self.chat(messages, **kwargs)
        for char in resp.content:
            yield char


def create_backend(config) -> LLMBackend:
    """根据配置创建 LLM 后端"""
    if config.provider == "mock":
        return MockBackend()
    return OpenAIBackend(
        api_key=config.api_key,
        base_url=config.base_url,
        model=config.model,
        temperature=config.temperature,
        max_tokens=config.max_tokens,
    )
