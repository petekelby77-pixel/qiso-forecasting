import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

from qiso.stock_intelligence import stock_page
from web_service import Handler


def test_stock_page_is_data_honest_and_contains_starter_symbols():
    page = stock_page()
    assert "Stock Intelligence" in page
    assert "Verified Market Data" in page
    assert "QISO Forecast" in page
    assert "DATA FEED NOT CONNECTED" in page
    assert "data-symbol=\"SPY\"" in page
    assert "data-symbol=\"NVDA\"" in page
    assert "Awaiting quote source" in page
    assert "No probability is being claimed" in page


def test_stocks_http_route():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    try:
        with urllib.request.urlopen(base + "/stocks") as response:
            body = response.read().decode("utf-8")
            assert response.status == 200
            assert "Stock Intelligence" in body
            assert "ROCK CITY READ" in body
        # Confirm the existing Crypto department still renders on this branch.
        with urllib.request.urlopen(base + "/crypto") as response:
            crypto_body = response.read().decode("utf-8")
            assert response.status == 200
            assert "Crypto" in crypto_body

        try:
            urllib.request.urlopen(base + "/stocks/unknown")
        except urllib.error.HTTPError as error:
            assert error.code == 404
        else:
            raise AssertionError("unknown stock route should return 404")
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
