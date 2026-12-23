from lifemanager.serve import redirect_response


def test_redirect_keeps_host_port_and_path():
    head = b"GET /habits?x=1 HTTP/1.1\r\nHost: laptop.local:8443\r\n\r\n"
    r = redirect_response(head, "localhost:8443").decode()
    assert r.startswith("HTTP/1.1 301")
    assert "Location: https://laptop.local:8443/habits?x=1\r\n" in r


def test_redirect_without_host_and_bad_input():
    r = redirect_response(b"GET http://evil/ HTTP/1.1\r\n\r\n", "localhost:8443").decode()
    assert "Location: https://localhost:8443/\r\n" in r
    r = redirect_response(b"GET / HTTP/1.1\r\nHost: a.local\r\nX: y\r\n\r\n", "localhost:8443").decode()
    assert "Location: https://a.local/\r\n" in r
