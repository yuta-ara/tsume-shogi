"""Pool of persistent one-thread Shidare workers, one process per thread."""
from concurrent.futures import ThreadPoolExecutor
import subprocess
import threading


def requests(program, lines, jobs):
    local = threading.local()
    children = []

    def start():
        local.proc = subprocess.Popen(['./'+program], stdin=subprocess.PIPE,
                                      stdout=subprocess.PIPE, text=True)
        children.append(local.proc)

    def send(line):
        p = local.proc
        print(line, file=p.stdin, flush=True)
        result = p.stdout.readline()
        if not result:
            raise RuntimeError(program+' exited without a result')
        return result.strip()

    try:
        with ThreadPoolExecutor(jobs, initializer=start) as pool:
            for chunk in lines:
                yield list(pool.map(send, chunk))
    finally:
        for proc in children:
            proc.stdin.close()
            proc.wait()
            proc.stdout.close()


def budget(n, attempt=0):
    scale = 3**min(attempt, 2)
    return (35000 if n < 45 else 75000)*scale, 700*scale
