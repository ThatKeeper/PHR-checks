from app.core.ratelimit import Limits, SlidingWindowLimiter, classify

UUID = "123e4567-e89b-12d3-a456-426614174000"


def test_blocks_after_limit_and_recovers_after_window():
    now = [0.0]
    lim = SlidingWindowLimiter(clock=lambda: now[0])
    assert [lim.hit("ip", 3)[0] for _ in range(3)] == [True, True, True]
    allowed, retry = lim.hit("ip", 3)
    assert not allowed and 1 <= retry <= 60
    now[0] = 60.5
    assert lim.hit("ip", 3)[0]


def test_keys_are_independent():
    lim = SlidingWindowLimiter()
    assert lim.hit("a", 1)[0] and not lim.hit("a", 1)[0] and lim.hit("b", 1)[0]


def test_memory_is_bounded():
    lim = SlidingWindowLimiter(max_keys=50)
    for i in range(500):
        lim.hit(f"k{i}", 5)
    assert len(lim._hits) <= 51


def test_classification():
    lim = Limits(600, 30, 60)
    assert classify("POST", "/api/v1/documents", lim) == ("upload", 30)
    assert classify("POST", "/api/v1/documents/scan", lim) == ("upload", 30)
    assert classify("GET", "/api/v1/financial-statements/pdf", lim) == ("export", 60)
    assert classify("GET", f"/api/v1/documents/{UUID}/download", lim) == ("export", 60)
    assert classify("GET", f"/api/v1/quotations/{UUID}/pdf", lim) == ("export", 60)
    assert classify("GET", "/api/v1/clients", lim) == ("api", 600)
    assert classify("GET", "/api/v1/health", lim) is None
    assert classify("GET", "/static/js/app.js", lim) is None
