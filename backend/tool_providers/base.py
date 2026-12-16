"""Shared provider types for the Doers tasks and communication modules.

This module deliberately contains only the shared contract.  Provider-specific
transport and authorization belong in the adapter modules.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol


class ProviderNotConnected(RuntimeError):
    pass


class ProviderPermissionDenied(RuntimeError):
    pass


class ProviderConflict(RuntimeError):
    pass


class ProviderUnavailable(RuntimeError):
    pass


ProviderRole = Literal['owner', 'operator', 'viewer']
ProviderKind = Literal['tasks', 'communication']
PROVIDERS = {'tasks': ('doers', 'notion', 'clickup'),
             'communication': ('doers', 'slack', 'microsoft_teams')}


@dataclass(frozen=True)
class ProviderContext:
    organization_id: str
    actor_id: str
    role: ProviderRole
    agent_id: str | None = None
    profile_id: str | None = None

    def __post_init__(self):
        if (self.agent_id is None) != (self.profile_id is None) or self.profile_id == '':
            raise ValueError('Agent bindings require an explicit Hermes profile')


@dataclass(frozen=True)
class Page:
    items: list[Any]
    next_cursor: str | None = None


@dataclass(frozen=True)
class ToolPreference:
    organization_id: str
    kind: ProviderKind
    provider: str = 'doers'
    config: dict[str, Any] = field(default_factory=dict)
    connection_ref: str | None = None
    verified_at: str | None = None
    updated_by: str | None = None
    updated_at: str | None = None


@dataclass(frozen=True)
class Task:
    id: str
    title: str
    revision: str | int
    url: str | None = None
    raw_ref: Any = None


@dataclass(frozen=True)
class TaskDraft:
    title: str
    project_id: str | None = None
    description: str | None = None
    assignee_id: str | None = None
    status: str | None = None
    due_at: str | None = None


@dataclass(frozen=True)
class Comment:
    id: str
    text: str
    url: str | None = None
    raw_ref: Any = None


@dataclass(frozen=True)
class Message:
    id: str
    text: str
    url: str | None = None
    raw_ref: Any = None


class TaskProvider(Protocol):
    provider_id: str

    def list_projects(self, ctx, *, cursor=None, limit=50) -> Page: ...
    def list_tasks(self, ctx, *, project_id=None, query=None, filters=None, cursor=None, limit=50) -> Page: ...
    def get_task(self, ctx, task_id) -> Task: ...
    def create_task(self, ctx, draft: TaskDraft, *, idempotency_key) -> Task: ...
    def update_task(self, ctx, task_id, patch: dict, *, expected_revision, idempotency_key) -> Task: ...
    def comment_task(self, ctx, task_id, text, *, mentions=(), idempotency_key) -> Comment: ...


class ChatProvider(Protocol):
    provider_id: str

    def list_channels(self, ctx, *, cursor=None, limit=100) -> Page: ...
    def read_messages(self, ctx, channel_id, *, thread_id=None, cursor=None, limit=50) -> Page: ...
    def post_message(self, ctx, channel_id, text, *, thread_id=None, mentions=(), idempotency_key) -> Message: ...
    def react(self, ctx, channel_id, message_id, emoji, *, idempotency_key) -> None: ...
    def search_messages(self, ctx, query, *, cursor=None, limit=20) -> Page: ...
