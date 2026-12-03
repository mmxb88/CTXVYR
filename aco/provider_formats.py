"""Offline, text-only provider envelopes; no transport or credentials."""
import json

from .bounded import LimitExceeded, _positive
from .journal import Conflict, canonical, digest
from .model_adapter import (ExchangeCaps, ModelRequest, _INSTRUCTION, _bad_constant,
                            _unique, validate)

FORMATS = ('chat_completions', 'anthropic_messages', 'gemini_generate_content')


def _parse(raw, budget):
    if type(raw) is not bytes:
        raise ValueError('bytes required')
    if len(raw) > budget:
        raise LimitExceeded('provider envelope exceeds byte budget')
    try:
        obj = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique,
                         parse_constant=_bad_constant)
    except (ValueError, RecursionError) as exc:
        raise Conflict('invalid provider JSON') from exc
    if type(obj) is not dict:
        raise Conflict('provider object required')
    return obj


def _request(request, caps):
    if type(request) is not ModelRequest or type(caps) is not ExchangeCaps:
        raise ValueError('host request and caps required')
    obj = _parse(request.body, caps.request_bytes)
    try:
        messages = obj['messages']
        system, user = messages
        if (set(obj) != {'messages'} or system != dict(role='system', content=_INSTRUCTION)
                or set(user) != {'role', 'content'} or user['role'] != 'user'):
            raise Conflict('unexpected host message envelope')
        data = _parse(user['content'].encode('utf-8'), caps.request_bytes)
        if (data.pop('request_id') != request.request_id or digest(data) != request.request_id
                or data['resume_token'] != request.resume_token):
            raise Conflict('host request integrity mismatch')
    except (KeyError, TypeError, AttributeError, UnicodeError, ValueError) as exc:
        raise Conflict('invalid host request') from exc
    return system['content'], user['content']


def encode_request(provider, request, *, model, max_output_tokens, caps):
    """Return a REST body only. Gemini model belongs in the host-selected URL."""
    if provider not in FORMATS or type(model) is not str or not model.strip():
        raise ValueError('explicit supported format and model required')
    _positive('max_output_tokens', max_output_tokens)
    system, user = _request(request, caps)
    if provider == 'chat_completions':
        body = dict(model=model, messages=[dict(role='system', content=system),
            dict(role='user', content=user)], max_completion_tokens=max_output_tokens)
    elif provider == 'anthropic_messages':
        body = dict(model=model, system=system, messages=[dict(role='user', content=user)],
                    max_tokens=max_output_tokens)
    else:
        body = dict(systemInstruction=dict(parts=[dict(text=system)]),
            contents=[dict(role='user', parts=[dict(text=user)])],
            generationConfig=dict(maxOutputTokens=max_output_tokens))
    raw = canonical(body).encode('ascii')
    if len(raw) > caps.request_bytes:
        raise LimitExceeded('provider request exceeds byte budget')
    return raw


def _one(items):
    if type(items) is not list or len(items) != 1 or type(items[0]) is not dict:
        raise Conflict('exactly one complete text result required')
    return items[0]


def decode_response(provider, session, request, response, *, caps):
    """Reject ambiguous, truncated, refused or non-text results; then use L13-C1."""
    if provider not in FORMATS:
        raise ValueError('unsupported provider format')
    _request(request, caps)
    obj = _parse(response, caps.response_bytes)
    if 'error' in obj:
        raise Conflict('provider error')
    try:
        if provider == 'chat_completions':
            choice = _one(obj['choices']); msg = choice['message']
            if (choice['finish_reason'] != 'stop' or msg['role'] != 'assistant'
                    or msg.get('refusal') is not None or msg.get('tool_calls') is not None
                    or msg.get('function_call') is not None or msg.get('audio') is not None):
                raise Conflict('nonfinal or nontext chat response')
            text = msg['content']
        elif provider == 'anthropic_messages':
            if obj['role'] != 'assistant' or obj['stop_reason'] != 'end_turn':
                raise Conflict('nonfinal messages response')
            part = _one(obj['content'])
            if set(part) != {'type', 'text'} or part['type'] != 'text':
                raise Conflict('nontext messages response')
            text = part['text']
        else:
            feedback = obj.get('promptFeedback', {})
            candidate = _one(obj['candidates']); content = candidate['content']
            if (feedback.get('blockReason') not in (None, 'BLOCK_REASON_UNSPECIFIED')
                    or candidate['finishReason'] != 'STOP' or content['role'] != 'model'):
                raise Conflict('blocked or nonfinal Gemini response')
            part = _one(content['parts'])
            if set(part) != {'text'}:
                raise Conflict('nontext Gemini response')
            text = part['text']
        if type(text) is not str or not text.strip():
            raise Conflict('nonempty response text required')
        raw = text.encode('utf-8')
    except (KeyError, TypeError, AttributeError, UnicodeError) as exc:
        raise Conflict('invalid provider response structure') from exc
    return validate(session, request, raw, caps=caps)
