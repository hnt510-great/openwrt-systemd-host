"""Resource-bounded scheduling for the release host. One lane runs one driver at a time."""
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
import os
from pathlib import Path
import threading
import time
from typing import NamedTuple


class Resources(NamedTuple):
    vcpus: int
    mib: int
    guests: int


# Peak simultaneous guests in each driver, including its LAN/WAN peers.
COST = {
    'kernel': Resources(4, 5632, 2),
    'apk': Resources(4, 3584, 2),
    'components': Resources(6, 7168, 3),
    'iso': Resources(6, 7168, 3),
    'network-smoke': Resources(6, 5120, 3),
    'pppoe': Resources(6, 6912, 3),
    'plasma': Resources(6, 5632, 2),
}
LIMIT = {2: Resources(12, 14 * 1024, 6), 3: Resources(16, 18 * 1024, 8)}
LANES = {
    2: (('kernel', 'apk', 'components'), ('network-smoke', 'iso', 'plasma', 'pppoe')),
    3: (('kernel', 'apk'), ('components', 'pppoe'), ('network-smoke', 'plasma', 'iso')),
}


def available_mib():
    for line in Path('/proc/meminfo').read_text().splitlines():
        if line.startswith('MemAvailable:'):
            return int(line.split()[1]) // 1024
    return 0


def capacity(jobs, memory, cpus, load):
    for count in (3, 2):
        budget = LIMIT[count]
        if (jobs >= count and cpus >= budget.vcpus and memory >= budget.mib + 6144
                and load <= cpus - (12 if count == 3 else 8)):
            return count
    return 1


def lanes_for(names, jobs):
    count = capacity(min(jobs, len(names)), available_mib(), len(os.sched_getaffinity(0)),
                     os.getloadavg()[0])
    if count == 1:
        return [list(names)]
    lanes = [[n for n in lane if n in names] for lane in LANES[count]]
    if sorted(names) != sorted(n for lane in lanes for n in lane):
        raise ValueError('Incomplete VM scheduling table')
    return lanes


def usage(names):
    return Resources(*(sum(column) for column in zip(*(COST[n] for n in names))))


def fits(count, active, name, memory):
    if not active:
        return True  # allow a serial run on smaller machines
    if name in ('iso', 'components') and set(active).intersection(('iso', 'components')):
        return False
    demand = usage([*active, name])
    return (memory >= COST[name].mib + 6144
            and all(need <= limit for need, limit in zip(demand, LIMIT[count])))


def schedule(lanes, launch, worker, finish):
    """Only the calling thread owns evidence collection and reporting."""
    pending = [lane.copy() for lane in lanes]
    active = {}
    stop = threading.Event()
    with ThreadPoolExecutor(max_workers=len(lanes)) as pool:
        try:
            while active or any(pending):
                memory = available_mib()
                for index, queue in enumerate(pending):
                    if not queue or index in active or stop.is_set():
                        continue
                    running = [job[0] for job in active.values()]
                    if not fits(len(lanes), running, queue[0], memory):
                        continue
                    name = queue.pop(0)
                    memory -= COST[name].mib
                    start = time.monotonic()
                    directory = launch(name, [*running, name])
                    active[index] = (name, start, directory, pool.submit(worker, name, directory, stop))
                if not active:
                    break
                done, _ = wait([job[-1] for job in active.values()], return_when=FIRST_COMPLETED)
                for index, (name, start, directory, future) in list(active.items()):
                    if future in done:
                        del active[index]
                        if not finish(name, start, directory, future.result()):
                            stop.set()
        finally:
            stop.set()
    return [name for queue in pending for name in queue]
