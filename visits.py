"""Count visits to this app. Nothing about the visitors is saved."""

import threading
import time

# Opening more pages within this time of the last one is still the same visit.
VISIT_SECONDS = 30 * 60


def visitor_address(request):
    """Return the address of the device that sent an HTTP request."""
    address = request.client_address[0]
    if address in ("127.0.0.1", "::1"):
        # Tailscale passes requests on from the Pi itself, and adds the device.
        address = request.headers.get("X-Forwarded-For", address)
    return address


class Visits:
    def __init__(self, clock=time.monotonic):
        self.count = 0  # since the app started
        self.clock = clock
        self.seen = {}  # when each address last opened a page
        self.lock = threading.Lock()

    def page_opened(self, address, count=True):
        """Count a visit, unless the address was here a short time ago."""
        with self.lock:
            now = self.clock()
            self.seen = {
                known: seen for known, seen in self.seen.items() if now - seen < VISIT_SECONDS
            }
            if count and address not in self.seen:
                self.count += 1
            self.seen[address] = now
