"""Count visits to this app. Nothing about the visitors is known or saved."""

import threading

# Put this in a script on each page. Opening the site is a visit: by its address,
# a bookmark, or a link on another site. Going from page to page inside the site,
# refreshing, and going back are not.
VISIT_SCRIPT = """
{
  const count = () => {
    const opened = performance.getEntriesByType("navigation")[0]?.type === "navigate";
    const inside = document.referrer && new URL(document.referrer).origin === location.origin;
    if (opened && !inside) fetch("/visit", { method: "POST", keepalive: true });
  };
  // A browser can load a page before the person decides to open it.
  if (document.prerendering) document.addEventListener("prerenderingchange", count, { once: true });
  else count();
}
"""


class Visits:
    def __init__(self):
        self.count = 0  # since the app started
        self.lock = threading.Lock()

    def add(self):
        with self.lock:
            self.count += 1
