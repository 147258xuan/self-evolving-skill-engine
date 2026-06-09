"""LLM 调用与重试机制"""

import os
import time
import requests
from typing import Optional

LLM_ENDPOINT = os.getenv("LLM_ENDPOINT", "https://token-plan-cn.xiaomimimo.com/v1")
LLM_API_KEY = os.getenv("LLM_API_KEY", "")  # 必须通过环境变量设置
LLM_MODEL = os.getenv("LLM_MODEL", "xiaomi/mimo-v2.5-pro")

# 重试配置
MAX_RETRIES = 3
TIMEOUT = 60
INITIAL_BACKOFF = 1  # 秒


class LLMError(Exception):
    """LLM 调用异常"""
    pass


def call_llm(
    system_prompt: str,
    user_prompt: str,
    max_retries: int = MAX_RETRIES,
    timeout: int = TIMEOUT,
    temperature: float = 0.3,
    max_tokens: int = 1024,
) -> str:
    """
    调用 LLM (OpenAI 兼容接口) 获取回复
    
    Args:
        system_prompt: 系统提示词
        user_prompt: 用户提示词
        max_retries: 最大重试次数
        timeout: 单次请求超时（秒）
        temperature: 采样温度
        max_tokens: 最大输出令牌数
    
    Returns:
        LLM 回复内容
    
    Raises:
        LLMError: LLM 调用失败
    """
    if not LLM_API_KEY:
        raise LLMError("LLM_API_KEY 环境变量未设置")

    backoff = INITIAL_BACKOFF
    last_error = None

    for attempt in range(max_retries):
        try:
            resp = requests.post(
                f"{LLM_ENDPOINT}/chat/completions",
                headers={
                    "Authorization": f"Bearer {LLM_API_KEY}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": LLM_MODEL,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    "temperature": temperature,
                    "max_tokens": max_tokens,
                },
                timeout=timeout,
            )
            resp.raise_for_status()
            return resp.json()["choices"][0]["message"]["content"].strip()

        except requests.Timeout as e:
            last_error = f"超时 ({timeout}s): {e}"
            print(f"⚠️ LLM 调用超时 (尝试 {attempt + 1}/{max_retries})")
        except requests.HTTPError as e:
            last_error = f"HTTP {e.response.status_code}: {e}"
            if e.response.status_code >= 500:
                print(f"⚠️ LLM 服务器错误 (尝试 {attempt + 1}/{max_retries})")
            else:
                # 客户端错误，无需重试
                raise LLMError(last_error)
        except (KeyError, ValueError) as e:
            last_error = f"响应解析错误: {e}"
            print(f"⚠️ LLM 响应格式错误 (尝试 {attempt + 1}/{max_retries})")
        except Exception as e:
            last_error = str(e)
            print(f"⚠️ LLM 调用异常 (尝试 {attempt + 1}/{max_retries}): {last_error}")

        # 如果还有重试机会，等待后重试
        if attempt < max_retries - 1:
            time.sleep(backoff)
            backoff *= 2  # 指数退避

    # 所有重试都失败
    raise LLMError(f"LLM 调用失败 (重试 {max_retries} 次): {last_error}")
