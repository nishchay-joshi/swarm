"""Execute one job through a transport and describe what happened."""

from collections.abc import Awaitable, Callable, Sequence

from trafficlab.engine.clock import Clock
from trafficlab.models import Job, Origin, Outcome
from trafficlab.transport.base import Request, Transport, TransportError, TransportTimeoutError

Handler = Callable[[Job], Awaitable[Outcome]]


def transport_handler(
    transport: Transport,
    requests: Sequence[Request],
    expected: Sequence[frozenset[int] | None],
    clock: Clock,
) -> Handler:
    async def handle(job: Job) -> Outcome:
        started = clock.now()
        try:
            response = await transport.send(requests[job.endpoint])
        except TransportError as error:
            timed_out = isinstance(error, TransportTimeoutError)
            return Outcome(
                job,
                Origin.CLIENT_TIMEOUT if timed_out else Origin.TRANSPORT,
                started,
                clock.now(),
                error_kind=error.kind,
            )
        finished = clock.now()
        allowed = expected[job.endpoint]
        success = response.status in allowed if allowed else 200 <= response.status < 400
        return Outcome(
            job,
            Origin.SERVER,
            started,
            finished,
            response.status,
            success,
            response.bytes_received,
            server_timing_ms=response.server_timing_ms,
        )

    return handle
