"""Seat switching and independent requests for explicitly configured multi-seat campaigns."""
from concurrent.futures import ThreadPoolExecutor


def switch(tag, year, month, actor):
    from bridge.engine import PAUSED, and_, at, console, state
    from bridge.config import TAGS
    if tag not in TAGS or len(TAGS) < 2:
        raise ValueError("unregistered cabinet")
    guard = and_(PAUSED, at(year, month), "Not(" + actor + ".IsLocalPlayer)")
    return state("take_" + tag, guard, [console("tag " + tag)], .05)


def vote(decide, jobs, provider):
    # One request receives exactly one packet and that seat's own completed history.
    with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
        futures = {tag: pool.submit(decide, packet, history, provider=provider)
                   for tag, (packet, history) in jobs.items()}
        return {tag: future.result() for tag, future in futures.items()}
