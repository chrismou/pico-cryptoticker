import time
import network
import urequests as requests
import ujson as json
from picographics import PicoGraphics, DISPLAY_PICO_DISPLAY_2, PEN_P8
from pimoroni import Button
from secrets import WIFI_SSID, WIFI_PASSWORD, FREECRYPTOAPI_KEY

# Display
display = PicoGraphics(display=DISPLAY_PICO_DISPLAY_2, pen_type=PEN_P8)
display.set_backlight(1.0)
WIDTH, HEIGHT = display.get_bounds()

BLACK = display.create_pen(0, 0, 0)
WHITE = display.create_pen(255, 255, 255)
GREEN = display.create_pen(0, 200, 120)
CYAN = display.create_pen(0, 180, 255)
YELLOW = display.create_pen(255, 215, 0)
RED = display.create_pen(255, 60, 60)
GREY = display.create_pen(80, 80, 90)

try:
    display.set_font("bitmap8")
except Exception:
    pass  # fallback to default font

# Buttons
# Pico Display/Pico Display 2.8 buttons are typically on GPIOs A=12, B=13, X=14, Y=15
button_y = Button(15)

# WiFi
def connect_wifi(ssid, password, timeout=20):
    wlan = network.WLAN(network.STA_IF)
    if not wlan.active():
        wlan.active(True)
    if not wlan.isconnected():
        wlan.connect(ssid, password)
        t0 = time.ticks_ms()
        while not wlan.isconnected():
            if time.ticks_diff(time.ticks_ms(), t0) > timeout * 1000:
                return None
            draw_status("Connecting to Wi-Fi...", dots=True)
            time.sleep(0.25)
    return wlan.ifconfig()

# Drawing helpers
def clear(bg_pen=BLACK):
    display.set_pen(bg_pen)
    display.clear()

def draw_text(text, x, y, color=WHITE, scale=2, wrap=WIDTH):
    display.set_pen(color)
    display.text(text, x, y, wrap, scale)


def draw_status(msg, sub=None, dots=False):
    clear()
    draw_text("Crypto Ticker", 8, 8, CYAN, scale=2)
    draw_text(msg + ("." * ((time.ticks_ms() // 300) % 4) if dots else ""), 8, 32, GREY, scale=2)
    if sub:
        draw_text(sub, 8, 56, GREY, scale=2)
    display.update()


def draw_paused():
    clear()
    draw_text("Crypto Ticker", 8, 8, CYAN, scale=2)
    draw_text("Updates Paused", 8, 40, YELLOW, scale=2)
    draw_text("Press Y to continue", 8, 66, GREY, scale=2)
    display.update()

# API
API_URL = "https://api.freecryptoapi.com/v1/getData"  # expects API key
SYMBOLS = ["BTC", "ETH", "XRP"]


def fetch_prices():
    headers = {
        "Authorization": "Bearer " + FREECRYPTOAPI_KEY,
    }

    def to_float(val):
        try:
            if isinstance(val, (int, float)):
                return float(val)
            if isinstance(val, str):
                return float(val.replace(",", ""))
        except Exception:
            return None
        return None

    prices = {}

    # Docs say you can bulk request but it doesn't actually work - might be a subscription level issue
    #  So instead, loop through and request each individually
    for sym in SYMBOLS:
        url = API_URL + "?symbol=" + sym
        data = None
        try:
            r = requests.get(url, headers=headers)
            try:
                data = r.json()
            finally:
                r.close()
        except Exception as e:
            # Per‑symbol failure; record None and continue
            prices[sym] = None
            continue

        # Normalize response for this one symbol
        try:
            if isinstance(data, dict) and isinstance(data.get("symbols"), list):
                for item in data.get("symbols"):
                    if not isinstance(item, dict):
                        continue
                    s2 = (item.get("symbol") or item.get("asset") or item.get("ticker") or "").upper()
                    price = item.get("last") or item.get("price") or item.get("rate") or item.get("usd")
                    p = to_float(price)
                    if s2 == sym and p is not None:
                        prices[sym] = p
                        break
                else:
                    prices.setdefault(sym, None)
            else:
                prices.setdefault(sym, None)
        except Exception:
            prices.setdefault(sym, None)

    # If all failed, raise to trigger backoff/display
    if not any(p is not None for p in prices.values()):
        raise RuntimeError("Unexpected API response (all symbols failed)")

    # Ensure all symbols present
    for s in SYMBOLS:
        prices.setdefault(s, None)
    return prices


def format_price(p):
    if p is None:
        return "--"
    # Format with thousands and 2 decimals for readability
    try:
        if p >= 100:
            return "${:,.2f}".format(p)
        elif p >= 1:
            return "${:,.4f}".format(p)
        else:
            return "${:,.6f}".format(p)
    except Exception:
        return str(p)


# Main loop
last_ok = None
retry_delay = 5  # seconds, increases on failure up to 60
paused = False

cfg = connect_wifi(WIFI_SSID, WIFI_PASSWORD, timeout=25)
if not cfg:
    draw_status("Wi-Fi failed", sub="Check secrets.py", dots=False)
    time.sleep(3)

while True:
    # Allow immediate pause toggle at the top of the loop
    if button_y.read():
        paused = not paused
        # Debounce: wait for release
        while button_y.read():
            time.sleep(0.05)

    if paused:
        draw_paused()
        # Stay paused until Y is pressed again
        while True:
            if button_y.read():
                # wait for release then unpause
                while button_y.read():
                    time.sleep(0.05)
                paused = False
                break
            time.sleep(0.1)
        continue

    try:
        draw_status("Fetching prices", dots=True)
        prices = fetch_prices()
        last_ok = time.localtime()
        retry_delay = 5

        # Render screen
        clear()
        draw_text("Crypto Prices", 8, 6, CYAN, scale=2)
        if last_ok:
            ts = "{:02d}:{:02d}:{:02d}".format(last_ok[3], last_ok[4], last_ok[5])
            draw_text("Updated: " + ts, 8, 28, GREY, scale=1)

        y = 52
        line_h = 24

        #TODO set this up to loops through the selected symbols

        # BTC
        draw_text("BTC:", 8, y, YELLOW, scale=2)
        draw_text(format_price(prices.get("BTC")), 90, y, WHITE, scale=2)
        y += line_h
        # ETH
        draw_text("ETH:", 8, y, GREEN, scale=2)
        draw_text(format_price(prices.get("ETH")), 90, y, WHITE, scale=2)
        y += line_h
        # XRP
        draw_text("XRP:", 8, y, CYAN, scale=2)
        draw_text(format_price(prices.get("XRP")), 90, y, WHITE, scale=2)

        display.update()

        # Wait before next refresh, but poll for pause
        total = 60.0
        step = 0.1
        elapsed = 0.0
        while elapsed < total:
            if button_y.read():
                # Enter paused state
                while button_y.read():
                    time.sleep(0.05)
                paused = True
                break
            time.sleep(step)
            elapsed += step

    except Exception as e:
        # Show error and retry with backoff
        clear()
        draw_text("Error fetching", 8, 8, RED, scale=2)
        draw_text(str(e)[:WIDTH // 8], 8, 32, GREY, scale=1)
        display.update()
        # Backoff wait, but allow pausing
        wait = retry_delay
        elapsed = 0.0
        step = 0.1
        while elapsed < wait:
            if button_y.read():
                while button_y.read():
                    time.sleep(0.05)
                paused = True
                break
            time.sleep(step)
            elapsed += step
        retry_delay = min(60, retry_delay * 2)