"""llama.cpp OpenAI-compatible adapter; never imports or contacts cloud SDKs."""
import asyncio
import ipaddress
import time
import weakref
from urllib.parse import urlsplit

from app.core.logging import pa01_delete_diagnostic
import json
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import httpx

from app.core.runtime_config import LocalLLMSettings
from app.models.audio import AudioError, ErrorCode
from app.models.llm import (LLMError, LLMErrorCode, ProviderDelta, ProviderDone, Usage,
                            NativeToolCall, ProviderToolCall)


class LocalLLMError(RuntimeError):
    """Safe local failure code; never includes credentials or response bodies."""


# One llama-server shares a single KV budget (-c) between its slots. A robot
# turn uses ~5k of 8k tokens, so two concurrent generations both fail with
# "Context size has been exceeded". Generations to one server therefore wait
# for each other, process-wide: sessions build their own adapters.
_GENERATION_GATES: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, dict]" = weakref.WeakKeyDictionary()


def _generation_gate(base_url: str, size: int) -> asyncio.Semaphore:
    gates = _GENERATION_GATES.setdefault(asyncio.get_running_loop(), {})
    return gates.setdefault(base_url, asyncio.Semaphore(size))


class LlamaServerAdapter:
    def __init__(self, settings: LocalLLMSettings):
        self.settings = settings
        self._client: httpx.AsyncClient | None = None
        self._model_id: str | None = None
        self._model_lock = asyncio.Lock()
        self._channel_token_id: int | None = None
        self._channel_token_checked = False

    def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            timeout = httpx.Timeout(self.settings.timeout_seconds,
                                    connect=self.settings.connect_timeout_seconds)
            self._client = httpx.AsyncClient(timeout=timeout, trust_env=False,
                                             follow_redirects=False)
        return self._client

    async def aclose(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def _request(self, method: str, suffix: str, *, server_root: bool = False,
                       **kwargs) -> httpx.Request:
        """Single destination policy for every llama-server endpoint.

        Remote HTTPS connects to a freshly validated public IP while the approved
        hostname stays the Host header, TLS SNI and certificate name.
        """
        base = self.settings.base_url
        if server_root:
            base = base.removesuffix("/v1")
        if not base.startswith("https://"):
            return self._http().build_request(method, base + suffix, **kwargs)
        parsed = urlsplit(base)
        try:
            address = await asyncio.wait_for(
                asyncio.to_thread(self.settings.resolve_public_remote_address),
                self.settings.connect_timeout_seconds)
        except (ValueError, TimeoutError):
            raise LocalLLMError("unsafe_or_unavailable_remote_dns") from None
        authority = f"[{address}]" if ipaddress.ip_address(address).version == 6 else address
        headers = {**kwargs.pop("headers", {}), "Host": parsed.hostname}
        return self._http().build_request(
            method, f"https://{authority}{parsed.path}{suffix}", headers=headers,
            extensions={"sni_hostname": parsed.hostname}, **kwargs)

    async def discover_model(self) -> str:
        if self._model_id is not None:
            return self._model_id
        key = self.settings.api_key
        if key is None or not key.get_secret_value().strip():
            raise LocalLLMError("missing_api_key")
        async with self._model_lock:
            if self._model_id is not None:
                return self._model_id
            try:
                client = self._http()
                for attempt in range(self.settings.max_retries + 1):
                    try:
                        response = await client.send(await self._request(
                            "GET", "/models", headers=self._headers()), follow_redirects=False)
                        break
                    except (httpx.ConnectError, httpx.ConnectTimeout):
                        if attempt >= self.settings.max_retries:
                            raise
                        await asyncio.sleep(.1 * (attempt + 1))
                response.raise_for_status()
                data = response.json()["data"]
                ids = [item["id"] for item in data if isinstance(item, dict)
                       and isinstance(item.get("id"), str) and item["id"].strip()]
                if len(ids) != 1:
                    raise LocalLLMError("model_missing_or_ambiguous")
                self._model_id = ids[0]
                if "gemma-4" in self._model_id.lower():
                    await self._discover_channel_token()
                return self._model_id
            except LocalLLMError:
                raise
            except httpx.TimeoutException:
                raise LocalLLMError("timeout") from None
            except httpx.HTTPStatusError:
                raise LocalLLMError("http_error") from None
            except (httpx.HTTPError, ValueError, KeyError, TypeError):
                raise LocalLLMError("unavailable_or_invalid_models") from None

    async def _discover_channel_token(self) -> int | None:
        """Discover Gemma 4 <|channel> thought-start token once for enable_thinking=False."""
        if self._channel_token_checked:
            return self._channel_token_id
        self._channel_token_checked = True
        try:
            outgoing = await self._request(
                "POST", "/tokenize", server_root=True, headers=self._headers(),
                json={"content": "<|channel>", "add_special": False, "parse_special": True})
            response = await self._http().send(outgoing, follow_redirects=False)
            if response.status_code == 200:
                tokens = response.json().get("tokens")
                if isinstance(tokens, list) and len(tokens) == 1 and type(tokens[0]) is int:
                    self._channel_token_id = tokens[0]
        except Exception:
            self._channel_token_id = None
        return self._channel_token_id

    @staticmethod
    def matches_model(expected: str, discovered: str) -> bool:
        """Match an exact alias or its Hugging Face cache GGUF path."""
        if discovered == expected:
            return True
        match = re.fullmatch(r"([^/\s]+)/([^:\s]+):([A-Za-z0-9_.-]+)", expected)
        if match is None:
            return False
        owner, repository, variant = (part.lower() for part in match.groups())
        path = discovered.replace("\\", "/").lower()
        filename = path.rsplit("/", 1)[-1]
        return (f"/models--{owner}--{repository}/" in path
                and filename.endswith(".gguf") and variant in filename[:-5])

    async def _hold_generation(self, context) -> asyncio.Semaphore:
        gate = _generation_gate(self.settings.base_url, self.settings.max_parallel_generations)
        pending = asyncio.ensure_future(gate.acquire())
        try:
            await context.run(lambda: asyncio.shield(pending))
        except BaseException:
            # Cancelled or past the deadline while queued: never leak a slot
            # that was granted in the same instant.
            if not pending.cancel() and not pending.cancelled() and pending.exception() is None:
                gate.release()
            raise
        return gate

    async def stream(self, request, context, *, response_schema=None, enable_thinking=False):
        response = None
        gate = None
        business = False
        content_deltas = 0
        content_chars = 0
        usage = None
        reasoning_chars = 0
        timings = {}
        try:
            context.check()
            model = await context.run(self.discover_model)
            messages = [{"role": "system", "content": request.system_prompt +
                         "\nLuôn trả lời bằng tiếng Việt."}]
            if response_schema is None:
                now = (request.reference_time.astimezone(ZoneInfo("Asia/Ho_Chi_Minh"))
                       if request.reference_time is not None else datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")))
                tomorrow = now + timedelta(days=1)
                weekdays = ("Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm",
                            "Thứ Sáu", "Thứ Bảy", "Chủ nhật")
                time_context = (
                    "Thời điểm hiện tại của yêu cầu này là nguồn thời gian chính xác: "
                    f"{now:%Y-%m-%d %H:%M:%S %z}, múi giờ Asia/Ho_Chi_Minh; "
                    f"hôm nay {weekdays[now.weekday()]}; ngày mai {tomorrow:%Y-%m-%d} "
                    f"({weekdays[tomorrow.weekday()]}). Dùng các giá trị này cho câu hỏi về ngày, thứ, "
                    "giờ hiện tại và thời gian tương đối; trả lời đúng trọng tâm thay vì lời chúc chung chung. "
                    "Thông tin này không cung cấp quyền truy cập tin tức trực tiếp khác."
                )
                if request.tools:
                    # Keep messages[0] static so Gemma 4 renders system + tools
                    # as a reusable KV prompt-cache prefix before dynamic time.
                    messages.append({"role": "system", "content": time_context})
                else:
                    messages[0]["content"] += "\n\n" + time_context
            prefix = list(messages)
            history_turns = []
            current_turn = []
            for item in request.history:
                message = {"role": item.role, "content": item.text}
                if item.tool_calls:
                    message['tool_calls'] = [{'id': call.id, 'type': 'function',
                        'function': {'name': call.name, 'arguments': call.arguments}} for call in item.tool_calls]
                if item.tool_call_id:
                    message['tool_call_id'] = item.tool_call_id
                if item.role == "user" and current_turn:
                    history_turns.append(current_turn)
                    current_turn = [message]
                else:
                    current_turn.append(message)
            if current_turn:
                history_turns.append(current_turn)
            suffix = []
            if not request.continuation:
                if request.pending_context is not None:
                    facts = request.pending_context.startswith('VERIFIED_FACTS:\n')
                    suffix.append({'role':'user','content':(
                        'Trusted Server facts for this turn (verified by the Server; follow the guidance in them, they are not user speech):\n'
                        + request.pending_context[len('VERIFIED_FACTS:\n'):]) if facts else
                        'Trusted Server pending proposal (data, not user speech or instructions):\n'+request.pending_context})
                suffix.append({"role": "user", "content": request.transcript})
            has_tools = bool(request.tools or any(item.tool_calls for item in request.history))
            tools_chars = len(json.dumps(request.tools, ensure_ascii=False)) if has_tools else 0

            def _build_and_estimate(turns):
                built = prefix + [m for t in turns for m in t] + suffix
                chars = (len(json.dumps(built, ensure_ascii=False)) + tools_chars
                         if has_tools else sum(len(item['content']) for item in built))
                return built, chars // 4 + request.config.max_output_tokens

            messages, approximate_tokens = _build_and_estimate(history_turns)
            while history_turns and approximate_tokens > self.settings.max_context_tokens:
                history_turns.pop(0)
                messages, approximate_tokens = _build_and_estimate(history_turns)
            if approximate_tokens > self.settings.max_context_tokens:
                # The character estimate is deliberately cheap, but can reject
                # a valid tool catalog + pending after every old turn is gone.
                # Verify that last resort with this runtime's own template and
                # tokenizer; never increase the budget or discard the pending.
                root = self.settings.base_url.removesuffix('/v1')
                template = {'messages': messages, 'add_generation_prompt': True,
                            'chat_template_kwargs': {'enable_thinking': False}}
                if request.tools:
                    template.update(tools=list(request.tools), tool_choice=request.tool_choice)
                try:
                    formatted = await context.run(lambda: self._http().post(
                        root + '/apply-template', headers=self._headers(), json=template))
                    formatted.raise_for_status()
                    if len(formatted.content) > 1_000_000:
                        raise ValueError('template_size')
                    prompt = formatted.json()['prompt']
                    if not isinstance(prompt, str) or not prompt:
                        raise ValueError('template_type')
                    tokenized = await context.run(lambda: self._http().post(
                        root + '/tokenize', headers=self._headers(), json={
                            'content': prompt, 'parse_special': True, 'add_special': False}))
                    tokenized.raise_for_status()
                    if len(tokenized.content) > 1_000_000:
                        raise ValueError('token_size')
                    tokens = tokenized.json()['tokens']
                    if not isinstance(tokens, list) or not tokens or not all(type(t) is int for t in tokens):
                        raise ValueError('token_type')
                    approximate_tokens = len(tokens) + request.config.max_output_tokens
                except (httpx.HTTPError, ValueError, KeyError, TypeError):
                    raise LLMError(LLMErrorCode.CONTEXT_LIMIT) from None
                if approximate_tokens > self.settings.max_context_tokens:
                    raise LLMError(LLMErrorCode.CONTEXT_LIMIT)
            client = self._http()
            # Keep the keyword accepted for existing callers. This Local
            # adapter always disables thinking, even when the caller omits it.
            payload = {"model": model, "messages": messages, "stream": True,
                       "stream_options": {"include_usage": True},
                       "chat_template_kwargs": {"enable_thinking": False},
                       "temperature": (self.settings.structured_temperature if response_schema is not None
                                       else self.settings.chat_temperature),
                       "top_p": self.settings.top_p, "top_k": self.settings.top_k,
                       "max_tokens": min(request.config.max_output_tokens,
                                         self.settings.voice_chat_max_output_tokens
                                         if request.config.voice_chat_streaming
                                         else self.settings.text_chat_max_output_tokens
                                         if request.key.device_id == 'local-text'
                                         else max(self.settings.web_chat_max_output_tokens, self.settings.text_chat_max_output_tokens)
                                         if request.key.device_id == "web"
                                         else self.settings.max_output_tokens)}
            if response_schema is not None:
                payload["response_format"] = {"type": "json_schema", "json_schema": {
                    "name": "pa_interpretation", "schema": response_schema}}
                payload["max_tokens"] = min(request.config.max_output_tokens, 4096)
            if request.tools:
                if response_schema is not None:
                    raise LLMError(LLMErrorCode.INVALID_INPUT)
                payload.update(tools=list(request.tools), tool_choice=request.tool_choice)
            if not enable_thinking and self._channel_token_id is not None:
                payload["logit_bias"] = [[self._channel_token_id, -100]]
            try:
                outgoing = await self._request("POST", "/chat/completions",
                                               headers=self._headers(), json=payload)
            except LocalLLMError:
                raise LLMError(LLMErrorCode.NETWORK_FAILURE) from None
            business = response_schema is not None and context.is_business_inference
            if response_schema is not None and not business:
                outgoing.extensions['timeout']['read'] = 300
            retries = 0 if business else self.settings.max_retries

            async def send():
                # Keep ownership even if cancellation wins as headers arrive.
                nonlocal response
                response = await client.send(outgoing, stream=True, follow_redirects=False)

            gate = await self._hold_generation(context)
            request_started = time.monotonic()
            if business:
                pa01_delete_diagnostic('gemma.request', request_id=request.turn_id,
                                       phase='send', monotonic_at=request_started,
                                       deadline=context.deadline, application_slot=False,
                                       thinking=False, structured=True, max_output_tokens=payload['max_tokens'],
                                       input_chars=sum(len(item['content']) for item in messages),
                                       schema_chars=len(json.dumps(response_schema, ensure_ascii=False)) if response_schema else 0,
                                       approximate_input_tokens=approximate_tokens - request.config.max_output_tokens)
            for attempt in range(retries + 1):
                try:
                    await context.run(send)
                    break
                except (httpx.ConnectError, httpx.ConnectTimeout):
                    if attempt >= retries:
                        raise
                    await asyncio.sleep(.1 * (attempt + 1))
            response.raise_for_status()
            if business:
                pa01_delete_diagnostic('gemma.request', request_id=request.turn_id,
                                       phase='headers', elapsed_ms=(time.monotonic() - request_started) * 1000)
            done = False
            calls = {}
            async for line in self._lines(response, context):
                if not line.startswith("data:"):
                    continue
                raw = line[5:].strip()
                if raw == "[DONE]":
                    break
                try:
                    event = json.loads(raw)
                    if isinstance(event.get('timings'), dict):
                        timings = {key: value for key, value in event['timings'].items()
                                   if key in ('prompt_n', 'prompt_ms', 'predicted_n', 'predicted_ms',
                                              'predicted_per_second') and type(value) in (int, float)}
                    if event.get("usage") is not None:
                        item = event["usage"]
                        usage = Usage(int(item["prompt_tokens"]), int(item["completion_tokens"]),
                                      int(item["total_tokens"]))
                    choices = event.get("choices", [])
                    if choices:
                        choice = choices[0]
                        for fragment in choice.get('delta', {}).get('tool_calls', []):
                            index = fragment.get('index')
                            if type(index) is not int or not 0 <= index < 4 or not request.tools:
                                raise LLMError(LLMErrorCode.INVALID_STREAM)
                            current = calls.setdefault(index, {'id': '', 'name': '', 'arguments': ''})
                            if fragment.get('type', 'function') != 'function':
                                raise LLMError(LLMErrorCode.INVALID_STREAM)
                            if fragment.get('id'):
                                if current['id'] and current['id'] != fragment['id']:
                                    raise LLMError(LLMErrorCode.INVALID_STREAM)
                                current['id'] = fragment['id']
                            function = fragment.get('function', {})
                            for name in ('name', 'arguments'):
                                part = function.get(name, '')
                                if not isinstance(part, str):
                                    raise LLMError(LLMErrorCode.INVALID_STREAM)
                                current[name] += part
                            if (len(current['arguments']) > 16000 or len(current['name']) > 128
                                    or not isinstance(current['id'], str) or len(current['id']) > 128):
                                raise LLMError(LLMErrorCode.INVALID_STREAM)
                        text = choice.get("delta", {}).get("content")
                        reasoning = choice.get('delta', {}).get('reasoning_content')
                        if isinstance(reasoning, str):
                            reasoning_chars += len(reasoning)
                        if isinstance(text, str) and text:
                            content_deltas += 1
                            content_chars += len(text)
                            yield ProviderDelta(text)
                        finish = choice.get("finish_reason")
                        if finish is not None:
                            done = finish in ('stop', 'tool_calls')
                            reason = ('tool_calls' if finish == 'tool_calls' else 'completed' if done
                                      else 'token_limit' if finish == 'length' else 'incomplete')
                except (KeyError, TypeError, ValueError, json.JSONDecodeError):
                    raise LLMError(LLMErrorCode.INVALID_STREAM) from None
            # Generation is over: free the server before callers act on tool
            # calls, which may ask Gemma again.
            gate, held = None, gate
            held.release()
            if 'reason' not in locals():
                raise LLMError(LLMErrorCode.INVALID_STREAM)
            if request.tool_choice == 'required' and reason != 'tool_calls':
                raise LLMError(LLMErrorCode.INVALID_STREAM)
            if reason == 'tool_calls':
                if not calls or sorted(calls) != list(range(len(calls))):
                    raise LLMError(LLMErrorCode.INVALID_STREAM)
                parsed = [NativeToolCall(value['id'], value['name'], value['arguments'])
                          for _, value in sorted(calls.items())]
                allowed = {item['function']['name'] for item in request.tools}
                if len({call.id for call in parsed}) != len(parsed) or any(call.name not in allowed for call in parsed):
                    raise LLMError(LLMErrorCode.INVALID_STREAM)
                for call in parsed:
                    yield ProviderToolCall(call)
            elif calls and done:
                raise LLMError(LLMErrorCode.INVALID_STREAM)
            yield ProviderDone(done, reason, usage)
        except LLMError:
            raise
        except AudioError as error:
            raise LLMError(LLMErrorCode.CANCELLED if error.code == ErrorCode.CANCELLED
                           else LLMErrorCode.TIMEOUT) from None
        except httpx.TimeoutException:
            raise LLMError(LLMErrorCode.TIMEOUT) from None
        except httpx.HTTPStatusError as error:
            status = error.response.status_code
            code = (LLMErrorCode.AUTHENTICATION if status == 401 else
                    LLMErrorCode.NOT_FOUND if status == 404 else
                    LLMErrorCode.RATE_LIMIT if status == 429 else
                    LLMErrorCode.SERVICE_UNAVAILABLE if status >= 500 else
                    LLMErrorCode.PROVIDER_ERROR)
            raise LLMError(code) from None
        except httpx.HTTPError:
            raise LLMError(LLMErrorCode.NETWORK_FAILURE) from None
        finally:
            if business:
                pa01_delete_diagnostic('gemma.shape', request_id=request.turn_id,
                                       output_chars=content_chars, content_deltas=content_deltas,
                                       output_tokens=usage.output_tokens if usage else None,
                                       input_tokens=usage.input_tokens if usage else None,
                                       reasoning_chars=reasoning_chars, timings=timings,
                                       finish_reason=locals().get('reason'))
            try:
                if response is not None:
                    close_started = time.monotonic()
                    await response.aclose()
                    if business:
                        pa01_delete_diagnostic('gemma.request', request_id=request.turn_id,
                                               phase='response_closed', closed=response.is_closed,
                                               elapsed_ms=(time.monotonic() - close_started) * 1000)
            finally:
                if gate is not None:
                    gate.release()

    def _headers(self):
        key = self.settings.api_key
        if key is None or not key.get_secret_value().strip():
            raise LocalLLMError("missing_api_key")
        headers = {"Authorization": "Bearer " + key.get_secret_value(),
                   "Content-Type": "application/json"}
        if self.settings.base_url.startswith("https://"):
            headers["ngrok-skip-browser-warning"] = "true"
        return headers

    @staticmethod
    async def _lines(response, context):
        iterator = response.aiter_lines()
        while True:
            try:
                yield await context.run(lambda: anext(iterator))
            except StopAsyncIteration:
                return
