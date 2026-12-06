"""Chat completion client with an offline default and bounded rate-limit retries."""

import os
from time import sleep

import mock_llm

BASE_DELAY = 0.05
MODEL = "openai/gpt-4o-mini"


class ChatError(RuntimeError):
    """A chat request failed or returned incomplete content."""


class ChatClient:
    """Maintain request counters for a series of calls."""

    def __init__(self):
        """Start counters for HTTP attempts and recovered rate limits."""
        self.posts = 0
        self.recovered = 0

    def call(self, messages, temperature=0.0, max_tokens=300):
        """Return complete generated text, retrying only rate limits."""
        if os.getenv("LLM_MODE", "mock") == "live":
            from requests import post

            key = os.getenv("OPENROUTER_API_KEY")
            if not key:
                raise ChatError("Live mode requires OPENROUTER_API_KEY")
            url = os.getenv("LLM_URL", mock_llm.URL)
            options = {"timeout": 30}
        else:
            post, url, key = mock_llm.post, mock_llm.URL, "offline-mock"
            options = {}
        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        payload = {
            "model": MODEL, "messages": messages, "temperature": temperature,
            "max_tokens": max_tokens,
        }
        for attempt in range(4):
            self.posts += 1
            response = post(url, headers=headers, json=payload, **options)
            status = response.status_code
            if status == 200:
                self.recovered += attempt
                choice = response.json()["choices"][0]
                if choice["finish_reason"] == "length":
                    raise ChatError("Completion truncated: finish_reason=length")
                return choice["message"]["content"]
            if status != 429 or attempt == 3:
                reasons = {400: "bad request", 401: "unauthorized", 404: "endpoint not found",
                           429: "rate limit persisted after three retries"}
                raise ChatError(f"HTTP {status}: {reasons.get(status, 'chat request failed')}")
            sleep(BASE_DELAY * 2**attempt)
        raise AssertionError("Unreachable retry state")


_default_client = ChatClient()


def call_llm(messages, temperature=0.0, max_tokens=300):
    """Call the default chat client and return complete response text."""
    return _default_client.call(messages, temperature=temperature, max_tokens=max_tokens)


def recovered_rate_limits():
    """Return the default client's cumulative count of recovered HTTP 429s."""
    return _default_client.recovered
