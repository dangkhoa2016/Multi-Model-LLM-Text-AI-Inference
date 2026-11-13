"""Redis-backed atomic rate limits and lockout shared by gateway replicas."""
from __future__ import annotations

import hashlib
from uuid import uuid4

from redis import Redis
from redis.exceptions import RedisError

from .auth_guard import AccessGuard
from .config import Settings


class GuardUnavailable(RuntimeError):
    """Shared protection unavailable; never downgrade to process-local state."""


PUBLIC = """
local t=redis.call('TIME')
local now=t[1]*1000+math.floor(t[2]/1000)
for i=1,2 do redis.call('ZREMRANGEBYSCORE',KEYS[i],'-inf',now-60000) end
if redis.call('ZCARD',KEYS[1])>=tonumber(ARGV[1]) or
   redis.call('ZCARD',KEYS[2])>=tonumber(ARGV[2]) then return 60 end
for i=1,2 do
  redis.call('ZADD',KEYS[i],now,ARGV[3])
  redis.call('PEXPIRE',KEYS[i],60000)
end
return 0
"""

AUTH = """
local t=redis.call('TIME')
local now=t[1]*1000+math.floor(t[2]/1000)
local ttl=redis.call('PTTL',KEYS[1])
if ttl>0 then return math.ceil(ttl/1000) end
redis.call('ZREMRANGEBYSCORE',KEYS[3],'-inf',now)
local active=redis.call('ZSCORE',KEYS[3],ARGV[3])
if not active and redis.call('ZCARD',KEYS[3])>=4096 then return 60 end
if ARGV[1]=='1' then
  redis.call('DEL',KEYS[2])
  redis.call('ZREM',KEYS[3],ARGV[3])
  return 0
end
redis.call('ZREMRANGEBYSCORE',KEYS[2],'-inf',now-300000)
redis.call('ZADD',KEYS[2],now,ARGV[2])
redis.call('PEXPIRE',KEYS[2],300000)
if redis.call('ZCARD',KEYS[2])>=3 then
  redis.call('SET',KEYS[1],'1','PX',900000)
  redis.call('DEL',KEYS[2])
  redis.call('ZADD',KEYS[3],now+900000,ARGV[3])
  redis.call('PEXPIRE',KEYS[3],900000)
  return 900
end
redis.call('ZADD',KEYS[3],now+300000,ARGV[3])
redis.call('PEXPIRE',KEYS[3],900000)
return 0
"""


class RedisAccessGuard(AccessGuard):
    def __init__(self, settings: Settings):
        super().__init__(settings)
        self.prefix = "llm-text:{" + settings.redis_namespace + "}:guard:v1:"
        try:
            self.redis = Redis.from_url(
                settings.redis_url, socket_connect_timeout=2, socket_timeout=2,
                retry_on_timeout=False, max_connections=32,
                **({"ssl_cert_reqs": "required", "ssl_check_hostname": True}
                   if settings.redis_url.startswith("rediss://") else {}),
            )
            self.redis.ping()
        except (RedisError, ValueError, TypeError):
            raise GuardUnavailable("Shared gateway protection unavailable") from None

    def _execute(self, script: str, keys: list[str], *args: str | int) -> int:
        try:
            result = self.redis.execute_command("EVAL", script, len(keys), *keys, *args)
            if not isinstance(result, int) or result < 0:
                raise ValueError("Invalid shared guard response")
            return result
        except (RedisError, ValueError, TypeError):
            raise GuardUnavailable("Shared gateway protection unavailable") from None

    @staticmethod
    def _digest(peer: str) -> str:
        return hashlib.sha256(peer.encode()).hexdigest()

    def allow_pre_auth(self, peer: str) -> int | None:
        result = self._execute(
            PUBLIC, [self.prefix + "public", self.prefix + "peer:" + self._digest(peer)],
            self.settings.max_requests_per_minute_per_process,
            self.settings.max_requests_per_minute_per_peer, uuid4().hex,
        )
        return result or None

    def authenticate(self, peer: str, authorization: str | None) -> tuple[str | None, int | None]:
        identified = self.identify(authorization)
        digest = self._digest(peer)
        result = self._execute(
            AUTH, [self.prefix + "blocked:" + digest, self.prefix + "fail:" + digest,
                   self.prefix + "active-failures"],
            int(identified is not None), uuid4().hex, digest,
        )
        return (None, result) if result else (identified, None)
