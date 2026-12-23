"""Which address and port the server listens on. Pure logic, no Qt."""
import os
import random
import socket

LOCAL_HOST = "127.0.0.1"
ALL_INTERFACES = "0.0.0.0"
RANDOM_PORTS = range(51000, 52001)


def port_is_free(port: int, host: str = LOCAL_HOST) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        if os.name == "posix":  # as the server does; on Windows this flag would let us "bind" a port in use
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind((host, port))
        except OSError:
            return False
    return True


def random_free_port(host: str = LOCAL_HOST) -> int | None:
    """A free port from `RANDOM_PORTS`, or None when all of them are taken."""
    return next((p for p in random.sample(RANDOM_PORTS, len(RANDOM_PORTS)) if port_is_free(p, host)), None)
