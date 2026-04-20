"""Distributed control plane message bus.

Provides a publish/subscribe abstraction over Redis Streams or Kafka
for communication between autoscaler components.
"""

from __future__ import annotations

import json
import time
from abc import ABC, abstractmethod
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Deque, Dict, List, Optional

from autoscaler.config.settings import ControlPlaneConfig
from autoscaler.utils.logging import get_logger

logger = get_logger("control_plane")


@dataclass(frozen=True)
class Message:
    """A control plane message."""
    channel: str
    payload: Dict[str, Any]
    timestamp: datetime
    source: str  # component that sent the message

    def to_dict(self) -> Dict:
        return {
            "channel": self.channel,
            "payload": self.payload,
            "timestamp": self.timestamp.isoformat(),
            "source": self.source,
        }


# --- Channels ---
CHANNEL_METRICS = "metrics"
CHANNEL_PREDICTIONS = "predictions"
CHANNEL_DECISIONS = "scaling_decisions"
CHANNEL_ANOMALIES = "anomalies"
CHANNEL_COST = "cost_reports"
CHANNEL_HEARTBEAT = "heartbeat"


class MessageBus(ABC):
    """Abstract message bus interface."""

    @abstractmethod
    def publish(self, channel: str, payload: Dict[str, Any], source: str) -> None:
        ...

    @abstractmethod
    def subscribe(self, channel: str, handler: Callable[[Message], None]) -> None:
        ...

    @abstractmethod
    def get_recent(self, channel: str, count: int = 10) -> List[Message]:
        ...

    @abstractmethod
    def health_check(self) -> bool:
        ...


class InMemoryBus(MessageBus):
    """In-memory message bus for local development and testing.

    Stores messages in bounded deques and dispatches synchronously.
    """

    def __init__(self, max_per_channel: int = 1000) -> None:
        self._max = max_per_channel
        self._channels: Dict[str, Deque[Message]] = {}
        self._handlers: Dict[str, List[Callable[[Message], None]]] = {}

    def publish(self, channel: str, payload: Dict[str, Any], source: str) -> None:
        msg = Message(
            channel=channel,
            payload=payload,
            timestamp=datetime.now(timezone.utc),
            source=source,
        )
        if channel not in self._channels:
            self._channels[channel] = deque(maxlen=self._max)
        self._channels[channel].append(msg)

        for handler in self._handlers.get(channel, []):
            try:
                handler(msg)
            except Exception:
                logger.exception("Handler error on channel %s", channel)

    def subscribe(self, channel: str, handler: Callable[[Message], None]) -> None:
        self._handlers.setdefault(channel, []).append(handler)

    def get_recent(self, channel: str, count: int = 10) -> List[Message]:
        msgs = self._channels.get(channel, deque())
        return list(msgs)[-count:]

    def health_check(self) -> bool:
        return True


class RedisBus(MessageBus):
    """Redis Streams-backed message bus for production use.

    Uses Redis Streams (XADD/XREAD) for durable, ordered messaging.
    Falls back to InMemoryBus if redis is not available.
    """

    def __init__(self, config: Optional[ControlPlaneConfig] = None) -> None:
        cfg = config or ControlPlaneConfig()
        self._prefix = cfg.channel_prefix
        self._redis = None
        self._handlers: Dict[str, List[Callable[[Message], None]]] = {}

        try:
            import redis
            self._redis = redis.from_url(cfg.redis_url, decode_responses=True)
            self._redis.ping()
            logger.info("Connected to Redis at %s", cfg.redis_url)
        except Exception:
            logger.warning("Redis unavailable — using in-memory fallback")
            self._fallback = InMemoryBus()

    def _stream_name(self, channel: str) -> str:
        return f"{self._prefix}:{channel}"

    def publish(self, channel: str, payload: Dict[str, Any], source: str) -> None:
        msg = Message(
            channel=channel,
            payload=payload,
            timestamp=datetime.now(timezone.utc),
            source=source,
        )
        if self._redis is not None:
            try:
                self._redis.xadd(
                    self._stream_name(channel),
                    {"data": json.dumps(msg.to_dict())},
                    maxlen=5000,
                )
                for handler in self._handlers.get(channel, []):
                    handler(msg)
                return
            except Exception:
                logger.exception("Redis publish failed, using fallback")
        self._fallback.publish(channel, payload, source)

    def subscribe(self, channel: str, handler: Callable[[Message], None]) -> None:
        self._handlers.setdefault(channel, []).append(handler)

    def get_recent(self, channel: str, count: int = 10) -> List[Message]:
        if self._redis is not None:
            try:
                raw = self._redis.xrevrange(
                    self._stream_name(channel), count=count,
                )
                messages = []
                for _id, fields in reversed(raw):
                    data = json.loads(fields["data"])
                    messages.append(Message(
                        channel=data["channel"],
                        payload=data["payload"],
                        timestamp=datetime.fromisoformat(data["timestamp"]),
                        source=data["source"],
                    ))
                return messages
            except Exception:
                logger.exception("Redis read failed")
        return self._fallback.get_recent(channel, count)

    def health_check(self) -> bool:
        if self._redis is not None:
            try:
                return self._redis.ping()
            except Exception:
                return False
        return True


def create_bus(config: Optional[ControlPlaneConfig] = None) -> MessageBus:
    """Factory: create the appropriate message bus backend."""
    cfg = config or ControlPlaneConfig()
    if cfg.backend == "redis":
        return RedisBus(cfg)
    return InMemoryBus()
