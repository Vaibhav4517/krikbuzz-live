"""Bounded, non-queuing access to an OpenAI-compatible text endpoint."""
import asyncio
import hashlib
import json
import logging
import math
import time
from collections import OrderedDict, deque
from email.utils import parsedate_to_datetime

import aiohttp

log = logging.getLogger(__name__)


class ProviderFailure(Exception):
    def __init__(self,status,delay):
        self.status=status
        self.delay=delay


def retry_delay(header, body):
    """Read Retry-After (seconds or an HTTP date) and Google RetryInfo."""
    delay = 0
    if header:
        try:
            delay = int(header)
        except ValueError:
            try:
                delay = parsedate_to_datetime(header).timestamp() - time.time()
            except (ValueError, TypeError, OverflowError):
                pass
    try:
        for detail in body["error"]["details"]:
            seconds = float(detail.get("retryDelay", "0s").removesuffix("s"))
            if math.isfinite(seconds):
                delay = max(delay, seconds)
    except (KeyError, AttributeError, ValueError, TypeError):
        pass
    return max(0, math.ceil(delay))


class ModelClient:
    def __init__(self, rpm=5, clock=time.monotonic):
        self.rpm = max(1, rpm)
        self.clock = clock
        self.starts = deque()
        self.pending = {}
        self.cache = OrderedDict()
        self.session = None
        self.failures = 0
        self.until = 0
        self.reason = None
        self.calls = self.hits = self.skipped = 0
        self.backup_calls = 0
        self.primary_until = 0

    async def start(self):
        self.session = aiohttp.ClientSession()

    async def close(self):
        if self.session:
            await self.session.close()
            self.session = None

    def status(self):
        now = self.clock()
        budget_until = self.starts[0]+60 if len(self.starts)>=self.rpm else 0
        remaining = max(0, math.ceil(max(self.until,budget_until)-now))
        reason = self.reason if self.until>now else "minute limit"
        return dict(state="cooldown" if remaining else "ready", retryAfter=remaining,
                    reason=reason if remaining else None, requests=self.calls,
                    cacheHits=self.hits, skipped=self.skipped, requestsPerMinute=self.rpm,
                    backupRequests=self.backup_calls)

    def pause(self, reason, minimum=0):
        # A late error from another in-flight request must not shorten a pause.
        now = self.clock()
        if now >= self.until:
            self.failures += 1
            self.reason = reason
            base = 60 if reason == "HTTP 429" else 10
            delay = max(minimum, min(900, base * 2**min(self.failures-1, 7)))
            self.until = now + delay
            log.warning("Model %s. Pausing new requests for %ds. Local fallbacks active.", reason, delay)
        else:
            self.until = max(self.until, now+minimum)

    def reserve(self, background, *, retry=False):
        now = self.clock()
        while self.starts and self.starts[0] <= now-60:
            self.starts.popleft()
        # Keep capacity for chat and questions. Only one probe can leave a cooldown.
        limit = max(1,self.rpm-2) if background else self.rpm
        if now < self.until or len(self.starts) >= limit or len(self.pending)-int(retry) >= (1 if self.failures else 2):
            self.skipped += 1
            return False
        self.starts.append(now)
        self.calls += 1
        return True

    async def request(self, url, key, payload, *, timeout, background=False, allowed=(), ttl=0, backup=None):
        # Store only a digest and a validated label/template, never the question,
        # the chat text, a score, or a completed commentary line.
        identity = hashlib.sha256(json.dumps([url,payload],sort_keys=True).encode()).digest()
        cached = self.cache.get(identity)
        if cached and cached[0] > self.clock() and cached[1] in allowed:
            self.cache.move_to_end(identity)
            self.hits += 1
            return cached[1]
        if identity in self.pending:
            return await asyncio.shield(self.pending[identity])
        if not self.reserve(background):
            return ""

        future = self.pending[identity] = asyncio.get_running_loop().create_future()
        result = ""
        try:
            # The server reuses a session. One-shot CLI checks own their session.
            if self.session:
                result = await self._attempt(self.session,url,key,payload,timeout,backup,background)
            else:
                async with aiohttp.ClientSession() as session:
                    result = await self._attempt(session,url,key,payload,timeout,backup,background)
            if result and result.lower() in allowed:
                result = result.lower()
            if result and ttl and result in allowed:
                self.cache[identity] = (self.clock()+ttl,result)
                self.cache.move_to_end(identity)
                if len(self.cache)>512:
                    self.cache.popitem(last=False)
            return result
        except ProviderFailure as err:
            self.pause(f"HTTP {err.status}",err.delay)
        except (TimeoutError, aiohttp.ClientError, OSError) as err:
            self.pause(type(err).__name__)
        except (KeyError, IndexError, ValueError, TypeError, AttributeError):
            self.pause("invalid response")
        finally:
            self.pending.pop(identity)
            future.set_result(result)
        return ""

    async def _attempt(self,session,url,key,payload,timeout,backup,background):
        if not backup:
            return await self._send(session,url,key,payload,timeout)
        alternate_key,alternate_payload=backup
        # Both attempts share the caller's deadline and rolling request budget.
        async with asyncio.timeout(timeout):
            if self.clock()>=self.primary_until:
                try:
                    return await self._send(session,url,key,payload,timeout*.55)
                except ProviderFailure as err:
                    # Never rotate keys for project quota limits or invalid input.
                    if err.status not in (401,403,404,408,500,502,503,504):
                        raise
                    self.primary_until=self.clock()+max(30,err.delay)
                    if not self.reserve(background,retry=True):
                        raise
                except (TimeoutError,aiohttp.ClientError,OSError):
                    self.primary_until=self.clock()+30
                    if not self.reserve(background,retry=True):
                        raise
            self.backup_calls+=1
            return await self._send(session,url,alternate_key,alternate_payload,timeout)

    async def _send(self,session,url,key,payload,timeout):
        async with session.post(url,headers={"Authorization":"Bearer "+key},
                                json=payload,allow_redirects=False,
                                timeout=aiohttp.ClientTimeout(total=timeout)) as response:
            if not 200 <= response.status < 300:
                delay = retry_delay(response.headers.get("Retry-After"),{})
                if response.status == 429:
                    try:
                        body = await response.json(content_type=None)
                        delay = max(delay, retry_delay(None,body))
                    except (ValueError, aiohttp.ClientError, TimeoutError):
                        pass
                elif 400 <= response.status < 500 and response.status != 408:
                    delay = max(delay,300)
                raise ProviderFailure(response.status,delay)
            value = (await response.json())["choices"][0]["message"]["content"].strip()
            if "response_format" in payload:
                value = json.loads(value)["line"]
            if not isinstance(value,str) or not value:
                raise ValueError("Empty model response")
            if self.clock() >= self.until:
                self.failures = 0
                self.reason = None
            return value
