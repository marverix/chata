import socket

from chata.core import network


def test_random_port_is_free_and_in_range():
    port = network.random_free_port()
    assert port in network.RANDOM_PORTS
    assert network.port_is_free(port)


def test_a_port_somebody_listens_on_is_not_free():
    with socket.socket() as s:
        s.bind((network.LOCAL_HOST, 0))
        s.listen()
        port = s.getsockname()[1]
        assert not network.port_is_free(port)
        assert not network.port_is_free(port, network.ALL_INTERFACES)
